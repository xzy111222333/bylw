import json
import unittest

import numpy as np

from .discovery import _groups, cluster, run


class Context:
    axis = 'knowledge'
    seed = 23
    k = 16

    def __init__(self, route, texts):
        self.route = route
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


if __name__ == '__main__':
    unittest.main()
