import copy,json,unittest
import pipeline as p
RECORDS=[{'record_id':'R1','text':'排序方向反了，合扣2分。'}]
def answer():
    return {'schema_version':p.SCHEMA,'records':[{'record_id':'R1','items':[{'local_id':'I01','status':'明确错误','object':'表格','evidence':[{'quote':'排序方向反了','occurrence':1}],'knowledge':'Excel/排序/方向','manifestation':'方向错误','actual':None,'expected':None,'quantity':None,'uncertainty':None,'deduction_group_ids':['D01'],'brief_reason':'原文明示'}],'deduction_groups':[{'group_id':'D01','evidence':[{'quote':'合扣2分','occurrence':1}],'amount':2,'status':'扣分','item_ids':['I01'],'scope':'本项','scope_known':True}],'record_states':[],'unresolved':[]}],'proposed_categories':[{'knowledge':'Excel/排序/方向','definition':'排序的升降序方向','boundary':'与排序范围区别','support':[{'record_id':'R1','quote':'排序方向反了','occurrence':1}]}]}
class Checks(unittest.TestCase):
    def bad(self,a):self.assertTrue(p.validate(a,RECORDS)[0])
    def test_valid(self):self.assertEqual(p.validate(answer(),RECORDS)[0],[])
    def test_ghost_evidence(self):
        a=answer();a['records'][0]['items'][0]['evidence'][0]['quote']='不存在';self.bad(a)
    def test_missing_record(self):
        a=answer();a['records']=[];self.bad(a)
    def test_duplicate_record(self):
        a=answer();a['records']*=2;self.bad(a)
    def test_wrong_version(self):
        a=answer();a['schema_version']='bad';self.bad(a)
    def test_extra_field(self):
        a=answer();a['records'][0]['items'][0]['confidence']=1;self.bad(a)
    def test_deduction_reverse(self):
        a=answer();a['records'][0]['deduction_groups'][0]['item_ids']=[];self.bad(a)
    def test_deduction_forward(self):
        a=answer();a['records'][0]['items'][0]['deduction_group_ids']=[];self.bad(a)
    def test_negative_deduction(self):
        a=answer();a['records'][0]['deduction_groups'][0]['amount']=-2;self.bad(a)
    def test_nan_deduction(self):
        a=answer();a['records'][0]['deduction_groups'][0]['amount']=float('nan');self.bad(a)
    def test_false_zero(self):
        a=answer();a['records'][0]['deduction_groups'][0]['status']='不扣分';self.bad(a)
    def test_bool_quantity(self):
        a=answer();a['records'][0]['items'][0]['quantity']=True;self.bad(a)
    def test_empty_no_explanation(self):
        a=answer();r=a['records'][0];r['items']=[];r['deduction_groups']=[];self.bad(a)
    def test_unknown_empty_allowed(self):
        a=answer();r=a['records'][0];r['items']=[];r['deduction_groups']=[];r['unresolved']=['无法判断'];self.assertEqual(p.validate(a,RECORDS)[0],[])
    def test_category_ghost(self):
        a=answer();a['proposed_categories'][0]['support'][0]['record_id']='R2';self.bad(a)
    def test_unicode_offsets(self):self.assertEqual(p.locate('甲😀乙甲','甲',2),{'start':3,'end':4})
    def test_overlap(self):self.assertEqual(p.locate('aaa','aa',2),{'start':1,'end':3})
    def test_no_quote(self):
        with self.assertRaises(ValueError):p.locate('a','',1)
    def test_occurrence(self):
        with self.assertRaises(ValueError):p.locate('a','a',2)
    def test_bool_occurrence(self):
        with self.assertRaises(ValueError):p.locate('a','a',True)
    def test_parse_fence(self):
        text=chr(96)*3+'json\n'+json.dumps(answer())+'\n'+chr(96)*3
        self.assertTrue(p.parse(text)[1])
    def test_parse_invalid(self):
        with self.assertRaises(ValueError):p.parse('不是json')
    def test_privacy(self):self.assertEqual(len(p.privacy_findings([{'记录编号':'R1','规范评语':'邮箱 a@example.com'}])),1)
    def test_no_privacy(self):self.assertEqual(p.privacy_findings([{'记录编号':'R1','规范评语':'字号12磅'}]),[])
if __name__=='__main__':unittest.main()
