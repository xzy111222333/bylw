import unittest
from unittest.mock import patch

from .advanced import run


def card(name, *ids):
    return dict(name=name, definition='未按要求设置' + name, include=name + '错误',
                exclude='其他错误', members=list(ids))


def action(tool, **params):
    return dict(tool=tool, brief='核对来源', **params)


def edit(version, remove, *put):
    return action('patch', version=version, patch=dict(remove=remove, put=list(put), reason='原文支持'))


class Session:
    route = 'C4'
    batch = 2
    ablation = 'none'
    units = [{'id': 'a', 'text': '字体错误，字号错误', 'module': 'Word'},
             {'id': 'b', 'text': '颜色错误', 'module': 'Word'}]

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.steps = len(responses)
        self.requests = {}

    def ask(self, stage, instruction, data):
        if stage in self.requests:
            raise AssertionError('reused request stage')
        self.requests[stage] = data
        return next(self.responses)

    def check(self):
        pass

    def save(self, name, value):
        if name == 'native':
            self.native = value

    def validate(self, cards, units):
        members = [uid for c in cards for uid in c['members']]
        if len(set(members)) != len(members) or set(members) - {u['id'] for u in units}:
            raise ValueError('invalid membership')

    def explain(self, groups, hints):
        self.groups = groups
        return [card('格式', *groups[0])]

    def induce(self, stage, instruction, data, units):
        self.direct = data['units']
        return [card('格式', *(u['id'] for u in units))]


class AgentTests(unittest.TestCase):
    def test_scope_rejection_stale_patch_and_member_conservation(self):
        old = card('格式', 'a', 'b')
        split = [card('字体', 'a'), card('颜色', 'b')]
        session = Session(action('read', ids=['a', 'foreign']), action('search', query='颜色'),
                          edit(0, [], old), action('read', ids=['a']), edit(0, [], old),
                          action('inspect', name='格式'), edit(0, ['格式'], *split),
                          edit(1, ['格式'], *split), edit(2, ['字体', '颜色'], card('格式', 'a')),
                          action('finish'))
        self.assertEqual(run(session), split)
        trace = session.native['trace']
        for index in (0, 2, 6, 8):
            self.assertIn('rejected', trace[index]['result'])
        self.assertEqual(trace[1]['result']['units'], [session.units[1]])
        self.assertEqual(trace[5]['result']['card'], old)
        self.assertEqual(session.native['changes'][1]['mapping'][1],
                         {'id': 'b', 'before': '格式', 'after': '颜色'})

    def test_stateless_agent_receives_accepted_cards_and_remaining_work(self):
        old = card('格式', 'a', 'b')
        session = Session(action('read', ids=['a','b']), edit(0, [], old), action('finish'))
        run(session)
        self.assertEqual(session.requests['agent_1']['unassigned_evidence'], session.units)
        self.assertEqual(session.requests['agent_2']['accepted_cards'], [old])
        self.assertEqual(session.requests['agent_2']['next_action'], 'finish')

    def test_inspection_surfaces_counterexample_before_revision(self):
        old = card('字体', 'a')
        session = Session(action('read', ids=['a', 'b']), edit(0, [], old),
                          action('inspect', name='字体'), edit(1, [], card('颜色', 'b')), action('finish'))
        self.assertEqual(run(session), [old, card('颜色', 'b')])
        self.assertEqual(session.requests['agent_2']['review_name'], '字体')
        review = session.requests['agent_3']['review_evidence']
        self.assertEqual([item['unit'] for item in review['examples']], session.units)
        self.assertIsNone(review['examples'][1]['owner'])
        self.assertEqual(session.native['uncovered'], [])

    def test_inspection_does_not_reveal_unread_counterexample(self):
        session = Session(action('read', ids=['a']), edit(0, [], card('字体', 'a')),
                          action('inspect', name='字体'), action('read', ids=['b']), action('finish'))
        run(session)
        examples = session.native['trace'][2]['result']['examples']
        self.assertEqual([item['unit']['id'] for item in examples], ['a'])
        self.assertEqual(session.native['uncovered'], ['b'])

    def test_repeat_and_illegal_tools_cannot_finish(self):
        old = card('格式', 'a', 'b')
        # 仍有未读原文时 finish 不成立，反复的重复补丁与非法工具只能耗到停滞上限。
        session = Session(action('read', ids=['a']), edit(0, [], card('格式', 'a')),
                          edit(1, ['格式'], card('格式', 'a')),
                          edit(1, ['格式'], dict(old, parent='格式')),
                          action('shell'), action('shell'), action('shell'))
        with self.assertRaises(RuntimeError):
            run(session)
        self.assertEqual(session.native['stop'], 'stalled')
        self.assertEqual(session.native['categories'], [card('格式', 'a')])
        self.assertNotIn('agent_7', session.requests)

    def test_early_finish_exhausts_budget(self):
        session = Session(action('read', ids=['a']), edit(0, [], card('字体', 'a')), action('finish'))
        with self.assertRaises(RuntimeError):
            run(session)
        self.assertEqual(session.native['stop'], 'step_limit')
        self.assertEqual(session.native['status'], 'partial')


def descriptions():
    return {'items': [{'id': 'b', 'issues': [{'text': '字色', 'quote': '颜色错误'}]},
                      {'id': 'a', 'issues': [{'text': '字体', 'quote': '字体错误'},
                                             {'text': '字号', 'quote': '字号错误'}]}]}


class FusionTests(unittest.TestCase):
    def test_no_cluster_preserves_multiple_issues_and_reviews_originals(self):
        split = [card('字体', 'a'), card('颜色', 'b')]
        revision = dict(edit(0, ['格式'], *split)['patch'], evidence=['b'])
        session = Session(descriptions(), {'patches': [revision]})
        session.route, session.ablation = 'D1', 'no_cluster'
        self.assertEqual(run(session), split)
        self.assertEqual(session.direct[0]['text'], '字体\n字号')
        self.assertEqual(session.native['status_by_id']['a'], 'multiple')
        self.assertEqual(session.requests['revision']['units'][0]['text'], '字体错误，字号错误')
        self.assertEqual(session.native['initial'], [card('格式', 'a', 'b')])
        self.assertEqual(session.native['changes'][0]['mapping'][0]['after'], '字体')

    def test_fabricated_quote_stops_before_clustering(self):
        response = descriptions()
        response['items'][0]['issues'][0]['quote'] = '不存在'
        session = Session(response)
        session.route = 'D1'
        with self.assertRaisesRegex(ValueError, '逐字'):
            run(session)
        self.assertEqual(session.native['batches'], [response])

    @patch('induction.discovery.cluster', return_value=([['a']], ['字体']))
    def test_no_revision_excludes_insufficient_units(self, cluster):
        response = descriptions()
        response['items'][0]['issues'] = []
        session = Session(response)
        session.route, session.ablation = 'D1', 'no_revision'
        self.assertEqual(run(session), [card('格式', 'a')])
        self.assertEqual([u['id'] for u in cluster.call_args.args[1]], ['a'])
        self.assertEqual(session.native['status_by_id']['b'], 'insufficient')
        self.assertNotIn('revision', session.requests)

    @patch('induction.discovery.cluster', return_value=([['a', 'b']], ['格式']))
    def test_no_abstract_rejects_loss_and_retains_native_clusters(self, cluster):
        bad = dict(edit(0, ['格式'], card('字体', 'a'))['patch'], evidence=['a'])
        session = Session({'patches': [bad]})
        session.route, session.ablation = 'D1', 'no_abstract'
        with self.assertRaisesRegex(ValueError, '遗漏'):
            run(session)
        self.assertEqual(cluster.call_args.args[1], session.units)
        self.assertEqual(session.native['groups'], [['a', 'b']])
        self.assertEqual(session.native['changes'], [])
