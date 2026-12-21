import unittest
from method_runner import run_experiment


class MethodRunnerTests(unittest.TestCase):
    def setUp(self):
        self.train = [
            {'id': 'T1', 'text': '页码没有设置', 'label': 'K_PAGE'},
            {'id': 'T2', 'text': '文档缺少页码', 'label': 'K_PAGE'},
            {'id': 'T3', 'text': '标题没有居中', 'label': 'K_ALIGN'},
            {'id': 'T4', 'text': '标题位置偏左', 'label': 'K_ALIGN'},
        ]
        self.predict = [
            {'id': 'P1', 'text': '页码未插入'},
            {'id': 'P2', 'text': '标题没有居中'},
            {'id': 'P3', 'text': '完全无法识别的新句子'},
        ]
        self.rules = {'K_PAGE': ['页码'], 'K_ALIGN': ['标题']}

    def test_all_supported_methods_run_and_save_no_score(self):
        result = run_experiment(self.train, self.predict, methods=['keyword-rules', 'tfidf-logistic-regression', 'tfidf-linear-svc', 'tfidf-complement-nb', 'majority-ensemble'], rules=self.rules, taxonomy_version='test-v1', repeats=3)
        self.assertEqual(result['status'], 'predictions-generated-no-reference-scoring')
        self.assertIsNone(result['score'])
        self.assertEqual(result['manifest']['predict_rows'], 3)
        self.assertEqual(set(result['predictions']), {'keyword-rules', 'tfidf-logistic-regression', 'tfidf-linear-svc', 'tfidf-complement-nb', 'majority-ensemble'})
        self.assertTrue(all(value['rate'] == 1.0 for value in result['repeat_stability'].values()))

    def test_training_and_prediction_ids_must_be_disjoint(self):
        with self.assertRaisesRegex(ValueError, '相同id'):
            run_experiment(self.train, [{'id': 'T1', 'text': '新样本'}], methods=['tfidf-linear-svc'], taxonomy_version='test-v1')

    def test_unknown_methods_fail_early(self):
        with self.assertRaisesRegex(ValueError, '受支持'):
            run_experiment(self.train, self.predict, methods=['setfit'], taxonomy_version='test-v1')

    def test_rules_reject_labels_outside_training_categories(self):
        with self.assertRaisesRegex(ValueError, '规则标签'):
            run_experiment(self.train, self.predict, methods=['keyword-rules'], rules={'UNKNOWN': ['页码']}, taxonomy_version='test-v1')

    def test_rule_ambiguous_text_abstains(self):
        result = run_experiment(self.train, [{'id': 'P4', 'text': '标题页码均有问题'}], methods=['keyword-rules'], rules=self.rules, taxonomy_version='test-v1')
        self.assertIsNone(result['predictions']['keyword-rules'][0]['label'])
        self.assertEqual(result['predictions']['keyword-rules'][0]['matched_rule_labels'], ['K_ALIGN', 'K_PAGE'])

    def test_taxonomy_version_is_required(self):
        with self.assertRaisesRegex(ValueError, '分类标准版本'):
            run_experiment(self.train, self.predict, methods=['tfidf-linear-svc'], taxonomy_version='')


if __name__ == '__main__':
    unittest.main(verbosity=2)
