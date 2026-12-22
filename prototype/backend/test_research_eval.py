import unittest
from research_eval import evaluate_comment, evaluate_dataset, validate_output

class ResearchEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.source='页码未设置，标题没有居中。'
        self.items=[
            {'start':0,'end':5,'evidence':'页码未设置','knowledge_id':'K1','manifestation_id':'M1','deduction_group_id':'D1'},
            {'start':6,'end':11,'evidence':'标题没有居中','knowledge_id':'K2','manifestation_id':'M2','deduction_group_id':None},
        ]
    def test_valid_output_requires_exact_offsets_and_known_categories(self):
        output={'schema_version':'1.0','comment_id':'C1','items':[dict(self.items[0]) ]}
        result=validate_output('C1',self.source,output,{'K1','K2'})
        self.assertTrue(result['valid'])
        self.assertEqual(result['items'][0]['evidence'],'页码未设置')
    def test_invalid_source_span_is_rejected(self):
        output={'schema_version':'1.0','comment_id':'C1','items':[{'start':0,'end':5,'evidence':'页码缺失','knowledge_id':'K1'}]}
        result=validate_output('C1',self.source,output,{'K1'})
        self.assertFalse(result['valid'])
        self.assertEqual(result['issues'][0]['code'],'span_evidence_mismatch')
    def test_unknown_category_is_rejected(self):
        item={**self.items[0],'knowledge_id':'NOT-APPROVED'}
        result=validate_output('C1',self.source,{'schema_version':'1.0','comment_id':'C1','items':[item]},{'K1','K2'})
        self.assertEqual(result['issues'][0]['code'],'unknown_knowledge_id')
    def test_boolean_offsets_are_rejected(self):
        output={'schema_version':'1.0','comment_id':'C1','items':[{'start':False,'end':5,'evidence':'页码未设置','knowledge_id':'K1'}]}
        result=validate_output('C1',self.source,output,{'K1'})
        self.assertFalse(result['valid'])
        self.assertEqual(result['issues'][0]['code'],'span_bounds')
    def test_exact_match_and_classification(self):
        result=evaluate_comment(self.items,self.items)
        self.assertEqual(result['issue_detection']['f1'],1.0)
        self.assertEqual(result['boundary']['exact_span_rate_on_matched'],1.0)
        self.assertEqual(result['labels']['knowledge_id']['accuracy_on_boundary_matched'],1.0)
    def test_missed_and_spurious_items_are_counted(self):
        result=evaluate_comment(self.items,[self.items[0],{**self.items[1],'start':12,'end':16,'evidence':'其他文字'}])
        self.assertEqual(result['issue_detection']['tp'],1)
        self.assertEqual(result['issue_detection']['fp'],1)
        self.assertEqual(result['issue_detection']['fn'],1)
    def test_boundary_tolerance_is_explicit_and_one_to_one(self):
        reference=[{'start':0,'end':5},{'start':6,'end':11}]
        predicted=[{'start':0,'end':4},{'start':1,'end':5},{'start':6,'end':11}]
        result=evaluate_comment(reference,predicted,threshold=0.5)
        self.assertEqual(result['issue_detection']['tp'],2)
        self.assertEqual(result['issue_detection']['fp'],1)
    def test_dataset_summary_aggregates_counts(self):
        result=evaluate_dataset({'C1':self.items},{'C1':self.items})
        self.assertEqual(result['issue_detection']['micro_f1'],1.0)
        self.assertEqual(result['status'],'requires-protocol-freeze-and-human-reference-audit')
    def test_predicted_deduction_link_is_scored_when_reference_has_none(self):
        reference=[{**self.items[0], 'deduction_group_id':None}]
        prediction=[{**self.items[0], 'deduction_group_id':'D1'}]
        result=evaluate_comment(reference,prediction)
        self.assertEqual(result['deduction_linkage']['comparable'],1)
        self.assertEqual(result['deduction_linkage']['agreements'],0)
    def test_group_names_are_local_but_membership_matters(self):
        refs = [dict(item, deduction_group_id='shared') for item in self.items]
        preds = [dict(item, deduction_group_id='G1') for item in self.items]
        self.assertEqual(evaluate_comment(refs, preds)['deduction_linkage']['agreements'], 2)
        preds[1]['deduction_group_id'] = 'G2'
        self.assertEqual(evaluate_comment(refs, preds)['deduction_linkage']['agreements'], 0)

    def test_predictions_without_reference_are_not_false_positives(self):
        self.assertIsNone(evaluate_dataset({}, {'A': self.items})['issue_detection'])
        result = evaluate_dataset({'A': self.items}, {'A': self.items, 'B': self.items})
        self.assertEqual(result['issue_detection']['fp'], 0)
        self.assertEqual(result['unreferenced_ids'], ['B'])

    def test_true_negative_only_is_not_a_perfect_detection_score(self):
        result = evaluate_dataset({'A': []}, {'A': []})
        self.assertIsNone(result['issue_detection']['micro_f1'])

    def test_threshold_validation_fails_early(self):
        with self.assertRaises(ValueError):
            evaluate_comment([],[],threshold=0)

if __name__=='__main__': unittest.main(verbosity=2)
