import unittest
from unittest.mock import patch
import check_api as api
class ApiChecks(unittest.TestCase):
    def test_config_count(self):
        with self.assertRaises(ValueError): api.validate_config({'candidates':[]})
    def test_config_order(self):
        config={'candidates':[{'api_key_env':'WRONG','requested_model':'test'} for _ in api.LABELS]}
        with self.assertRaises(ValueError): api.validate_config(config)
    def test_secret_redaction(self):
        self.assertEqual(api.sanitize({'x':'abc-secret','y':'sk-123abc'},['abc-secret']),{'x':'[REDACTED]','y':'[REDACTED]'})
    def test_chat_text(self):
        self.assertEqual(api.extract_text({'choices':[{'message':{'content':' 好 '}}]},'chat'),'好')
    def test_chat_parts(self):
        self.assertEqual(api.extract_text({'choices':[{'message':{'content':[{'text':'好'}]}}]},'chat'),'好')
    def test_responses_text(self):
        self.assertEqual(api.extract_text({'output':[{'content':[{'type':'output_text','text':'好'}]}]},'responses'),'好')
    def test_error_rejected(self):
        self.assertEqual(api.extract_text({'error':{'message':'bad'}},'chat'),'')
    def test_empty_rejected(self):
        self.assertFalse(api.valid_answer('',{'连接':'成功'}))
    def test_wrong_answer_rejected(self):
        self.assertFalse(api.valid_answer('{"编号":2}',{'编号':1}))
    def test_fenced_json(self):
        self.assertTrue(api.valid_answer('\x60\x60\x60json\n{"编号":1}\n\x60\x60\x60',{'编号':1}))
    def test_missing_choices(self):
        self.assertEqual(api.extract_text({},'chat'),'')
    def test_non_object(self):
        self.assertEqual(api.extract_text([], 'chat'),'')
    def test_auth_failure_preserved(self):
        import io, urllib.error
        failure=urllib.error.HTTPError('https://example.invalid',401,'unauthorized',{},io.BytesIO(b'{"error":"invalid key"}'))
        with patch('urllib.request.urlopen',side_effect=failure):
            self.assertEqual(api.request('https://example.invalid','fake')['http_status'],401)
    def test_transport_failure_preserved(self):
        import urllib.error
        with patch('urllib.request.urlopen',side_effect=urllib.error.URLError('test')):
            self.assertIn('transport_error',api.request('https://example.invalid','fake'))
if __name__=='__main__': unittest.main()
