import unittest
from method_runner import run_experiment


class MethodRunnerTests(unittest.TestCase):
    def setUp(self):
        self.train = [
            {'id': 'T1', 'text': '页码没有设置', 'label': 'KW020'},
            {'id': 'T2', 'text': '文档缺少页码', 'label': 'KW020'},
            {'id': 'T3', 'text': '标题没有居中', 'label': 'KW003'},
            {'id': 'T4', 'text': '标题位置偏左', 'label': 'KW003'},
        ]
        self.predict = [
            {'id': 'P1', 'text': '页码未插入'},
            {'id': 'P2', 'text': '标题字号太小'},
            {'id': 'P3', 'text': '完全无法识别的新句子'},
        ]
        self.rules = {'KW020': ['页码'], 'KW003': ['标题']}

    def test_all_supported_methods_run_and_save_no_score(self):
        result = run_experiment(self.train, self.predict, methods=['keyword-rules', 'tfidf-logistic-regression', 'tfidf-linear-svc', 'tfidf-complement-nb', 'majority-ensemble'], rules=self.rules, taxonomy_version='1.0', repeats=3)
        self.assertEqual(result['status'], 'predictions-generated-no-reference-scoring')
        self.assertIsNone(result['score'])
        self.assertEqual(result['manifest']['predict_rows'], 3)
        self.assertEqual(set(result['predictions']), {'keyword-rules', 'tfidf-logistic-regression', 'tfidf-linear-svc', 'tfidf-complement-nb', 'majority-ensemble'})
        self.assertTrue(all(value['rate'] == 1.0 for value in result['repeat_stability'].values()))

    def test_training_and_prediction_ids_must_be_disjoint(self):
        with self.assertRaisesRegex(ValueError, '相同id'):
            run_experiment(self.train, [{'id': 'T1', 'text': '新样本'}], methods=['tfidf-linear-svc'], taxonomy_version='1.0')

    def test_unknown_methods_fail_early(self):
        with self.assertRaisesRegex(ValueError, '受支持'):
            run_experiment(self.train, self.predict, methods=['setfit'], taxonomy_version='1.0')

    def test_rules_reject_labels_outside_training_categories(self):
        with self.assertRaisesRegex(ValueError, '规则标签'):
            run_experiment(self.train, self.predict, methods=['keyword-rules'], rules={'UNKNOWN': ['页码']}, taxonomy_version='1.0')

    def test_rule_ambiguous_text_abstains(self):
        result = run_experiment(self.train, [{'id': 'P4', 'text': '标题页码均有问题'}], methods=['keyword-rules'], rules=self.rules, taxonomy_version='1.0')
        self.assertIsNone(result['predictions']['keyword-rules'][0]['label'])
        self.assertEqual(result['predictions']['keyword-rules'][0]['matched_rule_labels'], ['KW003', 'KW020'])

    def test_near_duplicates_and_sibling_items_do_not_cross_partitions(self):
        for row in ({'id': 'P', 'text': '页码，没有 设置。'},
                    {'id': 'P', 'text': '其他事项', 'comment_id': 'same'}):
            self.train[0]['comment_id'] = 'same'
            with self.assertRaisesRegex(ValueError, '跨区'):
                run_experiment(self.train, [row], methods=['tfidf-linear-svc'], taxonomy_version='1.0')

    def test_one_run_has_no_stability_estimate(self):
        result = run_experiment(self.train, self.predict, methods=['tfidf-linear-svc'], taxonomy_version='1.0', repeats=1)
        self.assertIsNone(result['repeat_stability']['tfidf-linear-svc']['rate'])

    def test_taxonomy_version_is_required(self):
        with self.assertRaisesRegex(ValueError, '分类标准版本'):
            run_experiment(self.train, self.predict, methods=['tfidf-linear-svc'], taxonomy_version='')


if __name__ == '__main__':
    unittest.main(verbosity=2)
