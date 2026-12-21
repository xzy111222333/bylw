import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import stream_transport as s

class FakeResponse:
    status=200
    headers={'Content-Type':'text/event-stream'}
    def __init__(self,lines):self.lines=lines
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def __iter__(self):return iter(self.lines)

class StreamChecks(unittest.TestCase):
    def event(self,content=None,finish=None,usage=None):
        doc={'model':'relay-label','choices':[{'index':0,'delta':{'content':content},'finish_reason':finish}]}
        if usage is not None:doc['usage']=usage
        return json.dumps(doc)
    def test_merge(self):
        a=s.Accumulator();a.feed(self.event('甲'));a.feed(self.event('乙','stop',{'completion_tokens':2}));a.feed('[DONE]')
        self.assertEqual(a.body()['choices'][0]['message']['content'],'甲乙');self.assertEqual(a.body()['usage']['completion_tokens'],2)
    def test_missing_done(self):
        a=s.Accumulator();a.feed(self.event('甲','stop'))
        with self.assertRaises(s.StreamError):a.body()
    def test_missing_finish(self):
        a=s.Accumulator();a.feed(self.event('甲'));a.feed('[DONE]')
        with self.assertRaises(s.StreamError):a.body()
    def test_error_event(self):
        with self.assertRaises(s.StreamError):s.Accumulator().feed('{"error":"bad"}')
    def test_bad_json(self):
        with self.assertRaises(ValueError):s.Accumulator().feed('garbage')
    def test_unrequested_choice(self):
        with self.assertRaises(s.StreamError):s.Accumulator().feed('{"choices":[{"index":1}]}')
    def test_text_after_done(self):
        a=s.Accumulator();a.feed('[DONE]')
        with self.assertRaises(s.StreamError):a.feed('{}')
    def test_persist_events(self):
        lines=[('data: '+self.event('{"a":1}','stop')+'\n').encode(),b'\n',b'data: [DONE]\n',b'\n']
        with tempfile.TemporaryDirectory() as d,patch.object(s.urllib.request,'urlopen',return_value=FakeResponse(lines)):
            path=Path(d)/'events.jsonl';r=s.request('https://example.invalid','fake',{'stream':True},event_path=path)
            self.assertTrue(r['stream_complete']);self.assertTrue(path.exists());self.assertEqual(r['body']['choices'][0]['message']['content'],'{"a":1}')
    def test_cutoff_is_error(self):
        lines=[('data: '+self.event('{"a":1}','stop')+'\n').encode(),b'\n']
        with tempfile.TemporaryDirectory() as d,patch.object(s.urllib.request,'urlopen',return_value=FakeResponse(lines)):
            r=s.request('https://example.invalid','fake',{},event_path=Path(d)/'events.jsonl')
            self.assertIn('error',r['body']);self.assertFalse(r['stream_complete'])
if __name__=='__main__':unittest.main()
