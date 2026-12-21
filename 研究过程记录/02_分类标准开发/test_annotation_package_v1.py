"""人工标注材料的生成、编号、脚本及核心数据规则回归检查。"""
import copy
import csv
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location('annotation_generator', HERE / 'generate_annotation_package_v1.py')
GEN = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GEN)


class AnnotationPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root, _ = GEN.build(Path(cls.temporary.name) / '材料')
        cls.task = json.loads((cls.root / '甲' / '练习_材料.json').read_text(encoding='utf8'))

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_unique_category_identifiers(self):
        identifiers = [row['id'] for row in self.task['categories']]
        self.assertEqual(len(identifiers), 64)
        self.assertEqual(len(set(identifiers)), 64)
        self.assertTrue(all(identifiers))

    def test_identifiers_match_original_source(self):
        source = GEN.read_csv(HERE / '第二轮_80条开发' / '08_候选知识点与来源.csv')
        expected = {row['候选编号'] for row in source if row['节点角色'] == '知识点候选'}
        self.assertEqual(expected, {row['id'] for row in self.task['categories']})

    def test_repaired_ledger_has_all_identifiers(self):
        rows = GEN.read_csv(HERE / '分类候选证据台账_v1.csv')
        self.assertEqual(len({row['candidate_id'] for row in rows}), 67)
        self.assertTrue(all(row['candidate_id'] for row in rows))

    def test_common_text_available_in_three_modules(self):
        text = next(row for row in self.task['categories'] if row['id'] == 'C.TEXT')
        self.assertEqual(set(text['modules']), {'Word', 'Excel', 'PPT'})

    def test_all_eight_materials_match_counts(self):
        for person in ('甲', '乙'):
            for stage, count in zip(GEN.STAGES, (12, 40, 40, 220)):
                task = json.loads((self.root / person / (stage + '_材料.json')).read_text(encoding='utf8'))
                self.assertEqual(len(task['records']), count)
                self.assertEqual(task['annotator'], person)
                self.assertEqual(task['stage'], stage)
                digest = task.pop('release_hash')
                self.assertEqual(digest, GEN.digest(task))

    def test_same_samples_distinct_person_materials(self):
        a = self.task
        b = json.loads((self.root / '乙' / '练习_材料.json').read_text(encoding='utf8'))
        self.assertEqual(a['records'], b['records'])
        self.assertNotEqual(a['release_hash'], b['release_hash'])

    def test_text_groups_do_not_overlap(self):
        seen = set()
        for stage in GEN.STAGES:
            task = json.loads((self.root / '甲' / (stage + '_材料.json')).read_text(encoding='utf8'))
            texts = {record['text'].strip() for record in task['records']}
            self.assertEqual(len(texts), len(task['records']))
            self.assertFalse(texts & seen)
            seen.update(texts)
        self.assertEqual(len(seen), 312)

    def test_annotator_materials_have_no_mapping(self):
        for person in ('甲', '乙'):
            for path in (self.root / person).glob('*.json'):
                task = json.loads(path.read_text(encoding='utf8'))
                self.assertNotIn('mapping', task)
                self.assertTrue(all(set(r) == {'presentation_id', 'module', 'assignment', 'text'} for r in task['records']))
                self.assertNotIn('record_ids', path.read_text(encoding='utf8'))

    def test_output_directory_is_never_deleted(self):
        note = self.root / '保留的填写.json'
        note.write_text('{"keep": true}', encoding='utf8')
        with self.assertRaises(FileExistsError):
            GEN.build(self.root)
        self.assertEqual(note.read_text(encoding='utf8'), '{"keep": true}')

    def test_inline_data_cannot_close_script(self):
        task = copy.deepcopy(self.task)
        task['records'][0]['text'] = '</script><img src=x onerror=alert(1)>'
        page = GEN.make_html(task)
        self.assertEqual(page.count('</script>'), 1)
        self.assertNotIn('</script><img', page)

    def test_future_rounds_absent_from_index_links(self):
        page = (self.root / 'index.html').read_text(encoding='utf8')
        targets = re.findall(r'href="([^"]+)"', page)
        self.assertEqual(len(targets), 4)
        self.assertTrue(all((self.root / link).exists() for link in targets))
        self.assertTrue(all('协调端映射' not in link and '第二轮' not in link and '教师审核' not in link for link in targets))

    def test_all_generated_javascript_parses(self):
        node = shutil.which('node')
        self.assertIsNotNone(node, '需要Node检查浏览器脚本语法')
        for path in self.root.glob('*/*.html'):
            script = re.search(r'<script>(.*?)</script>', path.read_text(encoding='utf8'), re.S).group(1)
            target = Path(self.temporary.name) / 'check.js'
            target.write_text(script, encoding='utf8')
            result = subprocess.run([node, '--check', str(target)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_javascript_collection_validation_and_drafts(self):
        page = (self.root / '甲' / '练习.html').read_text(encoding='utf8')
        script = re.search(r'<script>(.*?)</script>', page, re.S).group(1)
        # 使用内存DOM替身检查数据逻辑，浏览器渲染仍需另做实测。
        script = script.removesuffix('\n').removesuffix('init();')
        node_script = '''
const vm=require('node:vm'),assert=require('node:assert/strict');
const store=new Map(), messages={textContent:'',className:''};let sections=[];
const context={console,Blob,URL,setTimeout,clearTimeout,confirm:()=>true,
 localStorage:{setItem:(k,v)=>store.set(k,v),getItem:k=>store.get(k),removeItem:k=>store.delete(k)},
 document:{getElementById:()=>messages,querySelectorAll:()=>sections},
 window:{addEventListener:()=>{}}};
vm.createContext(context);
vm.runInContext(SOURCE,context);
vm.runInContext(`
const base={schema:'human-label-1.1',handbook_version:TASK.handbook_version,release_hash:TASK.release_hash,annotator:TASK.annotator,stage:TASK.stage,records:TASK.records.map(r=>({presentation_id:r.presentation_id,complete:true,complete_note:'已读完并检查',items:[],states:[],deductions:[]}))};
if(validateResult(base).length)throw new Error('完整无事项记录不应被拒绝');
let bad=JSON.parse(JSON.stringify(base));bad.records[0].complete=false;if(!validateResult(bad).length)throw new Error('未完成须被拒绝');
bad=JSON.parse(JSON.stringify(base));bad.release_hash='other';if(!validateResult(bad).length)throw new Error('错误版本须被拒绝');
bad=JSON.parse(JSON.stringify(base));bad.records[1].presentation_id=bad.records[0].presentation_id;if(!validateResult(bad).length)throw new Error('重复评语须被拒绝');
const text=TASK.records[0].text,cat=allowedCategories(TASK.records[0])[0];
const item={id:'I1',object:'文件对象',status:'明确错误',knowledge_id:cat.id,manifestation_id:TASK.manifestations[0].id,quantity:null,actual:null,expected:null,evidence:text,uncertainty:''};
let data=JSON.parse(JSON.stringify(base));data.records[0].items=[item];if(validateResult(data).length)throw new Error('有效事项须通过');
data.records[0].items.push({...item});if(!validateResult(data).some(x=>x.includes('重复')))throw new Error('重复事项编号须被拒绝');
data=JSON.parse(JSON.stringify(base));data.records[0].items=[{...item,evidence:'不在原文中的证据XYZ'}];if(!validateResult(data).some(x=>x.includes('证据')))throw new Error('伪造证据须被拒绝');
data=JSON.parse(JSON.stringify(base));data.records[0].deductions=[{id:'D1',status:'明确不扣分',amount:0,entry_ids:['I999'],evidence:text,scope:'全文'}];if(!validateResult(data).some(x=>x.includes('关联')))throw new Error('悬空关联须被拒绝');
data=JSON.parse(JSON.stringify(base));data.records[0].items=[item];data.records[0].deductions=[{id:'D1',status:'明确不扣分',amount:0,entry_ids:['I1'],evidence:text,scope:'全文'}];if(validateResult(data).length)throw new Error('明确0分须通过');
data.records[0].deductions[0].status='未说明';if(!validateResult(data).some(x=>x.includes('留空')||x.includes('为空')))throw new Error('未说明不得填0');
if(nextId({querySelectorAll:()=>[{value:'I1'},{value:'I3'}]},'.item-id','I')!=='I4')throw new Error('事项编号须唯一');
`,context);
function value(v){return {value:v};}
const itemFields={'.item-id':value('I1'),'.object':value('标题'),'.status':value('明确错误'),'.knowledge':value('C.TEXT'),'.manifestation':value('E04'),'.quantity':value('2'),'.actual':value(''),'.expected':value('欣赏'),'.evidence':value('原文'),'.uncertainty':value('')};
const item={querySelector:s=>itemFields[s]};
sections=[{dataset:{pid:'T0001'},querySelector:s=>s==='.complete'?{checked:false}:value('说明'),querySelectorAll:s=>s==='.item'?[item]:[]}];
const doc=vm.runInContext('collect()',context);assert.equal(doc.records[0].complete,false);assert.equal(doc.records[0].items[0].quantity,2);assert.equal(doc.records[0].items[0].actual,null);
assert.equal(vm.runInContext('saveDraft(false)',context),true);assert.equal(store.size,1);assert.equal(JSON.parse([...store.values()][0]).records[0].items[0].object,'标题');
let restored;context.applyDraft=x=>{restored=x;};const elements={app:{innerHTML:''},handbook:{innerHTML:''},progress:{textContent:''}};
context.document.getElementById=id=>elements[id]??messages;elements.app.addEventListener=()=>{};
vm.runInContext('init()',context);assert.equal(restored.records[0].items[0].object,'标题');
console.log('核心填写、校验、保存和恢复路径通过');
'''.replace('SOURCE', json.dumps(script, ensure_ascii=False), 1)
        target = Path(self.temporary.name) / 'logic_tests.cjs'
        target.write_text(node_script, encoding='utf8')
        result = subprocess.run([shutil.which('node'), str(target)], capture_output=True, text=True, encoding='utf8')
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
