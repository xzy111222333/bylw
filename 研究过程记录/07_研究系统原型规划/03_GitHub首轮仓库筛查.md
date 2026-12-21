# 首轮 GitHub 仓库筛查记录

调查日期为2026年12月20日。仓库位于项目目录之外的 `C:\Users\Lenovo\Desktop\毕业论文_技术验证区`。提交号是本地浅克隆时记录的代码快照，不代表项目已安装或通过本任务数据验证。

| 仓库 | 快照提交 | 仓库许可证 | 对本项目的适用定位 | 本轮结论 |
|---|---|---|---|---|
| [doccano](https://github.com/doccano/doccano) | `36aa6ab` | MIT | 人工分类与片段标注工具 | 适合试标工具候选。先核对标签导出与多标注者任务流程，不能把它当分类算法。 |
| [Label Studio](https://github.com/HumanSignal/label-studio) | `a773baa` | Apache-2.0 | 可配置人工标注平台 | 功能可能覆盖doccano。第一阶段不必同时部署两套，先用同一批试标任务比较工作流。 |
| [BERTopic](https://github.com/MaartenGr/BERTopic) | `9036123` | MIT | 聚类和主题探索 | 可辅助找相似表达、候选簇和遗漏线索。聚类簇不能自动成为分类标准。 |
| [scikit-learn](https://github.com/scikit-learn/scikit-learn) | `3426b1c` | BSD 3-Clause | TF-IDF、线性分类器、数据切分及常用指标 | 传统基线核心候选。仓库体量较大，先读文本分析示例和相关API，不把整个仓库安装进主项目。 |
| [SetFit](https://github.com/huggingface/setfit) | `d70dad8` | Apache-2.0 | 少样本监督文本分类 | 值得列入后续候选。需要人工标签和预训练句向量模型，模型权重另查许可证与中文能力。 |
| [Sentence Transformers](https://github.com/UKPLab/sentence-transformers) | `4144e49` | Apache-2.0 | 句向量、相似度和检索组件 | 不是独立决策规则。需要明确采用近邻、类别原型或检索后判断，并单独评估候选召回。 |
| [FlagEmbedding](https://github.com/FlagOpen/FlagEmbedding) | `897baa6` | MIT | BGE等向量模型与检索实现 | 可作为中文检索候选。代码许可不代表每个模型权重许可相同，须按具体模型卡核查。 |
| [Instructor](https://github.com/567-labs/instructor) | `b01fff4` | MIT | 大模型结构化输出、类型校验和重试 | 可用来约束字段格式，无法证明错误拆分或语义类别正确。 |
| [Snorkel](https://github.com/snorkel-team/snorkel) | `45824f9` | Apache-2.0 | 弱监督标注函数与标签建模 | 仅在人工标签不足且存在多种有依据的启发式规则时考虑。产出的弱标签不能作为人工参考答案。 |
| [cleanlab](https://github.com/cleanlab/cleanlab) | `7506257` | Apache-2.0 | 排查疑似错标与数据质量问题 | 需要已有标签和模型预测作为线索，结果只进入人工复核队列，不自动改写参考答案。 |
| [label-studio-ml-backend](https://github.com/HumanSignal/label-studio-ml-backend) | `465409e` | Apache-2.0 | 为Label Studio暴露模型预测服务 | 这是部署适配层，不是分类方法。只有最终选择Label Studio并确需在线预标注时再引入。 |
| [datasketch](https://github.com/ekzhu/datasketch) | `dcb3372`（完整重试副本的`dcb3372908bed4ba723a3aa11609d23a5c4136e1`） | MIT | MinHash及近重复候选分组 | `datasketch-retry`为完整工作树；原`datasketch`目录的首次浅克隆缺少对象，保留作为失败记录，不用于验证。 |

## 仓库状态说明

目前共有12个可读的浅克隆工作树，其中datasketch以`datasketch-retry`目录为可读副本。浅克隆只用于快速阅读代码、文档和许可证，不代表依赖安装、示例运行或中文任务适配已验证。各方法的运行验证仍须写入隔离目录单独环境，避免仓库依赖进入主项目。

软件仓库许可证与模型权重、模型服务条款、数据传输要求分别核验。即使仓库许可证允许使用，也不能据此推断下载的第三方模型权重或外部API可用于所有研究和交付场景。

## 优先级和淘汰边界

第一轮优先把`scikit-learn`字符TF-IDF线性分类、规则基线、SetFit、句向量近邻/类别原型及固定配置的大模型抽取整理成可比较路线。BERTopic用于类别探索，doccano或Label Studio二选一用于试标，Instructor用于结构校验，cleanlab用于疑似错标提示。Snorkel、Label Studio ML Backend和独立实验追踪服务不进入第一批实现，等出现明确数据条件和使用需求再决定。

单错误分类和完整评语抽取必须分开评测。前者需要已拆分且人工确认的错误片段，后者还要单独评价漏拆、误拆、证据定位及扣分关系。不同组件可组成多条管线，但组合的价值必须通过同一冻结样本和逐项消融验证，不能凭工具名称推断优劣。



## 2026年12月20日隔离运行补充

| 组件 | 环境与动作 | 结果边界 |
|---|---|---|
| scikit-learn | 主项目 `.venv`，版本1.9.1；规则、Logistic Regression、Linear SVC、ComplementNB和多数投票统一运行器 | 合成中文样例执行成功，真实研究效果未测，不能形成方法排名 |
| Instructor | `毕业论文_技术验证区/instructor-smoke/.venv`；从本地仓库安装1.18.0；Pydantic模型离线验证 | 合法结构接受，越界、空证据和非法类别拒绝；没有API调用和模型下载 |
| SetFit | 只核读仓库setup.py和许可证，未安装训练依赖 | Apache-2.0代码许可已记录，中文权重和少样本效果未验证 |
| Sentence Transformers、FlagEmbedding、BERTopic | 只做仓库和依赖静态筛查 | 未下载模型和运行中文语料，不能写成已验证方法 |

本轮网页端到端测试使用临时数据库和临时分类标准目录，覆盖分类标准导入、实验预检、本地方法运行、预测留痕和人工核验，桌面与390px视口均无横向溢出，JavaScript错误0条。默认项目数据库没有写入端到端测试数据。
