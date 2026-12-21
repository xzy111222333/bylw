import copy,unittest
import full_run as f
class CompactTests(unittest.TestCase):
    def make(self):
        return {'record_id':'R1','items':[{'local_id':'I01','status':'明确错误','object':'表格','evidence':[{'quote':'排序反了','occurrence':1}],'knowledge':'Excel/排序/方向','manifestation':'方向不符','actual':None,'expected':None,'quantity':None,'uncertainty':None}],'record_states':[],'deduction_groups':[{'group_id':'D01','evidence':[{'quote':'扣1分','occurrence':1}],'amount':1,'status':'扣分','item_ids':['I01'],'scope':'排序','scope_known':True}],'unresolved':[]}
    def test_compatible(self):
        doc,_=f.normalize(self.make(),{'record_id':'R1','text':'排序反了，扣1分'})
        self.assertEqual(doc['records'][0]['items'][0]['deduction_group_ids'],['D01'])
    def test_no_mutation(self):
        a=self.make();b=copy.deepcopy(a);f.normalize(a,{'record_id':'R1','text':'排序反了，扣1分'});self.assertEqual(a,b)
    def test_ghost(self):
        with self.assertRaises(ValueError):f.normalize(self.make(),{'record_id':'R1','text':'没有错误'})
    def test_extra_field(self):
        a=self.make();a['items'][0]['confidence']=1
        with self.assertRaises(ValueError):f.normalize(a,{'record_id':'R1','text':'排序反了，扣1分'})
    def test_bad_ref(self):
        a=self.make();a['deduction_groups'][0]['item_ids']=['GHOST']
        with self.assertRaises(ValueError):f.normalize(a,{'record_id':'R1','text':'排序反了，扣1分'})
    def test_status_classification_preserves_prior_interruption(self):
        self.assertEqual(f.classify_status(False,True,True,True,[]),'interrupted')
        self.assertEqual(f.classify_status(False,True,False,True,[]),'in_progress')
        self.assertEqual(f.classify_status(False,False,False,False,[1]),'failed')
        self.assertEqual(f.classify_status(True,True,True,True,[1]),'valid')
    def test_empty(self):
        a=self.make();a['items']=[];a['deduction_groups']=[]
        with self.assertRaises(ValueError):f.normalize(a,{'record_id':'R1','text':'排序反了，扣1分'})
if __name__=='__main__':unittest.main()


class SummaryLockTests(unittest.TestCase):
 def test_summary_function_has_serialized_writer(self):
  import full_run
  self.assertTrue(hasattr(full_run,'_summarize_locked'))
  self.assertIn('summary.lock', full_run.summarize.__code__.co_consts)
