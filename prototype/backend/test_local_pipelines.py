import unittest

from lab_data import specification

from local_pipelines import run_local
from standard import VERSION, release
from workspace_exec import execute_single_record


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
        self.assertEqual([item['knowledge_id'] for item in result['outputs'][0]['items']], ['KW043', None])
        self.assertEqual(result['outputs'][0]['items'][1]['group'], '文字与段落')
        for row, data in zip(rows, result['outputs']):
            for item in data['items']:
                self.assertEqual(row['text'][item['start']:item['end']], item['evidence'])
        self.assertEqual([item['knowledge_id'] for item in result['outputs'][1]['items']], ['KE009', 'KE015'])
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
        self.assertEqual([(i['knowledge_id'], i['manifestation_id'], i['evidence_precision'])
                          for i in data['items']], [(None, None, 'EP02')])

    def test_full_compound_with_comma_keeps_one_source_span(self):
        row = dict(id='X', module='Excel', text='边框线型，颜色和粗细整体不符合要求，扣1分。')
        items, groups, _ = execute_single_record(row, 'keyword-rules', VERSION)
        self.assertEqual([(i['knowledge_id'], i['evidence_precision'], i['manifestation_id']) for i in items],
                         [('KE003', 'EP02', None)])
        self.assertEqual(items[0]['evidence'], '边框线型，颜色和粗细整体不符合要求')
        self.assertEqual(items[0]['deduction_group_id'], groups[0]['id'])

    def test_domain_partial_missing_and_non_errors(self):
        row = dict(id='A', module='Word', text='表格未居中；偶数页缺页码；字号有问题；建议检查行距；未提交文件。')
        items, groups, meta = execute_single_record(row, 'keyword-rules', 'current')
        self.assertEqual(groups, [])
        self.assertEqual(meta['taxonomy_fingerprint'], release()['fingerprint'])
        self.assertEqual([i['issue_status'] for i in items], ['IS01', 'IS01', 'IS01', 'IS02', 'IS04'])
        self.assertEqual([i['manifestation_id'] for i in items], ['IM04', 'IM01', None, None, None])
        self.assertEqual([i['evidence_precision'] for i in items], ['EP01', 'EP01', 'EP03', None, None])
        self.assertEqual((items[0]['knowledge_id'], items[0]['group']), (None, '表格'))
        self.assertEqual((items[1]['knowledge_id'], items[1]['scope']), ('KW020', '偶数页'))
        self.assertTrue(all(i['taxonomy_version'] == VERSION for i in items))
        with self.assertRaises(ValueError):
            execute_single_record(row, 'keyword-rules', 'draft')

    def test_frozen_excel_ids_and_supervised_coverage(self):
        row = dict(id='A', module='Excel', text='单元格字号有误；单元格边框未设置；金额错误；单元格外观不对。')
        rules, model = run_local([row], 'full', self.spec, ['keyword-rules', 'tfidf-linear-svc'])
        self.assertEqual([i['knowledge_id'] for i in rules['outputs'][0]['items']], ['KE002', 'KE003', None, None])
        self.assertEqual([i['knowledge_id'] for i in model['outputs'][0]['items']], [None] * 4)
        self.assertNotIn('KE002', model['meta']['training_coverage']['knowledge_ids'])
        self.assertEqual(model['meta']['training_coverage']['total'], 79)

    def test_invalid_method_and_task_rejected(self):
        with self.assertRaises(ValueError):
            run_local([], 'single', self.spec, ['unknown'])
        with self.assertRaises(ValueError):
            run_local([], 'batch', self.spec, [])


if __name__ == '__main__':
    unittest.main()
