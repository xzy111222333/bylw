import copy
import json
import tempfile
import unittest
from pathlib import Path

import review_submissions as r
import human_tasks as h


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.release = {
            "schema": "human-task-0.1",
            "release_hash": "release-a",
            "annotator": "甲",
            "handbook_version": "v1",
            "categories": [{"id": "E001", "module": "Excel"}],
            "manifestations": [{"id": "M02"}, {"id": "M09"}, {"id": "M07"}],
            "item_status": h.h.ITEM_STATUS,
            "record_status": h.h.RECORD_STATUS,
            "records": [{"presentation_id": "T1", "module": "Excel", "text": "结果为3，应为4。扣1分"}],
        }
        self.mapping = {"release_hash": "release-a", "presentation_to_record": {"T1": "R0001"}}
        self.base_item = {
            "id": "I1", "object": "结果", "evidence": [{"quote": "结果为3，应为4", "occurrence": 1}],
            "status": "明确错误", "knowledge_id": "E001", "new_category": "", "manifestation_id": "M02",
            "actual": "3", "expected": "4", "quantity": None, "uncertainty": "",
        }
        self.base_record = {
            "presentation_id": "T1", "complete": True, "no_entries_reason": "", "items": [self.base_item],
            "states": [], "deductions": [{"id": "D1", "evidence": [{"quote": "扣1分", "occurrence": 1}], "amount": 1, "status": "扣分", "entry_ids": ["I1"], "scope": "结果", "scope_known": True}], "unresolved": "",
        }

    def tearDown(self):
        self.tmp.cleanup()

    def write_side(self, name, release, mapping, record):
        release_path = self.root / f"release_{name}.json"
        mapping_path = self.root / f"mapping_{name}.json"
        submission_path = self.root / f"submission_{name}.json"
        release_path.write_text(json.dumps(release, ensure_ascii=False), encoding="utf-8")
        mapping_path.write_text(json.dumps(mapping, ensure_ascii=False), encoding="utf-8")
        submission = {"schema": "human-label-0.1", "release_hash": release["release_hash"], "annotator": release["annotator"], "handbook_version": release["handbook_version"], "records": [record]}
        submission_path.write_text(json.dumps(submission, ensure_ascii=False), encoding="utf-8")
        return release_path, mapping_path, submission_path

    def test_exact_evidence_and_field_disagreement(self):
        left = copy.deepcopy(self.base_record)
        right = copy.deepcopy(self.base_record)
        right["items"][0]["knowledge_id"] = "E001"
        right["items"][0]["uncertainty"] = "存在疑义"
        right["presentation_id"] = "T1"
        release_b = copy.deepcopy(self.release)
        release_b["release_hash"] = "release-b"
        release_b["annotator"] = "乙"
        mapping_b = {"release_hash": "release-b", "presentation_to_record": {"T1": "R0001"}}
        a = self.write_side("a", self.release, self.mapping, left)
        b = self.write_side("b", release_b, mapping_b, right)
        output = self.root / "review.json"
        args = type("Args", (), {"release_left": a[0], "mapping_left": a[1], "submission_left": a[2], "release_right": b[0], "mapping_right": b[1], "submission_right": b[2]})()
        result = r.compare(args)
        self.assertTrue(result["validation"]["both_mechanically_valid"])
        self.assertEqual(result["summary"]["exact_item_pairs"], 1)
        self.assertEqual(result["summary"]["records_with_item_disagreements"], 1)
        self.assertIn("uncertainty", result["records"][0]["item_disagreements"][0]["fields"])

    def test_different_split_is_not_forced(self):
        left = copy.deepcopy(self.base_record)
        right = copy.deepcopy(self.base_record)
        right["items"][0]["evidence"] = [{"quote": "结果为3", "occurrence": 1}]
        right["items"][0]["object"] = "实际结果"
        release_b = copy.deepcopy(self.release)
        release_b["release_hash"] = "release-b"
        release_b["annotator"] = "乙"
        mapping_b = {"release_hash": "release-b", "presentation_to_record": {"T1": "R0001"}}
        a = self.write_side("a", self.release, self.mapping, left)
        b = self.write_side("b", release_b, mapping_b, right)
        args = type("Args", (), {"release_left": a[0], "mapping_left": a[1], "submission_left": a[2], "release_right": b[0], "mapping_right": b[1], "submission_right": b[2]})()
        result = r.compare(args)
        self.assertEqual(result["summary"]["exact_item_pairs"], 0)
        self.assertTrue(result["records"][0]["item_unresolved"])

    def test_duplicate_mapping_is_rejected(self):
        bad = {"release_hash": "release-a", "presentation_to_record": {"T1": "R0001", "T2": "R0001"}}
        with self.assertRaises(ValueError):
            r.mapping_lookup(bad, self.release)


if __name__ == "__main__":
    unittest.main()



