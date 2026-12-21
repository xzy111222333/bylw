"""核验统一草案的数据结构、来源和对应关系。"""
import csv,json,re,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
class StandardTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.d=json.loads((HERE/'分类标准草案.json').read_text(encoding='utf8'))
  cls.c=cls.d['categories']
  with (ROOT/'清洗后数据/02_非空评语_脱敏.csv').open(encoding='utf-8-sig',newline='') as f:cls.records={r['记录编号']:r for r in csv.DictReader(f)}
 def test_counts(self):
  self.assertEqual(len(self.c),117);self.assertEqual(len(self.records),650)
  self.assertEqual(sum(bool(c['examples']) for c in self.c),111)
 def test_unique_ids(self):self.assertEqual(len({c['id'] for c in self.c}),117)
 def test_exact_quotes(self):
  for c in self.c:
   for e in c['examples']:
    text=self.records[e['record_id']]['规范评语']
    self.assertEqual(text[e['start']:e['end']],e['quote']);self.assertEqual(text,e['context'])
 def test_modules(self):
  for c in self.c:
   for e in c['examples']:self.assertEqual(c['module'],self.records[e['record_id']]['课程模块'])
 def test_deferred(self):
  for c in self.c:
   if not c['examples']:self.assertIn('暂不',c['status'])
 def test_all_model_cards(self):
  with (HERE/'三模型219项处理记录.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
  expected=set()
  for model in ['GPT','Gemini','DeepSeek']:
   p=ROOT/f'研究过程记录/06_三模型分类归纳/v1_1/taxonomy/deliverables/{model}_独立分类体系.json'
   d=json.loads(p.read_text(encoding='utf8'))
   for scope,cs in d['categories'].items():
    dim,module=scope.split('_',1)
    expected.update(f"{model}|{dim}|{module}|{c['id']}" for c in cs)
  self.assertEqual(len(rows),219);self.assertEqual({r['source_uid'] for r in rows},expected)
  known={c['id'] for c in self.c}|{'S01','S02','S03','S04'}
  for r in rows:
   if r['dimension']=='knowledge':self.assertTrue(set(r['target_ids'].split())<=known)
 def test_old_trace(self):
  with (HERE/'旧104项去向.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
  self.assertEqual(len(rows),104);self.assertEqual(len({r['old_id'] for r in rows}),104)
 def test_first_task(self):
  ids=json.loads((HERE/'首轮人工审查任务.json').read_text(encoding='utf8'))['category_ids']
  self.assertEqual(len(ids),20);self.assertTrue(set(ids)<={c['id'] for c in self.c if c['examples']})
 def test_no_false_human_validation(self):
  self.assertFalse(json.loads((HERE/'结构与证据核验.json').read_text(encoding='utf8'))['human_validated'])
  self.assertNotIn('研究者已核对',json.dumps(self.d,ensure_ascii=False))
 def test_page_current(self):
  import hashlib
  s=(HERE/'03_统一分类中文查阅与核验.html').read_text(encoding='utf8')
  self.assertIn(hashlib.sha256((HERE/'分类标准草案.json').read_bytes()).hexdigest(),s)
if __name__=='__main__':unittest.main()
