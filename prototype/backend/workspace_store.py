from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from auth import DEMO_USER_ID, init_auth

DEMO_COURSE_ID = 'CRS-DEMO'

DEMO_CLASSES = [
    (
        'CLS-THU',
        DEMO_USER_ID,
        DEMO_COURSE_ID,
        '周四班（2026秋）',
        '2026秋季学期',
        '周四实验课教学班（Word/Excel 5个批次）',
        0,
        '示例语料归属按来源文件名推断，待任课教师核实',
    ),
    (
        'CLS-EXP',
        DEMO_USER_ID,
        DEMO_COURSE_ID,
        '实验班（2026秋）',
        '2026秋季学期',
        '实验课对照班（Word/PPT 3个批次）',
        0,
        '示例语料归属按来源文件名推断，待任课教师核实',
    ),
]

DEMO_SHARED_KEYS = {
    'Word3': 'pair_word_style_toc',
    '实验04文字3样式和目录': 'pair_word_style_toc',
    'Word长文档排版': 'pair_word_longdoc',
    '实验05文字4长文档排版': 'pair_word_longdoc',
}

SHARED_KEY_LABELS = {
    'pair_word_style_toc': '样式与目录同题对照（Word3 vs 实验04）',
    'pair_word_longdoc': '长文档排版同题对照（长文档 vs 实验05）',
}


def _add_column_if_missing(db, table: str, column: str, definition: str) -> None:
    cols = {r['name'] for r in db.execute(f'PRAGMA table_info({table})').fetchall()}
    if column not in cols:
        db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')


def hash_source_student_id(teacher_id: str, raw_sid: str) -> str:
    normalized = re.sub(r'\s+', '', (raw_sid or '').strip()).lower()
    if not normalized:
        return ''
    return hashlib.sha256(f'{teacher_id}::{normalized}'.encode('utf-8')).hexdigest()


def mask_student_sid(raw_sid: str) -> str:
    s = (raw_sid or '').strip()
    if len(s) <= 4:
        return '*' * len(s) if s else ''
    return f'{s[:2]}***{s[-2:]}'


def init_workspace_schema(db) -> None:
    init_auth(db)

    db.execute('''CREATE TABLE IF NOT EXISTS ws_courses (
        id TEXT PRIMARY KEY,
        teacher_id TEXT NOT NULL,
        name TEXT NOT NULL,
        semester TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        is_demo INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL
    )''')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_classes (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        semester TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )''')
    _add_column_if_missing(db, 'ws_classes', 'teacher_id', f"TEXT NOT NULL DEFAULT '{DEMO_USER_ID}'")
    _add_column_if_missing(db, 'ws_classes', 'course_id', f"TEXT NOT NULL DEFAULT '{DEMO_COURSE_ID}'")
    _add_column_if_missing(db, 'ws_classes', 'archived', 'INTEGER NOT NULL DEFAULT 0')
    _add_column_if_missing(db, 'ws_classes', 'provenance_note', "TEXT NOT NULL DEFAULT ''")

    db.execute('''CREATE TABLE IF NOT EXISTS ws_assignments (
        id TEXT PRIMARY KEY,
        class_id TEXT NOT NULL,
        name TEXT NOT NULL,
        module TEXT NOT NULL,
        source_file TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )''')
    _add_column_if_missing(db, 'ws_assignments', 'teacher_id', f"TEXT NOT NULL DEFAULT '{DEMO_USER_ID}'")
    _add_column_if_missing(db, 'ws_assignments', 'shared_key', "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(db, 'ws_assignments', 'due_date', "TEXT NOT NULL DEFAULT ''")

    db.execute('''CREATE TABLE IF NOT EXISTS ws_students (
        id TEXT PRIMARY KEY,
        teacher_id TEXT NOT NULL,
        anon_code TEXT NOT NULL,
        source_sid_hash TEXT NOT NULL DEFAULT '',
        masked_sid TEXT NOT NULL DEFAULT '',
        display_alias TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_ws_students_teacher ON ws_students(teacher_id)')
    db.execute('CREATE INDEX IF NOT EXISTS idx_ws_students_hash ON ws_students(teacher_id, source_sid_hash)')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_class_members (
        class_id TEXT NOT NULL,
        student_id TEXT NOT NULL,
        teacher_id TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        joined_at TEXT NOT NULL,
        PRIMARY KEY (class_id, student_id)
    )''')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_custom_comments (
        id TEXT PRIMARY KEY,
        student_id TEXT NOT NULL,
        class_id TEXT NOT NULL,
        assignment TEXT NOT NULL,
        module TEXT NOT NULL,
        score TEXT NOT NULL DEFAULT '',
        deduction TEXT NOT NULL DEFAULT '',
        comment TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT '待整理',
        source_file TEXT NOT NULL DEFAULT '',
        models_json TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL
    )''')
    _add_column_if_missing(db, 'ws_custom_comments', 'teacher_id', f"TEXT NOT NULL DEFAULT '{DEMO_USER_ID}'")
    _add_column_if_missing(db, 'ws_custom_comments', 'text_version', 'INTEGER NOT NULL DEFAULT 1')
    _add_column_if_missing(db, 'ws_custom_comments', 'adopted_source', "TEXT NOT NULL DEFAULT ''")
    _add_column_if_missing(db, 'ws_custom_comments', 'is_empty', 'INTEGER NOT NULL DEFAULT 0')
    _add_column_if_missing(db, 'ws_custom_comments', 'identity_stable', 'INTEGER NOT NULL DEFAULT 1')
    _add_column_if_missing(db, 'ws_custom_comments', 'updated_at', "TEXT NOT NULL DEFAULT ''")

    db.execute('''CREATE TABLE IF NOT EXISTS ws_record_state (
        teacher_id TEXT NOT NULL,
        record_id TEXT NOT NULL,
        edited_text TEXT,
        text_version INTEGER NOT NULL DEFAULT 1,
        adopted_source TEXT NOT NULL DEFAULT '',
        review_completed INTEGER NOT NULL DEFAULT 0,
        review_completed_by TEXT NOT NULL DEFAULT '',
        review_completed_at TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL,
        PRIMARY KEY (teacher_id, record_id)
    )''')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_comment_revisions (
        id TEXT PRIMARY KEY,
        teacher_id TEXT NOT NULL,
        record_id TEXT NOT NULL,
        old_text TEXT NOT NULL,
        new_text TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )''')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_analysis_jobs (
        id TEXT PRIMARY KEY,
        teacher_id TEXT NOT NULL,
        class_id TEXT NOT NULL,
        assignment TEXT NOT NULL,
        module TEXT NOT NULL,
        method TEXT NOT NULL,
        taxonomy_version TEXT NOT NULL,
        status TEXT NOT NULL,
        total_count INTEGER NOT NULL DEFAULT 0,
        success_count INTEGER NOT NULL DEFAULT 0,
        failed_count INTEGER NOT NULL DEFAULT 0,
        skipped_count INTEGER NOT NULL DEFAULT 0,
        cost_note TEXT NOT NULL DEFAULT '',
        consented INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        finished_at TEXT NOT NULL DEFAULT ''
    )''')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_analysis_job_items (
        id TEXT PRIMARY KEY,
        job_id TEXT NOT NULL,
        record_id TEXT NOT NULL,
        status TEXT NOT NULL,
        error_message TEXT NOT NULL DEFAULT '',
        latency_ms REAL NOT NULL DEFAULT 0,
        output_id TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_ws_job_items_job ON ws_analysis_job_items(job_id)')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_analysis_outputs (
        id TEXT PRIMARY KEY,
        teacher_id TEXT NOT NULL,
        record_id TEXT NOT NULL,
        job_id TEXT NOT NULL DEFAULT '',
        method TEXT NOT NULL,
        taxonomy_version TEXT NOT NULL DEFAULT '',
        text_version INTEGER NOT NULL DEFAULT 1,
        is_stale INTEGER NOT NULL DEFAULT 0,
        items_json TEXT NOT NULL DEFAULT '[]',
        groups_json TEXT NOT NULL DEFAULT '[]',
        raw_meta_json TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_ws_outputs_rec ON ws_analysis_outputs(teacher_id, record_id)')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_item_decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        teacher_id TEXT NOT NULL,
        version TEXT NOT NULL,
        record_id TEXT NOT NULL,
        source_key TEXT NOT NULL,
        item_id TEXT NOT NULL,
        status TEXT NOT NULL,
        knowledge TEXT NOT NULL,
        group_name TEXT NOT NULL,
        behavior TEXT NOT NULL,
        deduction_group TEXT NOT NULL DEFAULT '',
        prev_json TEXT NOT NULL DEFAULT '{}',
        reason TEXT NOT NULL,
        operator_name TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )''')
    db.execute('CREATE INDEX IF NOT EXISTS idx_ws_decisions_rec ON ws_item_decisions(teacher_id, record_id, id DESC)')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_bookmarks (
        record_id TEXT PRIMARY KEY,
        note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )''')
    _add_column_if_missing(db, 'ws_bookmarks', 'teacher_id', f"TEXT NOT NULL DEFAULT '{DEMO_USER_ID}'")

    db.execute('''CREATE TABLE IF NOT EXISTS ws_manual_issues (
        id TEXT PRIMARY KEY,
        record_id TEXT NOT NULL,
        knowledge TEXT NOT NULL,
        group_name TEXT NOT NULL DEFAULT '人工补充',
        behavior TEXT NOT NULL,
        evidence TEXT NOT NULL,
        deduction TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )''')
    _add_column_if_missing(db, 'ws_manual_issues', 'teacher_id', f"TEXT NOT NULL DEFAULT '{DEMO_USER_ID}'")
    _add_column_if_missing(db, 'ws_manual_issues', 'version', "TEXT NOT NULL DEFAULT 'workspace-v2'")
    _add_column_if_missing(db, 'ws_item_decisions', 'output_id', "TEXT NOT NULL DEFAULT ''")
    for table in ('ws_item_decisions', 'ws_manual_issues'):
        _add_column_if_missing(db, table, 'fields_json', "TEXT NOT NULL DEFAULT '{}'")
        _add_column_if_missing(db, table, 'text_version', 'INTEGER NOT NULL DEFAULT 1')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_deduction_revisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        teacher_id TEXT NOT NULL, record_id TEXT NOT NULL, source_key TEXT NOT NULL,
        output_id TEXT NOT NULL, text_version INTEGER NOT NULL, version TEXT NOT NULL,
        prev_json TEXT NOT NULL, groups_json TEXT NOT NULL, reason TEXT NOT NULL,
        operator_name TEXT NOT NULL, created_at TEXT NOT NULL
    )''')
    db.execute('''CREATE INDEX IF NOT EXISTS idx_ws_deductions_rec
                  ON ws_deduction_revisions(teacher_id, record_id, source_key, output_id, text_version, id DESC)''')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_taxonomy_overrides (
        version TEXT NOT NULL,
        category_id TEXT NOT NULL,
        name TEXT NOT NULL,
        definition TEXT NOT NULL,
        include_text TEXT NOT NULL DEFAULT '',
        exclude_text TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT '待人工独立验证',
        enabled INTEGER NOT NULL DEFAULT 1,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (version, category_id)
    )''')
    _add_column_if_missing(db, 'ws_taxonomy_overrides', 'teacher_id', f"TEXT NOT NULL DEFAULT '{DEMO_USER_ID}'")

    db.execute('''CREATE TABLE IF NOT EXISTS ws_lesson_preps (
        id TEXT PRIMARY KEY,
        teacher_id TEXT NOT NULL,
        course_id TEXT NOT NULL DEFAULT '',
        scope_label TEXT NOT NULL,
        caliber_label TEXT NOT NULL,
        verified_coverage_text TEXT NOT NULL DEFAULT '',
        title TEXT NOT NULL,
        teacher_note TEXT NOT NULL DEFAULT '',
        practice_note TEXT NOT NULL DEFAULT '',
        contains_unverified INTEGER NOT NULL DEFAULT 1,
        snapshot_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    )''')

    db.execute('''CREATE TABLE IF NOT EXISTS ws_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )''')

    now = datetime.now(timezone.utc).isoformat()
    db.execute(
        '''INSERT OR IGNORE INTO ws_courses
           (id, teacher_id, name, semester, description, is_demo, created_at)
           VALUES (?,?,?,?,?,?,?)''',
        (
            DEMO_COURSE_ID,
            DEMO_USER_ID,
            '大学计算机基础',
            '2026秋季学期',
            '基于650条已授权脱敏评语构建的教学示范课程空间（班级归属由来源文件名推断，待任课教师核实）',
            1,
            now,
        ),
    )

    for cid, tid, course_id, name, sem, note, archived, prov in DEMO_CLASSES:
        db.execute(
            '''INSERT OR IGNORE INTO ws_classes
               (id, name, semester, note, created_at, teacher_id, course_id, archived, provenance_note)
               VALUES (?,?,?,?,?,?,?,?,?)''',
            (cid, name, sem, note, now, tid, course_id, archived, prov),
        )
        db.execute(
            '''UPDATE ws_classes SET provenance_note=?
               WHERE id=? AND (provenance_note IS NULL OR provenance_note='')''',
            (prov, cid),
        )
