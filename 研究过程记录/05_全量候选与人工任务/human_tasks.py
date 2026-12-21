"""生成无模型答案的离线独立标注表，并严格核验回收JSON。"""
import argparse,collections,hashlib,json,re
from pathlib import Path
import full_run as f
import build_handbook as h
HERE=f.HERE;p=f.p
PACKS=HERE/'人工包_协调端预审_v0.5'
CANDIDATE_ONLY_IDS={'E014'}
BOUNDARY_REVIEW=HERE/'36_协调端边界审阅草案_v0.1.json'

def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()
def evidence_errors(evs,text,prefix):
    errors=[]
    if not isinstance(evs,list) or not evs:return [prefix+'缺少原文证据']
    for e in evs:
        if not isinstance(e,dict) or set(e)!={'quote','occurrence'}:errors.append(prefix+'证据字段错误');continue
        q,n=e['quote'],e['occurrence']
        if not isinstance(q,str) or not q.strip() or type(n)!=int or n<1:errors.append(prefix+'证据或出现次数格式错误');continue
        starts=[i for i in range(len(text)) if text.startswith(q,i)]
        if len(starts)<n:errors.append(prefix+'证据未在指定次数出现')
    return errors

def validate_submission(doc,release):
    errors=[]
    if not isinstance(doc,dict):return ['提交根数据不是对象']
    if set(doc)!={'schema','release_hash','annotator','handbook_version','records'}:return ['提交根字段错误']
    expected_schema='human-label-0.2' if release.get('schema')=='human-task-0.2' else 'human-label-0.1'
    if doc['schema']!=expected_schema:errors.append('提交协议不符')
    if doc['release_hash']!=release['release_hash']:errors.append('材料版本哈希不符')
    if doc['handbook_version']!=release['handbook_version']:errors.append('分类手册版本不符')
    if doc['annotator']!=release['annotator']:errors.append('标注者不符')
    supplied=doc['records'];expected={r['presentation_id']:r for r in release['records']}
    if not isinstance(supplied,list):return errors+['记录不是数组']
    if any(not isinstance(r,dict) for r in supplied):return errors+['记录内容类型错误']
    ids=[r.get('presentation_id') for r in supplied]
    if len(ids)!=len(set(ids)):errors.append('重复呈现编号')
    if set(ids)!=set(expected):errors.append('未完整覆盖指定记录或夹入其他任务')
    cats={c['id']:c for c in release['categories']};manifest={c['id'] for c in release['manifestations']}
    for r in supplied:
        pid=r.get('presentation_id');orig=expected.get(pid)
        if not orig:continue
        if set(r)!={'presentation_id','complete','no_entries_reason','items','states','deductions','unresolved'}:errors.append(str(pid)+'记录字段不符');continue
        if r['complete'] is not True:errors.append(pid+'未声明完成')
        for name in ['items','states','deductions']:
            if not isinstance(r[name],list):errors.append(pid+name+'必须是数组')
        if any(not isinstance(r[name],list) for name in ['items','states','deductions']):continue
        if not isinstance(r['unresolved'],str) or not isinstance(r['no_entries_reason'],str):errors.append(pid+'备注类型错误')
        if not r['items'] and not r['states'] and not r['no_entries_reason'].strip():errors.append(pid+'空记录未说明原因')
        local_ids=[]
        for kind,key in [('问题','items'),('状态','states')]:
            for x in r[key]:
                if not isinstance(x,dict):errors.append(pid+kind+'不是对象');continue
                required={'id','object','evidence'}|({'status','knowledge_id','new_category','manifestation_id','actual','expected','quantity','uncertainty'} if key=='items' else {'state','note'})
                if set(x)!=required:errors.append(pid+kind+'字段不符');continue
                local_ids.append(x['id'])
                if not isinstance(x['id'],str) or not re.fullmatch(r'[IS]\d+',x['id']) or not x['id'].startswith('I' if key=='items' else 'S'):errors.append(pid+'局部编号错误')
                if not isinstance(x['object'],str) or not x['object'].strip():errors.append(pid+kind+'缺少对象')
                errors+=evidence_errors(x['evidence'],orig['text'],pid+kind)
                if key=='items':
                    if x['status'] not in release['item_status']:errors.append(pid+'问题状态非法')
                    if x['actual'] is not None and not isinstance(x['actual'],str):errors.append(pid+'实际值必须是文字或未知')
                    if x['expected'] is not None and not isinstance(x['expected'],str):errors.append(pid+'要求值必须是文字或未知')
                    if not isinstance(x['uncertainty'],str) or not isinstance(x['new_category'],str):errors.append(pid+'说明文字字段类型错误')
                    if x['knowledge_id'] not in cats and x['knowledge_id'] not in ['NEW','UNKNOWN']:errors.append(pid+'知识点非法')
                    if x['knowledge_id'] in cats and cats[x['knowledge_id']]['module']!=orig['module']:errors.append(pid+'知识点跨软件模块')
                    if x['knowledge_id'] in cats and not cats[x['knowledge_id']].get('selectable',True):errors.append(pid+'知识点仍是待确认候选，不能作为正式选项')
                    if x['knowledge_id']=='NEW' and (not isinstance(x['new_category'],str) or not x['new_category'].strip()):errors.append(pid+'新类别未说明')
                    if x['manifestation_id'] not in manifest:errors.append(pid+'表现非法')
                    if x['quantity'] is not None and (type(x['quantity'])!=int or x['quantity']<1):errors.append(pid+'数量必须正整数或未知')
                    if x['status'] in ['待确认','建议','矛盾'] and x['manifestation_id']!='M09':errors.append(pid+'尚不能认定错误的状态须配M09')
                    if x['status']=='明确错误' and x['manifestation_id']=='M09':errors.append(pid+'明确错误不能选择尚不能认定错误')
                    if x['status']=='复合不符合' and x['manifestation_id']!='M07':errors.append(pid+'复合状态须配M07')
                else:
                    if x['state'] not in release['record_status']:errors.append(pid+'记录状态非法')
                    if not isinstance(x['note'],str):errors.append(pid+'状态说明必须为文字')
        if len(local_ids)!=len(set(local_ids)):errors.append(pid+'局部编号重复')
        deduction_ids=[]
        for g in r['deductions']:
            if not isinstance(g,dict) or set(g)!={'id','evidence','amount','status','entry_ids','scope','scope_known'}:errors.append(pid+'扣分组字段错误');continue
            deduction_ids.append(g['id']);errors+=evidence_errors(g['evidence'],orig['text'],pid+'扣分')
            if not isinstance(g['id'],str) or not re.fullmatch(r'D\d+',g['id']):errors.append(pid+'扣分编号错误')
            amount=g['amount']
            if amount is not None and (type(amount) not in [int,float] or not __import__('math').isfinite(amount) or amount<0):errors.append(pid+'扣分数值错误')
            if g['status'] not in ['扣分','明确不扣分','未说明']:errors.append(pid+'扣分状态非法')
            if g['status']=='明确不扣分' and amount!=0:errors.append(pid+'明确不扣分必须记0')
            if g['status']=='扣分' and (type(amount) not in [int,float] or amount<=0):errors.append(pid+'明确扣分须有正数')
            if g['status']=='未说明' and amount is not None:errors.append(pid+'未说明扣分须保持未知')
            refs=g['entry_ids']
            if not isinstance(refs,list) or any(not isinstance(x,str) for x in refs):errors.append(pid+'扣分引用必须为编号数组')
            if not isinstance(refs,list) or any(x not in local_ids for x in refs) or len(refs)!=len(set(refs)):errors.append(pid+'扣分引用不存在或重复')
            if type(g['scope_known'])!=bool or not isinstance(g['scope'],str) or not g['scope'].strip():errors.append(pid+'扣分范围字段错误')
        if len(deduction_ids)!=len(set(deduction_ids)):errors.append(pid+'扣分编号重复')
    return errors

def make_release(handbook,rows,ids,name,annotator,repeats=(),boundary_review=None):
    records=[];mapping={};rng=__import__('random').Random(20261213+len(ids))
    sequence=list(ids)+list(repeats)
    if repeats:rng.shuffle(sequence)
    for i,rid in enumerate(sequence,1):
        pid=f'T{i:04}';r=rows[rid];records.append({'presentation_id':pid,'module':r['课程模块'],'text':r['规范评语']});mapping[pid]=rid
    categories=[]
    for c in handbook['categories']:
        item={k:c[k] for k in ['id','module','group','name','inclusion','exclusion']}
        item['selectable']=c['id'] not in CANDIDATE_ONLY_IDS
        item['selection_note']='待原文证据确认，当前不能作为正式知识点选项' if not item['selectable'] else ''
        categories.append(item)
    # 协调端边界预审只保存在研究记录中，不放入独立标注者材料，避免影响独立应用检验。
    boundary_notes=[]
    release={'schema':'human-task-0.2','name':name,'annotator':annotator,'handbook_version':handbook['version'],'handbook_sha256':digest(handbook),'categories':categories,'candidate_only_ids':sorted(CANDIDATE_ONLY_IDS),'boundary_notes':boundary_notes,'manifestations':handbook['manifestations'],'item_status':handbook['item_status'],'record_status':handbook['record_status'],'records':records,'status':'协调端预审草案，待人工独立试标验证后才能正式冻结'}
    release['release_hash']=digest(release)
    return release,mapping

def build(output_dir=None):
    handbook=h.read_json(HERE/'18_分类手册结构化草案.json');assign=h.read_json(HERE/'21_人工分层名单_协调端.json');rows={r['记录编号']:r for r in f.data()}
    boundary_review=h.read_json(BOUNDARY_REVIEW) if BOUNDARY_REVIEW.exists() else None
    packs=Path(output_dir) if output_dir else PACKS
    annotator_dir=packs/'标注者材料';coord_dir=packs/'协调端映射'
    annotator_dir.mkdir(parents=True,exist_ok=True);coord_dir.mkdir(parents=True,exist_ok=True);template=(HERE/'human_form.html').read_text(encoding='utf-8');inventory=[]
    # 第二轮和后续不提前固化旧版手册，第一轮复盘后重新生成。
    for name,ids in [('练习',assign['practice_ids']),('第一轮',assign['rounds'][0]['ids'])]:
        for annotator in ['甲','乙']:
            release,mapping=make_release(handbook,rows,ids,name,annotator,boundary_review=boundary_review);stem=name+'_'+annotator
            p.write_json(annotator_dir/(stem+'_材料.json'),release)
            p.write_json(coord_dir/(stem+'_协调映射.json'),{'release_hash':release['release_hash'],'presentation_to_record':mapping,'boundary':'只由协调端保管，不发标注者'})
            payload=json.dumps(release,ensure_ascii=False).replace('<','\\u003c').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
            page=template.replace('/*__TASK_DATA__*/',payload)
            (annotator_dir/(stem+'.html')).write_text(page,encoding='utf-8')
            inventory.append({'file':stem+'.html','records':len(ids),'release_hash':release['release_hash'],'file_sha256':p.sha_bytes((annotator_dir/(stem+'.html')).read_bytes())})
    p.write_json((packs/'25_人工材料生成核验.json'),{'at':p.now(),'files':inventory,'model_answers_included':False,'future_rounds_generated':False,'status':'技术草案，可本地操作验证，未正式发放'})
    print(json.dumps({'files':len(inventory),'status':'草案生成'},ensure_ascii=False))

def main():
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='command',required=True);build_parser=sub.add_parser('build');build_parser.add_argument('--output-dir',type=Path)
    val=sub.add_parser('validate');val.add_argument('submission',type=Path);val.add_argument('--release',type=Path,required=True)
    args=parser.parse_args()
    if args.command=='build':build(args.output_dir)
    else:
        errors=validate_submission(h.read_json(args.submission),h.read_json(args.release));print(json.dumps({'errors':errors,'mechanically_valid':not errors,'boundary':'只检查填写完整、证据与引用，不证明语义正确'},ensure_ascii=False,indent=2));raise SystemExit(1 if errors else 0)
if __name__=='__main__':main()
