"""按当前校验代码复核历史原始响应，结果另存，不改模型原答案。"""
import inspect,json,zipfile,io,sys
import pipeline as p

def revalidate():
    code_sha=p.sha_bytes((p.HERE/'pipeline.py').read_bytes())
    checks_sha=p.sha_bytes((''.join(inspect.getsource(x) for x in (p.validate,p.locate,p.parse))+p.SCHEMA).encode('utf-8'))
    files=sorted(p.HERE.glob('*.py'))+[p.ROOT/'研究过程记录/03_API接入检查/check_api.py']
    source_files={str(f.relative_to(p.ROOT)).replace('\\','/'):f.read_bytes() for f in files}
    inventory={name:p.sha_bytes(data) for name,data in source_files.items()}
    digest=p.sha_bytes(p.encode(inventory));buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,data in sorted(source_files.items()):
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            archive.writestr(info,data)
    snapshots=p.HERE/'代码快照';snapshots.mkdir(exist_ok=True)
    target=snapshots/('code_'+digest[:16]+'.zip');content=buffer.getvalue()
    if target.exists() and target.read_bytes()!=content:raise ValueError('代码快照同名内容变化')
    if not target.exists():target.write_bytes(content)
    rows=[]
    for version in ('v0.1','v0.2'):
        manifest_path,_,folder=p.version_paths(version)
        if not manifest_path.exists():continue
        manifest=json.loads(manifest_path.read_text(encoding='utf-8'))
        lookup={r['record_id']:r for b in manifest['batches'] for r in b['records']}
        for task_file in sorted(folder.glob('*/task.json')):
            task=json.loads(task_file.read_text(encoding='utf-8'))
            for source in sorted(task_file.parent.glob('attempt_*.json')):
                attempt=json.loads(source.read_text(encoding='utf-8'));body=attempt['response'].get('body') or {};errors=[]
                choices=body.get('choices') or []
                if attempt['response'].get('http_status')!=200 or body.get('error') or not choices or choices[0].get('finish_reason') not in ('stop','end_turn'):
                    errors=['HTTP、上游错误或结束标记未通过，不能只取部分正文计分']
                else:
                    try:
                        doc,_=p.parse(attempt['text']);errors,_=p.validate(doc,[lookup[x] for x in task['record_ids']])
                    except (ValueError,TypeError,KeyError) as exc:errors=['解析失败 '+str(exc)]
                rows.append({'source':str(source.relative_to(p.HERE)),'source_sha256':p.sha_bytes(source.read_bytes()),'original_pass':attempt['mechanically_valid'],'current_pass':not errors,'current_errors':errors})
    report={'checked_at':p.now(),'python_version':sys.version,'code_archive':str(target.relative_to(p.HERE)),'archive_sha256':p.sha_bytes(content),'source_inventory':inventory,'runner_file_sha256':code_sha,'validation_code_sha256':checks_sha,'attempts_checked':len(rows),'pass':sum(x['current_pass'] for x in rows),'fail':sum(not x['current_pass'] for x in rows),'original_status_changed':sum(x['original_pass']!=x['current_pass'] for x in rows),'rows':rows,'boundary':'机械复核，不证明语义正确；早期运行未保存代码哈希，本报告固定当前复核代码及每个响应文件哈希，不补造早期版本。'}
    p.write_json(p.HERE/'19_响应复核与代码哈希.json',report)
    print('历史响应机械复核',report['pass'],'通过',report['fail'],'未通过')
    return report
if __name__=='__main__':revalidate()
