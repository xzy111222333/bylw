import io
import json
from unittest.mock import patch
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

import app
from .web import _POOL
from .study import contrasts, overlap, trials


class WebInductionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr, app, 'DB_FILE', app.DB_FILE)
        app.DB_FILE = Path(tmp.name)/'test.db'
        self.client = app.app.test_client()
        self.base = '/api/induction'
        self.assertEqual(self.client.get(self.base+'/groups').status_code, 401)
        self.assertEqual(self.client.options(self.base+'/preview').status_code, 200)
        self.client.post('/api/auth/login', json={'username':'teacher','password':'teacher123'})

    def test_real_local_snapshot_and_account_boundary(self):
        preview = self.client.post(self.base+'/preview', data={'module':'all','limit':'18','axis':'both'}).get_json()
        self.assertEqual(preview['counts']['records'], 650)
        self.assertEqual(preview['counts']['candidates'], 18)
        self.assertEqual(len(preview['units']),18)
        self.assertGreater(preview['counts']['unsampled'],0)
        create = self.base+'/groups'
        data = dict(preview_id=preview['preview_id'], routes=['C1'])
        self.assertEqual(self.client.post(create, json=data).status_code, 400)
        data.update(routes=['A1','A2'])
        gid = self.client.post(create, json=data).get_json()['id']
        self.assertEqual(self.client.post(create, json=data).status_code, 409)
        _POOL.submit(bool).result(timeout=20)
        path = create+'/'+gid
        group = self.client.get(path).get_json()
        self.assertEqual(group['status'], 'succeeded', group.get('error'))
        self.assertEqual({r['axis'] for r in group['runs']}, {'knowledge','behavior'})
        for run in group['runs']:
            self.assertEqual(run['calls'], 0)
            self.assertTrue(all(c['include'] and c['exclude'] and c['members'] for c in run['categories']))
            native = self.client.get(path+'/native/'+run['run_id'])
            self.assertEqual(native.get_json()['route'],run['route'])
            native.close()
        excel = self.client.get(path+'/excel')
        book = load_workbook(io.BytesIO(excel.data), read_only=True)
        self.assertIn('归属与证据', book.sheetnames)
        book.close()
        excel.close()
        run = group['runs'][0]
        before = run['categories'][0]['name']
        run['categories'][0]['name'] = '修订后的名称'
        version = dict(id='v2',label='修订稿',note='核对',base_version_id='v1', categories=run['categories'], memberships=run['memberships'])
        target = path+'/revisions/r0'
        run['categories'][0]['parent_id'] = run['categories'][0]['id']
        self.assertEqual(self.client.post(target,json=version).status_code,400)
        run['categories'][0]['parent_id'] = ''
        self.assertEqual(self.client.post(target,json=version).status_code,201)
        self.assertEqual(self.client.post(target,json=version).status_code,409)
        saved = self.client.get(path).get_json()
        self.assertEqual(saved['runs'][0]['categories'][0]['name'],before)
        self.assertEqual(saved['runs'][0]['revisions'][0]['categories'][0]['name'],'修订后的名称')
        self.assertEqual(self.client.post(self.base+'/import',json=saved).status_code,201)
        saved['snapshot']['units'][0]['text'] = '替换证据'
        self.assertEqual(self.client.post(self.base+'/import',json=saved).status_code,400)
        self.assertEqual(self.client.post('/api/auth/register',json=dict(username='review_teacher',password='teacher123',display_name='其他教师')).status_code,201)
        self.assertEqual(self.client.get(path).status_code,404)
        self.assertEqual(self.client.get(create).get_json()['items'],[])

    def test_partition_repeated_local_trials_and_holdout(self):
        lines = ['模块,作业批次,评语', 'Word,甲,页眉错误；目录缺失', 'Word,乙,目录 缺失；页脚错误',
                 'Word,甲,页脚错误；字号错误', 'Word,乙,页眉错误；目录缺失']
        for batch in ('甲', '乙'):
            lines.extend(f'Word,{batch},{batch}第{i}段行距未设置' for i in range(6))

        def preview(**options):
            return self.client.post(self.base+'/preview', data=dict(split='fixed', module='Word', axis='knowledge',
                file=(io.BytesIO('\n'.join(lines).encode()),'source.csv'), **options))

        self.assertEqual(preview(limit='5').status_code, 400)
        first = preview().json
        self.assertEqual(first['partition'], preview().json['partition'])
        self.assertEqual(first['partition']['duplicates'], 4)
        self.assertTrue(all(s['holdout'] and s['build'] for s in first['partition']['strata']))
        data = dict(preview_id=first['preview_id'], routes=['A1'], repeats=2, params={'k':1})
        self.assertEqual(self.client.post(self.base+'/groups',json=dict(data, compare_ablations=True)).status_code,400)
        created = self.client.post(self.base+'/groups',json=data).json
        _POOL.submit(bool).result(timeout=20)
        path = self.base+'/groups/'+created['id']
        group = self.client.get(path).json
        manifest = group['snapshot']['partition']
        self.assertEqual(manifest['fingerprint'], first['partition']['fingerprint'])
        connected = next(g for g in manifest['groups'] if 'R00001' in g['records'])
        self.assertEqual(set(connected['records']), {'R00001','R00002','R00003','R00004'})
        self.assertEqual(set(manifest['build_ids']), {m['unit_id'] for m in group['runs'][0]['memberships']})
        self.assertFalse(set(manifest['holdout_ids']) & {u['id'] for u in group['snapshot']['units']})
        study = self.client.get(path+'/study?axis=knowledge&module=Word').json
        row = study['rows'][0]
        self.assertEqual({a['group_id'] for a in row['attempts']}, set(created['ids']))
        self.assertEqual({a['seed'] for a in row['attempts']}, {42,43})
        self.assertEqual((row['succeeded'],row['valid_pairs'],row['stability']), (2,1,1))
        options = dict(mode='holdout', axis='knowledge', module='Word')
        self.assertEqual(self.client.post(path+'/blind', json=dict(options,questions=['自选题'])).status_code,400)
        session = self.client.post(path+'/blind',json=options).json
        self.assertEqual(session['size'],manifest['holdout'])
        audit = self.client.post(path+'/blind',json=dict(options,sample=1)).json
        self.assertEqual(audit['size'],1)
        self.assertEqual(self.client.post(path+'/blind',json=dict(options,sample=0)).status_code,400)
        packet = self.client.post(path+'/blind/'+session['session_id']+'/packages').json
        for u in packet['manuals'][0]['units']:
            self.assertNotIn(u['text'],str(group['snapshot']['records']))
            self.assertEqual(set(u), {'module','code','text'})

    def test_local_representatives_and_immutable_manual_derivative(self):
        source = '模块,评语\nWord,未提交；暂不评分\nWord,页码未插入\nWord,页码未插入\nWord,表格未居中\n'
        preview = self.client.post(self.base+'/preview', data=dict(axis='knowledge', module='Word',
            file=(io.BytesIO(source.encode()), 'r.csv'))).json
        args = dict(preview_id=preview['preview_id'], routes=['A1'], granularity='auto', duplicates='unique')
        groups = self.base+'/groups'
        for wrong in [dict(preset='permissions'), dict(post='revise'), dict(p1=True), dict(p2=True), dict(duplicates='all')]:
            self.assertEqual(self.client.post(groups,json=dict(args,**wrong)).status_code,400)
        gid = self.client.post(groups,json=args).json['id']
        _POOL.submit(bool).result(timeout=20)
        parent = groups+'/'+gid
        run = self.client.get(parent).json['runs'][0]
        self.assertEqual(run['state'],'succeeded',run['error'])
        self.assertEqual(run['research']['unique'],2)
        self.assertEqual(len(run['memberships']),3)
        self.assertEqual(run['quality']['parts']['state'],100)
        owners = [m['category_id'] for m in run['memberships'] if m['evidence']=='页码未插入']
        self.assertEqual(len(owners),2)
        self.assertEqual(owners[0],owners[1])
        version = dict(id='v2',label='审核',note='修正边界',base_version_id='v1',categories=run['categories'],memberships=run['memberships'])
        version['categories'][0]['definition']='由原文核对显示情况'
        self.assertEqual(self.client.post(parent+'/revisions/r0',json=version).status_code,201)
        payload = dict(post='name',run_id='r0',version=1)
        self.assertEqual(self.client.post(parent+'/derive',json=payload).status_code,400)
        def answer(request, key):
            data = json.loads(request['input'][0]['content'].split('输入数据：')[-1])
            rows = [{'group':g['group'],'name':'操作'+str(g['group'])} for g in data['groups']]
            return {'output':[dict(content=[dict(type='output_text',text=json.dumps(dict(cards=rows)))])]}
        with patch('induction.web.get_key',return_value=True), patch('induction.web.send',side_effect=answer):
            child = self.client.post(parent+'/derive',json=dict(payload,consent=True)).json['id']
            _POOL.submit(bool).result(timeout=20)
        derived = self.client.get(groups+'/'+child).json['runs'][0]
        self.assertEqual(derived['state'],'succeeded',derived['error'])
        self.assertEqual(derived['memberships'],run['memberships'])
        self.assertEqual(derived['categories'][0]['definition'],version['categories'][0]['definition'])
        self.assertEqual(derived['research']['partition_hash'],run['research']['partition_hash'])
        self.assertEqual(derived['research']['parent']['version'],1)
        self.assertNotEqual(derived['categories'][0]['name'],run['categories'][0]['name'])
        self.assertNotEqual(self.client.get(parent).json['runs'][0]['categories'][0]['definition'],version['categories'][0]['definition'])

    def test_factorial_design_and_permissions_share_parent(self):
        base = dict(routes=['B1'], seed=15, ablation='none')
        stages = [row for _,row in trials(dict(base,preset='stages'),1,False)]
        self.assertEqual(len({(r['p1'],r['p2'],r['post']) for r in stages}),8)
        for left,right in zip(stages[::2],stages[1::2]):
            self.assertFalse(left['reuse'])
            self.assertTrue(right['reuse'])
            self.assertEqual((left['p1'],left['p2']),(right['p1'],right['p2']))
        versions = [r for _,r in trials(dict(base,preset='permissions'),1,False)]
        self.assertEqual([r['post'] for r in versions],['native','name','manual','revise'])
        self.assertEqual([r['reuse'] for r in versions],[False,True,True,True])

    def test_reference_template_rejects_changed_text_and_foreign_ids(self):
        stream=io.BytesIO('评语\n正文字号未设置\n标题未加粗\n页码未插入'.encode())
        preview=self.client.post(self.base+'/preview',data=dict(axis='knowledge',module='Word',file=(stream,'source.csv'))).json
        gid=self.client.post(self.base+'/groups',json=dict(preview_id=preview['preview_id'],routes=['A1'])).json['id']
        _POOL.submit(bool).result(timeout=20)
        url=self.base+'/groups/'+gid+'/alignment?axis=knowledge&module=Word'
        with patch('induction.reference.send',side_effect=AssertionError('GET must not send')):
            self.assertEqual(self.client.get(url).json['missing'],3)
            package=self.client.get(url+'&format=template').json
        self.assertEqual(self.client.post(url,json=package).status_code,400)
        package['human']['independent_human']=True
        rows=package['human']['assignments']
        for row in rows:
            row['category_id']='KW003'
        rows[-1]['category_id']='KE002'
        self.assertEqual(self.client.post(url,json=package).status_code,400)
        rows[-1]['category_id']=''
        result=self.client.post(url,json=package).json
        self.assertEqual(result['results'][0]['metrics']['n'],2)
        self.assertEqual(result['uncertain'],1)
        self.assertEqual(self.client.get(url).json['missing'],3)
        rows[0]['text']='其他批次'
        self.assertEqual(self.client.post(url,json=package).status_code,400)

    def test_unsplittable_duplicates_are_not_leaked(self):
        stream = io.BytesIO('评语\n页码错误\n页码 错误。\n'.encode())
        res = self.client.post(self.base+'/preview',data=dict(split='fixed',file=(stream,'source.csv')))
        self.assertEqual(res.status_code,400)
        self.assertIn('无法隔离',res.json['error'])

    def test_stability_ignores_label_ids_and_unshared_units(self):
        self.assertIsNone(overlap({'a':1,'b':2},{'b':1,'a':2})['jaccard'])
        left = {'a':1,'b':1,'c':2,'d':2,'e':1}
        right = {'a':3,'b':3,'c':3,'d':4}
        self.assertEqual(overlap(left,right), dict(common=4,shared=1,union=4,jaccard=.25))
        configs = [cfg for _,cfg in trials(dict(routes=['A1','D1'],seed=0,ablation='none'),2,True)]
        self.assertEqual([c['seed'] for c in configs if 'A1' in c['routes']], [0,1])
        self.assertEqual([c['ablation'] for c in configs if 'D1' in c['routes']],
                         ['none','no_abstract','no_cluster','no_revision']*2)

    def test_ablation_pairs_only_matching_successful_seeds(self):
        full = dict(state='succeeded', seed=4, categories=5, assigned=7, total=8, calls=6, seconds=9)
        reduced = dict(full, categories=6, assigned=6, calls=4, seconds=8)
        matched, missing = contrasts({('D1','none'):[full,dict(full, seed=5)],
            ('D1','no_abstract'):[reduced,dict(reduced, categories=8),dict(reduced, seed=5, state='failed')],
            ('D1','no_revision'):[dict(reduced, seed=10)]})
        self.assertEqual(matched['seeds'],[4])
        self.assertEqual(matched['delta'],dict(categories=2, coverage=-.125, calls=-2, seconds=-1))
        self.assertTrue(all(value is None for value in missing['delta'].values()))

    def test_upload_masking_scope_and_empty(self):
        book = Workbook()
        book.active.append(['姓名','意见','模块'])
        book.active.append(['李明','李明未设页码，目录未生成，合计扣1分','Word'])
        book.active.append(['王芳','公式错误','Excel'])
        stream = io.BytesIO()
        book.save(stream)
        stream.seek(0)
        preview = self.client.post(self.base+'/preview',data={'file':(stream,'data.xlsx'),'column':'意见','module':'Word'}).get_json()
        self.assertEqual(preview['counts']['records'],1)
        self.assertEqual(preview['counts']['candidates'],2)
        self.assertNotIn('李明',str(preview))
        self.assertEqual(len({u['deduction_group'] for u in preview['units']}),1)
        empty = self.client.post(self.base+'/preview',data={'file':(io.BytesIO('评语\n非常好'.encode()),'data.csv')}).get_json()
        self.assertFalse(empty['scopes'])
        self.assertEqual(self.client.post(self.base+'/groups',json=dict(preview_id=empty['preview_id'],routes=['A1'])).status_code,400)
