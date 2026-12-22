import json
import tempfile
import unittest
from pathlib import Path

import app
from standard import release
from workspace_core import effective_items


class ReviewTests(unittest.TestCase):
    base = '/api/workspace/records/R1/'
    source = 'keyword-rules'

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr, app, 'DB_FILE', app.DB_FILE)
        app.DB_FILE = Path(temp.name) / 'review.db'
        self.client = app.app.test_client()
        user = self.client.post('/api/auth/register', json={'username': 'reviewer', 'password': 'local-review'}).get_json()['user']
        self.teacher = user['id']
        self.node = next(c for c in release()['categories'] if c['module'] == 'Word')
        self.fields = dict(group=self.node['group'], knowledge_id=None, optional_detail='', issue_status='IS01',
                           evidence_precision='EP03', manifestation_id=None, scope='偶数页', reason='只说不对，未说明具体表现')
        self.items = [dict(id='A', evidence='文字不对', knowledge_id=self.node['id'], manifestation_id='IM03'),
                      dict(id='B', evidence='建议检查', issue_status='IS02')]
        with app.db_session() as db:
            db.execute("INSERT INTO ws_classes(id,name,semester,created_at,teacher_id) VALUES('C','班级','秋','1',?)", (self.teacher,))
            db.execute('''INSERT INTO ws_custom_comments(id,student_id,class_id,assignment,module,comment,teacher_id,created_at)
                          VALUES('R1','S','C','作业','Word','偶数页文字不对，建议检查。缺页码，共扣2分。',?,'1')''', (self.teacher,))
        self.output('first', self.items)

    def output(self, run, items):
        with app.db_session() as db:
            db.execute('''INSERT INTO ws_analysis_outputs(id,teacher_id,record_id,method,taxonomy_version,items_json,created_at)
                          VALUES(?,?,'R1',?,'1.0',?,'2026-01-01')''', (run, self.teacher, self.source, json.dumps(items)))

    def detail(self):
        return self.client.get('/api/workspace/review/R1').get_json()

    def decide(self, **overrides):
        payload = dict(self.fields, model=self.source, output_id='first', item_id='A', status='confirmed')
        payload.update(overrides)
        return self.client.post(self.base+'decisions', json=payload)

    def groups(self, *groups):
        return self.client.put(self.base+'deduction-groups', json=dict(source=self.source, output_id='first', groups=groups))

    def test_controlled_fields_revision_and_nonissue_caliber(self):
        for invalid in [dict(knowledge_id='unknown'), dict(optional_detail='随意输入'), dict(reason='  '),
                        dict(evidence_precision='EP02', manifestation_id='IM01'), dict(manifestation_id='B07'),
                        dict(group='任意领域'), dict(issue_status='IS02', evidence_precision='EP01')]:
            with self.subTest(invalid=invalid):
                self.assertEqual(self.decide(**invalid).status_code, 400)
        self.assertEqual(self.decide().status_code, 201)
        self.assertEqual(self.decide(item_id='B', issue_status='IS02', evidence_precision=None, reason='仅为建议').status_code, 201)
        rec = self.detail()
        items, included = effective_items(rec, 'verified_only')
        self.assertTrue(included)
        self.assertEqual([x['id'] for x in items], ['A'])
        self.assertIsNone(items[0]['knowledge_id'])
        self.assertEqual(items[0]['group'], self.node['group'])
        self.assertIsNone(items[0]['manifestation_id'])
        self.assertEqual(items[0]['scope'], '偶数页')
        self.assertEqual([x['issue_status'] for x in effective_items(rec, include_nonissues=True)[0]], ['IS01', 'IS02'])
        self.assertEqual(self.decide(knowledge_id=self.node['id']).status_code, 201)
        self.assertIsNone(self.detail()['history'][0]['previous']['knowledge_id'])

    def test_groups_manual_audit_and_rerun(self):
        response = self.client.post(self.base+'manual-issues', json=dict(self.fields, evidence='缺页码',
                                    manifestation_id='IM01', evidence_precision='EP01', reason='原文明示'))
        self.assertEqual(response.status_code, 201)
        mid = response.get_json()['id']
        shared = dict(item_ids=['A', mid], amount=2, evidence='共扣2分')
        self.assertEqual(self.groups(shared, dict(item_ids=['A'], amount=0)).status_code, 400)
        self.assertEqual(self.groups(shared).status_code, 200)
        items, _ = effective_items(self.detail())
        self.assertEqual([it['deduction_kind'] for it in items], ['shared', 'shared'])
        self.assertEqual({it['deduction_group_id']: it['deduction_amount'] for it in items}, {items[0]['deduction_group_id']: 2})
        self.assertEqual(self.groups(dict(item_ids=['A'], amount=0), dict(item_ids=[mid], amount=None)).status_code, 200)
        self.assertEqual([it['deduction_amount'] for it in effective_items(self.detail())[0]], [0, None])
        revised = self.client.put(self.base+'manual-issues/'+mid, json=dict(self.fields, evidence='缺页码', scope='第一页'))
        self.assertEqual(revised.status_code, 200)
        self.assertEqual(self.detail()['manual_issues'][0]['scope'], '第一页')
        self.assertEqual(self.client.delete(self.base+'manual-issues/'+mid).status_code, 200)
        self.assertEqual(self.decide().status_code, 201)
        self.output('rerun', self.items)
        rec = self.detail()
        self.assertIsNone(rec['models'][self.source][0]['decision'])
        self.assertFalse(rec['deduction_groups'][self.source])
        self.assertFalse(rec['manual_issues'])
        self.assertEqual(self.decide().status_code, 409)
        self.assertEqual(self.groups(shared).status_code, 409)
        self.assertEqual({event['status'] for event in rec['history']}, {'added', 'revised', 'deleted', 'confirmed', 'deductions'})
        self.output('clean', [])
        self.assertEqual(effective_items(self.detail()), ([], True))

    def test_legacy_manual_and_output_keep_provenance(self):
        with app.db_session() as db:
            db.execute('''UPDATE ws_analysis_outputs SET taxonomy_version='draft',items_json=? WHERE id='first' ''',
                       (json.dumps([dict(id='A', knowledge_id='W003', behavior_id='B06', evidence='文字不对')]),))
            db.execute('''INSERT INTO ws_manual_issues(id,record_id,knowledge,behavior,evidence,deduction,created_at,teacher_id)
                          VALUES('M','R1','未知旧类','旧描述','缺页码','0','1',?)''', (self.teacher,))
        projected, manual = effective_items(self.detail())[0]
        self.assertEqual(projected['source_version'], 'draft')
        self.assertEqual(projected['evidence_precision'], 'EP02')
        self.assertIsNone(projected['manifestation_id'])
        self.assertIsNone(manual['knowledge_id'])
        self.assertEqual(manual['source_knowledge'], '未知旧类')
        self.assertEqual(manual['deduction_amount'], 0)
