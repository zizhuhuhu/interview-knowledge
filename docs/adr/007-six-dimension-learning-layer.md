# ADR-007 六维学习内容层

状态：Proposed（P0–P3 已落地并核实：四表迁移、真实生成器、任务/读取 API、两处页面均可运行；条目级拆分已由 [ADR-008](008-subject-outline-and-dimension-articles.md) 修正为「五维整文 + 比较多项」）。

日期：2026-12-08。依据：[六维学习知识体系改造计划](../plans/2026-12-08-knowledge-learning-layer-plan.md)。

## 背景

现有链路只做两件事：从文档抽概念与关系、把已确认关系投影到六维视图。

- `backend/app/extraction.py` 要求术语与引文逐字来自原文，summary 只依据原文，因此不可能生成完整课程内容。
- `backend/app/expansion.py` 只在已抽概念之间补关系，不产出教学条目，且 EXPAND 默认不进展示图。
- `frontend/src/utils/knowledgeDimensions.ts` 是纯投影，不创建内容，`CONTRASTS_WITH` 全部落入 comparison 且没有教学优先级。
- 已核实的漏项：`collection.md` 第 162 段有「ArrayList 和 LinkedList 有什么区别」，LinkedList 节点也存在，但公共图里 ArrayList 只有 Vector、HashSet 两条对比边，没有 LinkedList。

结论：问题不是「少一条边」，而是缺少一个可以承载教学内容的独立层。

## 决策

采用**文档证据层 + 六维学习内容层**双层结构：

1. 文档继续决定学习范围、课程目录、原文重点与可追溯依据，原文抽取规则不放松。
2. 新增 MySQL 学习层（profile / version / job / reference snapshot），对每个中心概念生成六维条目：basics、mechanism、practice、comparison、prerequisites、advanced，顺序固定。
3. 生成通过后台任务预跑并版本化保存，读取接口与页面展开绝不触发模型调用；校验通过即自动发布，不新增逐条人工审核。
4. 生成内容按 claim 标注来源：`DOCUMENT`（原文明确支持，quote 必须逐字匹配）、`REFERENCE`（受控官方资料快照）、`GENERATED`（系统整理或补充）。三者不得混写成一个结论。
5. 比较对象由**版本化课程策略 + 可解释排序元组**先策划，模型只负责撰写：课程核心级别 → 同类可替代性 → 独立原文问题/星标 → 版本匹配 → 来源支持度 → 稳定语义键。ArrayList 固定 LinkedList 第一、CopyOnWriteArrayList 第二，Vector 与 HashSet 属补充。
6. 生成对象不自动写入 Neo4j 公共图，不计入原文知识点/关系统计，不获得原文金星。公共图中不存在的比较对象以 `{semanticKey, name, knowledgeId: null}` 形式作为学习条目的 relatedConcept 保存，只提供就地解释，不伪造节点。
7. 契约层（`backend/app/learning_schemas.py`）对模型输出做严格校验：六维顺序、每维条目预算、claim 与证据的引用闭合、对比行左右 claim 必须不同且存在、中心概念不得与自己比较、`READY` 必须有已发布条目和版本号。

## 代价与取舍

| 取舍 | 原因 |
| --- | --- |
| 增加四个 MySQL 表与一组接口 | 教学内容需要版本化与审计，不能塞进 Neo4j 事实图 |
| 预生成 + 缓存读 | 不让空间首屏等待模型；代价是后台成本需要预算与暂停点 |
| 六维固定但允许维度为空 | 结构稳定且不凑数；有些概念只有 1–2 个有效维度 |
| 规则策划 + 模型撰写 | 核心比较稳定可解释；纯邻接边会漏 LinkedList，纯自由发散会跑题 |
| 自动校验后发布 | 符合本项目「不加审核」的前提；不能保证零错误，因此保留版本回退与来源追溯 |

## 实施进展（2026-12-08 核实）

- 已交付：`learning.v1` 严格契约、四张学习表迁移（`b7d1e4f90c26`）、生成器与后台任务、7 个 admin 接口、知识页与图谱页的学习内容入口、`learning-baseline/backfill/report` 命令。
- 真实生成已跑通：ArrayList 在 `collection.md` 上生成六维内容并自动发布，`quality_report` 记录调用数与尝试次数。
- 已确认的偏差：以「每个要点一个条目」组织内容，会把 HashMap 的 putVal、扩容等细节与核心类平级铺开；本条已由 [专题组织与面试内容修复方案](../plans/2026-12-08-topic-organization-and-interview-content-repair-plan.md) 修正为「五维整文 + 比较多项」，S0 只读诊断结果见 [组织 S0 报告](../plans/2026-12-08-learning-outline-s0-report.md)。

## 未采用

- 不引入向量库、Kafka、Redis 队列或微服务；本期用语义标识、课程目录、小节与受控资料召回即可闭环。
- 不把生成文本直接写进 Neo4j，也不把 `IS_A` 当作「定义」维度通用关系。
- 不为该功能新增一套逐条人工审核，也不在 GET 或页面展开时调用模型。

## 落地顺序

P0 契约与基线（本 ADR、`learning_schemas.py`、ArrayList 黄金样例与契约测试、`app/cli.py learning-baseline`）→ P1 四表迁移与任务/读取 API（fake generator 跑通）→ P2 真实生成器、课程策略与来源快照 → P3 两处前端接入 → P4 分批回填与验收。

## 已知限制

- 自动生成不保证完备或完全正确；质量以黄金样例人工评估与来源可核对为准，不以模型自报置信度代替。
- 课程策略是推荐规则，不是面试频率统计，界面不得写成「高频」。
- 具体实现细节必须标注适用技术版本；用户未指定时展示「版本未指定」，无法核实的版本断言应省略。
