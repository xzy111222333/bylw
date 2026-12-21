import unittest
import corpus_audit as c
class CorpusChecks(unittest.TestCase):
    def test_exact_roundtrip(self):
        for text in ['甲；乙。\n丙;丁','。；;\n','😀字体错误，扣1分。','  ','']:
            self.assertEqual(''.join(x['text'] for x in c.segments(text)),text)
    def test_offsets(self):
        text='甲😀；字号错误。'
        for x in c.segments(text):self.assertEqual(text[x['start']:x['end']],x['text'])
    def test_zero_and_shared(self):
        self.assertEqual([m.group() for m in c.DEDUCTION.finditer('两项合扣2分。另一项不扣分。')],['扣2分','不扣分'])
    def test_not_infer_grade(self):self.assertEqual(list(c.DEDUCTION.finditer('得分85，字号12磅')),[])
if __name__=='__main__':unittest.main()
