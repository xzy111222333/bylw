import copy,unittest,json,tempfile
from pathlib import Path
from unittest.mock import patch
import pipeline as p
class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.rows=[{'record_id':'R1','module':'Word','text':'页码未插入，共扣1分。'}]
        self.good={'records':[{'record_id':'R1','items':[{'id':'I1','object':'页码','knowledge':['Word','页码','插入'],'behavior':'没插入','evidence':['页码未插入'],'quantity':None}],'states':[],'deductions':[{'amount':1,'evidence':['共扣1分'],'item_ids':['I1'],'scope':'页码'}],'uncertain':[]}]}
    def test_valid(self):p.validate(self.good,self.rows)
    def test_missing(self):
        self.good['records']=[]
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_duplicate_record(self):
        self.good['records']*=2
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_fabricated_quote(self):
        self.good['records'][0]['items'][0]['evidence']=['没有页码']
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_duplicate_item(self):
        self.good['records'][0]['items']*=2
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_module(self):
        self.good['records'][0]['items'][0]['knowledge'][0]='Excel'
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_missing_reference(self):
        self.good['records'][0]['deductions'][0]['item_ids']=['I9']
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_same_evidence_can_have_distinct_scope(self):
        self.good['records'][0]['deductions']*=2
        p.validate(self.good,self.rows)
    def test_negative_amount(self):
        self.good['records'][0]['deductions'][0]['amount']=-1
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_same_deduction_quote_distinct_files(self):
        self.rows=[{'record_id':'R1','module':'Word','text':'文件甲错误，合计扣1分。文件乙错误，合计扣1分。'}]
        self.good={'records':[{'record_id':'R1','items':[],'states':[],'deductions':[{'amount':1,'evidence':['合计扣1分'],'item_ids':[],'scope':'文件甲'},{'amount':1,'evidence':['合计扣1分'],'item_ids':[],'scope':'文件乙'}],'uncertain':['两文件各自扣分']}]} 
        p.validate(self.good,self.rows)
    def test_nan_amount(self):
        self.good['records'][0]['deductions'][0]['amount']=float('nan')
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_empty_explained(self):
        self.good['records'][0].update(items=[],deductions=[],uncertain=['含义不明'])
        p.validate(self.good,self.rows)
    def test_empty_unexplained(self):
        self.good['records'][0].update(items=[],deductions=[])
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_quantity_bool(self):
        self.good['records'][0]['items'][0]['quantity']=True
        with self.assertRaises(ValueError):p.validate(self.good,self.rows)
    def test_json_fence(self):self.assertEqual(p.parse('```json\n'+json.dumps(self.good)+'\n```'),self.good)
    def test_resume_no_network(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(p,'RUN',Path(tmp)),patch.object(p.stream_transport,'request') as request:
            p.write(Path(tmp)/'outputs/GPT/probe/valid.json',self.good)
            p.call('GPT','probe','prompt',lambda x:p.validate(x,self.rows),{'GPT':'test'})
            request.assert_not_called()
    def test_batches(self):
        m=p.prepare();flat=[r['record_id'] for b in m['batches'] for r in b];self.assertEqual(len(flat),650);self.assertEqual(len(set(flat)),650)
if __name__=='__main__':unittest.main()
