"""Resume automatic workspace review without overwriting human decisions."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import uuid


def fingerprint(record):
    data = [record['text'], record['text_version'], record['adopted_source'],
            record['sources_meta'].get(record['adopted_source'], {}).get('output_id', '')]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def protected(record):
    return bool(record.get('review_completed') or record.get('manual_issues') or any(
        item.get('decision') for items in record['models'].values() for item in items))


def publish(db, teacher, record, result, current):
    if protected(current) or fingerprint(current) != fingerprint(record):
        return False
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    state = db.execute('SELECT * FROM ws_record_state WHERE teacher_id=? AND record_id=?',
                       (teacher, record['id'])).fetchone()
    if state and (state['review_completed'] or state['text_version'] != record['text_version']
                  or state['updated_at'] != record.get('updated_at', '')):
        return False
    for table in ('ws_item_decisions', 'ws_manual_issues', 'ws_deduction_revisions'):
        if db.execute(f'SELECT 1 FROM {table} WHERE teacher_id=? AND record_id=? LIMIT 1',
                      (teacher, record['id'])).fetchone():
            return False
    now = datetime.now(timezone.utc).isoformat()
    db.execute('''INSERT INTO ws_analysis_outputs
        (id,teacher_id,record_id,job_id,method,taxonomy_version,text_version,
         items_json,groups_json,raw_meta_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
        ('OUT-' + uuid.uuid4().hex, teacher, record['id'], '', 'llm-review',
         result['meta']['taxonomy_version'], record['text_version'],
         json.dumps(result['items'], ensure_ascii=False), json.dumps(result['groups'], ensure_ascii=False),
         json.dumps(result['meta'], ensure_ascii=False), now))
    db.execute('''INSERT INTO ws_record_state
        (teacher_id,record_id,text_version,adopted_source,updated_at) VALUES(?,?,?,?,?)
        ON CONFLICT(teacher_id,record_id) DO UPDATE SET
        adopted_source=excluded.adopted_source,updated_at=excluded.updated_at''',
        (teacher, record['id'], record['text_version'], 'llm-review', now))
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ids', nargs='*')
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--refresh', action='store_true')
    args = parser.parse_args()
    import app
    from auth import DEMO_USER_ID
    from workspace_core import load_teacher_dataset
    from workspace_exec import execute_single_record
    from review_attention import attention
    def dataset():
        return load_teacher_dataset(app.db_session, app.load_comments, lambda: app.DATA_FILE, DEMO_USER_ID)['records']
    records = dataset()
    chosen = [r for r in records if (not args.ids or r['id'] in args.ids)
              and not protected(r) and (args.refresh or r['adopted_source'] != 'llm-review')]
    if args.limit is not None:
        chosen = chosen[:args.limit]
    root = app.DB_FILE.parent / 'automatic-review'
    root.mkdir(parents=True, exist_ok=True)
    def work(record):
        path = root / (record['id'] + '-' + fingerprint(record) + '.json')
        if path.exists():
            result = json.loads(path.read_text(encoding='utf-8'))
        else:
            try:
                items, groups, meta = execute_single_record(record, 'llm-review')
            except Exception as exc:
                failure = dict(id=record['id'], error=str(exc), meta=getattr(exc, 'meta', {}))
                path.with_suffix('.failed.json').write_text(json.dumps(failure, ensure_ascii=False), encoding='utf-8')
                raise
            result = dict(items=items, groups=groups, meta=meta)
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
            temp.replace(path)
        return result
    counts = dict(selected=len(chosen), published=0, protected=0, failed=0)
    errors = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(work, record): record for record in chosen}
        for future in as_completed(futures):
            record = futures[future]
            try:
                result = future.result()
                with app.db_session() as db:
                    applied = publish(db, DEMO_USER_ID, record, result, record)
                counts['published' if applied else 'protected'] += 1
                print(record['id'], 'published' if applied else 'protected', len(result['items']), flush=True)
            except Exception as exc:
                counts['failed'] += 1
                errors.append(dict(id=record['id'], error=str(exc)))
                print(record['id'], 'failed', str(exc), flush=True)
    after = dataset()
    counts.update(total=len(after), adopted=sum(r['adopted_source'] == 'llm-review' for r in after),
                  attention_records=sum(bool(attention(r)) for r in after))
    report = dict(counts=counts, errors=errors,
                  remaining=[dict(id=r['id'], findings=attention(r)) for r in after if attention(r)])
    (root / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(counts), flush=True)
    return int(bool(errors))


if __name__ == '__main__':
    raise SystemExit(main())
