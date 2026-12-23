import json
import unittest
from unittest.mock import patch

import automatic_review as engine
from standard import release
from workspace_exec import ANALYSIS_METHODS, SOURCE_LABELS, execute_single_record


def output(text, quote=None, *, kid='KE009', gid=None, amount=2, question=''):
    if quote is None:
        return dict(items=[], groups=[])
    start = text.index(quote)
    items = [dict(evidence=quote, start=start, end=start + len(quote), knowledge_id=kid,
                  group='', optional_detail='', scope='', issue_status='IS01', manifestation_id=None,
                  evidence_precision='EP03', deduction_group_id=gid, review_question=question)]
    groups = []
    if gid:
        evidence = f'扣{amount}分'
        at = text.index(evidence)
        groups.append(dict(id=gid, amount=amount, evidence=evidence, start=at, end=at + len(evidence)))
    return dict(items=items, groups=groups)


class AutomaticReviewTests(unittest.TestCase):
    def run_model(self, record, answers):
        responses = [dict(status='completed', model='gpt-6.3-astra', marker=n,
                          answer=json.dumps(answer, ensure_ascii=False) if not isinstance(answer, str) else answer,
                          usage=dict(input_tokens=10, output_tokens=5, total_tokens=15))
                     for n, answer in enumerate(answers)]
        with patch.object(engine, '_send_cached', side_effect=responses) as send, \
                patch.object(engine.lab_remote.credentials, 'extract_text', side_effect=lambda response, _: response['answer']):
            result, meta = engine.review_record(record, key='test-key')
        return result, meta, send

    def test_two_pass_corrects_first_and_keeps_ep03_without_teacher_question(self):
        record = dict(id='R1', module='Excel', text='IF等级公式缺失或结果错误，扣2分。')
        answer = output(record['text'], 'IF等级公式缺失或结果错误', gid='G1')
        result, meta, send = self.run_model(record, [output(''), answer])
        item = result['items'][0]
        self.assertEqual(item['knowledge_id'], 'KE009')
        self.assertEqual(item['evidence_precision'], 'EP03')
        self.assertIsNone(item['manifestation_id'])
        self.assertNotIn('review_question', item)
        self.assertEqual(item['file_id'], 'R1-F1')
        self.assertEqual(item['deduction_group_id'], result['groups'][0]['id'])
        self.assertEqual(meta['usage']['total_tokens'], 30)
        self.assertEqual(meta['calls'][1]['response']['marker'], 1)
        second = json.loads(send.call_args_list[1].args[0]['input'][0]['content'].split('输入数据：', 1)[1])
        self.assertEqual(json.loads(second['first_output']), output(''))
        self.assertEqual(len(second['knowledge_definitions']), len(release()['categories']))
        self.assertIn('EP03', send.call_args.args[0]['instructions'])

    def test_identical_quotes_across_files_keep_global_positions_and_group_ids(self):
        text = 'Excel1：IF公式有误，扣2分。\nExcel2：IF公式有误，扣2分。'
        segments = list(engine._segments(text, 'Excel', 'R2'))
        answers = []
        for segment in segments:
            answer = output(segment['text'], 'IF公式有误', gid='G1')
            answers.extend([answer, answer])
        result, _, _ = self.run_model(dict(id='R2', module='Excel', text=text), answers)
        self.assertEqual(len(result['items']), 2)
        self.assertEqual(len({i['file_id'] for i in result['items']}), 2)
        self.assertEqual(len({i['id'] for i in result['items']}), 2)
        self.assertEqual(len({g['id'] for g in result['groups']}), 2)
        self.assertNotEqual(result['items'][0]['start'], result['items'][1]['start'])
        for obj in result['items'] + result['groups']:
            self.assertEqual(text[obj['start']:obj['end']], obj['evidence'])

    def test_repeated_quote_in_one_file_uses_explicit_position(self):
        text = 'IF公式有误。IF公式有误。'
        answer = output(text, 'IF公式有误')
        item = dict(answer['items'][0], start=text.rindex('IF'), end=len(text) - 1)
        answer['items'].append(item)
        result, _, _ = self.run_model(dict(id='R3', module='Excel', text=text), [answer, answer])
        self.assertEqual([i['start'] for i in result['items']], [0, text.rindex('IF')])

    def test_negative_score_notation_keeps_literal_evidence(self):
        text = 'IF等级公式缺失或结果错误，-1；'
        answer = output(text, 'IF等级公式缺失或结果错误')
        answer['items'][0]['deduction_group_id'] = 'G1'
        answer['groups'] = [dict(id='G1', amount=1, evidence='-1', start=text.index('-1'), end=text.index('-1') + 2)]
        result, _, _ = self.run_model(dict(id='RN', module='Excel', text=text), [answer, answer])
        self.assertEqual(result['groups'][0]['evidence'], '-1')
        self.assertEqual(result['groups'][0]['amount'], 1)
        self.assertEqual(result['items'][0]['deduction_group_id'], result['groups'][0]['id'])

    def test_signed_amount_with_context_keeps_one_verified_deduction(self):
        text = 'IF公式有误，-1'
        item = output(text, 'IF公式有误')['items'][0]
        item['deduction_group_id'] = 'G1'
        answer = dict(items=[item], groups=[dict(id='G1', amount=-1, evidence=text,
                                               start=0, end=len(text))])
        result = engine._validate(json.dumps(answer, ensure_ascii=False),
                                  dict(text=text, module='Excel', file_id='F1'), 'R1', release())
        self.assertEqual(result['groups'][0]['amount'], 1)
        bad = dict(answer, groups=[dict(answer['groups'][0], amount=-2)])
        with self.assertRaises(ValueError):
            engine._validate(json.dumps(bad, ensure_ascii=False),
                             dict(text=text, module='Excel', file_id='F1'), 'R1', release())

    def test_real_filename_headers_preserve_ten_file_offsets(self):
        names = ['excel1-1基本操作.xlsx', 'excel1-2小张网店.xlsx', 'excel1-3if-rank.xlsx']
        names += [f'excel1-{n}练习.xlsx' for n in range(4, 11)]
        text = '\n'.join(f'{name}：IF等级公式缺失或结果错误；排名公式缺失或错误，-1；' for name in names)
        segments = list(engine._segments(text, 'Excel', 'R0261'))
        self.assertEqual(len(segments), 10)
        self.assertEqual(len({s['file_id'] for s in segments}), 10)
        for segment in segments:
            self.assertEqual(segment['module'], 'Excel')
            self.assertTrue(segment['text'].startswith('IF等级公式'))
            self.assertEqual(text[segment['start']:segment['end']], segment['text'])
        mixed = list(engine._segments('课程报告.docx：未设置页码。\n成绩.xlsx：IF公式有误。', 'Word', 'RM'))
        self.assertEqual([s['module'] for s in mixed], ['Word', 'Excel'])

    def test_cross_module_files_keep_their_own_knowledge(self):
        text = 'Word1：没有自动目录。\nExcel1：IF公式有误。'
        answers = []
        for segment, kid, quote in zip(engine._segments(text, 'Word', 'RX'),
                                       ('KW043', 'KE009'), ('没有自动目录', 'IF公式有误')):
            answer = output(segment['text'], quote, kid=kid)
            answers.extend([answer, answer])
        result, _, _ = self.run_model(dict(id='RX', module='Word', text=text), answers)
        self.assertEqual([(i['module'], i['knowledge_id']) for i in result['items']],
                         [('Word', 'KW043'), ('Excel', 'KE009')])

    def test_unique_quote_corrects_offsets_without_model_repair(self):
        record = dict(id='RY', module='Excel', text='IF公式有误。')
        good = output(record['text'], 'IF公式有误')
        invalid = json.loads(json.dumps(good))
        invalid['items'][0]['start'] = 1
        result, meta, _ = self.run_model(record, [good, invalid])
        self.assertEqual(result['items'][0]['start'], 0)
        self.assertEqual(result['items'][0]['end'], len('IF公式有误'))
        self.assertEqual(len(meta['calls']), 2)

    def test_invalid_structure_is_explicitly_repaired_once(self):
        record = dict(id='R4', module='Excel', text='IF公式有误。')
        good = output(record['text'], 'IF公式有误')
        result, meta, send = self.run_model(record, ['{}', good, good])
        self.assertEqual(result['items'][0]['knowledge_id'], 'KE009')
        self.assertEqual(len(meta['calls']), 3)
        self.assertIn('validation_error', meta['calls'][0])
        repair = json.loads(send.call_args_list[1].args[0]['input'][0]['content'].split('输入数据：', 1)[1])
        self.assertEqual(repair['invalid_output'], '{}')
        self.assertIn('validation_error', repair)

    def test_failed_repair_retains_raw_responses_without_fallback(self):
        record = dict(id='R5', module='Excel', text='IF公式有误。')
        with patch.object(engine, '_send_cached', return_value=dict(status='completed', output='raw')) as send, \
                patch.object(engine.lab_remote.credentials, 'extract_text', return_value='{}'):
            with self.assertRaises(engine.AutomaticReviewError) as raised:
                engine.review_record(record, key='test-key')
        self.assertEqual(send.call_count, 2)
        self.assertEqual(raised.exception.meta['status'], 'failed')
        self.assertEqual(raised.exception.meta['calls'][1]['response']['output'], 'raw')

    def test_transport_failure_is_not_retried(self):
        with patch.object(engine, '_send_cached', side_effect=OSError('transport failed')) as send:
            with self.assertRaises(engine.AutomaticReviewError) as raised:
                engine.review_record(dict(id='R6', module='Excel', text='IF公式有误'), key='test-key')
        self.assertEqual(send.call_count, 1)
        self.assertEqual(raised.exception.meta['calls'][0]['error'], 'transport failed')

    def test_praise_and_review_question_and_registration(self):
        result, _, _ = self.run_model(dict(id='R7', module='Excel', text='全部正确，做得很好。'),
                                      [output(''), output('')])
        self.assertEqual(result, dict(items=[], groups=[]))
        text = 'IF公式有误，扣2分。更正为扣1分。'
        answer = output(text, 'IF公式有误', question='同一扣分说明的两种金额，哪项有效？')
        audit = {'unresolved': [{'id': 'R8-I1', 'question': '扣1分和扣2分相互冲突，采用哪项？',
                                'quote_a': '扣2分', 'quote_b': '扣1分',
                                'alternative_a': '扣2分', 'alternative_b': '扣1分'}]}
        result, _, _ = self.run_model(dict(id='R8', module='Excel', text=text), [answer, answer, audit])
        self.assertEqual(result['items'][0]['review_question'], audit['unresolved'][0]['question'])
        cleared, _, _ = self.run_model(dict(id='R8', module='Excel', text=text),
                                        [answer, answer, {'unresolved': []}])
        self.assertEqual(cleared['items'][0]['review_question'], '')
        self.assertIn('llm-review', {m['id'] for m in ANALYSIS_METHODS})
        self.assertIn('llm-review', SOURCE_LABELS)
        with patch.object(engine, 'review_record', return_value=(result, dict(calls=[]))):
            items, groups, meta = execute_single_record(dict(id='R8', module='Excel', text=text), 'llm-review')
        self.assertEqual(items, result['items'])
        self.assertEqual(meta['engine'], 'llm-review')


if __name__ == '__main__':
    unittest.main()
