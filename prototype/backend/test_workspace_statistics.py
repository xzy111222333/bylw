import json
import tempfile
import unittest
from pathlib import Path

import app
from standard import release


class WorkspaceStatisticsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr, app, 'DB_FILE', app.DB_FILE)
        app.DB_FILE = Path(temp.name) / 'stats.db'
        self.client = app.app.test_client()
        self.client.post('/api/auth/register', json={
            'username': 'stats_test', 'password': 'secret123', 'display_name': '统计教师',
        })
        self.course = self.create('courses', name='统计课程', semester='秋')['id']
        self.cid = self.create('classes', name='甲班', semester='秋', course_id=self.course)['id']

    def create(self, route, **fields):
        response = self.client.post('/api/workspace/' + route, json=fields)
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def record(self, sid, items, *, module='Word', assignment='练习', amount=None, cid=None):
        rid = self.create('comments', class_id=cid or self.cid, raw_sid=sid, assignment=assignment,
                          module=module, comment='字号不符，字形不符。建议检查。')['id']
        if items is not None:
            groups = [{'id': 'g', 'amount': amount}]
            with app.db_session() as db:
                db.execute('''INSERT INTO ws_analysis_outputs
                    (id,teacher_id,record_id,method,taxonomy_version,items_json,groups_json,created_at)
                    SELECT id,teacher_id,id,'keyword-rules','1.0',?,?,created_at FROM ws_custom_comments WHERE id=?''',
                           (json.dumps(items), json.dumps(groups), rid))
        return rid

    def diagnostics(self, **params):
        return self.client.get('/api/workspace/diagnostics', query_string=params).get_json()

    def test_stable_denominators_unknown_manifestations_and_record_scoped_groups(self):
        first = dict(id='a', knowledge_id='KW003', evidence='字号不符', optional_detail='字号',
                     manifestation_id='IM03', deduction_group_id='g')
        second = dict(first, id='b', optional_detail='', evidence='字形不符')
        domain = dict(id='c', group='文字与段落', evidence='字号不符', evidence_precision='EP03')
        advice = dict(id='d', knowledge_id='KW003', issue_status='IS02', evidence='建议检查')
        rid = self.record('1001', [first, second, domain, advice], amount=3)
        self.record('1001', [first], amount=2)
        self.record('', [first], amount=0, assignment='不扣')
        self.record('1002', [advice])
        self.record('1003', None)
        self.record('1004', [], module='Excel', assignment='表格')
        home = self.client.get('/api/workspace/home').get_json()
        report = self.diagnostics(dimension='cell', knowledge_id='KW003', value='IM03')
        for stats in (home['kpis'], report['summary']):
            self.assertEqual((stats['students'], stats['issues'], stats['operation_items']), (3, 5, 4))
            self.assertEqual((stats['deduction_total'], stats['shared_groups']), (5, 1))
        for point in (home['rankings']['ALL'][0], report['drilldown']):
            self.assertEqual((point['students'], point['total_students'], point['rate'], point['items']), (1, 2, 50, 4))
        self.assertEqual(report['drilldown']['details'][0]['total_students'], 1)
        self.assertEqual(report['evidence']['total'], 4)
        self.assertEqual(report['dimensions']['domain'][0]['students'], 1)
        self.assertEqual(report['dimensions']['domain'][0]['items'], 5)
        self.assertEqual(self.diagnostics(dimension='issue_status', value='IS02')['evidence']['total'], 2)
        sample = self.diagnostics(dimension='manifestation_id', value='unknown')['evidence']['items'][0]
        self.assertEqual((sample['record_id'], sample['evidence_precision']), (rid, 'EP03'))
        no_penalty = self.diagnostics(assignment='不扣')
        self.assertIsNone(no_penalty['drilldown']['rate'])
        self.assertEqual(no_penalty['summary']['deduction_total'], 0)
        self.assertIsNone(self.diagnostics(module='Excel')['summary']['deduction_total'])

    def test_same_named_batches_and_shared_keys_stay_in_class_and_module(self):
        other = self.create('classes', name='乙班', semester='秋', course_id=self.course)['id']
        self.record('2001', [dict(id='a', knowledge_id='KW003', evidence='字号不符')])
        self.record('2002', [], cid=other)
        self.record('2003', [], cid=other, module='Excel', assignment='表格')
        with app.db_session() as db:
            db.execute("UPDATE ws_assignments SET shared_key='同题' WHERE class_id IN (?,?)", (self.cid, other))
        report = self.diagnostics()
        pair, = report['cross_class']
        row, = pair['items']
        self.assertEqual(sorted([row['left_rate'], row['right_rate']]), [0, 100])
        self.assertEqual(sorted(report['batch_trend']['error_rates']), [0, 0, 100])

    def test_snapshot_rejects_stale_taxonomy_and_preserves_release(self):
        self.create('lesson-preps', course_id=self.course, snapshot={'weak_points': []})
        history = self.client.get('/api/workspace/lesson-preps').get_json()['items']
        self.assertEqual(history[0]['snapshot']['taxonomy_fingerprint'], release()['fingerprint'])
        self.assertEqual(history[0]['snapshot']['taxonomy_version'], '1.0')
        response = self.client.post('/api/workspace/lesson-preps', json={'snapshot': {'taxonomy_version': '0.5'}})
        self.assertEqual(response.status_code, 409)
