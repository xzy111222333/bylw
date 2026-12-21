import io
import json
import tempfile
import unittest
from pathlib import Path

import openpyxl
import app


class WorkspaceApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(setattr, app, 'DB_FILE', app.DB_FILE)
        self.addCleanup(setattr, app, 'TAXONOMY_DIR', app.TAXONOMY_DIR)
        app.DB_FILE = Path(self.temp.name) / 'ws.db'
        app.TAXONOMY_DIR = Path(self.temp.name) / 'tax'
        self.client = app.app.test_client()

    def test_home_and_diagnostics_and_cross_class(self):
        home = self.client.get('/api/workspace/home')
        self.assertEqual(home.status_code, 200)
        hd = home.get_json()
        self.assertEqual(hd['kpis']['comments'], 650)
        self.assertEqual(hd['kpis']['students'], 172)
        self.assertEqual(len(hd['module_cards']), 3)
        self.assertGreater(len(hd['rankings']['ALL']), 5)

        diag = self.client.get('/api/workspace/diagnostics?module=Word')
        self.assertEqual(diag.status_code, 200)
        dd = diag.get_json()
        self.assertEqual(dd['summary']['comments'], 425)
        self.assertTrue(dd['drilldown']['knowledge'])
        self.assertGreater(len(dd['drilldown']['behaviors']), 0)
        self.assertEqual(len(dd['cross_class']), 2)
        self.assertGreater(len(dd['cross_class'][0]['items']), 0)

        # Student trajectory
        stu_id = dd['repeat_students'][0]['student']
        st = self.client.get(f'/api/workspace/students/{stu_id}')
        self.assertEqual(st.status_code, 200)
        self.assertGreaterEqual(st.get_json()['record_count'], 2)

    def test_excel_import_anonymization_and_custom_delete_guard(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = '批改表'
        ws.append(['学号', '姓名', '评语', '分数'])
        ws.append(['20260001', '张三', '张三的文档未插入自动目录，标题没有居中，合计扣2分。', '94'])
        ws.append(['20260002', '李四', '20260002未设置页码，扣1分。', '96'])
        buf = io.BytesIO()
        wb.save(buf)
        raw = buf.getvalue()

        prev = self.client.post(
            '/api/workspace/import/preview',
            data={'file': (io.BytesIO(raw), 'test_word.xlsx')},
            content_type='multipart/form-data',
        )
        self.assertEqual(prev.status_code, 200)
        pd = prev.get_json()
        self.assertEqual(pd['total_rows'], 2)
        self.assertNotIn('张三', pd['preview'][0]['anon_comment'])
        self.assertIn('[姓名已脱敏]', pd['preview'][0]['anon_comment'])
        self.assertNotIn('20260002', pd['preview'][1]['anon_comment'])

        com = self.client.post(
            '/api/workspace/import/commit',
            data={
                'file': (io.BytesIO(raw), 'test_word.xlsx'),
                'class_id': 'CLS-THU',
                'assignment': '导入测试批次',
                'module': 'Word',
                'auto_extract': 'true',
            },
            content_type='multipart/form-data',
        )
        self.assertEqual(com.status_code, 201)
        cd = com.get_json()
        self.assertEqual(cd['imported'], 2)
        self.assertGreaterEqual(cd['extracted_issues'], 2)

        # Base record cannot be deleted, custom record can
        self.assertEqual(self.client.delete('/api/workspace/comments/R0001').status_code, 403)
        rows = self.client.get('/api/workspace/comments?assignment=导入测试批次').get_json()['items']
        self.assertEqual(len(rows), 2)
        self.assertEqual(self.client.delete(f"/api/workspace/comments/{rows[0]['id']}").status_code, 200)

    def test_review_queue_manual_issue_bookmarks_and_taxonomy(self):
        q = self.client.get('/api/workspace/review/queue').get_json()
        self.assertGreater(q['total'], 0)
        rid = q['items'][0]['id']
        det = self.client.get(f'/api/workspace/review/{rid}').get_json()
        quote = det['text'][:6]

        # Non-verbatim manual evidence must be rejected
        bad = self.client.post(
            f'/api/workspace/records/{rid}/manual-issues',
            json={'evidence': '不存在的原文片段XYZ', 'knowledge': '目录', 'behavior': '缺少'},
        )
        self.assertEqual(bad.status_code, 400)

        ok = self.client.post(
            f'/api/workspace/records/{rid}/manual-issues',
            json={'evidence': quote, 'knowledge': '自定义补漏', 'behavior': '缺少或未完成'},
        )
        self.assertEqual(ok.status_code, 201)
        mid = ok.get_json()['id']
        self.assertEqual(self.client.delete(f'/api/workspace/records/{rid}/manual-issues/{mid}').status_code, 200)

        # Bookmark toggle
        b1 = self.client.post(f'/api/workspace/bookmarks/{rid}', json={}).get_json()
        self.assertTrue(b1['bookmarked'])
        self.assertEqual(len(self.client.get('/api/workspace/bookmarks').get_json()['items']), 1)
        b2 = self.client.post(f'/api/workspace/bookmarks/{rid}', json={}).get_json()
        self.assertFalse(b2['bookmarked'])

        # Taxonomy browser & edit override
        tx = self.client.get('/api/workspace/taxonomy').get_json()
        self.assertEqual(len(tx['categories']), 117)
        cid = tx['categories'][0]['id']
        up = self.client.put(
            f'/api/workspace/taxonomy/category/{cid}',
            json={'version': tx['active_version'], 'name': '文字核对修订', 'definition': '测试定义', 'enabled': True},
        )
        self.assertEqual(up.status_code, 200)
        tx2 = self.client.get('/api/workspace/taxonomy').get_json()
        self.assertEqual(tx2['categories'][0]['name'], '文字核对修订')

    def test_custom_free_text_lab_and_eval_summary(self):
        run = self.client.post(
            '/api/lab/runs',
            json={
                'source': 'custom',
                'task': 'full',
                'methods': ['keyword-rules', 'tfidf-linear-svc'],
                'custom_rows': [{'id': 'U1', 'module': 'Word', 'text': '未插入自动目录，标题没有居中，合计扣2分。'}],
            },
        )
        self.assertEqual(run.status_code, 201)
        rd = run.get_json()
        self.assertEqual(len(rd['results']), 2)
        self.assertEqual(len(rd['results'][0]['outputs'][0]['items']), 2)

        ev = self.client.get('/api/workspace/eval-summary').get_json()
        self.assertFalse(ev['formal_metrics_available'])
        self.assertEqual(ev['base_record_count'], 650)
        self.assertGreater(ev['lab_run_count'], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
