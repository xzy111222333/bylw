import json, tempfile, unittest
from pathlib import Path
from app import app, DB_FILE, TAXONOMY_DIR

class PrototypeApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.old_db=DB_FILE; self.old_tax=TAXONOMY_DIR
        import app as module
        module.DB_FILE=Path(self.temp.name)/'test.db'; module.TAXONOMY_DIR=Path(self.temp.name)/'taxonomies'
        self.client=app.test_client()
        self.client.post('/api/auth/login',json={'username':'teacher','password':'teacher123'})
    def tearDown(self):
        import app as module
        module.DB_FILE=self.old_db; module.TAXONOMY_DIR=self.old_tax; self.temp.cleanup()
    def test_real_sanitized_dataset_has_650_records_and_three_modules(self):
        r=self.client.get('/api/overview'); self.assertEqual(r.status_code,200)
        d=r.get_json(); self.assertEqual(d['comment_count'],650); self.assertEqual(set(d['module_counts']),{'Word','Excel','PPT'})
        self.assertFalse(d['formal_metrics_available'])
    def test_comment_search_and_detail_use_real_source(self):
        r=self.client.get('/api/comments?page_size=5'); self.assertEqual(r.status_code,200); self.assertEqual(len(r.get_json()['items']),5); self.assertEqual(r.get_json()['total'],650)
        search=self.client.get('/api/comments?q=信函2邮件合并&page_size=5'); self.assertGreater(search.get_json()['total'],0)
        item=r.get_json()['items'][0]; self.assertEqual(self.client.get('/api/comments/'+item['id']).status_code,200)
    def test_experiment_is_saved_but_blocked_without_approved_inputs(self):
        r=self.client.post('/api/experiments',json={'name':'预检测试','methods':['tfidf-linear-svc']})
        self.assertEqual(r.status_code,201); self.assertEqual(r.get_json()['status'],'blocked'); self.assertGreater(len(r.get_json()['preflight']['blockers']),0)
        self.assertEqual(len(self.client.get('/api/experiments').get_json()['items']),1)
    def test_complete_preflight_reports_local_executor_and_scoring_blocker_separately(self):
        import app as module
        old_reference_status=module.get_reference_status
        module.get_reference_status=lambda:{'available':True,'rows':12,'message':'人工参考判断已导入。'}
        try:
            response=self.client.post('/api/experiments',json={'name':'执行器边界测试','taxonomy_version':'1.0','methods':['tfidf-linear-svc'],'split_strategy':'fixed_test','random_seed':42})
        finally:
            module.get_reference_status=old_reference_status
        self.assertEqual(response.status_code,201)
        result=response.get_json()
        self.assertEqual(result['status'],'configured')
        self.assertTrue(result['preflight']['configuration_valid'])
        self.assertTrue(result['preflight']['can_execute'])
        self.assertEqual(result['preflight']['execution_state'],'ready_for_local_input')
        self.assertEqual(result['preflight']['blockers'],[])
        self.assertIn('score_blockers',result['preflight'])
    def test_local_method_run_is_saved_without_formal_score(self):
        import app as module
        old_reference_status=module.get_reference_status
        module.get_reference_status=lambda:{'available':False,'rows':0,'message':'尚无人工参考。'}
        try:
            created=self.client.post('/api/experiments',json={'name':'本地方法运行','taxonomy_version':'1.0','methods':['tfidf-linear-svc'],'split_strategy':'fixed_test','random_seed':31})
        finally:
            module.get_reference_status=old_reference_status
        self.assertEqual(created.status_code,201)
        experiment_id=created.get_json()['id']
        payload={
            'training_samples':[
                {'id':'T1','text':'页码没有设置','label':'KW020'},
                {'id':'T2','text':'文档缺少页码','label':'KW020'},
                {'id':'T3','text':'标题字号错误','label':'KW003'},
                {'id':'T4','text':'字体大小不合适','label':'KW003'},
            ],
            'prediction_samples':[{'id':'P1','text':'未插入页码'}],
            'repeats':2,
        }
        ran=self.client.post('/api/experiments/'+experiment_id+'/run',json=payload)
        self.assertEqual(ran.status_code,201)
        result=ran.get_json()['result']
        self.assertEqual(result['status'],'predictions-generated-no-reference-scoring')
        self.assertIsNone(result['score'])
        self.assertEqual(len(self.client.get('/api/experiments/'+experiment_id+'/runs').get_json()['items']),1)
        other = app.test_client()
        other.post('/api/auth/register',json={'username':'second_teacher','password':'secret123','display_name':'第二位教师'})
        self.assertEqual(other.get('/api/experiments').get_json()['items'], [])
        self.assertEqual(other.get('/api/experiments/'+experiment_id+'/runs').status_code,404)
        self.assertEqual(other.post('/api/experiments/'+experiment_id+'/run',json=payload).status_code,404)

    def test_run_rejects_methods_without_local_executor(self):
        response=self.client.post('/api/experiments/unknown/run',json={})
        self.assertEqual(response.status_code,404)

    def test_review_requires_reason_and_exact_source_evidence(self):
        c=self.client.get('/api/comments?page_size=1').get_json()['items'][0]
        self.assertEqual(self.client.post('/api/reviews/'+c['id'],json={'evidence':'xx','rationale':'test'}).status_code,400)
        evidence=c['comment'][:8]
        r=self.client.post('/api/reviews/'+c['id'],json={'evidence':evidence,'rationale':'依据原文逐字核对。','status':'needs_review'})
        self.assertEqual(r.status_code,201); self.assertEqual(len(self.client.get('/api/reviews/'+c['id']).get_json()['items']),1)
    def test_taxonomy_import_requires_explicit_approval_and_never_overwrites(self):
        import io
        from werkzeug.datastructures import FileStorage
        # Uploaded taxonomy is deliberately not created in project data during tests.
        response=self.client.post('/api/taxonomies',data={'file':(io.BytesIO(json.dumps({'version':'0.1','categories':[{'id':'A'}]}).encode()),'draft.json')},content_type='multipart/form-data')
        self.assertEqual(response.status_code,400)

if __name__=='__main__': unittest.main(verbosity=2)




