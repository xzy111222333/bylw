import unittest
from copy import deepcopy

from .intervention import render, render_from
from .local_cards import describe
from .runtime import Context


def fields(name):
    return dict(name=name, definition='检查' + name, include='涉及' + name, exclude='其他操作')


class Session:
    axis = 'knowledge'
    batch = 3

    def __init__(self, post, *answers, sampling='diverse'):
        self.config = dict(post=post, sampling=sampling)
        self.metrics, self.requests = {}, {}
        self.answers = iter(answers)
        self.units = [dict(id=i, text=t) for i,t in zip('abcdef',
                      ('页眉未设置','正文未居中','页眉未设置颜色','表格未居中','标题未居中','未插入页码'))]

    def ask(self, stage, instruction, data):
        if stage in self.requests:
            raise AssertionError('重复阶段')
        self.requests[stage] = data
        return next(self.answers)

    def save(self, name, data):
        self.trace = data


class InterventionTests(unittest.TestCase):
    def setUp(self):
        self.parent = [dict(fields('页眉'), id='B1-1', members=['a','b','c']),
                       dict(fields('居中'), id='B1-2', members=['d','e'])]
        self.manual = dict(cards=[dict(group=1, **fields('水平居中')), dict(group=0, **fields('页眉编辑'))])

    def test_native_abstracts_positions_and_is_not_first_member(self):
        ctx = Session('native')
        ctx.units = [dict(id='a', text='图表未居中'),
                     dict(id='b', text='第4节的偶数页页眉仍链接到第3节'),
                     dict(id='c', text='第5节的偶数页页眉仍然链接到第4节')]
        card, = render(ctx, [['a','b','c']], ['任意路线线索'])
        self.assertEqual(card['name'], '偶数页页眉链接')
        self.assertIn('仍链接', card['definition'])
        self.assertNotIn('图表', card['include'])
        self.assertEqual(card['members'], ['a','b','c'])
        self.assertFalse(ctx.requests)
        Context.validate([card], ctx.units)

    def test_local_axis_and_multiplicity(self):
        units = [dict(id='a', text='未插入图表'), dict(id='b', text='页码未插入', frequency=5)]
        for axis, expected in [('behavior','未插入'), ('knowledge','页码插入（待辨析）')]:
            card, = describe(units, [['a','b']], axis)
            self.assertEqual(card['name'], expected)

    def test_repeated_watermark_does_not_hide_news_picture(self):
        texts = ['未在新闻正文中插入新闻图片'] + ['未插入背景图片水印'] * 3
        units = [dict(id=str(i), text=text) for i, text in enumerate(texts)]
        members = [u['id'] for u in units]
        card, = describe(units, [members], 'knowledge')
        self.assertIn('待辨析', card['name'])
        self.assertIn('2 个片段中，1 个支持', card['definition'])
        self.assertEqual(card['members'], members)

    def test_parent_name_only_no_field_or_ownership_drift(self):
        copy = deepcopy(self.parent)
        ctx = Session('name', dict(cards=[dict(group=1, name='对齐方式'), dict(group=0, name='页眉设置')]))
        cards = render_from(ctx, self.parent)
        self.assertEqual(copy, self.parent)
        self.assertEqual(cards, [dict(fields('页眉'), name='页眉设置', members=['a','b','c']),
                                 dict(fields('居中'), name='对齐方式', members=['d','e'])])
        self.assertEqual(ctx.metrics, {})

    def test_rejects_model_overreach_at_fixed_levels(self):
        for post, rows in [('name', self.manual['cards']),
                           ('manual', [dict(r, members=['f']) for r in self.manual['cards']]),
                           ('manual', self.manual['cards'][:1]*2),
                           ('name', [dict(group=i, name='同名') for i in range(2)])]:
            with self.subTest(post=post), self.assertRaises(ValueError):
                render_from(Session(post, dict(cards=rows)), self.parent)

    def test_sampling_does_not_change_members_or_leak_unassigned(self):
        for mode in ['first', 'diverse']:
            ctx = Session('manual', self.manual, sampling=mode)
            ctx.units.extend(dict(id=str(i), text='页眉设置错误' + str(i), frequency=i+1) for i in range(11))
            groups = [[str(i) for i in range(11)], ['d','e']]
            cards = render(ctx, groups, ['', ''])
            self.assertEqual([c['members'] for c in cards], groups)
            pack = ctx.requests['p3_manual_0']['groups'][0]
            sampled = [u['id'] for u in pack['examples']]
            if mode == 'first':
                self.assertEqual(sampled, groups[0][:8])
                self.assertNotIn('neighbor', pack)
            else:
                self.assertIn('10', sampled)
                self.assertIn(pack['neighbor']['evidence']['id'], groups[1])
            self.assertNotIn('domains', ctx.metrics)

    def test_revision_reconciles_batches_and_preserves_assigned_scope(self):
        move = dict(members=['U2'], to=1, reason='正文应与表格同按居中判断')
        split = dict(members=['U3'], to=fields('页眉颜色'), reason='涉及颜色')
        merge = dict(groups=[0,2], evidence=['a','c'], reason='同属页眉编辑', **fields('页眉'))
        domains = dict(domains=[dict(group=0,domain='段落'), dict(group=1,domain='页面')])
        final = dict(cards=[dict(group=0, **fields('居中')), dict(group=1, **fields('页眉'))])
        ctx = Session('revise', self.manual, dict(changes=[move,split]), dict(changes=[]),
                      dict(merges=[merge]), final, domains)
        cards = render_from(ctx, self.parent)
        self.assertEqual([c['members'] for c in cards], [['d','e','b'],['a','c']])
        self.assertEqual(ctx.metrics, dict(moved=1, splits=1, merges=1, domains={'页眉':'页面','居中':'段落'}))
        self.assertEqual(ctx.trace['manual'][0]['members'], ['a','b','c'])
        groups = ctx.requests['p3_final_0']['groups']
        self.assertEqual({u['id'] for u in groups[0]['examples']}, {'b','d','e'})
        self.assertTrue(all(set(g) == {'group','size','examples'} for g in groups))
        self.assertEqual([c['kind'] for c in ctx.trace['changes']], ['move','split','merge'])
        self.assertEqual([c['members'] for c in ctx.trace['changes'][:2]], [['b'], ['c']])
        Context.validate(cards, ctx.units)

    def test_split_name_collision_is_repaired_before_publication(self):
        bad = dict(members=['U1'], to=fields(self.manual['cards'][1]['name']), reason='同名')
        ctx = Session('revise', self.manual, dict(changes=[bad]), dict(changes=[]), dict(changes=[]),
                      dict(merges=[]), dict(domains=[dict(group=i,domain='页面') for i in range(2)]))
        ctx.config['repair_edits'] = True
        cards = render_from(ctx, self.parent)
        self.assertEqual([c['members'] for c in cards], [['a','b','c'],['d','e']])
        self.assertIn('重名',ctx.requests['p3_adjust_0_repair']['error'])

    def test_invalid_batch_repaired_without_retaining_partial_move(self):
        move = dict(members=['U2'], to=1, reason='居中')
        bad = dict(members=['U1','U3'], to=1, reason='清空原组')
        domains = dict(domains=[dict(group=0,domain='页面'), dict(group=1,domain='段落')])
        ctx = Session('revise', self.manual, dict(changes=[move,bad]), dict(changes=[]),
                      dict(changes=[]), dict(merges=[]), domains)
        ctx.config['repair_edits'] = True
        cards = render_from(ctx, self.parent)
        self.assertEqual([c['members'] for c in cards], [['a','b','c'],['d','e']])
        self.assertEqual(ctx.trace['changes'], [])
        self.assertIn('清空', ctx.requests['p3_adjust_0_repair']['error'])
    def test_rejects_out_of_batch_repeated_noise_and_emptying_moves(self):
        for ids in [['U4'], ['f'], ['U1','U1'], ['U1','U2','U3']]:
            edit = dict(members=ids, to=1, reason='调整')
            ctx = Session('revise', self.manual, dict(changes=[edit]))
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                render_from(ctx, self.parent)
            self.assertFalse(ctx.metrics)

    def test_repeated_merge_is_rejected_as_a_whole(self):
        merge = dict(groups=[0,1], evidence=['a','d'], reason='判据相同', **fields('合并'))
        domains = dict(domains=[dict(group=0,domain='页面'), dict(group=1,domain='段落')])
        ctx = Session('revise', self.manual, dict(changes=[]), dict(changes=[]),
                      dict(merges=[merge,merge]), dict(merges=[]), domains)
        ctx.config['repair_edits'] = True
        cards = render_from(ctx, self.parent)
        self.assertEqual([c['members'] for c in cards], [['a','b','c'],['d','e']])
        self.assertNotIn('definition', ctx.requests['p3_merge']['categories'][0])
        self.assertEqual(ctx.trace['changes'], [])

    def test_rejects_one_sided_merge_evidence_and_incomplete_domains(self):
        bad = dict(groups=[0,1], evidence=['a'], reason='重复', **fields('合并'))
        for answers in [(dict(merges=[bad]),), (dict(merges=[]), dict(domains=[dict(group=0, domain='文档')]))]:
            ctx = Session('revise', self.manual, dict(changes=[]), dict(changes=[]), *answers)
            with self.assertRaises(ValueError):
                render_from(ctx, self.parent)
            self.assertFalse(ctx.metrics)
