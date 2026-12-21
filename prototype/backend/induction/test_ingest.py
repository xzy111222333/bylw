import csv
import json
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook

from .ingest import load


class IngestTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def csv(self, rows, encoding='utf-8-sig'):
        path = self.root / '作业.csv'
        with path.open('w', encoding=encoding, newline='') as stream:
            csv.writer(stream).writerows(rows)
        return path

    def test_csv_priority_privacy_and_duplicate_origins(self):
        text = '张三_2024123456.docx：页码未插入。\n李四同学，标题错误。'
        path = self.csv([['批改结果'], ['姓名', '学号/工号', '评语', '规范评语', '分数', '班级'],
                         ['张三', '2024123456', '其他内容', text, '禁用字段', '一班'],
                         ['李四', '2024876543', '', ' ', '', ''],
                         ['王五', '2024123457', '其他内容', text, '', '二班']])
        data = load(path)
        serialized = json.dumps(data, ensure_ascii=False)
        for secret in ('张三', '2024123456', '李四', '王五', '其他内容', '禁用字段'):
            self.assertNotIn(secret, serialized)
        self.assertEqual(data['counts']['duplicates'], 1)
        self.assertEqual(data['counts']['empty'], 1)
        self.assertEqual([(m['row'], m['school_class']) for m in data['meta'].values()], [(3, '一班'), (5, '二班')])
        self.assertEqual({u['record_id'] for u in data['units']}, set(data['records']))
        self.assertEqual(len(set(u['id'] for u in data['units'])), len(data['units']))

    def test_gb18030_manual_column_and_fallback(self):
        path = self.csv([['评语', '意见'], ['很好', '第3页标题缺失']], encoding='gb18030')
        data = load(path, column='意见', module='PPT')
        self.assertEqual([(u['text'], u['module']) for u in data['units']], [('第3页标题缺失', 'PPT')])
        self.assertEqual(load(path)['units'][0]['module'], '未指定')
        with self.assertRaises(ValueError):
            load(path, column='不存在')

    def test_workbook_select_and_skip(self):
        path = self.root / '批改.xlsx'
        book = Workbook()
        book.active.append(['说明'])
        first = book.create_sheet('Word练习')
        first.append(['日期', '教师'])
        first.append(['作业批语', '作业批次'])
        first.append(['未设置标题', '第二次'])
        second = book.create_sheet('其他')
        second.append(['课程模块', 'feedback'])
        second.append(['Excel', '计算结果错误'])
        book.save(path)
        book.close()
        snapshot = load(path)
        self.assertEqual(snapshot['counts']['skipped_sheets'], 1)
        self.assertEqual([(m['sheet'], m['row'], m['module'], m['batch']) for m in snapshot['meta'].values()],
                         [('Word练习', 3, 'Word', '第二次'), ('其他', 2, 'Excel', '')])
        self.assertEqual(list(load(path, sheets=['其他'])['records'].values()), ['计算结果错误'])
        with self.assertRaises(ValueError):
            load(path, sheets=['缺表'])

    def test_independent_issues_effect_and_score_scope(self):
        path = self.csv([['评语'], ['未知人名.docx：偶数页未插入页码，正文行距设置错误，合计扣1.5分。'
                                   '另一个人.xlsx：未按要求仅筛选女士，多出15位男士。扣1分。'
                                   '\n报告.pptx：标题缺失；正文缺失，-2']])
        data = load(path)
        self.assertNotIn('未知人名', str(data))
        units = data['units']
        self.assertEqual([u['text'] for u in units], ['偶数页未插入页码', '正文行距设置错误',
                                                     '未按要求仅筛选女士，多出15位男士', '标题缺失', '正文缺失'])
        self.assertEqual([u['module'] for u in units], ['Word', 'Word', 'Excel', 'PPT', 'PPT'])
        self.assertEqual(len({u['file_id'] for u in units}), 3)
        self.assertEqual([d['amount'] for d in data['deductions'].values()], [1.5, 1.0, 2.0])
        self.assertEqual(units[0]['deduction_group'], units[1]['deduction_group'])
        self.assertEqual(units[3]['deduction_group'], units[4]['deduction_group'])
        for unit in units:
            self.assertEqual(unit['status'], 'candidate')
            self.assertEqual(data['records'][unit['record_id']][unit['start']:unit['end']], unit['text'])
            self.assertIn(unit['deduction_group'], data['deductions'])

    def test_inline_filename_and_standalone_score(self):
        data = load(self.csv([['批语'], ['未提交张某甲.docx'], ['扣2分。'], ['未提交（课堂题，不扣分）']]))
        self.assertNotIn('张某甲', str(data))
        self.assertEqual([(u['text'], u['status']) for u in data['units']],
                         [('未提交[文件].docx', 'candidate'), ('扣2分', 'excluded'), ('未提交', 'candidate')])
        self.assertEqual([d['amount'] for d in data['deductions'].values()], [2.0, 0.0])

    def test_review_and_no_deduction_are_not_positive_labels(self):
        path = self.csv([['评语'], ['棒！'], ['六项作业均已提交，未发现需要扣分的问题。'],
                         ['可能有错误？'], ['页边距未设置（上、下5厘米，左、右3厘米）。少量错误，不扣分。'],
                         ['6-1 第2页漏书名号。\n6-2 第3页缺引号。']])
        data = load(path)
        candidates = [u for u in data['units'] if u['status'] == 'candidate']
        self.assertEqual([u['text'] for u in candidates], ['页边距未设置（上、下5厘米，左、右3厘米）', '第2页漏书名号', '第3页缺引号'])
        self.assertNotEqual(candidates[1]['file_id'], candidates[2]['file_id'])
        self.assertEqual(data['deductions'][candidates[0]['deduction_group']]['amount'], 0)
        self.assertEqual([u['text'] for u in data['units'] if u['status'] == 'review'], ['可能有错误？'])
        self.assertGreaterEqual(data['counts']['excluded'], 3)
