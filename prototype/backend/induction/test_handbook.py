import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook

from .handbook import export


def sample():
    parts = ['=1+1', '未设行距', '疑似重复', '完成良好']
    full = '；'.join(parts) + '，合计扣1分'
    units = [dict(id=f'U{i}', record_id='R1', file_id='F1', module='Word', text=text,
                  start=full.index(text), end=full.index(text) + len(text), status=status,
                  reason='需核对' if i == 2 else '非问题' if i == 3 else '', deduction_group='G1' if i < 2 else None)
             for i, (text, status) in enumerate(zip(parts, ['candidate', 'candidate', 'review', 'excluded']))]
    return dict(records={'R1': full}, meta={'R1': dict(sheet='作业', row=8, batch='第一批', school_class='01', module='Word')},
                counts={'records': 1}, warnings=[], units=units,
                deductions={'G1': dict(record_id='R1', text='合计扣1分', amount=1.0)})


def run(axis='knowledge'):
    return dict(axis=axis, module='all', route='B2', state='succeeded', calls=1, seconds=1.5, method='聚类', error='',
                categories=[dict(id='B2-1', name='=SUM(1,2)', definition='公式', include='算式', exclude='行距', members=['U0'])],
                memberships=[dict(unit_id='U0', category_id='B2-1', status='assigned', evidence='=1+1'),
                             dict(unit_id='U1', category_id=None, status='noise', evidence='未设行距')])


def rows(sheet):
    values = sheet.values
    headers = next(values)
    return [dict(zip(headers, row)) for row in values]


class HandbookTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)

    def workbook(self, snapshot, runs):
        path = export(self.folder, snapshot, runs)
        book = load_workbook(path)
        self.addCleanup(book.close)
        return book, json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))

    def test_axes_share_source_and_deductions_not_counts(self):
        snapshot = sample()
        book, data = self.workbook(snapshot, [run(), run('behavior')])
        self.assertEqual(data['status'], 'candidate')
        self.assertEqual([s['coverage'] for s in data['statistics']], [0.5, 0.5])
        cards = rows(book['候选类别手册'])
        self.assertEqual([(c['维度'], c['评语数'], c['复核提示']) for c in cards], [('知识点', 1, '单例'), ('错误表现', 1, '单例')])
        self.assertEqual(rows(book['路线对比'])[0]['覆盖率'], 0.5)
        self.assertEqual([r['处理原因'] for r in rows(book['排除与待复核'])], ['需核对', '非问题', '聚类噪声', '聚类噪声'])
        self.assertEqual([(r['组总扣分'], r['关联单元编号']) for r in rows(book['扣分组'])], [(1, 'U0、U1')])
        for row in rows(book['归属与证据']):
            self.assertEqual(row['脱敏完整评语'][row['起点']:row['终点']], row['归属证据'])
            self.assertEqual((row['来源行'], row['班级'], row['扣分组']), (8, '01', 'G1'))
        self.assertEqual(cards[0]['候选类别'], '=SUM(1,2)')
        self.assertFalse(any(cell.data_type == 'f' for sheet in book for row in sheet for cell in row))

    def test_empty_scope_failed_run_and_partial_missing_membership(self):
        failed = dict(run(), state='failed', error='超时', categories=[], memberships=[])
        partial = dict(run('behavior'), state='partial', memberships=run()['memberships'][:1])
        book, data = self.workbook(sample(), [failed, partial, dict(failed, module='Excel', state='succeeded', error='')])
        self.assertEqual([s['coverage'] for s in data['statistics']], [None, 0.5, None])
        self.assertEqual(rows(book['路线对比'])[0]['异常信息'], '超时')
        self.assertEqual([r['处理原因'] for r in rows(book['排除与待复核']) if r['路线'] == 'B2'],
                         ['任务失败', '任务失败', '未返回归属'])

    def test_excel_limits_do_not_damage_original_json_or_hide_unprocessed_units(self):
        snapshot = sample()
        text = '#N/A\x00' + '\U00020000' * 20000
        snapshot['warnings'] = [text]
        snapshot['deductions']['G1']['amount'] = None
        book, data = self.workbook(snapshot, [])
        self.assertEqual(data['snapshot'], snapshot)
        shown = rows(book['阅读指南'])[-1]['说明']
        self.assertIn('JSON', shown)
        self.assertLessEqual(len(shown.encode('utf-16-le')), 65534)
        self.assertIsNone(rows(book['扣分组'])[0]['组总扣分'])
        self.assertEqual([r['单元编号'] for r in rows(book['排除与待复核']) if r['处理状态'] == '未参与'], ['U0', 'U1'])

    def test_locked_workbook_keeps_both_previous_files(self):
        target = export(self.folder, sample(), [])
        previous = {file: file.read_bytes() for file in self.folder.iterdir()}
        replace = Path.replace

        def locked(source, dest):
            if dest == target:
                raise PermissionError('工作簿正在使用')
            return replace(source, dest)

        with patch.object(Path, 'replace', locked), self.assertRaises(PermissionError):
            export(self.folder, sample(), [run()])
        self.assertEqual({file: file.read_bytes() for file in self.folder.iterdir()}, previous)
