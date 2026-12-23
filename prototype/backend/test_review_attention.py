import unittest
from copy import deepcopy
from review_attention import attention


class AttentionTests(unittest.TestCase):
    def test_reviewed_unknown_is_reportable_without_becoming_teacher_task(self):
        r = self.record()
        r['adopted_source'] = 'llm-review'
        r['models']['llm-review'] = [dict(r['models']['A'][0], knowledge_id=None)]
        r['deduction_groups']['llm-review'] = []
        self.assertEqual(attention(r), [])
        r['models']['llm-review'][0]['review_question'] = '两处原文的扣分互相冲突，如何采用？'
        self.assertEqual(attention(r)[0]['code'], 'semantic_review')

    def record(self):
        return dict(text='页码未插入，扣1分', analysis_status='analyzed', adopted_source='A',
                    models={'A':[dict(id='1',evidence='页码未插入',knowledge_id='KW020',
                        issue_status='IS01',evidence_precision='EP01',manifestation_id='IM01')]},
                    manual_issues=[],deduction_groups={'A':[dict(id='g',item_ids=['1'],amount=1,evidence='扣1分')]})

    def test_normal_unreviewed_and_other_model_do_not_require_attention(self):
        r=self.record()
        r['models']['B']=[dict(id='bad',issue_status='IS05')]
        self.assertEqual(attention(r),[])
        for state in ('unanalyzed','failed','stale'):
            r['analysis_status']=state
            self.assertEqual(attention(r),[])

    def test_evidence_uncertainty_and_duplicate(self):
        r=self.record();r['models']['A'][0].update(evidence='不存在',issue_status='IS05')
        self.assertEqual({x['code'] for x in attention(r)},{'evidence','uncertain'})
        r=self.record();r['models']['A'][0].update(knowledge_id=None,evidence_precision='EP03')
        self.assertEqual({x['code'] for x in attention(r)},{'knowledge'})
        r=self.record();r['models']['A'][0]['review_question']='请判断具体偏差'
        self.assertEqual([(x['code'], x['item_ids']) for x in attention(r)],[('semantic_review',['1'])])
        r=self.record();r['models']['A'].append(dict(r['models']['A'][0],id='2'))
        self.assertEqual(attention(r)[0]['item_ids'],['1','2'])
        r=self.record();r['models']['A'].append(dict(r['models']['A'][0],id='2',file_id='F2'))
        self.assertNotIn('duplicate',{x['code'] for x in attention(r)})
        r=self.record();r['models']['A'].append(dict(r['models']['A'][0],id='2',scope='table 2'))
        self.assertNotIn('duplicate',{x['code'] for x in attention(r)})

    def test_confirmation_and_deduction_conflicts(self):
        r=self.record();r['models']['A'][0]['decision']=dict(status='confirmed',evidence='页码未插入')
        self.assertEqual(attention(r),[])
        r=self.record();r['deduction_groups']['A'].append(dict(id='h',item_ids=['1','missing'],amount=2,evidence='其他'))
        self.assertEqual({x['code'] for x in attention(r)},{'deduction_member','deduction_evidence','deduction_duplicate'})
