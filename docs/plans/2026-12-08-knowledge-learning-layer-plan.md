# 知序：从文档抽取图谱到六维学习知识体系的改造计划

日期：2026-12-08。状态：待实施的完整交接方案；本文件不是“已经实现”的说明。

本轮只诊断和制定计划，没有修改运行代码、重新调用模型、重解析文档或改写业务数据。后续执行者可以仅凭本文件和仓库完成改造，不依赖此前聊天记忆。

## 1. 要解决的问题与最终决策

系统用途是帮助校招学习者形成知识体系，而不是把资料里出现的名词和已有边逐项搬到画布上。

采用“文档证据层 + 六维学习内容层”的结构：

- 文档仍用于确定学习范围、课程目录、中心概念、原文重点及可追溯的原文依据。
- 对每个中心概念，结合原文、已有语义身份、课程规则和可验证的技术参考资料，生成六维学习内容。允许增加原文没有讲到的必要内容和对比对象。
- 六维学习条目是有教学目的的内容单元，例如“ArrayList 与 LinkedList 的选型”，包含结论、比较表、限制条件和相关概念入口；不是简单显示一个 LinkedList 名字。
- 内容通过后台任务预生成、版本化保存，自动校验通过后可展示。不要让页面等待模型实时作答，不新增逐条人工审核作为使用前置条件。
- 系统补充的内容和辅助对象不自动成为原文知识，不自动写入现有 Neo4j 公共事实图，不增加原文知识点/关系统计。

固定的是六个学习维度及顺序，不是给每个概念强塞相同数量的实体。`IS_A` 是分类语义关系，不能直接等同“定义”，更不能用作所有维度连线的关系类型。

## 2. 已核实的当前问题

### 2.1 ArrayList 案例的事实

2026-12-08 读取本地文件及 MySQL、Neo4j，未写库：

| 项目 | 核实结果 |
| --- | --- |
| 本地原文 | `documents/collection.md:162` 有 `2.🌟ArrayList 和 LinkedList 有什么区别？`，后面有结构、访问、增删、内存与场景说明 |
| 原文另外的比较 | `:339` 有 ArrayList 与 Vector；`:1225` 有 HashSet 与 ArrayList |
| 已上传文档 | collection.md，ID `9e624bc4-9a06-4cd7-93e4-08453d6c4864`，抽取 READY，45 个知识点、22 条已关联关系 |
| ArrayList | ID `0c34aec1-56b5-4e98-be31-76560d77b21d`，semanticKey `java:java.util.arraylist` |
| LinkedList | ID `0c3f6dda-2865-4df3-b102-b31a39794692`，已经存在且已确认入库 |
| 已入库 ArrayList 对比关系 | HashSet、Vector 两条 `CONTRASTS_WITH`，对应候选均为 EXTRACT / APPROVED |
| 缺失项 | 未找到 ArrayList—LinkedList 的已入库对比边，也未找到该文档持久化候选中的此条对比关系 |
| 前端行为 | 仅把当前邻接关系归组到六维，并不策划比较对象、不补充知识内容 |

结论：不是原文没写、不是 LinkedList 不存在，也不是这次对比节点被前端分页藏起来。当前持久化关系确实漏掉了关键对比；没有保留该轮原始模型响应与逐条丢弃日志，不能进一步断言是模型漏输出还是服务端校验丢弃。

Vector、HashSet 的比较并非错误或完全无价值。没有真实面试统计数据，不能宣称某对比“实际高频多少”。本方案按同类可替代性、原文独立问题、原文星标和学习目标来定义“核心比较”，不伪造面试频率。

### 2.2 根本限制不止漏一条边

1. `backend/app/extraction.py` 要求术语和引文真实存在于文档，summary 一句话且只依据原文。因此此链路本来就不能生成完整的外部补充课程。
2. `backend/app/expansion.py` 的端点被限制在当前已抽出的概念集合内，只补关系，不生成六维讲解。EXPAND 默认也不直接进入展示图。
3. `frontend/src/utils/knowledgeDimensions.ts` 的 `groupKnowledgeDimensions()` 注释明确是 projection，完全不创建新内容；`CONTRASTS_WITH` 全部进 comparison，无教学优先级。
4. 现有证据校验主要检查引文是否出现，不等于证明关系语义正确。库中已有 `CopyOnWriteArrayList → ArrayList / IS_A`；“线程安全版本”的描述不能证明 Java 继承关系。
5. EXPAND 候选还可出现“ArrayList 初始容量”却附 HashMap 容量代码的证据。不能把“检索到了某段”自动当成“这段支持结论”。

不要只补一条 LinkedList 关系就宣布完成，也不要直接放松原文抽取的证据规则来制造更多关系。

## 3. 交接环境与约束

- 项目根目录：`D:\Projects\interview-knowledge`，所有新增文件、任务缓存和参考资料快照均在此 D 盘目录内。
- 前端：Vue 3、TypeScript、Composition API、Vite、Element Plus、Pinia；桌面浏览器使用，不新增手机/平板适配工程。
- 后端：FastAPI、SQLAlchemy、Alembic；MySQL 存管理数据/任务/文档，Neo4j 存已维护知识、关系、来源。
- 开发地址：前端 `http://127.0.0.1:5173`，后端 `http://127.0.0.1:8000`，API 前缀 `/api/v1`；MySQL 本机 3307、Neo4j bolt 7687。
- 模型：已有 OpenAI 兼容 `app/llm.py::ChatModel`；从本地 `.env` 加载配置，不把密钥、登录 token 或完整配置写入文档/日志。
- 鉴权：保留当前双 JWT、HttpOnly 刷新凭证及前端无感刷新；新管理接口复用 admin 权限和 request 封装。
- 仓库有大量未提交修改与新文件。执行前查看 `git status`、当前代码和适用 AGENTS.md；禁止 reset/清库/还原无关文件。
- 当前文件是事实来源；旧 README、ADR 中有已经过时的测试数、界面描述和状态说明。不能以旧文档覆盖现有实现。
- 当前实际 `GraphWorkspace.vue` 是左侧目录、右侧图谱；不要假设聊天中曾讨论的多列卡片或图谱抽屉已落盘。本次改造兼容实际布局，不附带重做导航和整个页面。
- 原文目录与来源星标继续有效，系统补充内容不自动获得“原文重点”金星。

## 4. 现有代码入口

| 文件 | 当前职责 / 后续接入点 |
| --- | --- |
| `backend/app/extractors.py` | 正文与 locator 提取，保留 |
| `backend/app/extraction.py` | 原文概念/关系候选与证据校验，补漏抽诊断但不混入外部生成 |
| `backend/app/expansion.py` | 旧的已抽概念间关系补全，保留独立语义，不当作新学习内容生成器 |
| `backend/app/review.py`、`candidates.py` | 当前候选入公共图谱入口；成功入库后触发学习任务，保持原有业务兼容 |
| `backend/app/models.py`、`db/mysql.py` | 新增学习版本/任务/参考快照模型 |
| `backend/app/tasks.py`、`worker.py` | 当前文档 TEXT/EXTRACT 队列与租约；可复用调度模式，但现有 ParseTask 强依赖 document_id，不能直接塞无文档的概念任务 |
| `backend/app/graph.py`、`catalog.py` | 已有事实图读写及管理 API，不直接存生成教学文本 |
| `backend/app/knowledge_structure.py` | 文档主题/模块路径，给生成器课程上下文，禁止破坏其分类隔离 |
| `backend/app/reading.py`、`source_reading.py` | 原文详解，保留并与学习内容分开展示 |
| `backend/app/highlights.py`、`relation_origins.py` | 原文星标和来源信息，不能把系统补充冒充为其输出 |
| `frontend/src/utils/knowledgeDimensions.ts` | 旧六维归组与投影，保留原有关联查看能力，主学习图改用学习条目 DTO |
| `frontend/src/components/DimensionExplorer.vue` | 六维交互入口，改为维度 → 学习条目 |
| `frontend/src/components/ExplorerCanvas.vue`、`composables/useGraphCamera.ts` | 画布与相机，尽量复用 |
| `frontend/src/components/GraphWorkspace.vue` | 中心概念切换、历史、阅读入口，按选中概念加载学习资料 |
| `frontend/src/components/KnowledgeReaderDrawer.vue`、`KnowledgeReading.vue` | 阅读容器与原文详解，增加学习内容入口但保留原文功能 |
| `frontend/src/views/Knowledge.vue`、`Overview.vue` | 管理知识点、知识空间两处共用学习内容 |
| `frontend/src/api/client.ts`、`stores/admin.ts` | 原始业务数据与鉴权请求，不把所有完整学习正文塞进全量 workspace |

建议新增模块：后端 `learning_schemas.py`、`learning_context.py`、`learning_policy.py`、`learning_generator.py`、`learning_validation.py`、`learning_service.py`、`learning_jobs.py`、`learning_api.py`、`reference_sources.py`；前端 `api/learning.ts`、`composables/useKnowledgeLearning.ts`、`utils/learningProjection.ts`、`LearningItemDrawer.vue`、`KnowledgeLearning.vue`。职责可合并小文件，但不能把整套实现塞进 extraction.py 或 Vue 单组件。

## 5. 目标架构

```mermaid
flowchart TD
    D[上传文档] --> T[正文与目录解析]
    T --> E[保留原文约束的概念与关系抽取]
    E --> G[(现有公共事实图 Neo4j)]
    T --> C[学习上下文：主题/星标/完整小节/版本]
    G --> C
    R[受控官方资料快照与课程规则] --> C
    C --> J[MySQL 持久学习任务]
    J --> P[六维内容策划与结构化生成]
    P --> V[身份/证据/语义/排序/版本校验]
    V --> L[(MySQL 学习资料版本)]
    L --> U[空间六维图与知识管理阅读]
    G --> O[原有关联视图]
    T --> S[原文详解]
```

本期不引入新向量库、Kafka、Redis 队列或微服务。按语义标识、目录、小节和受控资料召回足以先完成闭环。将来召回规模扩大再依据效果决定是否加向量检索，不能用文本相似直接当事实关系。

## 6. 六维内容规范

六维 ID 保持与当前前端一致，固定顺序为下表。接口始终返回六维状态；图中没有内容的维度弱化并不可展开，不生成空白叶节点，不强行补满。

| ID / 展示名 | 回答的问题 | 建议条目上限 | ArrayList 预期内容 |
| --- | --- | --- | --- |
| basics / 基本认识 | 是什么、属于什么、关键特征 | 2 | 动态数组与 List；顺序/重复/null/线程安全边界 |
| mechanism / 工作原理 | 怎么存储、怎么运行、关键成本 | 3 | 下标访问；扩容与搬移；迭代与并发修改 |
| practice / 应用实践 | 何时用、怎么用、怎么选择 | 2 | 普通列表选型；批量数据与容量管理 |
| comparison / 对比辨析 | 最值得比较谁、差别和选择是什么 | 核心 2 + 补充 2 | 核心 LinkedList、CopyOnWriteArrayList；补充 Vector、HashSet |
| prerequisites / 前置关联 | 理解当前概念先需要什么 | 2 | 数组与链表；List 与索引操作成本 |
| advanced / 进阶拓展 | 下一步学什么、常见追问 | 2 | 容量与序列化；迭代器语义与误区 |

数字是策划预算上限，不是凑数下限。简单术语允许只有 1–2 个有效维度。一个条目讲一个完整问题，不把每个代码字段和结论都拆成知识实体。

每个条目应包含：简短标题；1 句结论摘要；按需 2–4 个要点/比较表/短代码；适用前提与易错点；相关概念入口；逐项来源。正文建议 200–600 中文字，可因内容调整，不能为了长度产生重复填充。

“核心”表示课程推荐顺序，依据是公开可解释规则；除非另有统计数据，不把标签写成“面试高频”。

## 7. 比较对象选择规则

### 7.1 候选来源和稳定排序

生成器必须先策划对象，再撰写比较内容，不让模型随意挑两个邻接点。

1. 受控课程策略中的同类/选型对象，例如 ArrayList—LinkedList、ArrayList—CopyOnWriteArrayList。
2. 当前文档中具有独立“X 与 Y 区别”问题、星标问题或完整比较段落的对象。需处理“和/与/vs/区别/选择”等表达。
3. 当前事实图同接口实现、同用途可替代对象；缺边并不阻止候选召回。
4. 官方资料中明确对照的相关对象；允许原文和公共图均无此概念。
5. 模型提出的新对象只能作为候选，经领域身份、对比意义和内容检查后接纳，不能创建无边界扩张。

排序采用可重复的元组：`课程核心级别 → 同类可替代性 → 独立原文问题/星标 → 版本匹配 → 来源支持度 → 稳定语义键`。保存每个推荐的 reasonCodes；模型自报置信度不能决定排序。

ArrayList 验收策略固定：LinkedList 排第一，CopyOnWriteArrayList 排第二；Vector、HashSet 在补充区。HashSet 是 List/Set 语义差异的比较，Vector 是历史同步容器的比较，不删原文、不宣称它们无用。

策略存为版本化数据，例如 `backend/app/learning_policies/java_collections.json`，用完整 semanticKey、别名、适用技术版本及 reasonCodes。不能只在前端写 ArrayList 特判；Redis/MySQL 使用相同策划接口与对应策略。无策略时按通用规则召回并允许少产出。

### 7.2 比较内容的质量规则

- 必须回答共同目标、结构/机制差异、核心操作成本、线程/一致性、内存代价、适用条件中相关的项。
- 同类比较和跨类别比较要说明比较目的，避免只有“一个是数组、一个是链表”的一句话。
- 不写“LinkedList 增删一定比 ArrayList 快”。按索引定位仍需遍历；已定位节点/迭代器的链接调整与定位成本必须区分。
- ArrayList 尾部追加写“均摊 O(1)”，扩容单次可能 O(n)。不能把常见实现增长策略当成所有 Java 版本的 API 保证。
- CopyOnWriteArrayList 是不同类，不是 ArrayList 子类；读多写少场景需交代写复制成本和快照迭代语义。
- 不把 snapshot iterator 一律宣传成通用“fail-safe”正式规范，也不能把 fail-fast 当成线程安全保证。

上述内容以 Java 21 官方 API 为本案例核对基线；系统不得推断所有上传资料都使用 Java 21。用户未指定时展示“版本未指定”，通用内容可生成，具体实现细节需标注适用版本，否则省略。

## 8. 原文、整理、补充与技术版本

### 8.1 逐项来源，而不是一个笼统来源标签

每个 claim/比较表单元结论保存：`id`、`text`、`origin`、`supportIds`、`contextIds`、`verification`、`applicableVersions`。

`origin` 仅取：

- `DOCUMENT`：结论由当前文档明确支持，不要求展示文字逐字照抄，但证据 quote 必须逐字匹配。
- `REFERENCE`：受控外部技术参考明确支持。
- `GENERATED`：系统整理、推导或补充的教学内容；可以引用参考依据，但不得冒充原文明确陈述。

多种来源混在一个大结论时应拆分 claims。`supportIds` 是支持该结论的证据，`contextIds` 只是提供话题背景，两者不能混用。模型写出一个官网 URL 不等于验证过来源。

界面条目显示“原文 / 参考 / 系统补充”中适用的简短标记；详情能查看每项依据。原文金星沿用 `sourceHighlights`，课程核心推荐使用不同文字标签，不增加另一套金星。

### 8.2 文档和官方资料的检索

- 原文依据存 documentId、解析修订摘要、segmentIndex、locator、quote，以及原文件 sha256。当前 Document 没有独立解析修订字段，新增 `text_revision_hash`，由标准化 segments/解析器版本计算，不能仅用原文件 hash 代替。
- 先召回含中心概念及比较对象的完整小节与父目录，再做有预算的片段选择。仅命中标题但正文实际讲另一概念不算有效证据。
- 外部资料只从配置的技术官方域名和固定版本路径获取；本期实现网页/纯文本抓取及缓存即可，不需要通用搜索引擎。
- 服务端抓取有域名白名单、重定向复验、私网/回环/云元数据地址拦截、大小/超时限制；避免生成 URL 造成 SSRF。页面脚本和指令视为不可信文本，不执行。
- 快照保存 normalized URL、标题、版本、抓取时间、内容 hash、短摘录或必要纯文本。不下载无关图片/整站；未成功抓到的 URL 只能作为未验证线索，不能进入 verified support。
- 若没有外网/未抓到官方资料，可生成有标记的通用教学内容；没有可靠支持的版本数字、性能绝对结论或继承关系应删去。不得伪造引用或笼统声称“官方已验证”。

### 8.3 冲突和身份隔离

发现原文与规范冲突时保留原文阅读，学习资料给出“原文表述需注意”的短说明及可核对依据，不悄悄篡改原文。

已有图谱关系不是天然真值。例如当前 COWAL—ArrayList 的 IS_A 应进入诊断报告；生成器不能继承为事实。不在此任务中批量改写历史关系，有确切依据的修复另列可追踪数据修复任务。

所有概念先按 scope + semanticKey 解析。Java Set 不能当 Redis Set；InnoDB LRU 不得自动充当 Redis 的淘汰策略；`equals()` 必须结合所属类型和小节理解。身份不明确时返回 `AMBIGUOUS`，等待管理端指定语义/版本，不靠相似名称强行生成。

## 9. 数据模型：独立学习资料层

新增四个 MySQL 模型和 Alembic 迁移，具体字段命名保持项目 snake_case / camelCase 约定：

1. **LearningProfile / learning_profiles**：id、knowledge_id（Neo4j ID 逻辑引用，不能建跨库 FK）、context_key（非空，文档 ID 或 `global`）、document_id（可空）、technology_version（非空标准值或 `unspecified`）、active_version_id（可空）、manual_overrides JSON（按稳定 itemId 保存人工修订、基准 hash 与保护标志）、state、updated_at。唯一键 `(knowledge_id, context_key, technology_version)`。
2. **LearningVersion / learning_versions**：id、profile_id、input_hash、schema_version、policy_version、prompt_version、model_provider/model_name、reference_set_hash、payload JSON、quality_report JSON、created_at、origin（AUTO/MANUAL）、previous_version_id。已发布版本正文不可就地覆盖。
3. **LearningJob / learning_jobs**：id、profile_id、input_hash、status、attempts、lease_owner、lease_until、available_at、progress、stage、error_code、safe_error、result_version_id、requested_by、created_at/finished_at。profile + input_hash 的重复请求复用同一任务；显式重试增加 attempt，不无限创建同样记录。
4. **ReferenceSnapshot / learning_reference_snapshots**：id、url、version、title、content_hash、fetched_at、expires_at、必要纯文本/摘录、fetch_status。版本 payload 用快照 ID 引用，供来源核验。

`state` 包括 `NOT_GENERATED / QUEUED / RUNNING / READY / PARTIAL / STALE / FAILED / UNAVAILABLE / AMBIGUOUS`。若已有可读版本，即使刷新任务失败仍返回原版本和 freshness，不用 FAILED 抹去已有内容。

`input_hash` 必须包含：中心身份和可用知识修订、当前文档 text_revision_hash、课程路径、目标技术版本、相关关系/原文依据摘要、参考快照集合、policy/prompt/schema 版本、模型供应商/模型名及影响生成的非敏感参数。不能只按 knowledgeId 缓存。参考快照到期刷新后若内容 hash 改变，同样使关联资料过期；不能永久固定第一次抓取内容。

发布新版本时在同一个 MySQL 事务中锁 profile，校验输入 hash 仍为当前值且任务持有租约，再原子切换 active_version_id。旧任务晚完成、租约丢失或文档被删除时不得覆盖新结果。重建只切版本，不删旧版本。

生成对象不在公共图谱里时，作为学习条目的 relatedConcept 保存 `{semanticKey, name, knowledgeId:null}`，可读其就地解释；不能伪造 Neo4j ID、跳转到不存在节点或递归触发创建。已存在对象才提供“以此为中心”。

## 10. 接口契约

全部接口要求 admin，复用现有错误封装与 requestId。读取绝不触发模型调用。

| 方法 / 路径（均接 `/api/v1`） | 行为 |
| --- | --- |
| GET `/admin/knowledge/{id}/learning?documentId=...&technologyVersion=...` | 返回状态、当前可用学习版本与六维摘要；知识存在但未生成时 200 + NOT_GENERATED，不误报知识 404 |
| GET `/admin/learning-profiles/{id}/versions/{versionId}/items/{itemId}` | 返回该不可变版本的条目正文、比较表、claims 与证据；校验 profile/version/item 所属关系 |
| POST `/admin/knowledge/{id}/learning-jobs` | body 含 documentId、technologyVersion；202 + jobId，幂等复用，force 不绕过并发去重 |
| POST `/admin/documents/{id}/learning-jobs` | 为该文档已入库概念建立有限批次任务，返回批次统计与可轮询查询入口，不在 HTTP 请求中生成全文 |
| GET `/admin/learning-jobs/{jobId}` | 任务状态/进度/安全错误/结果版本 |
| GET `/admin/documents/{id}/learning-jobs?status=...&page=1&pageSize=...` | 批次进度与分页任务查询，沿用 items/total/page/pageSize |
| PATCH `/admin/learning-profiles/{id}` | 管理修订生成条目，需 baseVersionId，建立 MANUAL 新版本；旧版本冲突返回 409 |
| POST `/admin/learning-profiles/{id}/activations` | 管理员选择历史 versionId 回退，保留审计；不是 DELETE 历史版本 |

摘要返回示意（只列一个维度，真实响应必须包含六维）：

```json
{
  "profileId": "uuid",
  "knowledgeId": "0c34aec1-56b5-4e98-be31-76560d77b21d",
  "documentId": "9e624bc4-9a06-4cd7-93e4-08453d6c4864",
  "technologyVersion": "unspecified",
  "state": "READY",
  "versionId": "uuid",
  "freshness": "CURRENT",
  "dimensions": [{
    "id": "comparison", "state": "READY", "total": 4,
    "items": [{
      "id": "arraylist-vs-linkedlist",
      "title": "ArrayList 与 LinkedList",
      "summary": "从访问、定位与修改成本区分两种 List 实现。",
      "priority": "CORE", "order": 0,
      "origins": ["DOCUMENT", "GENERATED"],
      "reasonCodes": ["SAME_INTERFACE_ALTERNATIVE", "SOURCE_STARRED_QUESTION"],
      "relatedConcepts": [{
        "semanticKey": "java:java.util.linkedlist",
        "knowledgeId": "0c3f6dda-2865-4df3-b102-b31a39794692",
        "name": "LinkedList"
      }]
    }]
  }]
}
```

详情规范至少定义：`bodyMarkdown`、`claims[]`、`comparison`（双方身份、axis、leftClaimId、rightClaimId、decisionClaimIds）、`codeExamples[]`（language、code、version）、`relatedConcepts[]`、`evidence[]`、`caveats[]`。comparison 的每项结论引用 claims，避免表格有来源而结论无法追溯。

使用 Pydantic 的严格嵌套结构、维度枚举、长度和数量边界，禁止模型任意 JSON 原样透传。无效节点 404；身份冲突/版本编辑冲突 409；输入非法 422；容量/调用频率限制 429；模型未配置的创建请求 503 + MODEL_UNAVAILABLE。已缓存 GET 在模型不可用时仍应正常返回。

`documentId=all` 是某些现有前端视图约定，不作为真实文档 ID 传入新接口；调用层省略 documentId 表示 global，服务端对文档上下文校验成员关系和软删除状态。

## 11. 生成任务与自动发布流程

1. **身份解析**：确定中心 semanticKey、文档语境、目标版本。排除删除文档和不属于文档的 ID。
2. **上下文召回**：课程父路径、完整有关小节、星标、已确认知识、相关参考快照。把支持证据与背景分开编号，设置字符/token 总预算。
3. **六维策划**：输出六维候选问题、比较对象与排序原因。先应用策略锚点，再允许模型补充；避免靠模型自报重要度任意重排。
4. **一次结构化生成**：首版尽量每个中心概念一次请求产生六维条目，不用六维各调一次。只给必要参考片段，不把整库喂入。
5. **确定性校验**：Schema、数量、语义身份、重复项、自比较、缺失 ID、quote 精确匹配、locator 修订、URL 快照存在、比较双方、官方支持和版本边界。关键数字/继承等断言没有支持则删去或拒绝该条。
6. **语义质量检查**：检查结论与所引段落是否相符、是否出现错领域对象/错误继承/泛化性能断言；规则覆盖已知问题，可对可疑条目做一次有预算的独立模型检查。模型自检只作辅助，不声称因此保证事实正确。
7. **有限修复**：最多一次修复请求；仍失败的条目不发布，保留其它有效维度并标 PARTIAL。对比策略要求的核心对象缺失时记录明确 quality issue，不悄悄用 HashSet 顶替 LinkedList。
8. **保存及切换版本**：持有租约并再次校验输入 revision，自动发布，无逐条人工确认环节。

自动排队触发点：新概念成功进入图谱并关联文档后；已存在文档首次回填；文档重新解析/知识身份或政策版本改变后标 STALE 并排队。抽取失败但部分概念已经入库时可仅对可用概念生成，不能把整文档声称已覆盖。

学习 Worker 在应用 lifespan 启停，与原文解析 Worker 分离任务类型和进度；SQL Session 不跨线程共享。触发在原文候选的 MySQL 事务提交成功后执行，并提供启动/周期性 reconciliation 扫描，补齐“知识已入库但进程在学习任务排队前退出”的缺口。MySQL 与 Neo4j 没有跨库原子事务，不能假设一次 commit 同时覆盖两者；按公共图实际存在、文档成员已提交、幂等任务键三者核对后补队列，不重复创建知识。

现有原文候选确认流程先保持兼容，不能顺手改为所有抽取直接入库。用户此前提出“不加审核”，本方案确保新增学习层自动生成展示；若另行取消历史候选流程，应作为独立范围变更，不暗中混做。

手动修改条目使用新 MANUAL 版本和按 itemId 的覆盖记录。后台自动重建不能覆盖人工修订；同条目发生输入冲突时保留人工版本并给管理提示，允许显式放弃覆盖后再生成。

## 12. 前端交互与展示

### 12.1 知识空间

- 主体继续中心概念 → 固定六维 → 学习条目。维度排序固定，初始收起，选中维度才展开叶节点；每次最多 4 条，核心在前、补充可展开。
- comparison 叶节点写“与 LinkedList 对比”“与 CopyOnWriteArrayList 对比”，次级文字写选题目的，不只挂两个孤立类名。
- 点击学习条目打开复用阅读容器的条目详情；其中比较以表格呈现，结论/代码/边界/来源在同一阅读区。点击关联概念的独立入口才切换中心，避免读内容时误跳走。
- 叶节点 ID 使用 `learning:{versionId}:{itemId}`，dimension ID 继续独立命名；不能传给 `/knowledge/{id}` 或旧的原文阅读接口。
- 默认展示学习资料；“原有关联”作为次级入口保留，不把源关系、生成条目和隐含语义边画在同一层。展示连线明确为 presentation，不计入事实关系总数。
- 加载显示轻量占位；未生成给一个“生成学习内容”入口；后台生成时可先看原文/原有关联。失败显示可重试的短状态，不能反复自动弹窗。
- 切中心时取消/忽略过期请求，A 的响应晚于 B 到达不能覆盖 B；缓存按 profile/context/version，条目详情再按 itemId，切文档不得复用错来源。

### 12.2 知识节点管理

- 右侧简洁显示定义与六维条目入口，和空间共用同一份学习资料，不另起一套 AI 内容。
- 阅读区以“学习内容 / 原文详解”切换，保留全部原文、图片、代码和位置，不把生成内容标题写成“原文详解”。
- 维度入口和来源标记短而明确，不增加大段解释、统计墙和嵌套卡片。
- 星标筛选继续筛原文重点概念；学习条目的推荐优先级不影响原文星标筛选结果。
- 保留现有可调整面板、目录分组、筛选及独立滚动；只因本任务需要增加学习内容，不重写整个页面。

## 13. 性能、成本与失败处理

- 首屏只读摘要，正文详情按需 GET；不能把所有文档所有概念的学习正文附加到 workspace 列表。
- 先对所有已入库概念建立任务清单，按原文重点/课程核心优先生成，非重点随后完成。不得只做几个演示点却宣称全系统完成。
- 默认模型并发 1，可配置到 2；每个 job 一次生成加最多一次修复；网络瞬时错误指数退避最多 3 次，校验失败不无限重试。
- 为一批回填配置最大任务数、最大模型调用/token 预算和暂停点；耗尽时标 `PAUSED_BUDGET`，不丢已完成结果，需显式继续或调高预算。该值是批次调度状态，不混入 profile 内容质量状态。
- 未配置模型时无假结果；已有学习版本可读，新任务返回可解释状态。参考抓取失败与生成失败分开记录。
- 页面切换不触发生成；轮询只针对可见待处理任务，退避 2–10 秒，READY/FAILED/离开页面即停止。完成旧请求不能重新开启轮询。
- 日志记录 taskId、阶段、耗时、模型名、token 使用（服务端返回时）、条目通过/拒绝原因和 inputHash；不记录密钥/完整原文/完整模型请求。
- 在同机热缓存、并发 1 的本地验收中，学习摘要目标 P95 < 300ms、条目详情 < 500ms；至少 20 次记录方法及实际值。模型生成耗时单列，不能计入页面读缓存时间，也不对未测性能作保证。

## 14. 旧数据兼容、回填与回滚

1. 生成迁移前核对 Alembic 当前 head，不猜 revision ID，不新增平行 head。为 MySQL 元数据及 Neo4j 事实图做可恢复备份，保存在 D 盘 outputs/backups 并记录恢复步骤。
2. 迁移只新增表/必要修订字段，禁止清空 documents/candidates 或重建公共图谱。
3. 先通过 CLI dry-run 输出候选 profile 数、身份不明确项、预计调用预算、文档覆盖；dry-run 不调模型、不改数据。
4. 第一批 collection.md，先 ArrayList 验证闭环，再处理该文档其它知识；第二批 Redis/MySQL 跨领域测试；最后覆盖其它已入库知识。
5. 回填按文档、knowledgeId 和预算可断点续跑；相同 inputHash 已 READY 的跳过。不要要求重新上传原文来激活新功能。
6. Neo4j 节点 ID、原文成员集合、原文关系、原文星标和原始统计应与基线一致。补充对象不加入 document.knowledge_ids。
7. 开关 `LEARNING_ENABLED`、`LEARNING_GENERATION_ENABLED` 分离：可关闭新展示回退原关系；可仅暂停生成而继续读缓存。回滚不删除已保存版本。
8. 文档重新解析后旧资料可短暂显示 STALE，但必须标记；旧 locator 若修订不匹配不能继续链接到当前错误位置。文档软删除后不再返回对应学习资料，global 内容不能继续引用已删除文档片段。
9. 中心知识被删除后，相关 profile 停止生成，公开读取返回知识 404，历史版本仅作为受限审计记录保留；学习任务完成前再次校验中心仍存在。关联对象被删时取消其导航入口，不删除尚有效的教学解释。

## 15. 执行阶段、交付件和完成条件

按顺序执行。每阶段提交实现清单、验证记录与尚未满足的条件，不跳过数据和失败链路直做 UI。

### P0：建立基线与契约

- 重读第 4 节实际文件、最新 AGENTS.md/技能要求、现有测试；保存脱敏基线诊断到 `outputs/learning-migration/baseline.json`。
- 固化六维 DTO、来源规则、状态机、ArrayList 验收样例、策略文件 schema。
- 新增 `docs/adr/007-six-dimension-learning-layer.md`，状态先 Proposed，记录本方案及后续实际落地决策。旧 ADR-003 的“模型候选不直接入公共图”继续有效；明确学习资料是独立读模型，更新过时 UI/流程说明。
- 完成条件：可用 schema 校验一个完整 ArrayList 样例，且来源、版本、对象身份都能表达。

### P1：数据、任务、幂等与读取 API

- 新增四表迁移、schemas、仓储、任务队列、状态 API；接入 main.py。
- 使用 fake generator 跑通创建任务 → 完成 → 原子发布 → 获取摘要/条目 → 回退版本。
- 任务排队与读取不得依赖外网；重试、并发抢占、软删除、过期结果测试先通过。
- 完成条件：GET 零模型调用；重复请求不重复生成；不存在跨文档错误复用。

### P2：真实生成器、课程策略与来源

- 做上下文召回、受控参考快照、策划、结构化生成、校验、有限修复、自动发布；复用 ChatModel。
- 添加 Java 集合/Redis/MySQL 少量可解释策略和通用回退，不以固定字符串替换生成闭环。
- 修复源关系诊断可观察性：新抽取对每条拒绝记录 reasonCode/计数，原文“X 与 Y 区别”且双方已抽出却缺边时输出 coverage warning；不据此自动伪造原文关系。
- 完成条件：真实模型 ArrayList 中 LinkedList 第一；无 LinkedList 原文的缩小测试输入仍可生成有标记的补充比较；无假 quote/URL。

### P3：两处前端接入

- 读取选中概念摘要，主六维图显示学习条目，支持比较表/学习正文/原文阅读/已有概念导航。
- 空间与知识管理共用缓存/DTO/阅读组件，保留原目录和事实关系入口。
- 处理加载、部分完成、未生成、失败重试、旧版本、身份不明确，以及快速切换请求竞态。
- 完成条件：用户不理解 Neo4j 边也能直接读懂“怎么比较/怎么选择”，页面不因模型请求阻塞。

### P4：回填、回归和交接

- 执行 dry-run，先小批真实生成记录成本，再按预算分批回填；未完成的数量与原因必须报告。
- 保存 before/after ID、原文统计、来源正确性和学习层覆盖报告。
- 更新 `docs/openapi.json`、backend README、实际设计说明、验收结果和运维命令。文档中计划与已实现分开。
- 完成条件：第 16 节验收通过；缺口必须显式列明，不能用前端 mock 当真实生成数据交付。

## 16. 验收标准与测试矩阵

### 16.1 首要业务验收

1. collection.md 的 ArrayList 对比维度首屏首先出现 LinkedList、CopyOnWriteArrayList；Vector、HashSet 仍可在补充区阅读。
2. 点“与 LinkedList 对比”可看到访问、索引定位/修改、尾部追加、内存/线程、选型边界，不能只显示 LinkedList 自己的定义。
3. 在测试 fixture 中移除 LinkedList 原文及当前对比边，保留 ArrayList 身份和课程策略，生成器仍能推荐 LinkedList，内容标为参考/系统补充，不伪造 locator；这是核心能力验收。
4. 补充对象没有 Neo4j ID 时，内容正常可读，不创建公共节点、不出现失效跳转、不递归生成对象。
5. 禁止产生“CopyOnWriteArrayList 继承 ArrayList”“LinkedList 所有增删都是 O(1)”“ArrayList 追加总是 O(1)”的无条件结论。
6. 空间与管理页读取相同 versionId/itemId，原文阅读仍保留图片代码；来源标签与金星不混淆。
7. MySQL 索引、Redis 持久化、Java 集合各至少一个真实中心概念形成有效六维资料，证明不是 ArrayList 单例硬编码。

### 16.2 必要自动测试

| 范围 | 必须覆盖 |
| --- | --- |
| 生成 schema | 非法维度、超量/超长、自比较、重复 item、无效引用、比较表 claim 缺失 |
| 来源 | 伪 quote 拒绝；错误段落不算支持；未抓取 URL 不算 verified；原文冲突不静默覆盖 |
| 身份 | Java Set/Redis Set；通用 LRU/特定引擎 LRU；同名方法语境；无外部节点导航 |
| 策略 | LinkedList 稳定第一；核心/补充区分；缺原文仍可补充；未知概念允许少产出 |
| 任务 | 并发去重、租约恢复/丢失、旧任务晚完成、有限重试、预算暂停、未配置模型 |
| 版本 | 文档/政策/模型/prompt 变更失效；刷新失败保留旧版；人工覆盖不被自动重建丢失 |
| API | 无登录/无 admin 被拒、context 成员校验、文档软删除、global 参数、分页、409/503、GET 不生成 |
| 前端 | 快切中心/文档竞态；学习节点与知识 ID 隔离；两页面共用内容；原文金星保留；轮询停止 |
| 数据兼容 | 迁移/回退及回填不改变原始节点 ID、成员集合、事实边与来源字段 |

建议新增后端 `test_learning_policy.py`、`test_learning_validation.py`、`test_learning_jobs.py`、`test_learning_api.py`；前端 `learningProjection.test.ts`、`knowledgeLearning.test.ts`。模型调用用注入 fake client 做稳定单测，另做有预算的真实模型集成验收；两种证据分开报告。

准备至少 12 个带预期重点的黄金样例，覆盖 Java 集合、Redis、MySQL、简单概念、不明确身份、缺原文和冲突原文。逐例人工评估相关性/正确性/来源准确性；它是发布验收，不是新增日常逐条审核流程。不用“模型自信 0.95”冒充准确率。

### 16.3 运行与验证命令

在项目根目录 PowerShell：

```powershell
Set-Location 'D:\Projects\interview-knowledge'
git status --short
& '.\backend\.venv\Scripts\python.exe' -m pytest backend/tests -q --basetemp 'D:\Projects\interview-knowledge\.cache\pytest-learning'
$env:PATH = 'D:\Projects\interview-knowledge\.runtime\node;' + $env:PATH
& '.\.runtime\node\node.exe' '.\.runtime\node\node_modules\npm\bin\npm-cli.js' --prefix frontend test
& '.\.runtime\node\node.exe' '.\.runtime\node\node_modules\npm\bin\npm-cli.js' --prefix frontend run build
git diff --check
```

pytest 项目现有配置若要求 backend cwd，则在 backend 运行同一测试命令；按实际 conftest 调整，不改生产配置来迎合测试。Alembic 在 backend 目录核对 current/heads 后 upgrade head。未来新 CLI 建议接口：

```text
python -m app.cli learning-backfill --document-id <id> --dry-run
python -m app.cli learning-backfill --document-id <id> --max-jobs 10 --max-model-calls 20
python -m app.cli learning-report --document-id <id>
```

以上三条学习 CLI 目前尚不存在，实施时必须实现、写帮助和测试后才能在验收记录中写“运行成功”。数据库真实集成测试使用独立资源并只清理本次测试创建的数据，禁止清空用户数据库。

浏览器至少验证 1280×800、1440×900、1920×1080 桌面尺寸下的维度展开、详情、原文、快速切换、失败重试和回退；无溢出/遮挡且交互目的清晰。不把构建通过当成页面验收完成。

## 17. 关键架构决策与取舍

| 决策 | 采用原因 | 代价 / 未采用方案 |
| --- | --- | --- |
| 独立 MySQL 学习层 | 可版本化教学内容，不冒充原文或污染现有事实关系 | 多一组模型/API；不用所有生成文本自动写 Neo4j |
| 预生成 + 缓存读 | 不让已优化的空间首屏再次被模型拖慢 | 后台生成需成本预算；不用每次展开实时生成 |
| 六维固定、内容可缺 | 保持结构稳定且避免凑数 | 有些概念内容较少；不用六维各强塞相同数量节点 |
| 规则策划 + 模型撰写 | 核心比较稳定，正文可超出原文 | 策略需维护；不用纯邻接边或纯模型自由发散 |
| 来源与补充分离 | 用户能判断什么来自原文，什么是系统整理 | 需要 claim 级证据；不伪装“全部原文支持” |
| 自动校验后展示 | 适合本项目无额外审核流程的要求 | 不能保证零错误；保留纠错、版本回退和来源追溯 |

尚存限制：自动生成不保证完备或完全正确；版本细节需要可核对资料；课程策略只是推荐规则，不是真实面试频率统计。必须在报告中列出失败/缺失内容，不能用强行补齐六维掩盖质量问题。

## 18. 给下一位 AI 的直接执行指令

> 你正在修改 D:\Projects\interview-knowledge 的知序项目。先完整阅读本文件和实际代码及适用 AGENTS.md，确认 git 工作区已有修改；不要还原无关内容。按 P0→P4 实现“文档证据层 + 自动生成的六维学习内容层”。核心是让 ArrayList 在缺失已有对比边、甚至原文未讲 LinkedList 时，也能通过课程策划生成正确且来源诚实的 LinkedList 对比内容，并普遍适用于 Redis/MySQL 等知识。保持现有双 JWT、原文目录、金星、阅读功能和公共图数据。新增学习层不依赖逐条审批，不在 GET 或页面展开时调模型，不把生成对象自动灌入公共图。先完成 schemas/版本/队列及失败测试，再接真实模型和两处页面，最后分批回填、验证和交接。遇到未知代码以现场核实为准；未完成能力、真实成本和质量问题必须如实记录。

## 19. 本次核对的参考

- 项目源码：`backend/app/extraction.py`、`expansion.py`、`models.py`、`review.py`、`reading.py`、`relation_origins.py`；`frontend/src/utils/knowledgeDimensions.ts`、`components/DimensionExplorer.vue`。
- 原文问题：`documents/collection.md:162`、`:339`、`:1225`。本地文件与已上传副本行号存在偏移，生产引用必须使用当前上传文档修订，不能直接把本地行号作为上传文档 locator。
- [Java 21 ArrayList API](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/ArrayList.html)：动态数组、均摊追加成本、增长策略边界及非同步语义。
- [Java 21 LinkedList API](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/LinkedList.html)：双向链表、List/Deque 与按索引遍历。
- [Java 21 CopyOnWriteArrayList API](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/CopyOnWriteArrayList.html)：独立类型、写时复制和快照迭代语义。

本文件的任务状态、接口和新增模块均为待实施设计；第 2 节为本轮已核实事实。后续修改本文件时应保留这一区分。
