import sqlite3
import unittest
from review_batch import publish
from workspace_store import init_workspace_schema


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        init_workspace_schema(self.db)
        self.db.commit()
        self.addCleanup(self.db.close)
        self.record = dict(id='R1', text='页码错误', text_version=1, updated_at='',
                           adopted_source='GPT', sources_meta={'GPT': {}}, models={'GPT': []})
        self.result = dict(items=[dict(id='F1-I1', knowledge_id='KW020')], groups=[],
                           meta=dict(taxonomy_version='v1.0'))

    def test_publish_keeps_history_and_does_not_confirm(self):
        self.assertTrue(publish(self.db, 'USR-DEMO', self.record, self.result, self.record))
        row = self.db.execute('SELECT * FROM ws_record_state').fetchone()
        self.assertEqual(row['adopted_source'], 'llm-review')
        self.assertEqual(row['review_completed'], 0)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ws_analysis_outputs').fetchone()[0], 1)
        self.db.commit()
        changed = dict(self.record, adopted_source='llm-review')
        self.assertFalse(publish(self.db, 'USR-DEMO', self.record, self.result, changed))

    def test_concurrent_human_completion_is_preserved(self):
        self.db.execute("INSERT INTO ws_record_state(teacher_id,record_id,text_version,adopted_source,review_completed,updated_at) VALUES('USR-DEMO','R1',1,'GPT',1,'new')")
        self.db.commit()
        self.assertFalse(publish(self.db, 'USR-DEMO', self.record, self.result, self.record))
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM ws_analysis_outputs').fetchone()[0], 0)

    def test_changed_text_and_manual_decisions_are_preserved(self):
        changed = dict(self.record, text='页码已修正')
        self.assertFalse(publish(self.db, 'USR-DEMO', self.record, self.result, changed))
        changed = dict(self.record, manual_issues=[dict(id='M1')])
        self.assertFalse(publish(self.db, 'USR-DEMO', self.record, self.result, changed))
