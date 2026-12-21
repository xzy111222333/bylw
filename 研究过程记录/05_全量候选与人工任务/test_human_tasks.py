import copy,json,unittest
import build_handbook as h
import human_tasks as t
class HandbookTests(unittest.TestCase):
 def test_unique_categories(self):
  cats=h.definitions();self.assertEqual(len(cats),len({c['id'] for c in cats}));self.assertTrue(all(c['inclusion'] and c['exclusion'] for c in cats))
 def test_evidence_locations(self):
  rows=t.f.data();cats=h.definitions()
  for c in cats:
   support=h.evidence_support(c,rows);texts={r['记录编号']:r['规范评语'] for r in rows}
   for s in support:self.assertEqual(texts[s['record_id']][s['start']:s['end']],s['quote'])
 def test_complete_assignment(self):
  a=h.assignment(t.f.data());ids=a['practice_ids']+a['rounds'][0]['ids']+a['rounds'][1]['ids']+a['remaining_ids'];self.assertEqual(len(ids),650);self.assertEqual(len(set(ids)),650);self.assertIn('R0404',a['practice_ids'])
 def test_stratification(self):
  rows={r['记录编号']:r for r in t.f.data()};a=h.assignment(list(rows.values()))
  for r in a['rounds']:self.assertEqual(__import__('collections').Counter(rows[x]['课程模块'] for x in r['ids']),{'Word':25,'Excel':11,'PPT':4})
 def test_candidate_only_category_is_not_selectable(self):
  book=h.read_json(t.HERE/'18_分类手册结构化草案.json');rows={r['记录编号']:r for r in t.f.data()};release,_=t.make_release(book,rows,['R0001'],'测试','甲')
  self.assertEqual(release['schema'],'human-task-0.2')
  e014=next(c for c in release['categories'] if c['id']=='E014')
  self.assertFalse(e014['selectable'])
  self.assertEqual(release['candidate_only_ids'],['E014'])
  self.assertEqual(release['boundary_notes'],[])

 def test_no_answers_in_release(self):
  book=h.read_json(t.HERE/'18_分类手册结构化草案.json');rows={r['记录编号']:r for r in t.f.data()};release,mapping=t.make_release(book,rows,['R0001'],'测试','甲');serialized=json.dumps(release,ensure_ascii=False);self.assertNotIn('学生匿名编号',serialized);self.assertNotIn('model_answers',serialized);self.assertNotIn('support',serialized);self.assertNotIn('R0001',serialized);self.assertEqual(mapping,{'T0001':'R0001'})
class SubmissionTests(unittest.TestCase):
 def setUp(self):
  self.release={'release_hash':'abc','annotator':'甲','handbook_version':'v1','categories':[{'id':'E001','module':'Excel'}],'manifestations':[{'id':'M02'},{'id':'M09'},{'id':'M07'}],'item_status':h.ITEM_STATUS,'record_status':h.RECORD_STATUS,'records':[{'presentation_id':'T1','module':'Excel','text':'结果为3，应为4。结果为3，应为4。扣1分'}]}
  self.item={'id':'I1','object':'结果','evidence':[{'quote':'结果为3，应为4','occurrence':2}],'status':'明确错误','knowledge_id':'E001','new_category':'','manifestation_id':'M02','actual':'3','expected':'4','quantity':None,'uncertainty':''}
  self.doc={'schema':'human-label-0.1','release_hash':'abc','annotator':'甲','handbook_version':'v1','records':[{'presentation_id':'T1','complete':True,'no_entries_reason':'','items':[self.item],'states':[],'deductions':[{'id':'D1','evidence':[{'quote':'扣1分','occurrence':1}],'amount':1,'status':'扣分','entry_ids':['I1'],'scope':'结果','scope_known':True}],'unresolved':''}]}
 def test_valid(self):self.assertEqual(t.validate_submission(self.doc,self.release),[])
 def test_bad_evidence(self):
  self.item['evidence'][0]['occurrence']=3;self.assertTrue(t.validate_submission(self.doc,self.release))
 def test_wrong_person(self):
  self.doc['annotator']='乙';self.assertTrue(t.validate_submission(self.doc,self.release))
 def test_missing_record(self):
  self.doc['records']=[];self.assertTrue(t.validate_submission(self.doc,self.release))
 def test_duplicate_id(self):
  self.doc['records'].append(copy.deepcopy(self.doc['records'][0]));self.assertTrue(t.validate_submission(self.doc,self.release))
 def test_ghost_reference(self):
  self.doc['records'][0]['deductions'][0]['entry_ids']=['I8'];self.assertTrue(t.validate_submission(self.doc,self.release))
 def test_no_deduction_zero(self):
  g=self.doc['records'][0]['deductions'][0];g['status']='明确不扣分';self.assertTrue(t.validate_submission(self.doc,self.release));g['amount']=0;self.assertEqual(t.validate_submission(self.doc,self.release),[])
 def test_unknown_cost(self):
  g=self.doc['records'][0]['deductions'][0];g['status']='未说明';g['amount']=None;self.assertEqual(t.validate_submission(self.doc,self.release),[])
 def test_empty_without_reason(self):
  r=self.doc['records'][0];r['items']=[];r['deductions']=[];self.assertTrue(t.validate_submission(self.doc,self.release));r['no_entries_reason']='原文只有完成情况，无可细分内容';self.assertEqual(t.validate_submission(self.doc,self.release),[])
 def test_new_class_requires_description(self):
  self.item['knowledge_id']='NEW';self.assertTrue(t.validate_submission(self.doc,self.release));self.item['new_category']='新类及范围';self.assertEqual(t.validate_submission(self.doc,self.release),[])
 def test_no_guessing_status(self):
  self.item['status']='待确认';self.assertTrue(t.validate_submission(self.doc,self.release));self.item['manifestation_id']='M09';self.assertEqual(t.validate_submission(self.doc,self.release),[])
 def test_composite(self):
  self.item['status']='复合不符合';self.assertTrue(t.validate_submission(self.doc,self.release));self.item['manifestation_id']='M07';self.assertEqual(t.validate_submission(self.doc,self.release),[])
 def test_quantity(self):
  for invalid in [-1,0,True,2.5]:self.item['quantity']=invalid;self.assertTrue(t.validate_submission(self.doc,self.release))
 def test_unicode_evidence(self):self.assertEqual(t.evidence_errors([{'quote':'😀','occurrence':2}],'字😀字😀',''),[])
 def test_false_completed(self):
  self.doc['records'][0]['complete']=False;self.assertTrue(t.validate_submission(self.doc,self.release))
 def test_negative_cost(self):
  self.doc['records'][0]['deductions'][0]['amount']=-1;self.assertTrue(t.validate_submission(self.doc,self.release))
if __name__=='__main__':unittest.main()
