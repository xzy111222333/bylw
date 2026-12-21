"""生成可离线阅读和独立核验的统一分类页面。"""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
def build():
 raw=(HERE/'分类标准草案.json').read_bytes()
 d=json.loads(raw)
 payload={'standard':d,'fingerprint':hashlib.sha256(raw).hexdigest(),'first':json.loads((HERE/'首轮人工审查任务.json').read_text(encoding='utf8'))['category_ids']}
 s=(HERE/'review_template.html').read_text(encoding='utf8')
 s=s.replace('__PAYLOAD__',json.dumps(payload,ensure_ascii=False).replace('<','\\u003c'))
 (HERE/'03_统一分类中文查阅与核验.html').write_text(s,encoding='utf8')
 print('页面生成完成')
if __name__=='__main__':build()
