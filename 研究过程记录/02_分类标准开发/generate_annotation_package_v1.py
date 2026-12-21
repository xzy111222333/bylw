"""生成可离线使用的独立标注材料，不删除或覆盖已有材料。"""
import argparse
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / '研究过程记录' / '02_分类标准开发'
OUT = BASE / '人工包_v1_修复版'
TEMPLATE = BASE / 'annotation_form_v1.html'
STAGES = ('练习', '第一轮试标', '第二轮复验', '教师审核人工样本')


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def catalog():
    original = read_csv(BASE / '第二轮_80条开发' / '08_候选知识点与来源.csv')
    ledger = read_csv(BASE / '分类候选证据台账_v1.csv')
    by_name = {row['名称']: row for row in original}
    if len(by_name) != len(original):
        raise ValueError('来源表存在重名候选，不能自动恢复编号')
    categories = []
    for row in ledger:
        source = by_name[row['candidate_name']]
        identifier = source['候选编号']
        if row['candidate_id'] and row['candidate_id'] != identifier:
            raise ValueError('候选编号与原始定义表不一致')
        if row['role'] != '知识点候选':
            continue
        modules = row['source_modules_in_80'].split('|')
        if identifier.startswith('C.'):
            modules = ['Word', 'Excel', 'PPT']
        categories.append({
            'id': identifier, 'name': row['candidate_name'],
            'modules': modules, 'definition': row['definition'],
            'boundary': row['boundary'],
        })
    identifiers = [row['id'] for row in categories]
    if len(identifiers) != 64 or len(set(identifiers)) != 64 or not all(identifiers):
        raise ValueError('64个知识点候选必须有非空唯一编号')
    manifestations = [{
        'id': row['manifestation_id'], 'name': row['manifestation_name'],
        'inclusion': row['inclusion'], 'boundary': row['boundary'],
    } for row in read_csv(BASE / '错误表现候选证据台账_v1.csv')]
    if len({row['id'] for row in manifestations}) != 10:
        raise ValueError('错误表现候选编号不完整')
    return categories, manifestations


def make_html(task):
    # 内嵌数据必须转义尖括号，防止原评语中出现脚本结束标签。
    payload = json.dumps(task, ensure_ascii=False).replace('<', '\\u003c')
    template = TEMPLATE.read_text(encoding='utf-8')
    if template.count('__TASK_DATA__') != 1:
        raise ValueError('页面模板必须只有一个任务数据插入点')
    return template.replace('__TASK_DATA__', payload)


def build(output_dir=OUT):
    categories, manifestations = catalog()
    rows = read_csv(BASE / '人工样本名单_v1.csv')
    expected = dict(zip(STAGES, (12, 40, 40, 220)))
    if len(rows) != 312 or len({row['comment_sha256'] for row in rows}) != 312:
        raise ValueError('样本数或全文等价组不符合名单')
    template_inventory = []
    files = {}
    for annotator in ('甲', '乙'):
        for stage in STAGES:
            selected = [row for row in rows if row['stage'] == stage]
            if len(selected) != expected[stage]:
                raise ValueError(stage + '样本数不符合名单')
            records, mapping = [], {}
            for index, row in enumerate(selected, 1):
                pid = f'T{index:04}'
                records.append({
                    'presentation_id': pid, 'module': row['module'],
                    'assignment': row['assignment'], 'text': row['comment'],
                })
                mapping[pid] = {
                    'record_ids': row['all_record_ids'], 'sha256': row['comment_sha256'],
                }
            task = {
                'schema': 'human-task-1.1', 'annotator': annotator, 'stage': stage,
                'handbook_version': 'candidate-64-10-review-1.1',
                'categories': categories, 'manifestations': manifestations,
                'records': records,
            }
            task['release_hash'] = digest(task)
            stem = Path(annotator) / stage
            files[str(stem) + '.html'] = make_html(task)
            files[str(stem) + '_材料.json'] = json.dumps(task, ensure_ascii=False, indent=2)
            files[str(Path('协调端映射') / (annotator + '_' + stage + '_映射.json'))] = json.dumps({
                'release_hash': task['release_hash'], 'mapping': mapping,
            }, ensure_ascii=False, indent=2)
            template_inventory.append({
                'annotator': annotator, 'stage': stage, 'records': len(records),
                'release_hash': task['release_hash'],
                'available_for_first_round': stage in STAGES[:2],
            })
    files['index.html'] = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>人工标注材料入口</title>
<style>body{font-family:"Microsoft YaHei",sans-serif;background:#f4f6f8;color:#17324d;max-width:800px;margin:48px auto;padding:0 20px;line-height:1.8}section{background:white;padding:24px;border-radius:12px;margin:20px 0}a{display:inline-block;padding:10px 18px;background:#2563eb;color:white;border-radius:6px;text-decoration:none;margin:6px}p{color:#52606d}</style>
<h1>人工标注材料入口</h1><p>先查看练习页，熟悉添加问题、证据和扣分组。候选分类尚待试标和教师修订。此处只提供练习及第一轮入口，后续材料需在手册修订后重新生成。</p>
<section><h2>标注员甲</h2><a href="甲/练习.html">打开甲的练习页</a><a href="甲/第一轮试标.html">打开甲的第一轮</a></section>
<section><h2>标注员乙</h2><a href="乙/练习.html">打开乙的练习页</a><a href="乙/第一轮试标.html">打开乙的第一轮</a></section>
<p>可以在本机浏览器中直接打开HTML文件，无需安装依赖。检查页面时建议先填写练习，使用“导出当前草稿”保存未完成内容。正式提交会检查填写完整性。</p></html>'''
    files['材料清单.json'] = json.dumps(template_inventory, ensure_ascii=False, indent=2)
    files['README.md'] = '''# 修复后的人工标注材料\n\n双击 index.html 或对应练习 HTML 即可打开，无需启动服务器。甲乙各自使用独立文件夹，协调端映射不得外发。\n\n草稿保存于当前浏览器和页面地址，换浏览器或移动文件时使用导出、导入草稿。第二轮及正式样本保留为协调端查看材料，第一轮修订手册后必须重新生成再发放。\n\n原版编号缺失，原版草稿可导入检查，但不能直接作为有效正式提交。\n'''
    output_dir = Path(output_dir)
    collisions = [output_dir / name for name in files if (output_dir / name).exists()]
    if collisions:
        raise FileExistsError('目标已存在，保留现有材料，请指定新的 --output-dir')
    for name, content in files.items():
        target = output_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
    return output_dir, len(files)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, default=OUT)
    args = parser.parse_args()
    path, count = build(args.output_dir)
    print(f'已生成 {count} 个文件：{path}')
