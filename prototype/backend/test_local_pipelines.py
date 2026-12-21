import unittest

from lab_data import specification

from local_pipelines import run_local


class LocalPipelineTests(unittest.TestCase):
    def setUp(self):
        self.spec = specification()

    def test_rules_split_multi_issue_and_attach_shared_deduction(self):
        rows = [
            {'id': 'w', 'module': 'Word', 'text': '未插入自动目录，标题没有居中，合计扣2分。'},
            {'id': 'e', 'module': 'Excel', 'text': 'IF条件写反了；没有筛选数据。'},
            {'id': 'p', 'module': 'PPT', 'text': '全部正确，做得很好。'},
        ]
        result = run_local(rows, 'full', self.spec, ['keyword-rules'])[0]
        self.assertEqual(result['status'], 'ok')
        self.assertEqual([item['knowledge_id'] for item in result['outputs'][0]['items']], ['W043', 'W005'])
        for row, data in zip(rows, result['outputs']):
            for item in data['items']:
                self.assertEqual(row['text'][item['start']:item['end']], item['evidence'])
        self.assertEqual([item['knowledge_id'] for item in result['outputs'][1]['items']], ['E009', 'E015'])
        self.assertEqual(result['outputs'][2]['items'], [])
        self.assertEqual(result['outputs'][0]['groups'][0]['amount'], 2.0)
        self.assertEqual(result['outputs'][0]['items'][0]['deduction_group_id'], result['outputs'][0]['groups'][0]['id'])

    def test_multiple_groups_and_explicit_zero(self):
        rows = [dict(id='A', module='PPT', text='切换效果有误，扣1分。没有设置母版，不扣分。')]
        data = run_local(rows, 'full', self.spec, ['keyword-rules'])[0]['outputs'][0]
        self.assertEqual([g['amount'] for g in data['groups']], [1,0])
        self.assertEqual([i['deduction_group_id'] for i in data['items']], ['G1','G2'])

    def test_single_compound_abstains_without_resplitting(self):
        rows = [dict(id='A', module='Word', text='字号，居中整体不符合要求')]
        data = run_local(rows, 'single', self.spec, ['keyword-rules'])[0]['outputs'][0]
        self.assertEqual([(i['knowledge_id'],i['manifestation_id']) for i in data['items']], [(None,'B06')])

    def test_invalid_method_and_task_rejected(self):
        with self.assertRaises(ValueError):
            run_local([], 'single', self.spec, ['unknown'])
        with self.assertRaises(ValueError):
            run_local([], 'batch', self.spec, [])


if __name__ == '__main__':
    unittest.main()
