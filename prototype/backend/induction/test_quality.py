import unittest

from .quality import assess


def fixture(groups):
    units, records, categories, memberships = [], {}, [], []
    for index, (name, values) in enumerate(groups):
        card = dict(id=f'c{index}', name=name, members=[])
        categories.append(card)
        for value in values:
            uid = str(len(units))
            records[uid] = '𠀀' + value
            units.append(dict(id=uid, record_id=uid, module='Word', text=value, status='candidate',
                              start=1, end=1+len(value)))
            card['members'].append(uid)
            memberships.append(dict(unit_id=uid, category_id=card['id'], status='assigned', evidence=value))
    return dict(module='Word', categories=categories, memberships=memberships), dict(units=units, records=records)


class AssessmentTests(unittest.TestCase):
    def test_duplicate_templates_do_not_hide_unrelated_members_or_status(self):
        run, snapshot = fixture([('仍链接到第3节', ['页眉仍链接到第3节']*25 +
                                  ['暂不评分', '目录缺项', '正文行距错误', '段前不符', '封面标题少字']),
                                 ('未全部设为小四', ['表格未居中', '参考文献无编号', '题注缺失', '合计错算'])])
        result = assess(run, snapshot)
        self.assertEqual({i['categoryId'] for i in result['items'] if i['type'] == 'mixed'}, {'c0', 'c1'})
        state = next(i for i in result['items'] if i['type'] == 'state')
        self.assertEqual(state['unitId'], '25')
        self.assertLess(result['parts']['state'], 100)
        self.assertEqual(result['parts']['purity'], 0)
        self.assertEqual(result['parts']['evidence'], 100)
        self.assertEqual({i['categoryId'] for i in result['items'] if i['review']}, {'c0', 'c1'})

    def test_unicode_spans_membership_and_scope(self):
        run, snapshot = fixture([('页码', ['页码缺失', '页码错位', '页码格式错误', '页码重复'])])
        snapshot['units'][0]['start'] = 2
        snapshot['units'][1]['status'] = 'holdout'
        run['memberships'][2]['evidence'] = '改写'
        run['memberships'].append(run['memberships'][3])
        result = assess(run, snapshot)
        self.assertEqual(result['parts']['evidence'], 25)
        self.assertEqual(result['parts']['coverage'], 66.7)
        self.assertEqual([i['unitId'] for i in result['items'] if i['type'] == 'state'], ['1'])

    def test_noise_and_failed_routes_have_no_fabricated_total(self):
        run, snapshot = fixture([('题注', ['缺图题注'])])
        run['categories'].clear()
        run['memberships'][0].update(status='noise', category_id=None)
        result = assess(run, snapshot)
        self.assertIsNone(result['score'])
        self.assertEqual(result['parts']['coverage'], 0)
        self.assertEqual(result['items'][0]['status'], 'noise')
        self.assertIsNone(assess(dict(run, state='failed'), snapshot)['score'])

    def test_empty_parent_is_not_an_unsupported_leaf(self):
        run, snapshot = fixture([('段落间距', ['段落间距不对', '段落间距过宽'])])
        baseline = assess(run, snapshot)
        run['categories'][0]['parent_id'] = 'parent'
        run['categories'].append(dict(id='parent', name='段落间距', members=[]))
        self.assertEqual(assess(run, snapshot), baseline)

    def test_duplicate_names_granularity_and_review_budget(self):
        run, snapshot = fixture([('页眉格式', [f'页眉格式{n}']) for n in range(8)])
        result = assess(run, snapshot)
        self.assertEqual(result['parts']['distinct'], 0)
        self.assertEqual(result['parts']['granularity'], 0)
        self.assertEqual(sum(i['review'] for i in result['items']), 5)
        self.assertTrue(all(i['peerCategoryId'] for i in result['items'] if i['review']))
