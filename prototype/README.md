# 教研台与研究系统原型

当前系统包含教师教学工作区、固定分类体系抽取实验及九路线无标签建类实验。完整架构、研究边界、数据位置和最新任务见[项目 README](../README.md)、[进度记录](../progress.md)及[当前计划](../task_plan.md)。

## 启动

从项目根目录运行 PowerShell 命令，保持终端开启。

```powershell
.\.venv\Scripts\python.exe -u -X utf8 .\prototype\run-local.py
```

网页为 http://127.0.0.1:5173/ ，后端健康接口为 http://127.0.0.1:5000/api/health 。启动器使用当前 Python 环境启动 Flask，使用 Node 启动 Vite，并检查端口及 API 就绪。Ctrl+C 同时停止服务，父进程退出也会终止前后端。请勿使用缺少 Flask 的系统 Python。

新环境先安装 `backend/requirements.txt` 和 `frontend/package-lock.json` 对应依赖；已有环境直接复用。语义与主题模型依赖单独维护，参见 `backend/semantic.py`、`backend/requirements-semantic.txt` 和 `backend/induction/requirements-topics.txt`。

## 功能结构

- 教学工作台、教学诊断看板、班级与评语管理、抽取核验台、课程知识点库、多方法实验台共六个主入口，另有个人中心、学生详情和讲评备课抽屉。
- `backend/standard.py` 以版本与文件指纹加载 v1.0 的18个领域、79个知识点，性质、表现及证据精度独立保存。应用冻结与 v1.0 参考审核分别记录。
- `backend/automatic_review.py` 进行两轮自动复核；`review_batch.py` 持久化恢复并保护人工修改；`review_attention.py` 只给具体异常建立核验发现。自动结果保留为 `llm-review` 来源，不变成人工确认。
- `backend/induction/` 实现 A1/A2、B1/B2、C1–C4、D1 九路线及双轴建类，支持干预、权限、消融、版本、对齐、盲审和导出。生成过程不得读入固定分类标准或参考标签。
- 实验台同时保留固定体系应用模式，区分单事项分类与完整评语解析。训练及预测 JSONL、规则 JSON 接口仍由对应执行器提供。

默认数据库为 `prototype/data/research.db`，可用 `PROTOTYPE_DB_FILE` 指定隔离库。自动复核及建类记录分别存于 `prototype/data/automatic-review/` 和 `prototype/data/induction/`。查看既有结果无需重新发起外部调用。

## 验证与研究边界

从项目根目录按修改范围运行后端模块测试。

```powershell
$env:PYTHONPATH = "prototype/backend"
.\.venv\Scripts\python.exe -m unittest test_automatic_review test_review_batch test_review_attention
```

前端命令在 `prototype/frontend` 运行。

```powershell
npm run build
npm run test:e2e
```

建类测试按 `induction.test_intervention` 等模块运行，普通目录发现可能漏掉命名空间包。浏览器回归前提见 `frontend/e2e-smoke.cjs`。

全量自动复核仍有失败与待核项。九路线小样本、全库五方法 v1.0 参考对齐和页面验证均不等于正式论文结论。正式评分前须固定评分协议和评价范围，不报告未经锁定的准确率、F1或方法排名。未经授权不追加真实评语外发。
