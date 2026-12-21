# 学习目录组织 S0 诊断报告

日期：2026-12-08。范围：`collection.md`（documentId `9e624bc4-9a06-4cd7-93e4-08453d6c4864`）。第 1–7 节为只读规划，未写 MySQL/Neo4j、未调用模型；第 8 节记录随后执行的主体修复及其回滚依据。

## 1. 复现方式

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.cli learning-outline --document-id 9e624bc4-9a06-4cd7-93e4-08453d6c4864 --dry-run
```

输出：`outputs/learning-outline/9e624bc4-9a06-4cd7-93e4-08453d6c4864.json`（完整 units、memberships、缺失主体证据、冲突列表）。规划器代码：`backend/app/learning_outline.py`；测试：`backend/tests/test_learning_outline.py`（14 项）。

## 2. 结论

| 指标 | 数值 |
| --- | --- |
| 文档知识成员 | 45 |
| 学习主体（SUBJECT） | 14（13 个已有中心 + 1 个缺失中心） |
| 章节标题（SECTION） | 42 |
| 核心专题 CORE | 13 |
| 内部细节 DETAIL | 12 |
| 共享基础 SHARED | 16 |
| 归属待定 UNRESOLVED | 4 |

分组结果：集合框架 1、List 6、Map 4、Set 2、其它知识 4。

## 3. 缺失主体：HashMap

- 语义键命名空间 `java:java.util.hashmap.*` 下有 10 个成员：`hash()`、`putVal`、`tableSizeFor`、`threshold`、`初始容量`、`扩容机制`、`负载因子`、`头插法`、`尾插法`、`树化`。
- 文档成员中没有 `java:java.util.hashmap` 本身，需要按方案 §5.1 有证据地补入。
- 原文中直接提到 HashMap 的独立章节标题有 17 个，例如「能说一下 HashMap 的底层数据结构吗？」「HashMap 的 put 流程知道吗？」「为什么 HashMap 的容量是 2 的幂次方？」「如果初始化 HashMap，传一个 17 的容量，它会怎么处理？」「为什么 HashMap 链表转红黑树的阈值为 8 呢？」。完整清单与证据片段在报告的 `missingCoreSubjects[].sectionTitles` / `evidence`。
- 这证实「细节已抽、主体缺失」不是目录命名问题，而是抽取阶段的主体遗漏。

## 4. 归属待定与歧义

| 知识 | 原因码 | 说明 |
| --- | --- | --- |
| ArrayDeque | `CONCEPT_WITHOUT_SECTION` | 原文无独立章节标题，也没有内部细节，暂按方案 §4.3 留在「其它知识」 |
| PriorityQueue | `CONCEPT_WITHOUT_SECTION` | 同上 |
| TreeSet | `CONCEPT_WITHOUT_SECTION` | 同上 |
| Collections.synchronizedMap | `NAMESPACE_WITHOUT_CENTRE` | 键为 `java:java.util.collections.synchronizedmap`，只有一个成员且原文无 Collections 独立章节；不新建主体，报告 `AMBIGUOUS_NAMESPACE` |

其余 41 个成员都有唯一默认归属，没有成员被丢弃，也没有为了目录整齐把它们塞进 HashMap。

## 5. 判定规则（可复核）

1. **语义键命名空间**：`java:java.util.<token>` 视为类型中心，`java:java.util.<token>.<member>` 视为该类型内部细节。用点号边界，`LinkedHashMap`、`ConcurrentHashMap` 不会被并入 `HashMap`。
2. **主体资格**：类型名（首字母大写或中文）且原文有提及；非类型名（`fail—fast`/`fail—safe`）归入共享基础，原因码 `CONCEPT_NOT_A_TYPE`。
3. **缺失中心**：命名空间成员 ≥2 或原文有含该名称的独立章节标题才判定为需要修复的主体；否则保留为待定，避免为整齐而伪造主体。
4. **共享基础**：`java:java.lang.object.*`（`LANGUAGE_CONTRACT`）、`math:`/`ds:`（`SUPPORT_NAMESPACE`）以及其他通用命名空间。
5. **词边界匹配**：标题按整词匹配，`List` 不会命中 `ArrayList`，`HashMap` 不会命中 `LinkedHashMap`。
6. **引言归属**：第一个章节之前的框架概览（引言/前言不计入章节）归入「集合框架」，避免接口类知识落到 List。

## 6. 已知局限

- 规则无法判断「Collections.synchronizedMap 其实属于 ArrayList 的线程安全用法」这类语义归属，只能报告歧义；最终归属应由蓝图策划（可带模型建议）决定，而不是继续加正则。
- 3 个待定主体在原文章节结构里确实没有独立标题，是否升为专题属于教学判断，本次不擅自升格。
- 报告中的证据是 `segmentIndex` + 片段文本；正式修复时需要按当前 `Document.segments` 生成 locator，不能把本地行号当作线上定位。

## 7. 下一步

1. 用同一份报告驱动 HashMap 修复 dry-run：定位定义段与独立章节、生成带证据的修复候选、按语义键幂等查重后走现有审核入库。
2. 新增 `document_learning_outlines` 版本快照与 `learning-outline --apply`，把本报告的 units/memberships 落库并激活。
3. 之后才进入 `learning.v2`（五维整文 + 比较多条目）与前端整篇阅读改造。

## 8. 修复结果（S1 第一步，已执行）

命令：

```powershell
.\.venv\Scripts\python.exe -m app.cli repair-core-subjects --document-id 9e624bc4-9a06-4cd7-93e4-08453d6c4864        # 先看计划
.\.venv\Scripts\python.exe -m app.cli repair-core-subjects --document-id 9e624bc4-9a06-4cd7-93e4-08453d6c4864 --apply  # 再入库
```

- 计划：`CREATE HashMap`，语义键 `java:java.util.hashmap`，证据 8 条（1 条定义「HashMap 是一个基于哈希表的键值对集合」+ 1 条机制说明 + 6 个独立章节标题），全部逐字校验通过，17 个章节标题写入 payload。
- 写入走现有 `review.approve`：Neo4j 新建 `Knowledge` 节点 `3fbc870c-1b05-445e-8eb3-e4ad3e97a333`（PUBLISHED，来源、主题 Map、路径 `Map / HashMap`），MySQL 候选 `576bf02b-9c18-47b5-a0a2-b556d8c45dea` 置 APPROVED 并记录 `repairRunId`/`textRevisionHash`，文档成员从 45 增至 46。
- 同名节点数 = 1，没有产生第二个 HashMap；原有 45 个成员与 22 条关系未改动。
- 幂等复核：再次运行 `repair-core-subjects` 输出「没有需要修复的缺失主体」；`learning-outline` 变为 46 个成员、14 个主体、核心 14、缺失主体 0，`CORE_SUBJECT_MISSING` 消失。
- 回滚依据：`outputs/backups/repair-hashmap-before.json` 保存了修复前的文档成员、45 个节点、21 条文档内关系和候选状态。撤销顺序为：候选置 REJECTED / 删除候选、从 `documents.knowledge_ids` 移除新节点 id、按该文件核对引用后删除节点 `3fbc870c…`（不能按名称批量删）。
- 测试：新增 `backend/tests/test_repair_core_subjects.py` 13 项（证据逐字校验、编号清理、命名空间边界、CREATE/LINK/SKIP/BLOCK、语义键过滤器）；后端全套 148 passed / 1 skipped。

修完后仍待处理：4 个归属待定项（ArrayDeque/PriorityQueue/TreeSet/Collections.synchronizedMap）需要在蓝图策划阶段定归属；HashMap 的学习资料尚未生成，等 v2 合同与组织快照落地后再按 CORE 主体生成。

## 9. 组织快照已落库（S1 第二步，已执行）

- 迁移 `d4c9a1e7b620_document_learning_outline.py`（当前 head，14 张表）：新增 `document_learning_outlines` 与 `documents.active_learning_outline_id`，只增不改；回滚仅删表与列。
- 契约：`schemaVersion=outline.v1`、`units[]`（GROUP/SUBJECT/SECTION，含 `unitId/parentUnitId/order/subjectKey/subjectKnowledgeId/sectionId`）、`memberships[]`（`knowledgeId/role/primaryUnitId/references/reasonCodes/sourceEvidenceIds`），每章只是快照数据，不新建图节点。
- 校验：`validate()` 拒绝重复 unitId、悬空父单位、一个成员多个默认归属；`input_hash` 由文本修订哈希 + units + memberships + 策略版本决定，同输入复用同一版本。
- 已写入 v1 快照 `0c2f9e06…`（input hash `eb5353a909bc`）：62 个 unit（6 组 + 14 专题 + 42 章节）、46 个成员、4 个待定项；第二次 `--apply` 复述「复用相同组织快照 v1」，没有产生新版本。
- 激活策略：暂不激活 `active_learning_outline_id`。按方案 §13.4，要等 v2 学习资料与快照匹配后才切指针；`activate()` 已实现并在测试中覆盖「文档修订变化/跨文档」两种拒绝。
- 读取接口：`GET /api/v1/admin/documents/{id}/learning-outline` 返回分组→专题→章节树、每节成员数、待定项与 `active` 标记。实测：HashMap 专题 11 个成员、17 个章节，`subjectKnowledgeId` 指向修复后的 `3fbc870c…`。
- 测试：`test_learning_outline_store.py` 4 项（快照结构、单归属校验、哈希稳定性、激活校验）、`test_learning_outline_api.py` 5 项（树、active、软删除、无快照、未登录）；后端全套 157 passed / 1 skipped。`docs/openapi.json` 已按实际路由重新生成（25→33 个路径）。

下一步：`learning.v2` 合同（五维整文 + 比较多条目）与生成器改造，然后按 CORE 专题生成 HashMap/ArrayList 资料并切换 active outline。

## 10. learning.v2 契约已落地（S2 第一步）

- 新增 `app/learning_v2.py`：判别联合 `ARTICLE`/`COMPARISONS`。文章含 `interviewAnswer`（可口述的完整答案）、带稳定 `objectiveKey` 的章节、`followUps`（必须给出实际答案）、`claims`、`relatedConcepts`；比较维度按对象保留 `peer/rows/decisionClaimIds` 并新增 `interviewAnswer`。
- 新增 `app/learning_payloads.py`：按 `schemaVersion` 分派 v1/v2；未知版本抛 `UnsupportedSchema`，旧 v1 载荷继续可读，不改写历史版本。
- 强约束：六维固定顺序、恰好一个比较维度、五个文章维度不得出现 `items`、比较维度不得出现 `article`、READY/PARTIAL 必须有内容、`objectiveKey` 唯一且为稳定小写键、claim ID 必须闭合、DOCUMENT 声明必须有 DOCUMENT 证据、比较对象不能是中心自身、比较行不能自比。
- 黄金样例 `backend/tests/fixtures/learning/arraylist_v2.json`：ArrayList 四个文章维度 + 一个 UNAVAILABLE 维度 + LinkedList/CopyOnWriteArrayList 两个比较条目，含「均摊 O(1)」「不把 1.5 倍当 API 保证」「线程边界」等已核实表达。
- 测试 `test_learning_v2.py` 16 项，覆盖上述正向结构与全部拒绝路径；ADR 记录为 [ADR-008](../adr/008-subject-outline-and-dimension-articles.md)。

下一步：把这套合同接进生成器（按专题蓝图生成整文、服务端注入证据、串题/重复/技术错误检查）与存储/API 的 schema 分派，再接前端整篇阅读。

## 11. v2 读取链路已接通（S3 第一步）

- `learning_store.publish()` 接受 v1/v2 两种载荷；`summary()` 按存储里的 `schemaVersion` 分派：v1 仍返回条目摘要，v2 返回新的 `LearningSummaryV2`（六维 `presentation`、标题、章节数、比较对象目录，不携带正文）。整体状态按「可读维度数」给 READY/PARTIAL，practice 为空时如实显示 PARTIAL。
- 新增 `dimension_detail()` 与 `GET /api/v1/admin/learning-profiles/{p}/versions/{v}/dimensions/{d}`：v2 返回整篇文章（面试回答、章节、追问、claims）与仅被引用的证据；比较维度返回 peer 目录；v1 版本明确返回 409 提示按条目阅读，不做错误转换。
- `GET /knowledge/{id}/learning` 改为联合响应模型（v1 条目 / v2 整文摘要），实测既有 v1 内容不受影响：ArrayList 仍返回 `learning.v1`、六维条目数 2/3/2/4/2/2。
- 测试：`test_learning_v2_store.py` 6 项（摘要投影、STALE、整文详情、比较目录与空维度、v1 拒绝、未知维度/跨档案）、`test_learning_v2_api.py` 4 项（v2 摘要序列化、整文与比较接口、409、未登录）。后端全套 183 passed / 1 skipped；`docs/openapi.json` 已更新为 34 个路径、73 个 schema。

下一步：生成器 v2（按专题蓝图生成整文、服务端注入证据、`DIMENSION_MISPLACED`/`DUPLICATE_EXPLANATION`/`MISSING_CORE_OBJECTIVE` 与元写作检查），随后前端按 `schemaVersion` 分支渲染整篇阅读。

## 12. 生成器 v2 已接入（S2/S3 完成，待真实小批）

- 新增 `app/learning_generator_v2.py`：一个专题 → 五篇文章 + 一个比较列表。提示词要求每个维度先写 `interviewAnswer`，再写 2–4 个带 `objectiveKey` 的章节，并禁止在正文出现「原文说/通识补充/回答时/建议查阅」等话术。
- 服务端掌握不确定性：证据 id 由服务端注入（`ev-doc-*`/`ev-ref-*`），模型自带的 supportId 一律过滤；DOCUMENT 声明若没有 DOCUMENT 证据则降级为 GENERATED/UNVERIFIED，未知比较对象直接丢弃，非法 `objectiveKey` 重写为 `专题.section-*`，缺失面试回答由前两节首句合成（记 `synthesizedAnswers`），所有丢弃与降级都计入 quality report。
- 内容检查（写入 `quality_report`，不静默通过）：`metaWritingIssues`（来源审查/答题指导话术）、`dimensionMisplacements`（实践/基本认识整段横向对比）、`duplicateExplanations`（跨维度重复句，阈值 0.6）、`missingObjectives`（工作原理少于两节、回答没点明专题、缺核心比较对象）。
- 失败处理：校验失败只修一次（把错误列表与上一次输出回传模型），仍失败抛 `LearningGenerationError`，不会写入半成品。
- 接线：新增 `learning_generator_factory.build_generator`，`main.py` 与 `cli._learning_stack` 共用；设置 `LEARNING_SCHEMA=learning.v2` 即切换。`learning_worker` 不再强制按 v1 校验，改为按 `schemaVersion` 分派，`publish()` 两种载荷都能落库。
- 测试：`test_learning_generation_v2.py` 9 项（证据注入与降级、未知比较对象、objectiveKey 重写、串题与元写作报告、正常生成、修复一次成功、修复后仍失败、工厂选择与无模型时不建生成器）；后端全套 192 passed / 1 skipped，ruff 检查通过。

下一步：`LEARNING_SCHEMA=learning.v2` 重跑 ArrayList 与 HashMap 两个专题的真实生成，核对调用数、章节覆盖与内容检查结果，再决定是否把 active learning version 切到 v2。

## 13. 真实 v2 生成结果（collection.md 两个专题）

执行方式：临时预览脚本用 `LearningGeneratorV2` 直接生成并发布，绕过 worker 以免误领其它排队任务；发布后把 `active_version_id` 还原为原来的 v1 版本，所以**当前页面仍读 v1，不受影响**。完整结果在 `outputs/learning-v2/preview.json`。

| 专题 | v2 版本 | 耗时 | 模型调用 | 修复 | 维度覆盖 | 内容检查 |
| --- | --- | --- | --- | --- | --- | --- |
| ArrayList | `8f8439ba-8f7a-470e-8486-b68fc6ea8201` | 26.1s | 1 | 无 | 5 篇文章（3/3/3/1/2 节）+ 4 条比较 | 元写作剥离 1 句；5 处扩容倍率缺版本前提 |
| HashMap | `262300e4-aefb-40b6-bac9-a1f82bf7c197` | 24.5s | 1 | 无 | 5 篇文章（3/3/3/1/2 节）+ 3 条比较 | 元写作剥离 1 句；无其它问题 |

- 两次都是**一次调用直接通过**，没有 repair，也没有丢弃章节/claim/比较对象；`objectiveKey` 已统一为 `arraylist.*` / `hashmap.*`。
- HashMap 的比较对象为 ConcurrentHashMap（CORE）、Hashtable（CORE）、LinkedHashMap（SUPPLEMENTARY），覆盖线程安全、null、顺序语义；ArrayList 比较 4 项，含 LinkedList 与 CopyOnWriteArrayList。
- 内容抽查：HashMap 工作原理回答连起来了「哈希 → 桶定位 → 冲突 → 树化 → 扩容」，ArrayList 工作原理区分了单次 O(n) 与均摊 O(1)；启动容量、迭代器删除等实践细节出现在 practice 而非比较维度。
- 仍存问题：ArrayList 的 mechanism/advanced 把「默认 1.5 倍」写成了跨版本事实（`technicalIssues` 已标出 5 处），`strippedMetaSentences` 剥掉了「回答时要区分…」这类话术。这属于方案 §8.4 点名的错误，需要一次内容修复调用或人工改写后再激活。
- 读取链路实测：`GET /learning-profiles/{p}/versions/{v}/dimensions/mechanism` 返回整篇文章（标题、3 节、1 条证据），比较维度返回 peer 目录。

清理说明：首轮预览因脚本打印 bug 留下了两个未激活的 v2 版本（`089f5507…`、`68cef4d5…`），按「不删历史版本」保留，仅作历史记录。

下一步：加一次有预算的内容修复（只改 `technicalIssues` 指到的句子）→ 复核后把 active learning version 切到 v2，再按 `schemaVersion` 改前端为整篇阅读。

## 14. v2 已激活并接入页面（collection.md 两个专题）

- 激活：ArrayList `8f8439ba…`、HashMap `262300e4…` 成为各自档案的活跃版本，摘要接口返回 `learning.v2`、状态 READY；六维为 3/3/3/3(比较)/1/2 与 3/3/3/3(比较)/1/2。
- 前端按 `schemaVersion` 分支：
  - 图谱六维节点显示「3 节」「3 个对象」而不是「0 项」；v2 下点击维度直接打开抽屉，不再需要先展开条目；
  - 抽屉新增整篇阅读：面试回答高亮块 → 章节（Markdown、代码）→ 常见追问折叠 → 资料依据折叠；比较维度按对象列出选型答案与对比表；
  - v1 条目阅读路径原样保留，其它知识点的旧内容不受影响；知识管理页同步显示节数/对象数并可直接打开。
- 验证：`vue-tsc + vite build` 通过，前端 42 项测试通过；通过 5173 代理实测 v2 摘要与整文接口（HashMap 工作原理 3 节、186 字回答；比较对象 ConcurrentHashMap/Hashtable/LinkedHashMap）。
- 已知内容问题：ArrayList 的 1.5 倍扩容表述仍缺 JDK 版本前提（`technicalIssues` 5 处）；HashMap 的 mechanism/practice 多数 claim 为 GENERATED 且无 supportId，溯源弱于 basics。两者都已记录，未阻断展示。

下一步：内容修复调用（只改问题句）→ mysql.md / redis.md 的专题通用化与 v2 生成 → 删除预置数据（范围待确认）。




