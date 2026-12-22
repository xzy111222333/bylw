import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from flask import Blueprint, Flask, abort

from .blind import register


def answer(packet, name, status='fit'):
    rows = []
    for manual in packet['manuals']:
        category = next(c['code'] for c in manual['categories'] if c['name'].startswith('页码'))
        for unit in manual['units']:
            assigned = status in ('fit', 'ambiguous')
            rows.append(dict(blind_code=manual['blind_code'], unit_code=unit['code'], status=status,
                             assigned_code=category if assigned else '', granularity='ok' if assigned else '',
                             teaching='' if status == 'skip' else 'yes', note='判断依据', seconds=3))
    return dict(package_id=packet['package_id'], reviewer_id=name, exposed=False, judgments=rows)


class BlindTests(unittest.TestCase):
    root = '/groups/owner/blind'

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.group = dict(snapshot=dict(records={'R12':'未设页码'}, units=[
            dict(id='U123', text='未设页码', module='Word', status='candidate'),
            dict(id='U234', text='公式错误', module='Excel', status='candidate'),
            dict(id='U345', text='待核实', module='Word', status='review')]), runs=[])
        for route, axis, module, state in [('A1','knowledge','Word','succeeded'), ('B2','knowledge','Word','succeeded'),
                                           ('C1','knowledge','Word','failed'), ('C2','behavior','all','succeeded'),
                                           ('C3','knowledge','all','succeeded')]:
            cards = [dict(id=route+'-1', name='页码设置', definition=f'{route}-1，U123，BERTopic',
                          include='未设置', exclude='格式', members=['U123']), dict(id=route+'-2', name='段落')]
            self.group['runs'].append(dict(run_id='private-'+route, route=route, axis=axis, module=module,
                                           state=state, categories=cards, calls=14, seconds=1.1))
        self.options = dict(axis='knowledge', module='Word', mode='internal', size=1)
        self.client = self.app().test_client()

    def app(self):
        app = Flask(__name__)
        app.testing = True
        bp = Blueprint('test_blind', __name__)
        register(bp, lambda gid: (self.folder, self.group) if gid == 'owner' else abort(404))
        app.register_blueprint(bp)
        return app

    def start(self, **options):
        response = self.client.post(self.root, json={**self.options, **options})
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        return self.root + '/' + response.json['session_id']

    def issue(self, path):
        response = self.client.post(path + '/packages')
        self.assertEqual(response.status_code, 201)
        return response.json

    def test_frozen_scope_and_anonymity(self):
        self.assertEqual(self.client.get('/groups/other/blind').status_code, 404)
        path = self.start()
        self.group['runs'][0]['categories'][0]['name'] = '不应改变冻结手册'
        packet = self.issue(path)
        raw = json.dumps(packet, ensure_ascii=False)
        for private in ('A1','B2','BERTopic','private-', 'U123','R12','calls','seconds','route','session_id','不应改变'):
            self.assertNotIn(private, raw)
        self.assertEqual(len(packet['manuals']), 2)
        self.assertEqual(len({m['units'][0]['code'] for m in packet['manuals']}), 2)
        for m in packet['manuals']:
            self.assertEqual([u['text'] for u in m['units']], ['未设页码'])
        session = self.client.get(self.root).json['sessions'][0]
        self.assertEqual(session['planned'], 3)
        self.assertTrue(all(row['coverage'] is None for row in session['rows']))

    def test_legacy_snapshot_cannot_supply_holdout(self):
        self.group['snapshot']['holdout'] = [dict(text='自填题',module='Word')]
        options = dict(mode='holdout', axis='knowledge', module='Word')
        self.assertEqual(self.client.post(self.root,json=options).status_code,400)

    def test_external_revision_and_no_reused_questions(self):
        self.group['runs'][0]['revisions'] = [dict(categories=[dict(id='x',name='新版')])]
        for items in ([], ['未设 页码！'], ['新题', '新题。']):
            res = self.client.post(self.root, json=dict(self.options, mode='external', questions=items))
            self.assertEqual(res.status_code, 400)
        path = self.start(mode='external', version=2, questions=['图例位置不正确'])
        manuals = self.issue(path)['manuals']
        self.assertEqual([m['categories'][0]['name'] for m in manuals], ['新版'])
        self.assertEqual(manuals[0]['units'][0]['text'], '图例位置不正确')

    def test_mixed_missing_duplicate_and_changed_answers_rejected_atomically(self):
        path = self.start()
        packet = self.issue(path)
        original = answer(packet, 'R1')
        def send(data):
            return self.client.post(path + '/answers', json=data).status_code
        self.assertEqual(send(answer(self.issue(self.start()), 'R2')), 400)
        self.assertEqual(send(dict(original, draft=0)), 400)
        self.assertEqual(send(dict(original, judgments=original['judgments'][:1])), 400)
        self.assertEqual(send(dict(original, judgments=original['judgments'][:1] * 2)), 400)
        for k, v in [('assigned_code', original['judgments'][1]['assigned_code']), ('status', 'skip'),
                     ('seconds', True), ('note', ' '), ('unit_code', 'U123'), ('teaching', 'invalid')]:
            bad = deepcopy(original)
            bad['judgments'][0][k] = v
            self.assertEqual(send(bad), 400)
        self.assertEqual(send(original), 200)
        self.assertEqual(send(answer(packet, 'R2')), 400)
        self.assertEqual(send(answer(self.issue(path), ' ｒ１ ')), 400)

    def test_all_pairs_realign_across_independent_packets_and_persist(self):
        path = self.start()
        for i, status in enumerate(['skip', 'fit', 'fit', 'unfit']):
            submission = answer(self.issue(path), str(i), status)
            result = self.client.post(path + '/answers', json=submission).json
            if i < 2:
                self.assertIsNone(result['rows'][0]['agreement'])
            if i == 0:
                self.assertIsNone(result['rows'][0]['coverage'])
        summary = self.app().test_client().get(self.root).json['sessions'][0]
        self.assertEqual(len(summary['differences']), 2)
        for row in summary['rows']:
            self.assertEqual((row['judgments'], row['skipped'], row['pairs']), (3, 1, 3))
            self.assertEqual((row['coverage'], row['agreement'], row['unfit']), (66.7, 33.3, 33.3))
