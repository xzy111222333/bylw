import json
import tempfile
import unittest
from pathlib import Path

from .file import process, scopes
from .ingest import load


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        source=self.folder/'test.csv'
        source.write_text('姓名,模块,评语\n张三,Word,标题未居中；副标题未居中\n李四,Excel,公式未填写\n',encoding='utf8')
        self.snapshot=load(source)
        self.config=dict(routes=['C1'],axis='both',k=2,seed=1,steps=5,batch=3,prompt='optimized',
                         ablation='none',features='char',model='test',window=1,max_calls=12,
                         output_tokens=1000,input_bytes=10000)
        self.calls=[]

    def provider(self,request):
        content=request['input'][0]['content']
        self.assertNotIn('张三',content)
        self.calls.append(content)
        data=json.loads(content.split('输入数据：')[-1])
        fields=dict(name='未设置',definition='缺少指定设置',include='未执行',exclude='参数不符')
        if 'units' in data:
            self.assertEqual(set(data['units'][0]),{'id','text','module'})
            result={'categories':[dict(fields,members=[data['units'][0]['id']])]}
        else:
            result={'merges':[dict(fields,indices=[c['index'] for c in data['categories']])]}
        return {'output':[{'content':[{'type':'output_text','text':json.dumps(result)}]}]}

    def test_dual_axis_replay_and_evidence(self):
        self.assertEqual(sorted(len(u) for _,_,u in scopes(self.snapshot,'both')),[1,2,3])
        path,runs=process(self.folder,self.snapshot,self.config,self.provider)
        self.assertEqual([r['state'] for r in runs],['succeeded']*3)
        self.assertEqual(sorted(len(r['categories'][0]['members']) for r in runs),[1,2,3])
        self.assertEqual(len(self.calls),8)
        self.assertEqual(sum(r['calls'] for r in runs),8)
        self.assertTrue(path.is_file())
        process(self.folder,self.snapshot,self.config,self.provider)
        self.assertEqual(len(self.calls),8)

    def test_global_budget_not_per_module(self):
        _,runs=process(self.folder,self.snapshot,dict(self.config,max_calls=1),self.provider)
        self.assertEqual(len(self.calls),1)
        self.assertTrue(all(r['state']=='partial' for r in runs))
