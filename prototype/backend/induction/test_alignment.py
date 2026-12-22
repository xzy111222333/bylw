import io
import json
import unittest
from openpyxl import load_workbook
from .alignment import compare, structural
from .alignment_book import export
from .reference import _parse, catalog
from .intervention import render_from
from .test_intervention import Session, fields


class ReferenceTests(unittest.TestCase):
    def test_rejections_are_not_perfect_separation(self):
        m=structural({'1':'a','2':'a','3':'b'}, {})
        self.assertEqual((m['pair_recall'],m['separated'],m['b3_f1']),(0,0,0))
        self.assertIsNone(m['pair_precision'])
        self.assertIsNone(structural({}, {})['ari'])
        self.assertIsNone(structural({'u':'a'},{'u':'c'})['pair_f1'])

    def test_partial_cross_and_unknown(self):
        labels=dict(a='X',b='X',c='Y',d='X',e='Z',f='UNKNOWN',g='')
        units=[dict(id=k,text=k,module='Word') for k in labels]
        cards=[dict(fields('页眉'),id='1',members=['a','c','f']),dict(fields('页脚'),id='2',members=['b','g'])]
        r=compare(cards,labels,dict(X={},Y={},Z={}),units,[],{})
        self.assertEqual({e['ids'][0]:e['relation'] for e in r['edges']},
                         dict(a='N:M',b='1:N',c='N:1',d='部分漏分',e='未发现',f='待核新增',g='参考未定'))
        m=r['metrics']
        self.assertEqual((m['split'],m['merged'],m['assigned'],m['n']),(1,1,3,5))
        self.assertEqual(m['separated'],14.29)
        r.update(route='A1',version='v1',calls=0,seconds=1)
        data=dict(axis='knowledge',module='Word',source='人工导入',fingerprint='f',total=7,uncertain=1,
                  results=[r],nodes={},evidence={k:'=1+2' for k in labels})
        stream=io.BytesIO();export([('测试',data)],stream);stream.seek(0)
        book=load_workbook(stream,read_only=True)
        self.assertEqual(book['证据']['I2'].data_type,'s')
        self.assertEqual(len(list(book['证据'].values)),8)
        book.close()

    def test_alias_and_invalid_model_id(self):
        self.assertIn('字号',catalog('Word')['KW003']['optional_details'])
        for rows in ([[0,'KW003','IM01'],[0,'KW003','IM02']],[[0,'KE002','IM03']]):
            response=dict(status='completed',output=[dict(content=[dict(type='output_text',text=json.dumps(dict(rows=rows)))])])
            with self.assertRaises(ValueError):
                _parse('Word',response,len(rows))

    def test_blind_expressions_hide_previous_names_and_lock_members(self):
        cards=[dict(fields('旧名一'),members=['a','b']),dict(fields('旧名二'),members=['d','e'])]
        ctx=Session('manual',dict(cards=[dict(group=i,**fields(n)) for i,n in enumerate(['新一','新二'])]),
                    dict(domains=[dict(group=i,domain='版面') for i in range(2)]))
        ctx.config['blind_manual']=True
        result=render_from(ctx,cards)
        self.assertNotIn('旧名',str(ctx.requests))
        self.assertEqual([c['members'] for c in result],[['a','b'],['d','e']])
        self.assertEqual(ctx.metrics['domains'],{'新一':'版面','新二':'版面'})
