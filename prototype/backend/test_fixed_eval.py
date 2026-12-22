import unittest
import tempfile
from pathlib import Path

import app

from fixed_eval import _assess, _prepare
from standard import VERSION


class FixedExperimentTests(unittest.TestCase):
    def setUp(self):
        self.config = dict(name='分区测试', taxonomy_version=VERSION, source='custom', methods=['keyword-rules'], rows=[
            dict(id='A', module='Word', text='正文缺少页码', split='development'),
            dict(id='B', module='Word', text='未插入自动目录', split='holdout', items=[
                dict(start=0, end=7, evidence='未插入自动目录', issue_status='IS01', knowledge_id='KW043', manifestation_id='IM01')]),
        ])

    def test_reference_and_development_are_not_model_inputs(self):
        inputs, split, refs = _prepare(self.config, None)
        self.assertEqual(inputs, [dict(id='B', module='Word', text='未插入自动目录')])
        self.assertEqual(split['development_count'], 1)
        output = dict(method='keyword-rules', status='ok', outputs=[dict(id='B', items=refs['B'])])
        measures = _assess(output, inputs, refs)
        self.assertEqual(measures['evaluation']['labels']['issue_status']['macro_f1_end_to_end'], 1)
        self.assertEqual(measures['evaluation']['labels']['knowledge_id']['per_class']['KW043']['support'], 1)
        output['outputs'] = []
        self.assertIsNone(_assess(output, inputs, refs)['evaluation'])

    def test_old_taxonomy_and_bad_axis_fail_before_execution(self):
        with self.assertRaisesRegex(ValueError, '主任务'):
            _prepare(dict(self.config, taxonomy_version='0.5'), None)
        self.config['rows'][1]['items'][0]['manifestation_id'] = 'B01'
        with self.assertRaisesRegex(ValueError, 'manifestation_id'):
            _prepare(self.config, None)

    def test_partial_references_are_not_implicitly_negatives(self):
        self.config['rows'].append(dict(id='C', module='Excel', text='引用错误', split='holdout'))
        with self.assertRaisesRegex(ValueError, '逐条'):
            _prepare(self.config, None)

    def test_deduplication_precedes_seeded_split(self):
        rows = [dict(id=str(i), module='Word', text=t) for i, t in enumerate(
            ('正文缺少 1 个页码。', '正文缺少2个页码', '没有自动目录', '字号不对', '标题有误'))]
        inputs, split, refs = _prepare(dict(self.config, rows=rows), None)
        self.assertEqual(split['group_by_id']['0'], split['group_by_id']['1'])
        reversed_inputs, _, _ = _prepare(dict(self.config, rows=rows[::-1]), None)
        self.assertEqual({r['id'] for r in inputs}, {r['id'] for r in reversed_inputs})
        self.assertFalse(refs)

    def test_rule_run_round_trip_and_external_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = app.DB_FILE
            self.addCleanup(setattr, app, 'DB_FILE', original)
            app.DB_FILE = Path(tmp) / 'fixed.db'
            client = app.app.test_client()
            url = '/api/fixed-eval/runs'
            self.assertEqual(client.post(url, json=self.config).status_code, 401)
            client.post('/api/auth/login', json={'username': 'teacher', 'password': 'teacher123'})
            remote = dict(self.config, methods=['llm-direct'])
            self.assertEqual(client.post(url, json=remote).status_code, 403)
            self.assertEqual(client.post(url, json=dict(remote, source='local', consent=True)).status_code, 403)
            response = client.post(url, json=self.config)
            self.assertEqual(response.status_code, 201, response.data)
            result = response.get_json()
            self.assertFalse(result['formal_metrics_available'])
            self.assertEqual(result['measures'][0]['evaluation']['issue_detection']['tp'], 1)
            summary = client.get('/api/workspace/eval-summary').get_json()
            self.assertEqual(summary['fixed_runs'][0]['id'], result['id'])
            self.assertEqual(client.get(url + '/' + result['id']).get_json(), result)

    def test_synthetic_input_has_no_reference(self):
        inputs, split, refs = _prepare(dict(self.config, source='synthetic'), None)
        self.assertFalse(refs)
        self.assertEqual(split['strategy'], 'synthetic-only')
        self.assertNotIn('B', [r['id'] for r in inputs])
