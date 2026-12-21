import json
from pathlib import Path
import tempfile
import unittest

import app
from lab_data import EXAMPLES, specification
from lab_remote import normalize, payload


class LabTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(setattr, app, 'DB_FILE', app.DB_FILE)
        app.DB_FILE = Path(temp.name) / 'lab.db'
        self.client = app.app.test_client()

    def test_local_only_and_cost_guards(self):
        data = dict(task='full', methods=['llm-direct'], source='local', ids=['R0001'], consent=True)
        self.assertEqual(self.client.post('/api/lab/runs', json=data).status_code, 403)
        data.update(source='synthetic', ids=['F1'], consent=False)
        self.assertEqual(self.client.post('/api/lab/runs', json=data).status_code, 403)
        data.update(methods=['keyword-rules'], ids=['R0001'])
        self.assertEqual(self.client.post('/api/lab/runs', json=data).status_code, 400)
        self.assertEqual(self.client.get('/api/lab').json['history'], [])

    def test_persisted_two_labels_and_no_grade(self):
        data = dict(task='full', methods=['keyword-rules','tfidf-linear-svc'], source='synthetic', ids=['F1','F3'])
        result = self.client.post('/api/lab/runs', json=data).json
        stored = self.client.get('/api/lab/runs/'+result['id']).json
        self.assertEqual(stored,result)
        self.assertIsNone(stored['score'])
        for method in stored['results']:
            first, praise = method['outputs']
            self.assertEqual(praise['items'],[])
            self.assertEqual(len(first['items']),2)
            self.assertEqual([g['amount'] for g in first['groups']],[2])
            for item in first['items']:
                self.assertTrue(item['knowledge_id'] and item['manifestation_id'])

    def test_scoped_labels_and_evidence(self):
        row = EXAMPLES['full'][0]
        spec = specification()
        _, allowed = payload(row,'full',spec,'llm-module',[])
        self.assertIn('W043',allowed)
        self.assertNotIn('P005',allowed)
        item = dict(evidence='未插入自动目录', knowledge_id='W043', manifestation_id='B01', deduction_group_id=None)
        for change in [dict(evidence='并不存在'),dict(knowledge_id='P005'),dict(manifestation_id='B99'),dict(deduction_group_id='X')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                normalize(json.dumps(dict(items=[item|change],groups=[])),row,allowed,{'B01'},'full')

    def test_decisions_are_separate_by_model_and_append_only(self):
        first = self.client.get('/api/teaching').json['records'][0]
        item = first['models']['GPT'][0]
        endpoint = '/api/teaching/'+first['id']
        decision = dict(model='GPT', item_id=item['id'], status='confirmed', knowledge='修正', group='核验', behavior='缺少', reason='核验原文')
        for status in ('confirmed','excluded'):
            self.assertEqual(self.client.post(endpoint+'/decisions',json=decision|dict(status=status)).status_code,201)
        self.assertEqual([x['status'] for x in self.client.get(endpoint+'/history').json['items']],['excluded','confirmed'])
        updated = self.client.get('/api/teaching').json['records'][0]
        self.assertEqual(updated['models']['GPT'][0]['decision']['status'],'excluded')
        self.assertEqual(updated['models']['GPT'][0]['knowledge'],item['knowledge'])
        self.assertEqual(updated['models']['Gemini'],first['models']['Gemini'])
