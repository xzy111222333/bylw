import unittest,sys
sys.path.insert(0,'研究过程记录/06_三模型分类归纳');import cluster_candidates as c
class T(unittest.TestCase):
 def test_cluster_complete(self):
  d={'categories':[{'name':'段落行距','definition':'文字行距','include':'明确行距错','exclude':'段前距离','candidate_ids':['C1','C2']}]}
  self.assertEqual(c.validate_cluster(d,[{'candidate_id':'C1'},{'candidate_id':'C2'}]),d)
 def test_cluster_omission(self):
  d={'categories':[{'name':'A','definition':'A','include':'A','exclude':'B','candidate_ids':['C1']}]}
  with self.assertRaises(ValueError):c.validate_cluster(d,[{'candidate_id':'C1'},{'candidate_id':'C2'}])
 def test_cluster_duplicate(self):
  d={'categories':[{'name':'A','definition':'A','include':'A','exclude':'B','candidate_ids':['C1','C1']}]}
  with self.assertRaises(ValueError):c.validate_cluster(d,[{'candidate_id':'C1'}])
 def test_cluster_unknown(self):
  d={'categories':[{'name':'A','definition':'A','include':'A','exclude':'B','candidate_ids':['C2']}]}
  with self.assertRaises(ValueError):c.validate_cluster(d,[{'candidate_id':'C1'}])
 def test_merge_complete(self):
  d={'categories':[{'name':'页码','definition':'页码设置','include':'页码问题','exclude':'目录页码','proposal_ids':['P1','P2']}]}
  self.assertEqual(c.validate_merge(d,[{'proposal_id':'P1'},{'proposal_id':'P2'}]),d)
if __name__=='__main__':unittest.main()
