import json
import unittest
from pathlib import Path
import handbook_audit as a

class AuditTests(unittest.TestCase):
    def test_audit_is_conservative_and_complete(self):
        data=a.read(a.HERE/'34_分类手册结构审计.json')
        self.assertEqual(data['category_count'],104)
        self.assertEqual(len(data['zero_support']),1)
        self.assertEqual(data['zero_support'][0]['id'],'E014')
        self.assertEqual(data['duplicate_names'],[])
        self.assertTrue(all(x['decision'].startswith('人工检查') for x in data['pair_candidates']))
        self.assertTrue(all('max_text_jaccard' in x for x in data['pair_candidates']))

    def test_audit_does_not_edit_handbook(self):
        handbook=a.HERE/'18_分类手册结构化草案.json'
        before=handbook.read_bytes()
        a.audit()
        self.assertEqual(before,handbook.read_bytes())

if __name__=='__main__': unittest.main()
