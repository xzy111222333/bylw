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
        login = self.client.post('/api/auth/login', json={'username': 'teacher', 'password': 'teacher123'})
        self.assertEqual(login.status_code, 200)

    def test_home_and_diagnostics_and_cross_class(self):
        home = self.client.get('/api/workspace/home')
        self.assertEqual(home.status_code, 200)
        hd = home.get_json()
        self.assertEqual(hd['kpis']['comments'], 650)
        self.assertEqual(hd['kpis']['students'], 172)
        self.assertIn('attention_records', hd['kpis'])
        queue = self.client.get('/api/workspace/review/queue?page_size=1').get_json()
        self.assertEqual(hd['kpis']['attention_records'], queue['total'])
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
        self.assertTrue(dd['cross_class'][0]['left_assignment'])
        self.assertTrue(dd['cross_class'][0]['right_assignment'])
        self.assertIn('left_count', dd['cross_class'][0]['items'][0])
        self.assertTrue(dd['repeat_students'][0]['modules'])
        self.assertEqual(len(dd['batch_trend']['error_rates']), len(dd['batch_trend']['batches']))
        self.assertTrue(dd['typical_cases']['top_freq'][0]['excerpt'])
        confirmed = self.client.get('/api/workspace/diagnostics?module=Word&caliber=verified_only').get_json()
        self.assertEqual(confirmed['weak_points'], [])
        self.assertEqual(confirmed['coverage']['included_records'], 0)
        self.assertTrue(all(value is None for value in confirmed['batch_trend']['error_rates']))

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
        q = self.client.get('/api/workspace/review/queue?scope=all').get_json()
        self.assertGreater(q['total'], 0)
        flagged = self.client.get('/api/workspace/review/queue').get_json()
        self.assertTrue(all(row['attention'] for row in flagged['items']))
        self.assertLessEqual(flagged['total'], q['total'])
        for row in q['items']:
            self.assertEqual(row['count_gap'], max(row['counts'].values()) - min(row['counts'].values()))
        equal = self.client.get('/api/workspace/review/queue?scope=all&q=R0273').get_json()['items']
        self.assertEqual(equal[0]['count_gap'], 0)
        pending = self.client.get('/api/workspace/review/queue?state=pending').get_json()
        self.assertTrue(all(row['review_state'] == 'pending' for row in pending['items']))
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
            json={'evidence': quote, 'issue_status':'IS01','evidence_precision':'EP03','reason':'偏差未明确'},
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

        tx = self.client.get('/api/workspace/taxonomy').get_json()
        self.assertEqual(tx['active_version'], '1.0')
        self.assertEqual(tx['status_text'], '正式冻结稿')
        self.assertEqual(len(tx['categories']), 79)
        self.assertEqual(len(tx['behaviors']), 5)
        old = tx['versions'][1]['version']
        self.assertEqual(self.client.put('/api/workspace/taxonomy/active',json={'version':old}).status_code,409)
        self.assertEqual(self.client.put('/api/workspace/taxonomy/category/KW020',json={'name':'修改'}).status_code,409)
        historic = self.client.get('/api/workspace/taxonomy',query_string={'version':old}).get_json()
        self.assertEqual(len(historic['categories']),117)
        self.assertEqual(historic['active_version'],'1.0')

    def test_free_text_projection_uses_original_evidence_not_model_guess(self):
        from workspace_review import project_observation
        raw = dict(knowledge='设置页码域', group='页码', behavior='编号不连续', evidence='偶数页未插入页码')
        item = project_observation(raw, 'Word', 'old', '偶数页未插入页码，扣1分。')
        self.assertEqual((item['knowledge_id'], item['optional_detail'], item['manifestation_id']),
                         ('KW020', '显示或位置', 'IM01'))
        self.assertEqual(item['source_behavior'], '编号不连续')
        missing = project_observation(raw, 'Word', 'old', '原文无此描述')
        self.assertIsNone(missing['knowledge_id'])
        self.assertEqual(missing['issue_status'], 'IS05')

    def test_source_mapping_preserves_split_and_unknowns(self):
        from standard import normalize_item
        def excel(detail):
            return normalize_item(dict(knowledge_id='KE002', optional_detail=detail), 'Excel', '0.6')
        self.assertIsNone(excel('')['knowledge_id'])
        self.assertEqual(excel('边框')['knowledge_id'], 'KE003')
        self.assertEqual(excel('文字外观')['knowledge_id'], 'KE002')
        self.assertEqual(normalize_item({'knowledge_id':'KE002'}, 'Excel', '1.0')['knowledge_id'], 'KE002')
        page = normalize_item(dict(knowledge_id='W021', behavior_id='B07'), 'Word')
        self.assertEqual((page['knowledge_id'],page['optional_detail']), ('KW020','起算或连续性'))
        self.assertEqual((page['manifestation_id'],page['evidence_precision']), (None,'EP03'))
        self.assertIsNone(normalize_item(dict(knowledge_id='W001'), 'Word')['knowledge_id'])

    def test_auth_isolation_stable_identity_and_stale_analysis(self):
        guest = app.app.test_client()
        self.assertEqual(guest.get('/api/workspace/home').status_code, 401)
        registered = self.client.post('/api/auth/register', json={
            'username': 'isolated_teacher', 'password': 'secret123', 'display_name': '隔离教师',
        })
        self.assertEqual(registered.status_code, 201)
        self.assertEqual(self.client.get('/api/workspace/home').get_json()['kpis']['comments'], 0)
        course = self.client.post('/api/workspace/courses', json={
            'name': '隔离课程', 'semester': '2026春',
        })
        self.assertEqual(course.status_code, 201)
        self.assertEqual(self.client.post('/api/workspace/classes', json={
            'name': '新建班', 'semester': '2026春', 'course_id': course.get_json()['id'],
        }).status_code, 201)
        classes = self.client.get('/api/workspace/classes').get_json()['classes']
        self.assertEqual(len(classes), 1)

        # Login as demo again and verify the registered teacher cannot see demo records.
        self.client.post('/api/auth/logout')
        self.assertEqual(self.client.post('/api/auth/login', json={'username': 'teacher', 'password': 'teacher123'}).status_code, 200)
        self.assertEqual(self.client.get('/api/workspace/home').get_json()['kpis']['comments'], 650)

    def test_stable_roster_identity_and_analysis_job(self):
        classes = self.client.get('/api/workspace/classes').get_json()['classes']
        cid = classes[0]['id']
        self.assertEqual(self.client.post(f'/api/workspace/classes/{cid}/roster', json={
            'students': [{'student_id': '20260001', 'display_alias': '学生甲'}],
        }).status_code, 201)
        self.assertEqual(self.client.post('/api/workspace/comments', json={
            'class_id': cid, 'assignment': '批量分析测试', 'module': 'Word',
            'raw_sid': '20260001', 'comment': '未插入自动目录，标题没有居中。',
        }).status_code, 201)
        self.assertEqual(self.client.post('/api/workspace/comments', json={
            'class_id': cid, 'assignment': '批量分析测试2', 'module': 'Word',
            'raw_sid': '20260001', 'comment': '页码没有设置。',
        }).status_code, 201)
        rows = self.client.get('/api/workspace/comments?q=T001&page_size=20').get_json()['items']
        self.assertGreaterEqual(len(rows), 2)
        self.assertEqual(len({r['student'] for r in rows}), 1)
        assignment = next(a for a in self.client.get('/api/workspace/assignments').get_json()['assignments'] if a['name'] == '批量分析测试')
        job = self.client.post(f"/api/workspace/assignments/{assignment['id']}/analysis", json={'method': 'keyword-rules', 'scope': 'all'})
        self.assertEqual(job.status_code, 201)
        self.assertEqual(job.get_json()['job']['status'], 'completed')
        rid = next(r['id'] for r in self.client.get('/api/workspace/comments?assignment=批量分析测试').get_json()['items'])
        detail = self.client.get(f'/api/workspace/review/{rid}').get_json()
        self.assertIn('keyword-rules', detail['models'])
        self.assertEqual(detail['adopted_source'], 'keyword-rules')
        edited = self.client.put(f'/api/workspace/comments/{rid}', json={
            'comment': '已修改评语，页码没有设置。', 'text_version': detail['text_version'],
        })
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(self.client.get(f'/api/workspace/review/{rid}').get_json()['analysis_status'], 'stale')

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
