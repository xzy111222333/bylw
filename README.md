# 基于大语言模型的作业评语智能分析系统

面向大学计算机基础课程的教师评语，研究分类体系构建、结构化信息抽取及教学分析，并提供 Vue + Flask 教研台。覆盖 Word、Excel、PowerPoint，保留原文证据、文件边界、知识点、错误表现及共享扣分关系。

本文根据当前代码与保存产物整理。运行产物会继续变化，实时状态以服务、数据库及对应报告为准。逐目录、逐文件的说明与权威版本速查见 [00_文件导引.md](00_文件导引.md)。历史过程见 [progress.md](progress.md)，当前任务见 [task_plan.md](task_plan.md)，接手入口见 [CONTEXT.md](CONTEXT.md)。计划中的旧阶段记录不代表当前实现状态。

## 当前状态

| 工作线 | 已实现或已有产物 | 尚需完成 |
| --- | --- | --- |
| 分类标准 | v1.0 已接入应用，以文件指纹锁定；18个领域、79个知识点、5类错误表现，经教师审核作为固定评分参考 | 正式实验按该参考与固定评分协议执行 |
| 教学应用 | 登录、课程与班级、评语管理、抽取、核验、诊断、备课单及实验管理 | 根据实际异常继续核对数据与业务流程 |
| 自动复核 | 独立 `llm-review` 来源、两轮抽取与复核、文件级证据校验、缓存恢复、人工修改保护 | 全量651条已处理：649条采用复核结果、2条人工修改保护、4条待关注（以 report.json 快照为准） |
| 分类体系发现 | 四类九路线、知识点与错误表现双轴、原生/统一手册、阶段与权限对照、结构修订、盲审及导出 | 小样本和开发验证不代表九路线全库正式比较 |
| 参考对齐 | 同证据参考归属、结构指标、留出应用及全库五方法 v1.0 参考对齐 | 教学可用性与信度评价 |
| 论文材料 | 开题报告 v7 泛化修订版（2026-12-27）及 Word 泛化版/泛化对比版已生成；文献综述以 v5 终稿版为准 | 开题汇报 PPT 制作；正式实验按冻结的 v1.0 参考与固定评分协议开展 |

研究主数据为650条脱敏评语。当前工作区包含新增记录，自动复核报告中的总数为651。不同阶段的文件段数、候选数来自不同拆分版本，不能直接混作同一统计口径。

## 研究主线

### 从评语发现分类体系

输入是带原文证据的问题事项。先分流建议、提交状态及证据不足内容，再分别归纳操作知识点与可观察错误表现。保留频次、原记录与文件回链。

| 路线 | 方法 |
| --- | --- |
| A1 | 词汇聚类 |
| A2 | NMF 主题发现 |
| B1 | 语义 K-means |
| B2 | BERTopic |
| C1 | 提示式直接归纳 |
| C2 | TnT-LLM 第一阶段适配 |
| C3 | TopicGPT 适配 |
| C4 | 工具建类智能体 |
| D1 | 抽象、聚类与证据修订融合 |

九路线已存在后端和网页入口。方法适配、合成样例成功、真实小样本验证和正式实验结果须分开报告。当前真实九路线共同对照集中在 Word 小样本；全库已有 A1/A2/B1/B2 与 C1 的扩展产物。

研究同时区分模型介入阶段和权限。

- 阶段 P0–P4分别为无生成式介入、聚类前表示、聚类中约束、聚类后处理、自主建类。
- 权限 L0–L4分别为原生输出、仅命名、手册表达、结构修订、自主建类。
- 固定成员命名与成册要求成员、层级、离群项不变；结构修订另存前后差异。
- B1 提供四档权限及八种阶段组合，另有等规模随机分组与直接归纳对照。
- D1 提供完整方法与去抽象、去聚类、去修订消融。
- v1.0 类名、类别数和参考归属不得进入无标签建类生成或调参；生成完成后由独立评价流程对齐。

详细依据见 [大模型介入阶段与决策权限研究设计](研究过程记录/大模型介入阶段与决策权限_研究设计.md)。

### 按固定体系抽取与教学应用

应用使用 [分类标准 v1.0](研究过程记录/07_统一分类标准/分类体系_v1.0/分类标准_v1.0.json)。Word 40项、Excel 22项、PPT 17项。`standard.py` 校验版本、节点数量、软件分布及文件指纹，旧标签按明确映射迁移，旧 KE002 必须区分文字格式与边框。

任务书的三个主对照为关键词规则、大模型直接抽取、课程知识范围约束抽取。现有代码还保留 TF-IDF 监督分类、向量等研究基线。单事项分类与完整评语解析分别评价，不能把漏抽、拆分错误与分类错误混成单一结论。

正式评价仍需要至少200条经教师审核的完整评语参考样本、独立测试与固定配对计分协议。模型输出、自动对齐及投票结果不作为人工真值。

## 网页功能

| 主导航 | 当前职责 |
| --- | --- |
| 教学工作台 | 课程概览、任务与异常入口 |
| 教学诊断看板 | 按课程、班级、模块及知识点汇总，区分预测与人工确认口径 |
| 班级与评语管理 | 班级、作业、学生、导入、评语与分析任务 |
| 抽取核验台 | 原文定位、事项修改、知识点/表现选择、扣分组及异常处理 |
| 课程知识点库 | 冻结标准、领域、细节、边界、证据及统计 |
| 多方法实验台 | 建类实验与固定体系应用实验两种模式 |

实验台建类模式包含新建实验、运行历史、候选手册、评价与对比。应用模式保留实时、批量与评价入口。个人中心管理教师相关信息；学生详情与讲评备课使用共享抽屉。备课保存范围与统计口径快照。

## 自动复核与异常核验

`automatic_review.py` 以完整记录及文件边界进行两轮分析，保存每次请求和响应，校验证据位置、标签、重复事项和扣分关系。结果作为独立 `llm-review` 来源保存，不覆盖历史模型结果。

`review_batch.py` 支持缓存恢复，发布前检查原文、采用来源和人工修改。已确认或存在人工决策的记录受保护。`review_attention.py` 根据采用结果生成具体异常，未采用模型的问题不进入当前教师队列。

- EP02/EP03、缺少具体参数或复核后仍无法细分，不自动等于教师待办。
- 合法未知保留到未归类统计；明确证据冲突、重复或扣分关系异常才单独处理。
- 自动通过不等于人工已确认。
- 最近保存的 `prototype/data/automatic-review/report.json` 记录651条、649条采用自动复核来源、2条受人工修改保护、4条待关注（R0177、R0261为旧人工工作记录，R0404原文数值自相矛盾，R0631疑似重复事项）。这是报告快照，不能视为实时状态或最终错误率。

详见 [自动复核与异常核验实施计划](研究过程记录/07_研究系统原型规划/自动复核与异常核验实施计划.md)。不要仅为查看状态重新发起批量模型调用。

## 本地启动

在项目根目录使用 PowerShell，优先复用现有 `.venv` 和已安装的前端依赖。

```powershell
.\.venv\Scripts\python.exe -u -X utf8 .\prototype\run-local.py
```

- 网页地址为 http://127.0.0.1:5173/ 。
- 后端健康接口为 http://127.0.0.1:5000/api/health 。
- 启动器检查5000与5173端口，使用当前 Python 启动 Flask，并用 Node 启动 Vite。
- 保持终端开启；Ctrl+C 停止前后端。父进程或托管会话退出会终止服务。
- 普通 `python` 可能不含 Flask，使用项目虚拟环境。端口占用时先确认已有服务，避免重复启动或直接结束无关进程。
- 这是本地开发服务，不用于公网部署。

新环境需要 Python、Node.js 与 npm。基础依赖安装方式如下，不会启动模型调用。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\prototype\backend\requirements.txt
Set-Location .\prototype\frontend
npm ci
Set-Location ..\..
```

语义编码与主题模型有独立依赖环境，参见 `prototype/backend/semantic.py`、`prototype/backend/requirements-semantic.txt` 和 `prototype/backend/induction/requirements-topics.txt`。不要把大型模型依赖无差别装入基础环境。

## 代码与数据位置

| 路径 | 内容 |
| --- | --- |
| `prototype/frontend/src/App.vue` | 登录会话、导航与共享交互 |
| `prototype/frontend/src/pages/` | 六个主页面及个人中心 |
| `prototype/frontend/src/components/induction/` | 建类实验组件 |
| `prototype/backend/app.py` | Flask 入口与 API 注册 |
| `prototype/backend/workspace*.py` | 教师工作区、数据持久化、执行与人工修订 |
| `prototype/backend/standard.py` | 固定分类规范与旧标签映射 |
| `prototype/backend/automatic_review.py` | 两轮自动复核与证据校验 |
| `prototype/backend/review_batch.py` | 可恢复批量复核及保护性发布 |
| `prototype/backend/review_attention.py` | 具体异常判定 |
| `prototype/backend/induction/` | 九路线、输入分区、干预、手册、盲审、结构评价与导出；`runtime.py` 响应缓存、`prompts.py` 集中提示词 |
| `prototype/backend/lab*.py`、`fixed_eval.py` | 固定体系实验与评价 |
| `prototype/deploy/` | 云服务器部署配置（systemd 服务与 Nginx 代理） |
| `00_文件导引.md` | 逐目录、逐文件说明、权威版本速查与开题 PPT 素材地图 |
| `开题报告与文献综述有关草稿/` | 开题报告 v7、文献综述 v5 终稿、任务书及历史稿 |
| `prototype/data/research.db` | 默认 SQLite 数据库 |
| `prototype/data/automatic-review/` | 自动复核结果、失败及请求缓存 |
| `prototype/data/induction/` | 建类运行、调用记录与工作簿 |
| `清洗后数据/02_非空评语_脱敏.csv` | 原始研究输入 |
| `研究过程记录/07_统一分类标准/` | 分类规范、审阅与历史版本 |

`PROTOTYPE_DB_FILE` 与 `PROTOTYPE_TAXONOMY_DIR` 可指定隔离数据位置。密钥不写入 README、源代码或导出文件。启动网页不代表授权外发真实评语。

现有实验交付见 [real36交付目录](prototype/data/induction/real36/交付)，包含 Word 九路线、规范化与修订、跨模块表现、全库五方法及分类手册。评分、抽查与调用细节以独立工作簿为准，网页导入不保证保留全部研究元数据。

## 开发检查

修改后选择相关模块检查，避免为了状态确认重跑全库或外部模型。

## 本地启动与公开仓库边界

本地网页使用浏览器访问 `http://127.0.0.1:5173/`，Flask API 监听 `http://127.0.0.1:5000/`。从项目根目录执行 `\.venv\Scripts\python.exe prototype\run-local.py`，停止时按 Ctrl+C。启动器只绑定回环地址，适合本机预览。

演示账户为 `teacher`，默认密码 `teacher123`，仅供本机演示。不要部署到公网或复用在云服务器。公开仓库只放代码、必要的脱敏研究材料和运行文档。不要提交 `prototype/data/*.db`、学生原始作业、关联映射、已填写独立答卷、凭据或 `.env` 文件。公开仓库不是数据库备份。

浏览器 E2E 只允许连接隔离 API 和空白 SQLite 数据库。先在项目根目录启动测试 API，再启动 Vite，最后执行 E2E。

```powershell
$testDb = Join-Path $env:TEMP 'jyt-e2e-research.db'
$env:HOST = '127.0.0.1'
$env:PORT = '5190'
$env:PROTOTYPE_WEB_PORT = '5190'
$env:PROTOTYPE_DB_FILE = $testDb
$env:VITE_API_BASE = 'http://127.0.0.1:5190/api'
Start-Process -PassThru -NoNewWindow -FilePath '.\.venv\Scripts\python.exe' -ArgumentList 'prototype\backend\app.py'
$env:TEST_API_PORT = '5190'
$env:TEST_WEB_URL = 'http://127.0.0.1:5173/'
Set-Location .\prototype\frontend
npm run test:e2e
```

测试用隔离数据库副本和独立账户，测试写入不会落到正式本地数据库。数据库路径必须是绝对路径，且不能指向 `prototype/data/research.db`。检查完成后停止单独启动的进程。

```powershell
# 从项目根目录运行相关后端测试，替换为本次修改涉及的模块
$env:PYTHONPATH = "prototype/backend"
.\.venv\Scripts\python.exe -m unittest test_automatic_review test_review_batch test_review_attention

# 前端构建与已有浏览器回归
Set-Location .\prototype\frontend
npm run build
npm run test:e2e
```

九路线测试按模块指定，例如 `induction.test_intervention`、`induction.test_alignment`、`induction.test_web`。目录发现方式可能漏掉命名空间包中的测试。浏览器回归的服务和数据前提以 `prototype/frontend/e2e-smoke.cjs` 为准。

本次 README 更新为静态代码、计划及产物核对，没有重新运行应用测试、全量模型实验或付费调用。历史通过次数与截图见进度记录，不能替代当前修改后的验收。

## 下一阶段

1. 制作开题汇报 PPT（素材入口见 `00_文件导引.md` 第十二节）。
2. 自动复核已补齐失败项，人工核对剩余4条待关注记录，报告随机抽查结果。
3. 固定建类输入、参数与独立留出，补充分歧类别及教学可用性验证。
4. 完成任务书要求的至少200条教师审核参考样本与正式评分协议。
5. 确认开题报告 Word 最终提交版，严格区分开发验证与正式研究结论。

早期80条预检、104/117候选、v0.3–v0.6审阅材料及最初五类方法计划保留于研究目录供追溯，不作为当前启动或派工入口。
