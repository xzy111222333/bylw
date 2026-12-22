"""Chinese sentence-transformer methods in an isolated CPU environment.

Setup from the repository root (Python 3.11 and uv are required)::

    uv venv --python 3.11 prototype/data/semantic/.venv
    uv pip sync --python prototype/data/semantic/.venv/Scripts/python.exe prototype/backend/requirements-semantic.txt --extra-index-url https://download.pytorch.org/whl/cpu
    prototype/data/semantic/.venv/Scripts/python.exe prototype/backend/semantic.py --setup

On POSIX use .venv/bin/python. classify() itself uses only the standard library.
All trained weights and downloaded artifacts stay in prototype/data/semantic.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1] / "data" / "semantic"
MODEL_ID = "BAAI/bge-small-zh-v1.5"
MODEL_REVISION = "7999e1d3359715c523056ef9478215996d62a620"
BASE = ROOT / "base" / MODEL_REVISION
FILES = ["1_Pooling/config.json", "config.json", "config_sentence_transformers.json",
         "model.safetensors", "modules.json", "sentence_bert_config.json",
         "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json", "vocab.txt"]
PARAMS = {"max_seq_length": 128, "batch_size": 8, "max_steps": 12,
          "num_iterations": 4, "body_learning_rate": 2e-5,
          "sampling_strategy": "oversampling", "torch_threads": 2,
          "nearest_min_similarity": 0.5, "prototype_min_similarity": 0.35,
          "setfit_min_probability": 0.35, "implementation": 2}


def classify(parts, spec, methods):
    """Return method results with predictions aligned to parts, or per-method errors."""
    methods = list(dict.fromkeys(methods))
    if not methods:
        return {}
    unknown = set(methods) - {"nearest", "prototype", "setfit"}
    if unknown:
        raise ValueError(f"Unknown semantic methods: {sorted(unknown)}")
    python = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        return {name: {"error": "Semantic environment is missing. Run the setup commands in semantic.py."}
                for name in methods}
    started = time.perf_counter()
    environment = dict(os.environ, PYTHONUTF8="1", TOKENIZERS_PARALLELISM="false",
                       HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_OFFLINE="1")
    environment.pop('RESEARCH_GPT_API_KEY', None)
    try:
        run = subprocess.run([str(python), str(Path(__file__).resolve()), "--worker"],
                             input=json.dumps({"parts": parts, "spec": spec, "methods": methods}, ensure_ascii=False),
                             capture_output=True, text=True, encoding="utf-8", env=environment,
                             timeout=900, check=False)
        if run.returncode:
            raise RuntimeError(f"Semantic subprocess exited {run.returncode}: {run.stderr[-6000:]}")
        result = json.loads(run.stdout)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        for value in result.values():
            value.setdefault("meta", {})["subprocess_total_ms"] = elapsed
        return result
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        return {name: {"error": str(exc)} for name in methods}


def _download():
    from huggingface_hub import snapshot_download
    snapshot_download(MODEL_ID, revision=MODEL_REVISION, local_dir=str(BASE), allow_patterns=FILES)
    print(json.dumps({"model": MODEL_ID, "revision": MODEL_REVISION, "path": str(BASE)}))


def _fingerprint(spec):
    value = {"model": MODEL_ID, "revision": MODEL_REVISION, "parameters": PARAMS, "spec": spec}
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _worker(payload):
    import numpy as np
    import torch
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(PARAMS["torch_threads"])
    parts, spec, methods = payload["parts"], payload["spec"], payload["methods"]
    fingerprint = _fingerprint(spec)
    meta = {"model": MODEL_ID, "revision": MODEL_REVISION, "spec_version": spec.get("version"),
            "fingerprint": fingerprint, "seed": spec.get("seed", 42), "device": "cpu",
            "parameters": PARAMS, "training_rows": len(spec["train"]),
            "taxonomy_fingerprint": spec["fingerprint"], "training_coverage": spec["training_coverage"]}
    result = {}
    if not parts:
        return {name: {"ms": 0, "predictions": [], "meta": meta} for name in methods}
    categories = spec["categories"]
    behaviors = spec["behaviors"]
    train = spec["train"]
    knowledge_ids = {row["id"] for row in categories}
    behavior_ids = {row["id"] for row in behaviors}
    if any(row["knowledge_id"] not in knowledge_ids or
           (row["manifestation_id"] is not None and row["manifestation_id"] not in behavior_ids) for row in train):
        raise ValueError("Training labels must belong to the supplied category and behavior definitions")
    missing = [name for name in FILES if not (BASE / name).is_file()]
    if missing:
        raise RuntimeError(f"Pinned model files are missing: {missing}. Run semantic.py --setup in its isolated environment.")
    base = None
    vectors = None
    train_vectors = None
    definition_vectors = None
    behavior_vectors = None

    def encode(model, texts):
        return model.encode(texts, batch_size=16, normalize_embeddings=True,
                            convert_to_numpy=True, show_progress_bar=False)

    def allowed(part):
        module = part.get("module")
        return [i for i, row in enumerate(categories) if row["module"] == module]

    for method in methods:
        started = time.perf_counter()
        try:
            method_meta = dict(meta)
            predictions = []
            if method in ("nearest", "prototype"):
                if base is None:
                    base = SentenceTransformer(str(BASE), device="cpu", local_files_only=True)
                    base.max_seq_length = PARAMS["max_seq_length"]
                    vectors = encode(base, [part["text"] for part in parts])
                if method == "nearest":
                    if not train:
                        raise ValueError("Nearest example retrieval requires training examples")
                    if train_vectors is None:
                        train_vectors = encode(base, [row["text"] for row in train])
                    similarities = vectors @ train_vectors.T
                    for part, scores in zip(parts, similarities):
                        ids = {categories[i]["id"] for i in allowed(part)}
                        indices = [i for i, row in enumerate(train) if row["knowledge_id"] in ids]
                        rank = sorted(indices, key=lambda i: float(scores[i]), reverse=True)
                        candidates = list(dict.fromkeys(train[i]["knowledge_id"] for i in rank))[:3]
                        index = rank[0] if rank else None
                        score = float(scores[index]) if index is not None else None
                        accepted = score is not None and score >= PARAMS["nearest_min_similarity"]
                        predictions.append({"knowledge_id": train[index]["knowledge_id"] if accepted else None,
                                            "manifestation_id": train[index]["manifestation_id"] if accepted else None,
                                            "candidates": candidates, "similarity": score,
                                            "neighbor_index": index, "abstained": not accepted})
                else:
                    if definition_vectors is None:
                        definition_vectors = encode(base, [f'{row["name"]}。{row["definition"]}' for row in categories])
                        behavior_vectors = encode(base, [f'{row["name"]}。{row["definition"]}' for row in behaviors])
                    similarities = vectors @ definition_vectors.T
                    behavior_similarities = vectors @ behavior_vectors.T
                    for part, scores, b_scores in zip(parts, similarities, behavior_similarities):
                        rank = sorted(allowed(part), key=lambda i: float(scores[i]), reverse=True)[:3]
                        index = rank[0] if rank else None
                        score = float(scores[index]) if index is not None else None
                        b_index = int(np.argmax(b_scores))
                        b_score = float(b_scores[b_index])
                        accepted = score is not None and score >= PARAMS["prototype_min_similarity"]
                        predictions.append({"knowledge_id": categories[index]["id"] if accepted else None,
                                            "manifestation_id": behaviors[b_index]["id"] if accepted and b_score >= PARAMS["prototype_min_similarity"] else None,
                                            "candidates": [categories[i]["id"] for i in rank],
                                            "candidate_scores": [float(scores[i]) for i in rank],
                                            "similarity": score, "manifestation_similarity": b_score,
                                            "abstained": not accepted})
                method_meta["score_type"] = "cosine_similarity"
            else:
                models, cache_hit = _setfit_models(spec, fingerprint)
                method_meta["cache_hit"] = cache_hit
                method_meta["score_type"] = "classifier_probability"
                texts = [part["text"] for part in parts]
                probabilities = {key: model.predict_proba(texts, as_numpy=True)
                                 for key, model in models.items()}
                for position, part in enumerate(parts):
                    allowed_ids = {categories[i]["id"] for i in allowed(part)}
                    prediction = {}
                    for key, model in models.items():
                        scores = probabilities[key][position]
                        classes = list(model.model_head.classes_)
                        rank = [i for i, label in enumerate(classes) if key != "knowledge_id" or str(label) in allowed_ids]
                        rank.sort(key=lambda i: float(scores[i]), reverse=True)
                        index = rank[0] if rank else None
                        score = float(scores[index]) if index is not None else None
                        prediction[key] = str(classes[index]) if score is not None and score >= PARAMS["setfit_min_probability"] else None
                        prediction[key + '_top'] = str(classes[index]) if index is not None else None
                        prediction[key + "_probability"] = score
                        if key == "knowledge_id":
                            prediction["candidates"] = [str(classes[i]) for i in rank[:3]]
                    prediction["abstained"] = prediction["knowledge_id"] is None
                    if prediction["abstained"]:
                        prediction["manifestation_id"] = None
                    predictions.append(prediction)
            result[method] = {"ms": round((time.perf_counter() - started) * 1000, 2),
                              "predictions": predictions, "meta": method_meta}
        except Exception as exc:
            result[method] = {"ms": round((time.perf_counter() - started) * 1000, 2),
                              "error": f"{type(exc).__name__}: {exc}", "meta": meta}
    return result


def _setfit_models(spec, fingerprint):
    from datasets import Dataset
    from filelock import FileLock
    from setfit import SetFitModel, Trainer, TrainingArguments
    from transformers import set_seed

    seed = int(spec.get("seed", 42))
    cache = ROOT / "trained" / fingerprint
    cache.mkdir(parents=True, exist_ok=True)
    with FileLock(str(cache / "training.lock"), timeout=850):
        complete = cache / "complete.json"
        hit = complete.is_file()
        models = {}
        for key in ("knowledge_id", "manifestation_id"):
            destination = cache / key
            if hit:
                models[key] = SetFitModel.from_pretrained(str(destination), device="cpu", local_files_only=True)
                continue
            set_seed(seed)
            model = SetFitModel.from_pretrained(str(BASE), device="cpu",
                                               head_params={"max_iter": 1000, "random_state": seed},
                                               local_files_only=True)
            model.model_body.max_seq_length = PARAMS["max_seq_length"]
            labeled = [row for row in spec["train"] if row[key] is not None]
            dataset = Dataset.from_dict({"text": [row["text"] for row in labeled],
                                         "label": [row[key] for row in labeled]})
            args = TrainingArguments(output_dir=str(cache / (key + "-trainer")),
                                     batch_size=PARAMS["batch_size"],
                                     max_steps=PARAMS["max_steps"],
                                     num_iterations=PARAMS["num_iterations"],
                                     sampling_strategy=PARAMS["sampling_strategy"],
                                     body_learning_rate=PARAMS["body_learning_rate"],
                                     max_length=PARAMS["max_seq_length"],
                                     seed=seed, use_amp=False, report_to="none",
                                     save_strategy="no", logging_strategy="no",
                                     show_progress_bar=False)
            trainer = Trainer(model=model, args=args, train_dataset=dataset)
            trainer.train()
            model.save_pretrained(str(destination))
            models[key] = model
        if not hit:
            complete.write_text(json.dumps({"fingerprint": fingerprint, "parameters": PARAMS,
                                            "seed": seed}, ensure_ascii=False), encoding="utf-8")
        return models, hit


def _main():
    if sys.argv[1:] == ["--setup"]:
        _download()
    elif sys.argv[1:] == ["--worker"]:
        # Third-party training messages must not corrupt the JSON stdout protocol.
        import contextlib
        payload = json.load(sys.stdin)
        with contextlib.redirect_stdout(sys.stderr):
            try:
                result = _worker(payload)
            except Exception as exc:
                result = {name: {"error": f"{type(exc).__name__}: {exc}"} for name in payload["methods"]}
        print(json.dumps(result, ensure_ascii=False))
    else:
        raise SystemExit("Use --setup, --worker, or import classify(parts, spec, methods)")


if __name__ == "__main__":
    _main()
