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
                         [('未提交[文件].docx', 'excluded'), ('扣2分', 'excluded'), ('未提交', 'excluded')])
        self.assertEqual([d['amount'] for d in data['deductions'].values()], [2.0, 0.0])

    def test_administrative_clauses_do_not_hide_operations(self):
        data = load(self.csv([['评语'], ['名单标记为待批，但附件压缩包中未找到该学生的提交文件，暂不评分。'],
                              ['未交，-10'], ['未找到可批改的作业文件'], ['作业未提交（暂不评分）'],
                              ['未提交，但未插入页码，暂不评分。'], ['未交但公式错误'],
                              ['暂不评分：未设置标题。'], ['未提交完成后的新闻图文混排文档，扣10分'],
                              ['未完成统计公式，文件无法打开'], ['未提交 未设置行距']]))
        self.assertEqual([u['text'] for u in data['units'] if u['status'] != 'excluded'],
                         ['未插入页码', '公式错误', '未设置标题', '未完成统计公式', '未设置行距'])
        self.assertEqual(data['counts']['candidates'], 5)
        self.assertEqual([u['text'] for u in data['units'] if u['deduction_group']],
                         ['未交', '未提交完成后的新闻图文混排文档'])

    def test_shared_deduction_offsets_and_distinct_repeated_evidence(self):
        data = load(self.csv([['评语'], ['长文档.docx：页边距未全部设为2.54厘米、装订线未设为1厘米，'
                                   '合计扣1.5分。标题缺失且标题缺失（扣1.5分）。'
                                   '表格.xlsx：未提交，-10']]))
        units = data['units']
        self.assertEqual([u['text'] for u in units], ['页边距未全部设为2.54厘米', '装订线未设为1厘米',
                                                      '标题缺失', '标题缺失', '未提交'])
        self.assertEqual([u['module'] for u in units], ['Word', 'Word', 'Word', 'Word', 'Excel'])
        self.assertLess(units[2]['start'], units[3]['start'])
        self.assertEqual([u['deduction_group'] for u in units],
                         ['D00001', 'D00001', 'D00002', 'D00002', 'D00003'])
        for item in [*units, *data['deductions'].values()]:
            self.assertEqual(data['records'][item['record_id']][item['start']:item['end']], item['text'])
        for unit in units:
            self.assertEqual(data['deductions'][unit['deduction_group']]['file_id'], unit['file_id'])

    def test_actual_expected_values_examples_and_effects_stay_together(self):
        problems = ['刊名为“同城物流周报”，要求为“同程物流周报”', 'Sheet2字段标题在第5行，应在第1行',
                    '取整后工资有4处错误，如G5填了2500.2，应为2500', 'C2员工人数应使用COUNT统计，结果应为10',
                    '目录与正文之间未插入下一页分节符，未独立分节', '页眉日期格式未按“年、月、日、星期”设置',
                    '文档仍保留邮件合并域，未输出完整的合并结果', '原数据表的字段标题被删改']
        data = load(self.csv([['评语'], ['；'.join(problems) + '。建议下次不要遗漏。']]))
        self.assertEqual([u['text'] for u in data['units'] if u['status'] == 'candidate'], problems)
        self.assertEqual(data['units'][-1]['status'], 'review')

    def test_sheet_record_names_are_masked_before_spans_are_built(self):
        data = load(self.csv([['评语'], ['Sheet2中张三的成绩应为70、90、56；应在李四下一行插入张三，成绩依次为70、90、56']]))
        self.assertNotIn('张三', str(data))
        self.assertNotIn('李四', str(data))
        self.assertIn('下一行插入[已脱敏]', data['records']['R00001'])

    def test_submission_contents_are_not_slide_content(self):
        data = load(self.csv([['评语'], ['提交包内只有文物赏析，未交企业宣讲；第5页只有标题'],
                             ['未找到毕业论文文件：压缩包内未找到该项作业的可批改文件'],
                             ['该文件是排版要求，未找到排版后的毕业论文文件'], ['未交叉引用图编号']]))
        self.assertEqual([u['text'] for u in data['units'] if u['status']=='candidate'],
                         ['第5页只有标题', '未交叉引用图编号'])

    def test_lock_file_status_and_named_list_examples(self):
        data = load(self.csv([['评语'], ['该文件是Word临时锁定文件，未找到可打开的长文档正文文件'],
                             ['成绩表漏了2条，如张三；工资错误，如G5填了200']]))
        self.assertNotIn('张三', str(data))
        self.assertEqual([u['text'] for u in data['units'] if u['status']=='candidate'],
                         ['成绩表漏了2条，如[已脱敏]', '工资错误，如G5填了200'])

    def test_shared_negation_and_numbering_effect(self):
        issues = ['背景未同时应用于目录和正文', '章标题保留手工编号，叠加自动编号，出现重复',
                  '“目录”标题应用标题样式，被收录进目录', '正文页码仍为i，未从1开始']
        data = load(self.csv([['评语'], ['；'.join(issues) + '；多项缺漏']]))
        self.assertEqual([u['text'] for u in data['units'] if u['status']=='candidate'], issues)

    def test_continuation_and_numbered_scope_do_not_become_orphans(self):
        issues = ['正文页码重复或重新起算：文档第7页为3，之后第9页又为1',
                  '“产品推介”写成“商品推介”', '第3、4页引号不成对', '第5页标题缺失']
        text = '，'.join(issues)
        data = load(self.csv([['评语'], [text]]))
        self.assertEqual([text[u['start']:u['end']] for u in data['units']], issues)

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
