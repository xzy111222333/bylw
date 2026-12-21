import contextlib,io,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import pipeline as p
from test_pipeline import answer,RECORDS

class RunnerChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.data=self.root/'data.csv';self.data.write_text('fixed',encoding='utf-8')
        self.prompt=self.root/'prompt.txt';self.prompt.write_text('固定提示',encoding='utf-8')
        self.config=self.root/'config.json'
        p.write_json(self.config,{'candidates':[{'api_key_env':'RESEARCH_'+label.upper()+'_API_KEY','secret_label':label,'requested_model':label+'-test','base_url':'https://example.invalid'} for label in p.api.LABELS]})
        manifest={'dataset_sha256':p.sha_bytes(self.data.read_bytes()),'prompt_sha256':p.sha_bytes(self.prompt.read_bytes()),
            'course_framework':{'version':'test','principle':'test','modules':[{'module':'Excel'}]},
            'batches':[{'batch_id':'P01','records':[dict(RECORDS[0],module='Excel')]}]}
        p.write_json(self.root/'04_试运行输入清单.json',manifest)
        self.stack=contextlib.ExitStack()
        for field,value in [('HERE',self.root),('DATA',self.data),('PROMPT',self.prompt),('CONFIG',self.config)]:self.stack.enter_context(patch.object(p,field,value))
        self.stack.enter_context(patch.object(p.api,'load_secrets',return_value={x:'fake' for x in p.api.LABELS}))
        self.stack.enter_context(patch.object(p.time,'sleep'))
        self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
    def tearDown(self):self.stack.close();self.temp.cleanup()
    def response(self,tokens=100):return {'http_status':200,'seconds':1,'body':{'choices':[{'message':{'content':json.dumps(answer(),ensure_ascii=False)},'finish_reason':'stop'}],'usage':{'completion_tokens':tokens}}}
    def test_success_and_resume(self):
        with patch.object(p.api,'request',return_value=self.response()) as req:
            p.run(['GPT'],1);p.run(['GPT'],1);self.assertEqual(req.call_count,1)
    def test_usage_alert_on_success(self):
        with patch.object(p.api,'request',return_value=self.response(13000)) as req:
            p.run(['GPT'],1);p.run(['GPT'],1);self.assertEqual(req.call_count,1)
        self.assertEqual(len(list(self.root.glob('试运行_v0.1/*/usage_alert.json'))),1)
    def test_auth_failure_once(self):
        with patch.object(p.api,'request',return_value={'http_status':401,'seconds':1,'body':{'error':'bad'}}) as req:
            p.run(['GPT'],1);self.assertEqual(req.call_count,1)
    def test_two_attempt_limit(self):
        with patch.object(p.api,'request',return_value={'http_status':502,'seconds':1,'body':{}}) as req:
            p.run(['GPT'],1);p.run(['GPT'],1);self.assertEqual(req.call_count,2)
    def test_retry_and_original_preserved(self):
        bad={'http_status':502,'seconds':1,'body':{}}
        with patch.object(p.api,'request',side_effect=[bad,self.response()]) as req:
            p.run(['GPT'],1);self.assertEqual(req.call_count,2)
        attempts=sorted(self.root.glob('试运行_v0.1/*/attempt_*.json'))
        a,b=[json.loads(x.read_text(encoding='utf-8')) for x in attempts]
        self.assertEqual(len(a['request']['messages']),2);self.assertEqual(len(b['request']['messages']),3)
    def test_interrupted_never_auto_replay(self):
        with patch.object(p.api,'request',return_value=self.response()):p.run(['GPT'],1)
        d=next(self.root.glob('试运行_v0.1/*'));(d/'validated.json').unlink();p.write_json(d/'interruption.json',{'reason':'test'})
        with patch.object(p.api,'request') as req:
            p.run(['GPT'],1);req.assert_not_called()
    def test_changed_prompt_stops_before_request(self):
        self.prompt.write_text('已改变',encoding='utf-8')
        with patch.object(p.api,'request') as req:
            with self.assertRaises(ValueError):p.run(['GPT'],1)
            req.assert_not_called()
    def test_auth_failure_stops_later_batches(self):
        path=self.root/'04_试运行输入清单.json';manifest=json.loads(path.read_text(encoding='utf-8'))
        manifest['batches'].append(dict(manifest['batches'][0],batch_id='P02'));p.write_json(path,manifest)
        with patch.object(p.api,'request',return_value={'http_status':403,'seconds':1,'body':{'error':'denied'}}) as req:
            p.run(['GPT'],2);p.run(['GPT'],2);self.assertEqual(req.call_count,1)
    def test_started_without_response_is_not_replayed(self):
        with patch.object(p.api,'request',return_value=self.response()):p.run(['GPT'],1)
        d=next(self.root.glob('试运行_v0.1/*'));(d/'validated.json').unlink();(d/'attempt_01.json').unlink()
        with patch.object(p.api,'request') as req:
            p.run(['GPT'],1);req.assert_not_called()
        self.assertTrue((d/'interruption.json').exists())
    def test_invalid_version(self):
        with self.assertRaises(ValueError):p.version_paths('unknown')
    def test_summary_unreceived_response_is_not_model_failure(self):
        with patch.object(p.api,'request',return_value=self.response()):p.run(['GPT'],1)
        d=next(self.root.glob('试运行_v0.1/*'));(d/'validated.json').unlink();(d/'attempt_01.json').unlink()
        summary=p.summarize(quiet=True)
        self.assertEqual(summary['failures'],[]);self.assertIn('响应尚未存档',summary['tasks'][0]['execution_status'])
if __name__=='__main__':unittest.main()
