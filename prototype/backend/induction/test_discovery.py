import json
import unittest

import numpy as np

from .discovery import _density_evidence, _groups, _partition, _views, abstract_units, cluster, discover, run
from .guidance import select, settings


class Context:
    axis = 'knowledge'
    seed = 23
    k = 16

    def __init__(self, route, texts):
        self.route = route
        self.config = dict(p1=False, p2=False, granularity='fixed')
        self.metrics = {}
        self.units = [dict(id=str(i), text=text, module='文档') for i, text in enumerate(texts)]

    def check(self):
        pass

    def save(self, name, value):
        self.native = json.loads(json.dumps(value, allow_nan=False))


class DiscoveryTests(unittest.TestCase):
    def test_empty_never_calls_explainer(self):
        for route in ('A1', 'A2', 'B1', 'B2'):
            with self.subTest(route=route):
                ctx = Context(route, [' ', '\u3000'])
                self.assertEqual(run(ctx), [])
                self.assertEqual(ctx.native['uncovered'], ['0', '1'])

    def test_single_feature_and_oversized_k(self):
        for route in ('A1', 'A2'):
            with self.subTest(route=route):
                ctx = Context(route, ['否', '否 ', '', '否'])
                groups, hints = cluster(ctx, ctx.units)
                self.assertEqual([set(g) for g in groups], [{'0', '1', '3'}])
                self.assertEqual(hints, ['否'])
                self.assertEqual(ctx.native['uncovered'], ['2'])
                self.assertEqual(ctx.native['distinct_vectors'], 1)

    def test_nmf_preserves_soft_weights_and_short_text(self):
        ctx = Context('A2', ['页码3', '页码4', '未对齐', '未对齐页码3'])
        ctx.k = 2
        groups, _ = cluster(ctx, ctx.units)
        weights = np.array(ctx.native['document_topic'])
        self.assertEqual(weights.shape, (4, 2))
        self.assertEqual(ctx.native['labels'], weights.argmax(axis=1).tolist())
        self.assertIn('3', ctx.native['vocabulary'])
        self.assertIn('未', ctx.native['vocabulary'])
        self.assertCountEqual([uid for group in groups for uid in group], ['0', '1', '2', '3'])

    def test_noise_excluded_and_boundary_sampled(self):
        ctx = Context('B2', ['文档'] * 20)
        native = {'uncovered': []}
        labels = np.array([-1] + [0] * 19)
        groups, _ = _groups(ctx.units, labels, np.arange(20), native)
        self.assertEqual(native['uncovered'], ['0'])
        self.assertEqual(groups[0][:2], ['19', '1'])
        self.assertCountEqual(groups[0], [str(i) for i in range(1, 20)])
        labels.fill(-1)
        native = {'uncovered': []}
        self.assertEqual(_groups(ctx.units, labels, np.zeros(20), native), ([], []))
        self.assertEqual(native['uncovered'], [u['id'] for u in ctx.units])

    def test_single_document_not_a_density_cluster(self):
        ctx = Context('B2', ['未加页码'])
        self.assertEqual(run(ctx), [])
        self.assertEqual(ctx.native['uncovered'], ['0'])


class GuidanceTests(unittest.TestCase):
    def test_lexical_normalization_preserves_native_and_ids(self):
        ctx = Context('A1', ['第１题ＡＢＣ未设置', '第1题abc未设置', '第2题abc未设置'])
        cluster(ctx, ctx.units)
        self.assertEqual(ctx.native['distinct_vectors'], 3)
        groups, _ = discover(ctx)
        self.assertIn({'0', '1'}, [set(g) for g in groups])
        self.assertIn('2', ctx.native['vocabulary'][:ctx.native['task_offset']])
        self.assertNotIn('2', ctx.native['vocabulary'][ctx.native['task_offset']:])
        self.assertEqual(ctx.units[0]['text'], '第１题ＡＢＣ未设置')

    def test_topic_scale_margin_does_not_replace_raw_assignment(self):
        ctx = Context('A2', ['页码', '页码', '页眉', '页眉', '页码页眉'])
        ctx.k = 2
        discover(ctx)
        native = ctx.native
        weights = np.array(native['document_topic'])
        self.assertEqual(native['labels'], weights.argmax(axis=1).tolist())
        contributions = weights * np.linalg.norm(native['topic_term'], axis=1)
        expected = np.abs(contributions[:, 0]-contributions[:, 1]) / contributions.sum(axis=1)
        np.testing.assert_allclose(native['topic_margin'], expected)
        self.assertIn('4', native['scale_ambiguous'])

    def test_semantic_local_focus_is_separate_from_evidence(self):
        ctx = Context('B1', ['第3题页眉未设置', '未设置页眉'])
        view, task = _views(ctx, ctx.units, {})
        self.assertEqual(view[0]['text'], '第3题页眉未设置')
        self.assertEqual([u['text'] for u in task], ['页眉设置', '页眉设置'])
        self.assertEqual(ctx.metrics['focus_changed'], 2)

    def test_noise_review_does_not_reassign_and_ties_use_centroid(self):
        ctx = Context('B2', ['甲', '乙', '乙', '丙', '丁', '疑'])
        native = dict(noise=['5'], noise_fraction=1/6, metrics={}, uncovered=[])
        x = np.array([[.6,.8], [1,0], [1,0], [0,1], [0,1], [.99,.1]])
        labels = np.array([2,2,2,4,4,-1])
        centrality = _density_evidence(ctx.units, x, labels, native)
        groups, _ = _groups(ctx.units, labels, np.ones(6), native, centrality)
        self.assertEqual(groups[0], ['1','0','2'])
        self.assertEqual(native['noise_review'][0]['nearest_label'], 2)
        self.assertEqual(native['uncovered'], ['5'])

    def test_d1_singleton_no_density_or_relation_claim(self):
        ctx = Context('D1', ['页码'])
        ctx.config['p2'] = True
        native = dict(distinct_vectors=1)
        labels, scores = _partition(ctx, ctx.units, np.eye(1), native, True)
        self.assertEqual(labels.tolist(), [0])
        self.assertEqual(scores.tolist(), [1])
        self.assertIsNone(ctx.metrics['consensus'])
        self.assertEqual(ctx.metrics['constraints'], 0)
        self.assertEqual(native['consensus_views']['density'], [-1])

    def test_d1_disagreement_drives_choice_without_changing_k(self):
        ctx = Context('D1', ['页码']*3 + ['页眉']*3)
        ctx.k = 2
        ctx.config['p2'] = True
        x = np.array([[1.,0], [1.,0], [.6,.8], [0,1.], [0,1.], [0,1.]])
        def judge(stage, prompt, data):
            return dict(relations=[dict(pair=p['pair'], relation='same' if p['left']==p['right'] else 'different',
                                        reason='核对原文对象') for p in data['pairs']])
        ctx.ask = judge
        native = dict(distinct_vectors=3)
        labels, _ = _partition(ctx, ctx.units, x, native, True)
        self.assertEqual(len(set(labels)), 2)
        self.assertEqual(labels[0], labels[2])
        self.assertGreater(ctx.metrics['view_pairs'], 0)
        self.assertEqual(set(native['relations'][0]['votes']), {'lexical', 'semantic', 'density'})
        self.assertEqual(ctx.metrics['satisfaction'], 1)
        self.assertEqual(native['candidates'][native['chosen']]['labels'], labels.tolist())
        json.dumps(native, allow_nan=False)

    def test_behavior_uses_predicate_without_replacing_evidence(self):
        ctx = Context('A1', ['页码未设置', '页眉未设置'])
        ctx.axis = 'behavior'
        discover(ctx)
        self.assertEqual(ctx.metrics['chosen_k'], 1)
        self.assertNotIn('页', ctx.native['vocabulary'])
        self.assertEqual(ctx.units[1]['text'], '页眉未设置')
        ctx.axis = 'knowledge'
        discover(ctx)
        self.assertEqual(ctx.metrics['chosen_k'], 2)
        self.assertIn('页', ctx.native['vocabulary'])

    def test_auto_selected_memberships_match_saved_candidate(self):
        ctx = Context('A1', ['页眉设置', '页眉链接', '页码起始', '页码格式', '标题字号', '标题颜色'])
        ctx.config['granularity'] = 'auto'
        ctx.k = 1
        groups, _ = discover(ctx)
        native = ctx.native
        selected = native['candidates'][native['chosen']]
        self.assertEqual(native['labels'], selected['labels'])
        self.assertEqual(len(groups), ctx.metrics['chosen_k'])
        self.assertGreater(len(groups), 1)
        self.assertEqual(selected['score'], max(c['statistical_score'] for c in native['candidates']))

    def test_phrase_collapse_cannot_erase_originals(self):
        for route in ('A1', 'A2'):
            with self.subTest(route=route):
                ctx = Context(route, ['页码缺失', '页眉遗漏'])
                ctx.config.update(p1=True)
                ctx.ask = lambda stage, instruction, data: dict(phrases=[
                    dict(id=u['id'], phrase='缺少') for u in data['units']])
                discover(ctx)
                self.assertEqual(ctx.native['distinct_vectors'], 2)
                offset = ctx.native['task_offset']
                self.assertIn('码', ctx.native['vocabulary'][:offset])
                self.assertIn('少', ctx.native['vocabulary'][offset:])
                self.assertEqual(ctx.units[0]['text'], '页码缺失')
                self.assertEqual(ctx.metrics['p1_valid'], 2)

    def test_ablation_preserves_frequency_and_unsupported_text(self):
        ctx = Context('D1', ['页码缺失', '待核实'])
        ctx.units[0]['frequency'] = 8
        ctx.ask = lambda *args: dict(phrases=[dict(id='0', phrase='页码'), dict(id='1', phrase='')])
        result = abstract_units(ctx)
        self.assertEqual(result, [dict(ctx.units[0], text='页码'), ctx.units[1]])
        self.assertEqual(ctx.units[0]['text'], '页码缺失')
        self.assertEqual(ctx.metrics['p1_valid'], 1)
        ctx.ask = lambda *args: dict(phrases=[dict(id='1', phrase='页码'), dict(id='1', phrase='')])
        with self.assertRaisesRegex(ValueError, '编号'):
            abstract_units(ctx)

    def test_rejected_or_unavailable_relations_never_count_as_success(self):
        ctx = Context('A1', ['重复', '重复', '重复'])
        ctx.config.update(p2=True, granularity='auto')
        groups, _ = discover(ctx)
        self.assertEqual(len(groups), 1)
        self.assertEqual(ctx.metrics['pairs'], 0)
        self.assertIsNone(ctx.metrics['satisfaction'])
        ctx = Context('B2', ['甲', '乙', '丙'])
        ctx.config.update(p2=True)
        candidates = [dict(labels=np.array(labels)) for labels in ([0, 0, -1], [0, 1, -1])]
        ctx.ask = lambda *args: dict(relations=[dict(pair=0, relation='unsure', reason='证据不足')])
        select(ctx, ctx.units, np.eye(3), candidates, {})
        self.assertEqual(ctx.metrics['pairs'], 1)
        self.assertEqual(ctx.metrics['constraints'], 0)
        self.assertIsNone(ctx.metrics['satisfaction'])
        ctx.ask = lambda *args: dict(relations=[dict(pair=True, relation='same', reason='相同')])
        with self.assertRaisesRegex(ValueError, '编号'):
            select(ctx, ctx.units, np.eye(3), candidates, {})

    def test_relation_selects_partition_and_never_treats_noise_as_class(self):
        ctx = Context('B2', ['页眉', '页脚', '节间链接', '装订线', '分栏'])
        ctx.config.update(p2=True)
        candidates = [dict(labels=np.array(labels)) for labels in ([0, 0, 1, 1, -1], [0, 1, 1, 1, -1])]
        def judge(stage, prompt, data):
            answers = []
            for p in data['pairs']:
                self.assertEqual(p['left'], '页脚' if p['right'] != '页脚' else '页眉')
                self.assertNotIn('分栏', p.values())
                relation = 'different' if p['left'] == '页眉' else 'same'
                answers.append(dict(pair=p['pair'], relation=relation, reason='按操作演示判断'))
            return dict(relations=answers)
        ctx.ask = judge
        native = {}
        chosen = select(ctx, ctx.units, np.eye(5), candidates, native)
        self.assertEqual(chosen, 1)
        self.assertTrue(ctx.metrics['p2_changed'])
        self.assertEqual(ctx.metrics['satisfaction'], 1)
        self.assertEqual(native['candidates'][0]['conflicts'], [0, 1, 2])
        self.assertEqual(native['candidates'][1]['labels'][-1], -1)

    def test_fixed_k_and_density_are_not_interchangeable(self):
        ctx = Context('D1', [])
        ctx.config.update(p2=True)
        self.assertEqual({p['k'] for p in settings(ctx, 200, 50)}, {16})
        ctx.config.update(granularity='auto')
        self.assertGreater(len({p['k'] for p in settings(ctx, 200, 50)}), 1)
        ctx.route = 'B2'
        self.assertGreater(len({p['min_cluster_size'] for p in settings(ctx, 200, None)}), 1)

    def test_cancellation_between_phrase_batches(self):
        ctx = Context('A1', ['页码', '页眉'])
        ctx.config.update(p1=True, batch=1)
        def ask(stage, instruction, data):
            ctx.check = lambda: self.fail('cancelled')
            return dict(phrases=[dict(id='0', phrase='页码')])
        ctx.ask = ask
        with self.assertRaisesRegex(AssertionError, 'cancelled'):
            discover(ctx)
        self.assertEqual(ctx.metrics['p1_count'], 1)


if __name__ == '__main__':
    unittest.main()
