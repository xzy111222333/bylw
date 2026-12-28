import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from .corpus import prepare, select, synthetic
from .runtime import execute, Context, read, configure_cache


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.units = synthetic()
        self.config = dict(routes=['C1'],axis='knowledge',k=4,seed=1,steps=4,batch=6,
                           prompt='optimized',ablation='none',features='char',model='test',
                           max_calls=1,output_tokens=1024,input_bytes=8000)

    def test_snapshot_duplicate_closure_and_heldout_exclusion(self):
        path = self.root/'data.csv'
        with path.open('w',encoding='utf8',newline='') as f:
            writer=csv.writer(f)
            writer.writerow(['记录编号','规范评语','课程模块','作业批次'])
            for i,text in enumerate(['甲.docx：目录未更新；行距不符','乙.docx：缺页眉',
                                     '甲.docx：目录未更新；行距不符\n乙.docx：缺页眉','没有文件名']):
                writer.writerow([str(i),text,'Word','1'])
        snap=prepare(path)
        for u in snap['units']:
            u.update(status='confirmed',split='evaluation' if u['record_id']=='3' else 'build',answer='hidden')
        chosen=select(snap,'Word')
        self.assertEqual(len(chosen),6)
        self.assertEqual(set(chosen[0]),{'id','text','module'})
        self.assertEqual(snap['units'][0]['group'],snap['units'][2]['group'])
        snap['units'][2]['split']='evaluation'
        with self.assertRaisesRegex(ValueError,'泄漏'):
            select(snap,'Word')

    def test_no_duplicate_or_foreign_members(self):
        for ids in [['S01','S01'],['other'],[]]:
            with self.assertRaises(ValueError):
                Context.validate([dict(name='页码',definition='编号',include='页码',exclude='行距',members=ids)],self.units)

    def test_only_outer_object_delimiter_can_be_repaired(self):
        def invoke(request):
            return {'output':[{'content':[{'type':'output_text','text':'{"patch":{"remove":[]}' }]}]}
        with patch.object(Context,'execute',lambda ctx:ctx.ask('patch','说明',{})):
            result=execute(self.root,self.config,self.units,invoke)
        self.assertEqual(result['C1']['patch'],{'remove':[]})
        self.assertTrue(list((self.root/'C1').glob('format_*.json')))

    def test_progress_message_is_not_part_of_final_action(self):
        def invoke(request):
            return {'output': [dict(phase=phase, content=[dict(type='output_text', text=text)])
                               for phase, text in [('commentary', '先读原文。'), ('final_answer', '{"tool":"read"}')]]}
        with patch.object(Context, 'execute', lambda ctx: ctx.ask('agent_0','说明',{})):
            self.assertEqual(execute(self.root, self.config, self.units, invoke)['C1']['tool'], 'read')

    def test_uncertain_charge_blocks_resend(self):
        calls=[]
        def invoke(req):
            calls.append(req)
            raise TimeoutError('timeout')
        with patch.object(Context,'execute',lambda ctx:ctx.ask('stage','说明',{})):
            for _ in range(2):
                result=execute(self.root,self.config,self.units,invoke)
        self.assertEqual(len(calls),1)
        self.assertEqual(result['C1']['calls'][0]['state'],'outcome_unknown')
        self.assertEqual(result['C1']['state'],'partial')

    def test_shared_cache_reuses_identical_request_across_groups(self):
        calls = []
        def invoke(req):
            calls.append(req)
            return {'output': [{'content': [{'type': 'output_text', 'text': json.dumps({'n': 7})}]}]}
        cache = self.root/'shared-cache.db'
        configure_cache(cache)
        self.addCleanup(lambda: configure_cache(None))
        with patch.object(Context, 'execute', lambda ctx: ctx.ask('same', '说明', {})):
            first = execute(self.root/'g1', self.config, self.units, invoke)
            second = execute(self.root/'g2', self.config, self.units, invoke)
        self.assertEqual(first['C1']['n'], 7)
        self.assertEqual(second['C1']['n'], 7)
        self.assertEqual(len(calls), 1)
        self.assertEqual(second['C1']['cache_hits'], 1)

    def test_recover_checkpoint_and_preserve_budget(self):
        calls=[]
        def invoke(req):
            calls.append(req)
            return {'output':[{'content':[{'type':'output_text','text':json.dumps({'n':3})}]}]}
        def work(ctx):
            ctx.save('native',ctx.ask('first','说明',{}))
            return ctx.ask('second','说明',{})
        with patch.object(Context,'execute',work):
            for _ in range(2):
                result=execute(self.root,self.config,self.units,invoke)
        self.assertEqual(read(self.root/'C1/native.json'),{'n':3})
        self.assertIn('预算',result['C1']['error'])
        self.assertEqual(len(calls),1)
        with self.assertRaisesRegex(ValueError,'已改变'):
            execute(self.root,self.config,self.units[:2],invoke)
