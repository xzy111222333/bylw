"""Teacher-scoped post-hoc comparison; GET never triggers a model call."""
from io import BytesIO
from flask import abort, jsonify, request, send_file
from .alignment_book import export
from lab_remote import get_key
from . import alignment, reference
from .corpus import digest
from .runtime import read


def _human(data, units, axis, module):
    if not isinstance(data,dict) or data.get('independent_human') is not True or (data.get('axis'),data.get('module'))!=(axis,module):
        abort(400,'独立标注来源或范围不符')
    rows = data.get('assignments')
    if not isinstance(rows,list):
        abort(400,'缺少标注表')
    pool = {u['id']:u for u in units}
    labels = {}
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('unit_id'),str):
            abort(400,'标注行无效')
        uid = row['unit_id']
        u = pool.pop(uid,None)
        if not u or any(row.get(k)!=u[k] for k in ('text','start','end','record_id')):
            abort(400,'问题重复或原文不匹配')
        label = row.get('category_id')
        if not isinstance(label,str):
            abort(400,'分类编号无效')
        labels[uid] = label.strip()
    if pool:
        abort(400,'标注表缺行，未判定项请留空')
    return labels


def register(bp, owned):
    @bp.route('/groups/<gid>/alignment', methods=['GET','POST'])
    def alignment_report(gid):
        folder,group = owned(gid)
        axis,module = request.args.get('axis'),request.args.get('module')
        if not any(r['axis']==axis and r['module']==module and r['state']=='succeeded' for r in group['runs']):
            abort(400,'当前范围没有成功结果')
        snap = group['snapshot']
        units = [u for u in snap['units'] if u['status']=='candidate' and module in ('all',u['module'])]
        questions = []
        if group.get('partition_id'):
            manifest = snap['partition']
            pool = read(folder/'holdout.json')
            if (group['partition_id'] != digest({k:v for k,v in manifest.items() if k!='fingerprint'})
                    or digest(pool)!=manifest['holdout_hash']):
                abort(409,'留出分区指纹不匹配')
            questions = [q for q in pool if module in ('all',q['module'])]
        if request.args.get('format')=='template':
            def template(pool):
                return dict(axis=axis,module=module,independent_human=False,assignments=[
                    dict(unit_id=u['id'],text=u['text'],record_id=u['record_id'],start=u['start'],end=u['end'],category_id='')
                    for u in pool])
            package = dict(human=template(units),nodes=reference.reference_nodes(axis,module))
            if questions:
                package['holdout'] = template(questions)
            return jsonify(package)
        body = request.get_json() if request.method=='POST' else {}
        if not isinstance(body,dict):
            abort(400,'评价请求无效')
        if 'human' in body:
            labels = _human(body['human'],units,axis,module)
            source = '人工导入'
            if 'holdout' in body:
                test = _human(body['holdout'],questions,axis,module)
                nodes = reference.reference_nodes(axis,module)
                if any(v and v!=reference.UNKNOWN and v not in nodes for v in test.values()):
                    abort(400,'留出标注须使用 v1.0 编号')
            else:
                questions,test = [],{}
        else:
            if request.method=='POST':
                if body.get('generate') is not True:
                    abort(400,'请选择参考来源')
                key = get_key()
                if not key:
                    abort(409,'研究模型未配置')
                try:
                    reference.prepare(folder.parent,units+questions,key)
                except (ValueError,OSError,KeyError,TypeError) as error:
                    abort(502,f'自动参考未完成：{error}')
            labels = reference.labels_for(folder.parent,units,axis)
            test = reference.labels_for(folder.parent,questions,axis)
            source = 'v1.0 参考'
            missing = sum(x is None for x in labels.values())+sum(x is None for x in test.values())
            if missing:
                return jsonify(missing=missing,total=len(labels)+len(test),source=source)
        try:
            data = alignment.report(group['runs'],axis,module,units,labels,source=source,
                                    latest=request.args.get('stage','latest')=='latest',questions=questions,test=test)
        except ValueError as error:
            abort(400,str(error))
        if request.args.get('format')=='xlsx':
            stream = BytesIO()
            export([(group['name'],data)],stream)
            stream.seek(0)
            return send_file(stream,download_name='v1.0-alignment.xlsx',as_attachment=True)
        return jsonify(dict(data,group_id=gid))
