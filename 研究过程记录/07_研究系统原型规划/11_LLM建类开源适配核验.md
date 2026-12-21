# LLM 建类开源适配核验

> 核验范围为公开网页、GitHub API/仓库内容、作者论文页面和文档。本文只记录已查证事实、适配推断和未验证项。没有安装依赖，没有调用任何模型，也没有声称本项目实际运行过以下仓库。GitHub star 只作为可见度线索，不作为中文教师评语适配指标。

## 1. 结论摘要与清单纠错

|项目|公开状态与许可证|可复用判断|
|---|---|---|
|TopicGPT，`chtmp223/topicGPT`|公开代码和提示词，README 标为 NAACL'24，GitHub 许可证为 MIT。仓库当前包含 `topicgpt_python`、`prompt/`、`templates/`、`demo.ipynb`、样例输入输出。|适合 C1 优化提示直接归纳、C3 TopicGPT。它是可直接改造的提示流水线，已有多级主题生成、合并细化、分配和纠正接口，但原始输出格式和英文提示需要中文适配。|
|TnT-LLM LangGraph 示例|官方 `langchain-ai/langgraph` 中曾合入 PR #246，文件为 `examples/tnt-llm/tnt-llm.ipynb`。当前目录只保留迁移说明，正式教程位于 `docs/docs/tutorials/tnt-llm/tnt-llm.ipynb` 的历史固定版本，当前主分支教程索引可见 `examples/tutorials/tnt-llm/tnt-llm.ipynb`。LangGraph 仓库许可证为 MIT。|可以说“官方 LangGraph 示例公开过且已迁移”，不能写成 LangChain 官方提供一个独立、持续维护的 TnT 产品包。示例重点是第一阶段分类体系生成，后面才展示 LLM 标注、embedding + Logistic Regression 分类器和部署。|
|CLIMB，`aida-ugent/CLIMB`|代码公开，当前 GitHub 仓库有 `src/`、演示 notebook、提示和评估脚本。`LICENSE.txt` 是 CC BY-NC 4.0，版权标注 Ghent University 2025。当前仓库 README 的数据运行说明提到 `data.zip`，但仓库文件清单没有看到该数据压缩包，不能据此宣称数据已随仓库完整提供。|“CLIMB 无代码”是错误表述。正确说法是“代码已公开，许可证为 CC BY-NC 4.0，数据和可复现实验资产需按当前仓库逐项核对”。适合 D1 抽象聚类证据修订，或作为 B1 embedding KMeans 解释、C4 工具智能体的工程参考。|
|TIGA，论文 `arXiv:2611.13966`，代码 `bschaarmann/TIGA`|论文 arXiv 页面明确给出代码链接。GitHub 公开 Python 源码、配置、测试和锁文件，许可证为 MIT。仓库明确说明不包含 benchmark 数据、凭据、模型响应和实验输出，数据需从固定上游准备。|可以说“代码公开”，不能说“论文只有概念没有实现”，也不能说“下载仓库即可复现实验结果”。适合 C4 工具智能体和 D1 证据修订的架构参考。|
|DataCamp RankGPT 链接|与 TnT 无关。`https://www.datacamp.com/tutorial/rankgpt-rag-reranking-agent` 是 RankGPT 的 RAG 检索结果重排教程，示例调用 `sunnweiwei/RankGPT` 的 `permutation_pipeline`。TnT 教程是 `https://www.datacamp.com/tutorial/gpt-4o-langgraph-tnt-llm`。|用户转贴清单若把 DataCamp 的 RankGPT URL 当作 TnT 链接，应改成上述 TnT URL，并保留 RankGPT URL 作为“检索重排工具”的独立条目。RankGPT 不应被当作建类方法。|

## 2. 证据与入口核验

### 2.1 TopicGPT

官方仓库 [chtmp223/topicGPT](https://github.com/chtmp223/topicGPT) 的 README 将包划分为五个主要函数。

- `generate_topic_lvl1` 从文档生成高层、较一般的主题。
- `generate_topic_lvl2` 在高层主题下生成细粒度子主题。
- `refine_topics` 合并相近主题并可移除低频主题。
- `assign_topics` 将主题分配给输入文本，并要求给出支撑引文。
- `correct_topics` 重新提示模型，使分配结果回到给定主题列表。

主要入口在 `topicgpt_python/generation_1.py`、`generation_2.py`、`refinement.py`、`assignment.py`、`correction.py`。一级生成的参数包括 `api`、`model`、JSONL `data`、提示文件、种子文件、输出文件、主题文件，以及 `max_tokens`、`temperature`、`top_p`、`early_stop`、`context_len` 和可选 `reasoning_effort`。输入 JSONL 至少含 `text`，可选 `id`、`label`。输出包括逐文档响应 JSONL 和 Markdown 主题文件。分配输出包含主题和证据引文，具体字段应在适配时固定并做 schema 校验。

源码核验到的行为如下。

- `generation_1.py` 默认读取 `prompt/seed_1.md`。官方样例种子为 `[1] Trade: Mentions the exchange of capital, goods, and services.`，因此不能把 TopicGPT 描述成完全无种子约束的路线。种子可以是空或最小中文先验，但这需要另行设计实验条件。
- 主题解析格式为 `[级别] 名称: 描述`，一级生成会跳过非一级主题。重复主题会累计计数，`early_stop` 控制连续重复后的提前停止。
- refinement合并解析正则对描述允许的标点有枚举限制，中文标点或不匹配输出可能被跳过。replace_topic_key使用字符串替换更新主题名，存在相邻名称/子串误替换的适配风险。merge_topics在循环中重新构造相似主题模型，中文适配同时应避免无必要的重复加载。以上为源码风险，尚未运行触发验证。
- 上下文超限时，代码会截断文档，或使用 `all-MiniLM-L6-v2` 计算文档与候选主题相似度后裁剪候选主题列表。这一相似度模型是英文偏置的工程默认，中文评语适配需要替换或验证多语模型。
- `refinement.py` 使用 `all-MiniLM-L6-v2` 找相似主题对，默认余弦阈值为 0.5，每轮最多挑选两对交给模型合并。`remove_topics` 默认按一级主题计数低于总量 1% 的条件移除低频主题。对“罕见但关键的教师评语问题”，直接沿用 1% 会误删，建议改为报告候选并人工确认，或者按最小支持数、类别风险和证据覆盖联合判定。
- `utils.py` 的 `APIClient` 支持 OpenAI、Azure、Vertex、Gemini、Ollama 和 vLLM 分支，并对 OpenAI-compatible 形式使用 `chat.completions.create`。兼容 API 不能只看接口名称，必须核对 `max_completion_tokens` 与 `max_tokens`、`reasoning_effort`、结构化输出、错误重试、模型上下文和流式行为。

许可证证据为仓库根目录 [LICENSE](https://raw.githubusercontent.com/chtmp223/topicGPT/main/LICENSE) 的 MIT 文本。第三方模型、数据和 API 服务仍受各自条款约束，MIT 不等于模型权重或输入数据可任意使用。

**适配建议。** 将教师评语先规范为 `{id, text}`，保留原文和抽取证据。提示中明确“类别名称、定义、证据片段、置信度、无法判断原因”的 JSON schema。主题生成和主题分配分开保存。中文低频类不要静默删除。固定随机性、提示版本、种子内容、模型标识和 API 配置，才能比较 C1 与 C3。

### 2.2 TnT-LLM 与 LangGraph 示例

原始方法论文为 [TnT-LLM](https://arxiv.org/abs/2403.12173)。论文描述两个阶段。第一阶段从少量文档摘要开始，零样本、多阶段地生成和迭代细化标签体系。第二阶段让 LLM 为更多数据打标签，再用轻量监督分类器进行大规模部署。

LangGraph 官方仓库的 [PR #246](https://api.github.com/repos/langchain-ai/langgraph/pulls/246) 标题为 `TNT-LLM`，状态为 merged，合并提交为 `2a2f91eb5685b3909db9d6801bfc807f6978ab9e`。PR 文件明确是 `examples/tnt-llm/tnt-llm.ipynb` 和配图。PR 描述同时承认当时没有实现“把 taxonomy 用于标注并训练 Logistic Regression 分类器”的最后步骤，也没有实现递归子类扩展。这一点应写入复用边界。

当前仓库的旧路径 notebook 明确写着“this file has been moved”，并指向 `docs/docs/tutorials/tnt-llm/tnt-llm.ipynb`。该固定版本教程包含以下公开入口和数据结构。

- `Doc` 字段为 `id`、`content`、`summary`、`explanation`、`category`。
- `TaxonomyGenerationState` 保存 `documents`、`minibatches` 和候选 `clusters` 的轨迹。
- 先通过 `wfh/tnt-llm-summary-generation` 摘要文档，再随机打乱文档形成 minibatch。
- `batch_size` 默认 200，示例调用可以配置 `use_case`、`batch_size`、`suggestion_length`、`cluster_name_length`、`cluster_description_length`、`explanation_length`、`max_num_clusters` 和 `max_concurrency`。
- 生成、更新、最终审查分别使用 LangChain Hub 中的 `wfh/tnt-llm-taxonomy-generation`、`wfh/tnt-llm-taxonomy-update` 和 `wfh/tnt-llm-taxonomy-review`。输出通过 XML 标签 `<id>`、`<name>`、`<description>` 解析为 cluster 字典。
- 示例第二阶段使用 `wfh/tnt-llm-classify` 进行分类，之后使用 embedding 和 `LogisticRegression`。部署示例将 embedding encoder、已训练分类器和类别名称串成 Runnable。

因此，“TnT 只能从零复现”不准确。准确说法是“原始论文没有给出一个面向本项目的现成可运行包，公开的 LangGraph notebook 给出第一阶段和教学性的第二、三阶段片段，仍需要在中文教师评语上改写数据适配、提示、输出解析、分类训练和评估”。同时，“从零”若指无需种子，TnT 的论文路线确实强调 zero-shot taxonomy induction，但官方示例仍依赖提示模板、模型服务、随机 minibatch 和人工配置，并非脱离工程配置即可运行。

TnT 的中文适配风险包括摘要阶段压缩否定词、程度副词和主语信息，XML 解析对中文标点与模型额外文本较敏感，随机 minibatch 可能让低频错误类型未进入更新批次，单次运行容易出现类别合并不稳定。建议固定文档抽样种子，增加全量低频扫描批次，为每个类别保存原文证据和覆盖计数，并将 taxonomy 生成与最终评语分类分成两个可审计阶段。

### 2.3 CLIMB

作者论文为 ACL Anthology 的 [EMNLP Industry Track 2025 论文](https://aclanthology.org/2025.emnlp-industry.113/) 和 [arXiv:2509.15786](https://arxiv.org/abs/2509.15786)。论文明确把 GitHub 地址写为 `aida-ugent/CLIMB`，并描述 CLIMB 为 `CLusterIng-based Multi-agent taxonomy Builder`。

当前 [GitHub 仓库](https://github.com/aida-ugent/CLIMB) 有 `src/LLM_annotation.py`、`annotate_posting_segments.py`、`chunk_job_postings.py`、`clustering.py`、`get_embeddings.py`、`same_occupation_classification.py`、`same_occupation_job_pair_sampling.py`、`taxonomy_evaluation.py`、`train_classifier.py`、`tree_multiagent.py` 等代码，另有 Palestine、Botswana、USA 三个 notebook 入口。README 给出 Python 3.10、环境变量和 notebook 运行顺序。

关键输入输出与参数证据如下。

- `LLM_annotation.py` 的 `annotate_occupations(prompts, save_path, client, model="gpt-4o-mini", temperature=0., max_tokens=4000, provider="openai")` 接受 prompt 字典和 provider client，逐项写入 pickle，保存 annotation、抽样职位标题和索引。
- `clustering.py` 读取预先生成的 embedding pickle，使用 XGBoost 预测成对相似度，再对对称相似度矩阵运行 `AffinityPropagation(affinity='precomputed', random_state=0)`，并计算 silhouette score。代码当前写死部分数据路径、设备和模型文件名，工程迁移需要参数化。
- `tree_multiagent.py` 的 `GeneratorAgent` 生成 `title`、`description`、`kids` JSON 列表。`ExaminerAgent` 检查缺失孩子、重复分配、额外孩子、父子同名和规范化冲突。`WorkflowManager.run_taxonomy_generation` 默认最多 5 层、重试 3 次、父节点继续阈值 10，并可展开规范化标题的原始变体。
- 论文方法包含可选的段落蒸馏、embedding、LLM 标注的“同一职业”成对判断、XGBoost 相似度、Affinity Propagation、LLM 抽象叶节点、Generator/Evaluator 逐层建树。论文还明确指出 Affinity Propagation 的二次复杂度和 LLM 代理标注带来的偏差。

许可证不能写成宽松 MIT。仓库 [LICENSE.txt](https://raw.githubusercontent.com/aida-ugent/CLIMB/main/LICENSE.txt) 是 CC BY-NC 4.0，要求署名、链接许可证、说明修改，且禁止商业用途。仓库虽有代码，但当前 GitHub 文件清单未见论文 README 所称的 `data.zip`，所以“CLIMB 是否无代码”的转贴结论应改为“代码已公开，数据包和完整复现资产的当前可得性尚需逐项核对”。

对中文教师评语的复用不能直接照搬职位领域的 `same occupation` 标注。可以复用“全局相似度聚类→LLM 抽象短标签→生成器/评估器校验父子映射”的结构。建议将叶节点输入改为“评语问题证据片段 + 原始评语 ID + 频数”，让评估器检查证据是否真的支持该类别。中文与方言、错别字、短句和低频严重问题都需要独立测试。论文显示 Palestine 数据含英语和阿拉伯语，但这不是中文质量证据。

### 2.4 TIGA

作者论文 [arXiv:2611.13966](https://arxiv.org/abs/2611.13966) 的 Comments 字段给出代码链接 [bschaarmann/TIGA](https://github.com/bschaarmann/TIGA)。论文标题为“Controlled Knowledge Engineering for Taxonomy Induction with Tool-Grounded LLM Agents and Runtime-Adaptive Policies”。论文摘要说明 TIGA 使用显式状态、受约束动作空间、可执行 taxonomy 工具、记录工具调用/理由/结果的 memory、运行时自适应组织策略和可选全局 reviewer。

仓库 README 是重要的公开状态证据。它说明仓库提供四个 benchmark 的数据准备、确定性实验矩阵和 edge、ancestor、entity precision/recall/F1 评估。它明确不包含 benchmark 数据、凭据、模型响应和实验输出。数据从固定上游下载并校验。默认 reproduction matrix 有 735 个模型驱动 case，`configs/openai-compatible.example.toml` 提供 OpenAI-compatible 配置，字段包括 `provider`、`model`、`base_url`、`api_key_env`、`temperature`、`timeout_seconds`、`max_retries`、`native_structured_output`、`parallel_tool_calls`、矩阵 prompt variants、reviewer、repetitions、record_limit、`last_n_messages` 和 `max_reviewer_rounds`。
该仓库当前Requirements明确列macOS或Linux、Python 3.11及uv锁文件。Windows尚未获其声明支持，本项目优先借鉴工具与状态模块，不能承诺整套直接运行。

主要代码入口在 `src/tiga/cli.py`、`runner.py`、`experiments.py`、`agent/factory.py`、`agent/middleware.py`、`agent/reviewer.py`、`taxonomy.py` 和 `providers.py`。`taxonomy.py` 给出明确工具接口。

- `add_category(parent_id, category_name, rational)` 增加类别并返回新 ID。
- `remove_category(category_id, rational)` 删除类别及其子树，根节点不可删除。
- `view_category_subtree(category_id, rational)` 读取指定子树，使用 0 查看完整 taxonomy。
- 输入 taxonomy 可由带数字 ID 的缩进 Markdown 读取，根节点 ID 必须为 0，缩进必须是两个空格的倍数。
- benchmark 输入 `root`、去重的 `entity_list` 和父子 `relation_list`。schema 会检查根节点存在、关系端点存在、无自环、无重复和所有实体从根可达。

许可证证据为仓库根目录 [LICENSE](https://raw.githubusercontent.com/bschaarmann/TIGA/main/LICENSE)，是 MIT。这里的 MIT 只覆盖仓库原始代码和文档，README 明确排除下载数据、第三方依赖、模型服务和模型生成输出。故应报告“代码公开且许可证清楚，数据、模型响应和结果表不随仓库提供”。

对教师评语的复用建议是借鉴状态约束、工具调用审计、策略版本和 reviewer，而不是把固定实体集合benchmark的entity指标直接移植。可将 `entity_list` 改为待覆盖的评语问题候选，或者把每条评语的已确认证据作为受约束实体。`add_category` 等工具要增加证据 ID、来源文本哈希和修改前后 diff。OpenAI-compatible 适配虽有示例，但 structured output、tool call 格式、并行工具调用和 Responses API 的差异仍需逐提供商验证。

## 3. 九条路线的适配定位

|路线|适配结论|主要风险与建议|
|---|---|---|
|A1 TF-IDF + KMeans 解释|分组核心不依赖LLM，主路线的可使用类别手册仍采用共用LLM解释器。|中文分词、字符 n-gram、同义表述和稀有问题会明显影响簇。固定向量化、K 值和随机种子，解释词只作为证据线索。|
|A2 NMF 解释|可通过非负主题词和文档主题权重产生可读主题。|主题数与初始化敏感，短评语稀疏时主题不稳定。保留重构误差、主题词和文档权重，不能把主题名当人工类别。|
|B1 embedding KMeans 解释|适合语义近邻和候选簇发现，CLIMB 的聚类部分可作机制参考。|中文 embedding 模型选择、短句和类别不均衡会改变边界。保存模型标识、归一化方式、KMeans seed、中心向量和近中心样本。|
|B2 BERTopic 解释|适合探索主题、关键词和代表文档。|BERTopic 的降维、HDBSCAN 和 c-TF-IDF 参数链条复杂，中文停用词和短文本需专门验证。输出只能作为候选发现。|
|C1 优化提示直接归纳|调用链较短，可对比固定模板、结构化输出和证据要求，实际成本须计入提示优化后测量。|提示漂移和模型版本变化会造成类别变动。固定提示版本、JSON schema、温度、重试策略和模型 ID。|
|C2 TnT 第一阶段|用摘要、随机 minibatch、初始 taxonomy、批次更新、最终 review 生成可解释类别。|当前 LangGraph 示例并非完整独立产品，原始 PR 未实现全部训练部署步骤。应锁定随机种子，增加中文低频覆盖扫描和结构校验。|
|C3 TopicGPT|已有生成、细化、分配、纠正函数，适合把评语问题抽取与主题证据绑定。|默认种子、英文 MiniLM、正则解析和 1% 低频删除都需改造。建议先保留罕见类别，单独输出低频候选。|
|C4 工具智能体|TIGA 的工具、状态、memory、policy 和 reviewer 适合约束分类体系修改，CLIMB 的 Generator/Evaluator 适合父子层级校验。|工具调用增加 token、API 次数、延迟和审计成本。工具必须有证据引用、可回滚 diff 和禁止无证据删除。|
|D1 抽象聚类证据修订|本项目主流程先LLM抽象问题，再语义聚类，最后用原文证据修订。CLIMB可参考聚类后的抽象和层级审查，其顺序及任务不同。|LLM代理标注可能形成循环验证，簇中心可能掩盖低频问题。需独立评价和原文支持，跨模型复核作为扩展验证。|

## 4. 中文、种子、低频和兼容 API 统一风险

### 中文与短文本

当前核验到的 TopicGPT 默认 `all-MiniLM-L6-v2`，CLIMB 论文使用 BAAI/bge-m3、Qwen3-Embedding-8B 等模型，TnT 示例主要使用英文对话和 Anthropic Chat 模型。上述事实不能推出中文教师评语上的效果。适配时应至少记录中文字符级和词级特征、繁简体、标点、错别字、否定表达、程度副词、方言词和多问题同句。每个输出类别必须保存原文片段和评语 ID，避免只凭生成的类别描述评分。

### 种子与“从零”表述

TopicGPT 的 `seed_1.md` 有明确种子示例，TnT 论文强调 zero-shot taxonomy induction，CLIMB 论文强调 seed-free bottom-up，而这些描述处于不同层次。研究文档应区分“没有人工类别清单”“有任务说明和提示模板”“有代码默认种子”“模型本身带有预训练知识”。实验表格须把无种子、最小种子、人工候选清单三种条件分开。

### 低频策略

TopicGPT 默认可以删除一级主题中低于总量 1% 的类别，TnT 的随机 minibatch 可能漏掉低频问题，CLIMB 的聚类可能将少量特征并入大簇，TIGA 的约束工具可防止实体遗漏但不会自动发现未给入的实体。教师评语中低频错误可能具有高教学价值，不能沿用通用主题建模的频率阈值。建议输出三个字段：出现频数、证据覆盖率、人工风险等级。低频类别先保留并进入复核队列，是否拆合依据概念边界、原文支持和教学用途判断，不能只看频数。自动路线的拆合保留建议状态和日志，人工批准另行记录。

### OpenAI-compatible API

仓库之间的“兼容 API”含义不同。TopicGPT 通过 chat completions 分支适配若干 provider，TIGA 通过 TOML 指定 `base_url` 并支持 `openai_compatible`，CLIMB 的标注脚本分别处理 OpenAI 与 Google client，LangGraph notebook 使用 Anthropic。迁移到本项目时应建立适配层并逐项记录：消息角色格式、最大输出字段、结构化 JSON 或 XML、工具调用 schema、reasoning 参数、并行调用、超时和重试、错误返回、上下文上限、成本和日志脱敏。只改 base URL 不能证明行为兼容，也不应在本次研究文档中宣称已完成兼容验证。

## 5. 许可证与引用注意事项

- TopicGPT 和 LangGraph 的仓库代码许可证为 MIT。
- CLIMB 仓库许可证为 CC BY-NC 4.0，研究复用需要署名、链接许可证、说明修改，并且不能直接用于商业用途。论文、代码、数据集的权利范围仍需分别确认。
- TIGA 仓库原始代码和文档为 MIT。其下载的 benchmark 数据、依赖、模型服务和模型生成输出不由 MIT 覆盖。
- TnT-LLM arXiv 页面标注论文分发许可，不能据此推导 LangGraph 示例、LangChain Hub prompt、模型服务和数据都使用同一许可证。
- 论文结果和 GitHub star 不是本项目的中文适配证据。正式报告引用论文时应同时给出仓库 commit 或访问日期，并说明本项目未运行外部代码。

## 6. 未验证项与下一步核验边界

以下事项在本轮没有运行，保持未知。

1. 没有安装任何依赖，未验证四个仓库在当前 Python 版本上的安装和执行成功率。
2. 没有发送模型请求，未验证中文教师评语上的类别质量、稳定性、成本和延迟。
3. 没有下载 CLIMB 论文或 README 所称数据包，未确认数据是否因 Git LFS、外部链接或分支差异而另行提供。
4. 没有核对每个仓库的全部提交历史、release 版本、第三方依赖许可证和模型权重许可证。
5. 没有验证 TnT 当前 LangChain 文档 URL 在主分支页面中的渲染状态，仅核对了 GitHub notebook 迁移说明、固定版本文件、PR 文件清单和仓库教程目录。
6. 没有验证 OpenAI-compatible provider 对结构化输出、工具调用和 reasoning 参数的逐项兼容性。
7. 没有将任何外部方法结果写入教师评语的分类体系，因此本文不构成方法优劣结论。

建议后续进入实现阶段先做schema、解析器、随机种子和证据存储设计，再以小规模、来源明确的开发材料贯通各路线。模型调用使用已有授权范围并独立记账，依赖在隔离环境验证，不增加重复审批要求。公开状态不等于本项目运行成功，开发样例也不等于独立人工参考答案。

## 7. 一手链接索引

- [TopicGPT GitHub](https://github.com/chtmp223/topicGPT)
- [TopicGPT LICENSE](https://raw.githubusercontent.com/chtmp223/topicGPT/main/LICENSE)
- [LangGraph TnT PR #246](https://github.com/langchain-ai/langgraph/pull/246)
- [LangGraph PR 文件 API](https://api.github.com/repos/langchain-ai/langgraph/pulls/246/files)
- [LangGraph 当前教程目录](https://github.com/langchain-ai/langgraph/tree/main/examples/tutorials/tnt-llm)
- [LangGraph TnT 迁移固定版本](https://github.com/langchain-ai/langgraph/blob/23961cff61a42b52525f3b20b4094d8d2fba1744/docs/docs/tutorials/tnt-llm/tnt-llm.ipynb)
- [TnT-LLM 论文](https://arxiv.org/abs/2403.12173)
- [DataCamp TnT 教程](https://www.datacamp.com/tutorial/gpt-4o-langgraph-tnt-llm)
- [DataCamp RankGPT 教程](https://www.datacamp.com/tutorial/rankgpt-rag-reranking-agent)
- [CLIMB GitHub](https://github.com/aida-ugent/CLIMB)
- [CLIMB LICENSE](https://raw.githubusercontent.com/aida-ugent/CLIMB/main/LICENSE.txt)
- [CLIMB EMNLP Industry 论文](https://aclanthology.org/2025.emnlp-industry.113/)
- [CLIMB arXiv 论文](https://arxiv.org/abs/2509.15786)
- [TIGA GitHub](https://github.com/bschaarmann/TIGA)
- [TIGA LICENSE](https://raw.githubusercontent.com/bschaarmann/TIGA/main/LICENSE)
- [TIGA arXiv 论文](https://arxiv.org/abs/2611.13966)
