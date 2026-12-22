from openpyxl import Workbook
from .handbook import _Table, _styles


def export(reports, path):
    book = Workbook(write_only=True)
    _styles(book)
    def sheet(name, columns):
        return _Table(book,name,[(title, 54 if title in ('原文','定义','判据','理由','说明') else 23)
                                 for title in columns.split('|')],'C2')
    info = sheet('口径','项目|说明')
    summary = sheet('结构与粒度','实验|范围|路线|版本|计数|参考问题|已归|有证据参考类|触达|拆分|合并|候选类别|应合对|应分对|应合保持%|应分保持%|成对P%|成对F1%|B³ P%|B³ R%|B³ F1%|ARI|AMI|调用|秒')
    links = sheet('参考对齐','实验|范围|路线|版本|参考编号|参考名称|关系|候选编号|候选类别|数量|定义|判据|证据编号示例')
    raw = sheet('证据','实验|范围|路线|版本|参考编号|候选编号|关系|问题编号|原文')
    transfer = sheet('留出应用','实验|范围|路线|版本|有效题|缺参考|Macro F1%|Micro F1%|未知题|未知召回%|低频题|低频召回%|非拒分%')
    errors = sheet('逐题应用','实验|范围|路线|版本|问题编号|原文|预期|预测|候选编号|判定|依据')
    for k,v in [('基准','v1.0，按问题编号列联，不按类别名称或类别数打分。所有指标独立报告。'),
                ('结构','仅对已知参考归属计算；未分项成对和B³不获正确分，ARI/AMI视为各自单例。无分母留空。'),
                ('粒度','拆分、合并是多对多关系信号，不直接判错。去重仅当同模块同文本归属一致时报告。'),
                ('应用','建类侧严格多数映射，留出题仅检索手册；UNKNOWN为范围外，缺参考不计分。低频指建类侧1–5条。')]:
        info.add([k,v])
    for title,data in reports:
        scope = data['module'] if data['axis']=='knowledge' else '错误表现'
        info.add([title, f"{scope} · {data['source']} · 指纹 {data['fingerprint']} · 问题 {data['total']} · 未判定 {data['uncertain']}"])
        for r in data['results']:
            prefix = [title,scope,r['route'],r['version']]
            m = r['metrics']
            for name,values in [('原频次',m),('去重',r['distinct'])]:
                if values is None:
                    continue
                summary.add(prefix+[name,values['n'],values['assigned']]+[m[k] for k in ('supported','touched','split','merged','categories')]
                            +[values[k] for k in ('same_pairs','different_pairs','pair_recall','separated','pair_precision','pair_f1','b3_precision','b3_recall','b3_f1','ari','ami')]+[r['calls'],r['seconds']])
            for e in r['edges']:
                ref,c = e['reference'],e['candidate']
                node = data['nodes'].get(ref,{})
                card = r['cards'].get(c,{})
                links.add(prefix+[ref,node.get('name'),e['relation'],c,card.get('name'),e['count'],card.get('definition'),node.get('rule'),e['ids'][0]])
                for uid in e['ids']:
                    raw.add(prefix+[ref,c,e['relation'],uid,data['evidence'][uid]])
            t = r['transfer']
            if t:
                transfer.add(prefix+[t[k] for k in ('n','missing','macro_f1','micro_f1','unknown_n','unknown_recall','rare_n','rare_recall','coverage')])
                for row in t['rows']:
                    errors.add(prefix+[row[k] for k in ('id','text','expected','predicted','card_id','correct','reason')])
    for table in (info,summary,links,raw,transfer,errors):
        table.finish()
    book.save(path)
