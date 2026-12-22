import json
import unittest

from .transfer import evaluate


def question(uid, text):
    return dict(id=uid, text=text)


class TransferTests(unittest.TestCase):
    def test_open_set_metrics_missing_labels_and_stable_predictions(self):
        cards = [dict(id='a', name='页码', members=['1', '2', '3']),
                 dict(id='b', include='首行缩进', members=['3'])]
        train = {'1': 'A', '2': 'A', '3': 'B'}
        questions = [question('x', '页码错误'), question('y', '首行缩进'),
                     question('z', '图表'), question('w', '缺少页码'), question('u', '页码')]
        result = evaluate(cards, train, questions, {'x': 'A', 'y': 'A', 'z': 'UNKNOWN', 'w': 'UNKNOWN'})
        self.assertEqual(result['n'], 4)
        self.assertEqual(result['missing'], 1)
        self.assertEqual(result['coverage'], 75)
        self.assertEqual(result['unknown_recall'], 50)
        self.assertEqual(result['rare_recall'], 50)
        self.assertEqual(result['micro_f1'], 50)
        self.assertEqual(result['macro_f1'], 58.33)
        self.assertEqual([r['id'] for r in result['errors']], ['y', 'w'])
        self.assertIsNone(result['rows'][-1]['correct'])
        blind = evaluate(cards, train, questions, {})
        self.assertEqual([r['predicted'] for r in blind['rows']], ['A', 'B', 'UNKNOWN', 'A', 'A'])
        for key in ('macro_f1', 'micro_f1', 'coverage', 'unknown_recall', 'rare_recall'):
            self.assertIsNone(blind[key])
        json.dumps(blind, allow_nan=False)

    def test_ambiguous_mapping_and_ranking_do_not_fall_through(self):
        train = {'1': 'A', '2': 'B', '3': 'UNKNOWN'}
        cards = [dict(id='a', name='页码', members=['1', '1', '2', '3', '4']),
                 dict(id='b', name='页码格式', members=['1']),
                 dict(id='c', name='行距', members=['3', '4'])]
        questions = [question('x', '页码'), question('y', '行距')]
        result = evaluate(cards, train, questions, {'x': 'A', 'y': 'B'})
        self.assertEqual([r['reason'] for r in result['rows']], ['no_majority', 'unmapped'])
        self.assertEqual(result['coverage'], 0)
        self.assertIsNone(result['unknown_recall'])
        cards[1]['name'] = '页码'
        for order in (cards, cards[::-1]):
            row = evaluate(order, train, questions, {})['rows'][0]
            self.assertEqual(row['tied_cards'], ['a', 'b'])
            self.assertEqual(row['predicted'], 'UNKNOWN')

    def test_card_fields_only_and_frequency_from_training_not_card_members(self):
        cards = [dict(id='图表', definition='ＳＵＭ', evidence='段落', exclude='边框', members=['页码'])]
        train = {str(i): 'A' for i in range(5)}
        train['页码'] = 'A'
        questions = [question(str(i + 10), text) for i, text in enumerate(('sum', '图表', '段落', '边框', '页码'))]
        result = evaluate(cards, train, questions, {'10': 'A', '11': 'UNSEEN'})
        self.assertEqual([r['predicted'] for r in result['rows']], ['A'] + ['UNKNOWN'] * 4)
        self.assertIsNone(result['rare_recall'])
        self.assertEqual(result['micro_f1'], 50)
        self.assertEqual(evaluate([], {}, questions, {'10': 'A'})['micro_f1'], 0)

    def test_disjoint_unique_question_ids(self):
        q = question('x', '行距')
        with self.assertRaises(ValueError):
            evaluate([], {}, [q, q], {})
        with self.assertRaises(ValueError):
            evaluate([], {'x': 'B'}, [q], {})
        with self.assertRaises(ValueError):
            evaluate([dict(id='a', members=['x'])], {}, [q], {})
