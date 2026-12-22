import io
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

import app
from .web import _POOL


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
