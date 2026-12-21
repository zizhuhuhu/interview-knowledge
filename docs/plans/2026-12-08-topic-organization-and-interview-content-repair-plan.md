# 知序知识体系与面试内容优化修复方案

日期：2026-12-08。状态：待实施的交接方案。本轮只核实代码、数据与资料并编写方案，没有修改运行代码或业务数据，没有重新调用生成模型。

本文可以直接交给没有项目聊天记忆的 AI 执行。目标是在已经接入的六维学习层上修复专题组织、内容碎片化、维度串题和面试表达问题，不推倒重建后端，不仅做前端节点合并。

## 1. 本次决策与替代范围

采用三个不同粒度，分别承担不同任务：

1. **原始概念粒度**：保留方法、机制、参数、共享基础等可定位、可检索的概念及其证据。
2. **学习专题粒度**：以 ArrayList、HashMap、LinkedHashMap 等核心对象组织学习，其内部细节进入专题章节，不再与核心类平级铺满目录。
3. **阅读粒度**：除对比辨析外，一个维度是一篇连贯讲解，点击维度直接打开抽屉；对比辨析按对象展开多个比较节点。

本文取代前版方案中“基本认识最多两条、工作原理最多三条等均作为叶节点展示”的设计。保留已经实现的 MySQL 学习层、后台生成、版本保存、来源追溯、公共图隔离及双 JWT。旧版计划 `2026-12-08-knowledge-learning-layer-plan.md` 可以参考，但存在冲突时按本文执行；不要把它的条目数量预算继续用作新 UI 的拆分依据。

不把全部 Map 知识强行合并成一个巨大 HashMap 节点；不删除细粒度实体；不以隐藏目录条目来冒充体系已经建立；不把旧生成正文直接拼接后当最终稿。

## 2. 已核实的现状与根因

### 2.1 核实快照

2026-12-08 只读检查当前本地 MySQL、Neo4j 和源码：

| 项目 | 当前事实 |
| --- | --- |
| 文档 | collection.md，documentId `9e624bc4-9a06-4cd7-93e4-08453d6c4864`，45 个文档知识成员、22 条关联关系 |
| HashMap 中心 | Neo4j 中未找到 name=HashMap 或 semanticKey=`java:java.util.hashmap` 的知识节点；该文档概念候选中也未找到 HashMap |
| 原文是否缺 HashMap | 不缺。`documents/collection.md:120` 有定义；`:366` 起有 HashMap 数据结构、put、hash、容量、冲突、树化、扩容等完整问题 |
| 已有细节 | 扩容机制、hash()、putVal、头插法、尾插法、初始容量、tableSizeFor、负载因子、threshold 等均已独立入库并归在 Map |
| 其他 Map 内容 | LinkedHashMap、hashCode()、equals()、哈希冲突、位运算、泊松分布等混在同一主题，语义上并不全部专属于 HashMap |
| ArrayList 中心 | knowledgeId `0c34aec1-56b5-4e98-be31-76560d77b21d`；当前 collection.md 学习版本 `2aa09838-dea9-4101-9020-ef667a839cee`，schema=`learning.v1`，prompt=`prompt.v0`，状态 READY |
| 已存内容形态 | basics 两条、mechanism 三条、practice 两条；practice 中有“常见集合类对比中的定位” |
| 已存内容语气 | 多处“原文明确”“通识补充（非原文结论）”“面试表达建议”“回答时不要……”；存在答题指导多于实际答案的问题 |

这些 ID 是本次诊断快照，后续脚本先按语义键和文档身份核实，不能硬编码为生产规则。没有保留当时原始模型响应，不能断言 HashMap 究竟在模型输出还是校验阶段丢失。

### 2.2 实际根因

1. **核心概念完整性没有通过验收**：细节抽出来了，学习主体 HashMap 却缺失。
2. **当前目录只做主题归类**：`knowledge_structure.py` 对 Redis 有显式模块策略；Java 集合仍主要沿用主题/小节，缺少“核心专题—内部章节”角色。前端 `buildKnowledgeOutline()` 把 `path.slice(1)` 合成字符串，不能自然表达更深的专题结构。
3. **学习 DTO 以 items 为中心**：`learning_schemas.py` 用六维 items 列表和条数预算；这是上限而非强制数量，但模型与投影共同把每个要点都变成了叶节点。
4. **投影无维度交互区别**：`learningProjection.ts` 对选中维度的所有 items 统一画第三层节点；`DimensionExplorer.vue::activate()` 点维度只是展开，不能直接阅读整维内容。
5. **归属校验不足**：当前 Schema 能禁止 practice 带 comparison 数据块，但禁止不了其正文仍在写横向比较；`normalise_output()` 删除错放的 comparison 块，也可能保留错放正文。
6. **正文和证据说明混在一起**：生成提示词要求来源诚实，但没有明确来源元数据与学习答案的分工。最终正文把“文档讲了什么”写给了学习者。
7. **展示存在附加问题**：`KnowledgeReaderDrawer.vue` 用普通 `<p>` 输出 bodyMarkdown，未按 Markdown 渲染；已经定义的 codeExamples 也未在该学习详情模板中展示。这会让新内容即使包含代码也不完整。
8. **未就绪时会混入旧投影**：`DimensionExplorer.vue` 的 projection 在学习版本未 READY/PARTIAL 时退回原有关联投影，即使当前标签仍是“学习内容”，容易出现标识和行为不一致。

## 3. 项目环境、约束与执行边界

- 根目录：`D:\Projects\interview-knowledge`。代码、方案、缓存、备份和验收文件都放 D 盘。
- 前端：Vue 3 / TypeScript / Composition API / Vite / Element Plus / Pinia；仅桌面浏览器。
- 后端：FastAPI / SQLAlchemy / Alembic；MySQL 管文档与学习版本、任务；Neo4j 管已维护知识实体、关系、来源。
- 前端本地 5173、后端 8000，API 前缀 `/api/v1`。模型客户端复用 `backend/app/llm.py::ChatModel`。
- 登录保留当前双 JWT 与自动刷新，新增接口继续 admin 权限，不引入新会话机制。
- 已有工作区大量修改和未跟踪文件；执行前检查适用 AGENTS.md、git 状态、现场代码和迁移 head。禁止 reset、清库、覆盖无关变更。
- 当前仅针对 collection.md 做数据修复与重新生成，先闭环再决定其它文档回填；通用代码不得只适用于 ArrayList/HashMap 名称。
- 不增加日常逐条人工审批；可以自动校验后发布，发布验收仍需要核对样例。
- 本文只授权后续实施应做什么，不代表本轮已实施。本轮不改现有方案之外的 UI 风格、导航、登录或数据库部署。

## 4. 学习目录：核心专题统领细节

### 4.1 默认目录目标

```text
Java 集合
├─ 集合框架与公共基础
│  ├─ Collection / Map / List / Set 的整体关系
│  ├─ equals 与 hashCode 契约
│  └─ 哈希与冲突处理基础
├─ List
│  ├─ ArrayList
│  ├─ LinkedList
│  └─ CopyOnWriteArrayList（存在可靠身份与内容时展示）
├─ Map
│  ├─ HashMap
│  │  ├─ 定义与数据结构
│  │  ├─ put / get 与键判断
│  │  ├─ 容量、负载因子与扩容
│  │  ├─ 碰撞、树化与退化
│  │  └─ 版本差异与线程边界
│  └─ LinkedHashMap
└─ Set
   └─ HashSet
```

这是目标组织示意，不是宣布所有父概念都已存在或要求自动创建示意图中全部实体。默认先显示专题行，选择专题即可学习，内部章节折叠或在抽屉目录呈现。不能为导航强行新增公共图中的 Collection/Map 等虚假实体；导航分组有自己的 unitId。

HashMap 下 putVal、resize 等是内部知识的定位入口，不继续按一串同级“独立课程”展示。选择内部入口直接打开 HashMap 对应维度/章节，并滚动到锚点，保留“深入该概念”的次级入口。

### 4.2 具体归属与边界

| 现有概念 | 默认学习位置 | 处理方式 |
| --- | --- | --- |
| putVal、hash() | HashMap / 工作原理 / put-get 与寻址 | 作为内部方法说明，保留实体和来源 |
| HashMap 扩容机制、initial capacity、threshold、load factor、tableSizeFor | HashMap / 工作原理 / 容量与扩容 | 一起讲清关联，不分散开设课程 |
| 头插法、尾插法 | HashMap / 进阶拓展 / 版本差异 | 按 JDK 7 / JDK 8 的具体上下文说明，不当所有链表的专属事实 |
| 树化 | HashMap / 工作原理 / 冲突与树化 | 连同触发条件讲，不能只背一个阈值 |
| LinkedHashMap | 独立专题 | 可引用 HashMap 基础，但不能被当作 HashMap 内部字段 |
| equals()、hashCode() | 公共基础主入口；HashMap 中引用其键判断含义 | 允许多专题引用，不能归为 HashMap 专有方法 |
| 哈希冲突、拉链法、开放地址法 | 公共基础主入口；HashMap 引用所用机制 | 泛化算法不因在该文档出现就改成 HashMap 专属 |
| 位运算、取模、泊松分布 | 支撑知识 | 有关章节就地解释；不必每个都作为默认核心课程 |

“属于哪个学习专题”是教学组织关系，不直接等于 Neo4j 的 PART_OF/IS_A。一个知识实体可以有一个默认学习位置和多个专题引用，不能因为多处使用而复制实体或改写其语义身份。

### 4.3 角色与识别规则

文档范围内增加教学角色：`CORE`（核心专题）、`DETAIL`（内部细节）、`SHARED`（共享基础）、`UNRESOLVED`（归属待判定）。角色是文档学习视角的元数据，不是全局 Knowledge 的永久分类。

识别顺序：显式语义键/所属类 → 独立章节及内容 → 上下文中的定义 → 已校验关系 → 模型建议。已有 `.hashmap.resize` 等键只提供强线索，不能取代证据核对；匹配 `java:java.util.hashmap.` 的命名空间边界，不能用包含“hashmap”把 LinkedHashMap/ConcurrentHashMap 一起归入。

星标不是 CORE 的充分条件：被星标的问题中的 putVal 仍可作为 HashMap 的重点章节。专题可显示“包含重点”的汇总标记，但不能伪造中心概念自己在原文被星标。重点筛选保留命中细节的祖先专题，并定位匹配章节。

不确定归属保留“其它知识”入口并报告原因，禁止为了目录整齐把所有剩余知识都塞进 HashMap。

## 5. 先修复缺失主体，再优化后续抽取

### 5.1 现有 collection.md 的修复

1. 只读生成报告：核心专题候选、现有节点匹配、证据片段、预期成员归属、冲突、需新增的中心；dry-run 不调模型、不改库。
2. HashMap 以完整 semanticKey 查重；已有则复用，没有则从当前上传副本的真实定义与独立章节建立 EXTRACT 概念修复候选，带 documentId、textRevisionHash、quote、locator、repairRunId。
3. 通过身份与证据校验后，经当前 `review.py`/图谱领域服务自动完成修复入库和文档成员关联，保留审计，不增设用户逐项确认界面。不要直接写 Cypher/SQL 绕过查重、来源、状态和审计规则。
4. 跨 MySQL/Neo4j 写入按已有幂等语义键和修复记录恢复，不能假设两库原子提交。崩溃后先核对实体和文档关联再补足，禁止创建第二个 HashMap。
5. 原有 45 个知识成员和 22 条事实关系保留；新修复主体会使知识数合理增加，不能继续声称计数“完全不变”。报告新增和复用 ID。默认不为教学分组新增事实关系。
6. 原有细节与历史学习版本不删除。按 CORE/SHARED 主体重新生成新资料版本；DETAIL 默认融入所属主体，不再逐个自动生成同规格的六维课程。

不把模型补充内容伪装成 EXTRACT。只有当前原文真实支持的缺失主体可以通过上述修复通道建立原文概念；没有原文支持的新对象沿用学习层 relatedConcept，不自动加入公共事实图。

### 5.2 新上传文档的抽取改造

在原有分块概念抽取前增加轻量“主体清单策划”，之后做跨块覆盖校验：

```text
文档解析 → 识别章节/核心主体清单 → 分块抽取概念与证据
         → 核验主体是否缺失 → 有证据地补取缺失主体
         → 规划角色/归属 → 写入原文层 → 生成专题学习内容
```

- 单块数量预算先为核心主体预留位置，辅助方法和参数不能挤掉其所属类。
- “有一组对象的内部方法/字段/机制却无该对象”触发 `MISSING_CORE_SUBJECT`；补取最多一次，失败明确标 `PARTIAL`，不能报告 READY 且没有覆盖告警。
- 抽取 prompt 允许产出角色/建议 owner，但原文实体仍须逐字证据和已有身份校验。教学 owner 只存学习组织层，不混作事实边。
- 不是每个术语都要继续入图：后续新抽取把代码临时变量、普通操作词等无独立含义的词留在正文；有复用意义的方法/机制可保留 DETAIL。本次旧数据不批量删除。
- 独立基础概念仍可 CORE/SHARED；“减少碎片”不是把所有知识都压成一个长文本。

## 6. 六维交互：五篇整文，一类比较

| 维度 | 默认交互 | 抽屉内容 | 是否展开第三层 |
| --- | --- | --- | --- |
| 基本认识 | 点击直接打开该维度 | 定义、定位、关键特征、使用边界 | 否 |
| 工作原理 | 点击直接打开该维度 | 连贯机制说明、流程、必要代码、成本解释 | 否 |
| 应用实践 | 点击直接打开该维度 | 场景、实现步骤、代码、工程约束 | 否 |
| 对比辨析 | 展开比较对象，再点击阅读 | 单个对象对比表与选型答案 | 是 |
| 前置关联 | 点击直接打开该维度 | 理解当前主体所需的最小基础，附关联入口 | 否 |
| 进阶拓展 | 点击直接打开该维度 | 版本差异、深入问题、完整追问答案 | 否 |

工作原理内部可以有 3–6 个章节，但它们是同一篇文章的目录锚点，不是画布第三层节点。复杂主题不必强行压缩成一屏，采用固定抽屉头 + 正文单区域滚动 + 轻量目录。

对比辨析继续区分核心和补充对象，保留 ArrayList—LinkedList、ArrayList—CopyOnWriteArrayList 等比较。不复制它们到应用实践来凑条数。

没有内容的维度弱化/显示简短状态，不能为了满足六维结构制造重复内容。学习资料未生成时，学习标签下显示空状态和生成入口；只有显式点“原有关联”才切到原关系投影。

## 7. 内容分工：防止维度串题与重复

| 维度 | 主责内容 | 不应承担的内容 |
| --- | --- | --- |
| basics | 是什么、特征和约束 | 展开源码流程、长篇对比 |
| mechanism | 内部表示、操作流程、成本原因 | 再讲一篇使用场景或横向比较 |
| practice | 如何用当前对象完成任务，参数与代码 | “常用集合类对比”或泛泛列其它类 |
| comparison | 共同目标、机制差异、选型边界 | 单独复述两个对象的完整教程 |
| prerequisites | 够用的前置解释及链接 | 重写完整数组、链表、概率论课程 |
| advanced | 版本/深入追问及答案 | 重复机制正文中的扩容过程 |

一个事实允许在另一维度一句话引用，但只有一个主要讲解位置。例如扩容完整过程归 mechanism；practice 可以写预估容量减少复制，不再整段复述扩容；comparison 为解释成本可以引用一句机制，不重新贴整个实现。

为每个核心事实/章节指定稳定 `conceptKey`、`objectiveKey` 和 `primaryDimensionId`，相同技术对象在不同维度的不同教学目标可以共存。去重同时看“对象 + 教学目标”，不能只因关键词“扩容”出现两次就删掉合法内容。

添加三个内容质量检查：

- `DIMENSION_MISPLACED`：正文主要回答其它维度的问题，例如应用实践大段比较 ArrayList/LinkedList。
- `DUPLICATE_EXPLANATION`：跨维度重复相同讲解且没有新教学目标。
- `MISSING_CORE_OBJECTIVE`：工作原理没有覆盖该主体必需的学习目标，例如 HashMap 只有 hash() 没有 put/get/resize 的联系。

先修正策划归属再重写正文。不能只删除 comparison JSON 字段，就当正文已经不在比较。

## 8. 面试表达：给出答案，而不是指导用户怎么回答

### 8.1 每个维度的阅读结构

1. **面试回答**：一段可直接说出口的完整答案，通常 30–60 秒；复杂主题可更长并说明层次，不机械以字数代替质量。
2. **展开理解**：有组织的解释、流程/代码和成本原因，支撑上面的答案。
3. **常见追问**：只在值得追问时出现，每项必须有实际答案，不能只有问题或“建议查阅”。
4. **资料依据**：折叠区域，保存原文/参考/系统补充及可追溯位置。

主文不写“原文说”“文档未展开”“通识补充（非原文结论）”“回答时应该先……”“注意不要编造”。这些是来源元数据或编辑指令，不是学生的面试答案。确有技术边界时直接表达条件，例如“这里的 O(1) 指均摊追加成本，发生扩容的单次操作可能是 O(n)”；不要只写一个“注意”。

来源诚实仍必须保留，但通过折叠依据、简短来源标识和 claim 追踪实现，而不是把证据审查过程塞进每一段话。未经核实的断言应删去或标为内容未完成，不用“原文没写，所以用户自己查”代替必要解释。

### 8.2 ArrayList 工作原理的期望样例

下例是内容验收样式，不要求逐字硬编码：

> ArrayList 的底层是可调整容量的数组，size 表示已存元素数量，容量表示底层数组能容纳的元素数。按下标访问时可以直接定位，所以 get 和 set 是 O(1)。尾部追加在容量足够时直接写入；容量不足时会申请更大的数组并复制原有元素，因此尾部追加是均摊 O(1)，发生扩容的单次操作可能是 O(n)。在中间插入或删除需要移动后续元素，通常是 O(n)。如果能预估数据规模，可以提前指定容量来减少扩容复制。

展开理解只需一篇文章，按“存储与 size/capacity → get/set → add/remove → 扩容 → 操作成本”讲清联系。具体增长倍率放在有明确 JDK 版本和实现依据的段落，不把常见 1.5 倍策略写成 Java API 的永久保证。

### 8.3 ArrayList 应用实践的期望样例

回答“当我们如何使用 ArrayList”而非“所有集合怎么比较”。例如：

- 承载接口返回的有序结果、按索引访问和顺序遍历。
- 批量装入已知规模的数据时预估初始容量，给出短代码和参数含义。
- 遍历删除时采用正确的迭代器/removeIf 用法，解释条件；多线程共享可变状态需同步，不能只写“读多写少所以线程安全”。

本维度可给“需要不同数据结构时查看对比辨析”的短链接，不展开 ArrayList—LinkedList 或 Map/Set 选择表。

### 8.4 技术纠错与版本边界

同时审计现有中心 summary、article、比较表和 claims，不能只重写抽屉而首页标题下继续展示旧错误：

- 已存 ArrayList—COWAL 比较 summary 有“单线程或读多写少且可接受弱一致性时用 ArrayList”的表达，可能把并发一致性与非线程安全混淆，不能原样迁移。
- 已有“负载因子介于 0 和 1”是过度限制；应区分常用取值、默认值与构造参数合法性，以目标 JDK 官方资料核对。
- JDK 7 / JDK 8 的头尾插、迁移、并发问题要分上下文；历史扩容风险不能说成当前所有版本机制。
- 树化不是只满足一个“链长超过 8”条件；初始化和扩容后的 threshold 含义需结合源码阶段，不把 tableSizeFor 一律描述为当前扩容阈值公式。
- ArrayList 的数组存储的是元素引用，不能写成所有元素对象都物理连续存放。

原文可能有过时/简化表述。保留原文阅读，学习正文用核实后的技术解释；差异在折叠依据说明，不重复渲染成“原文错了请注意”的主文。

## 9. 数据与接口设计：复用学习层，升级为 v2

### 9.1 教学组织快照

新增一个版本化文档组织快照表 `document_learning_outlines`，字段建议：id、document_id、outline_version、input_hash、text_revision_hash、policy_version、payload JSON、quality_report JSON、created_at。文档增加 active_learning_outline_id，激活时校验修订一致。不要为每个章节都新建 Neo4j 节点或数据库表。

快照 payload 中有 `units[]` 和 `memberships[]`：

- unit：稳定 unitId、parentUnitId、kind=`GROUP/SUBJECT/SECTION`、title、order、subjectKnowledgeId（GROUP 可空）、dimensionId、sectionId。
- membership：knowledgeId、role、primaryUnitId、references[]、reasonCodes、sourceEvidenceIds。每个原文成员恰有一个默认归属；允许多个引用，不重复统计。
- SECTION 的跳转目标是专题的 dimensionId/sectionId，不是新的公共知识节点 ID。

先持久化一个完整、可回滚的小型 JSON 快照，避免本期增加复杂课程管理系统。现有 `documentPaths` 可继续兼容旧管理 API，但新的递归目录不再依赖把多级路径拼成一段字符串。

学习版本的 inputHash 加入 outline hash、内容 schema、写作规则、策划策略、模型和目标技术版本；重组成员及其证据变化应使所属专题资料 STALE。不能只按中心 name/旧 prompt.v0 命中缓存。

### 9.2 learning.v2 结构

区分 `ARTICLE` 与 `COMPARISONS`，用 Pydantic 严格判别联合，而不是继续在五个维度输出多个 items 再由浏览器拼接：

```json
{
  "schemaVersion": "learning.v2",
  "knowledgeId": "中心知识ID",
  "outlineVersionId": "当前组织快照ID",
  "dimensions": [
    {
      "id": "mechanism",
      "presentation": "ARTICLE",
      "state": "READY",
      "article": {
        "id": "mechanism",
        "title": "ArrayList 的工作原理",
        "interviewAnswer": {"text": "可直接使用的完整回答", "claimIds": ["c1"]},
        "sections": [
          {
            "id": "capacity-growth",
            "objectiveKey": "arraylist.capacity-growth",
            "title": "容量与扩容",
            "bodyMarkdown": "组织后的讲解",
            "claimIds": ["c1"],
            "sourceConceptIds": ["已存在的细节知识ID"],
            "codeExamples": []
          }
        ],
        "followUps": [],
        "relatedConcepts": [],
        "claims": []
      }
    },
    {
      "id": "comparison",
      "presentation": "COMPARISONS",
      "state": "READY",
      "items": ["保持结构化对象的比较条目，此处仅为结构示意"]
    }
  ]
}
```

以上只示意两个维度；真实响应仍为六维固定顺序，claims 需真实定义并闭合引用。比较条目保留现有 peer、rows、decisionClaimIds，并增加实际 interviewAnswer；每个比较按对象组织，不丢已有核心/补充优先级。

五个 ARTICLE 维度不允许 items，多比较维度不允许同时再放一篇内容重复的总文章。section/claim ID 使用版本内命名空间并保持稳定语义，不让旧 itemId 与新 dimensionId 混用。未知 schema 返回明确不支持，不按 v1 强行解析。

### 9.3 API 变更

复用当前 `/api/v1/admin`：

| 接口 | 行为 |
| --- | --- |
| GET `/documents/{id}/learning-outline` | 返回当前组织版本、递归专题摘要、归属与覆盖状态；不调用模型 |
| GET `/knowledge/{id}/learning?documentId=...` | 摘要含 schemaVersion、outlineVersionId、维度 presentation、标题、状态、章节数；不携带所有正文 |
| GET `/learning-profiles/{id}/versions/{versionId}/dimensions/{dimensionId}` | 返回整维 ARTICLE、claims 与 evidence；在比较维度仅返回可比较对象目录，不返回几个文章的拼接 |
| GET `/learning-profiles/{id}/versions/{versionId}/items/{itemId}` | 保持比较条目阅读；旧 v1 条目仍可历史读取 |
| POST `/documents/{id}/learning-jobs` | 增加 scope=`SUBJECTS`，按当前组织快照调度 CORE/必要 SHARED，不再默认所有 DETAIL 都生成完整课程 |

生成/修复 CLI 沿用现有 cli.py，先核对已经实现的参数再扩展；文档组织与核心修复命令见第 12 节。新接口仍要求 admin，校验文档成员、版本归属、软删除、活跃版本和 schema。学习组织虚拟 ID 不得传入 Knowledge CRUD。

### 9.4 v1 兼容与人工修订

- 保留 v1 历史 payload 和读取 schema，新增 v2 模型与按 schemaVersion 分派，不能直接把 `SCHEMA_VERSION` 改成 v2 后用它读取所有旧 JSON。
- 新生成写 v2。切换期间可显示 v1 原有内容，但明确标旧版本；不能为五维继续生成第三层叶节点。临时合并展示不视为最终内容验收通过。
- 完整新版生成和质量校验通过后才切 active_version；失败仍能读旧版。旧异步任务、旧 outline hash、丢租约结果不能覆盖新版。
- 人工修订按 dimensionId/sectionId/itemId 显式迁移；无法自动对应的 override 保留并报告冲突，不丢失或生搬硬套到另一段。
- 新 HashMap 主体的学习资料由其成员集合与原文共同生成，不应只用新增的一句话定义作上下文。

## 10. 生成链路与质量校验

### 10.1 策划与上下文

建立一份专题 `LearningBlueprint`：主体身份、版本上下文、所属课程、成员/共享引用、六维目标、章节顺序、核心比较对象和关键事实位置。

例如 HashMap mechanism 覆盖：数据结构 → hash/定位 → put 与键判断 → get → 容量与 resize → 冲突与树化。头尾插的历史差异进入 advanced，通用 equals/hashCode 契约由 prerequisites 引用。不要把这些安排写成一组同级新实体。

现有 `learning_context.py` 只取前若干命中、小节和引文，且 peer 名称会参与召回，可能挤掉主体后面的关键章节。改为：按 blueprint 的学习目标召回所属主体及成员证据；基础/机制/实践分别有覆盖预算；比较对象资料主要供 comparison 使用。不按整文档出现顺序取前 3 个段落当“完整上下文”。

对有关小节取完整或有边界的段落，按版本/目标组织；超预算时按目标压缩并报告未覆盖目标，不能截一半流程仍标已覆盖。保留所有证据精确定位与来源，不向模型虚构 quote。

### 10.2 生成步骤

1. 创建/读取组织快照与 blueprint，解决身份和核心主体缺失。
2. 以专题为单位撰写六维，其中五维为完整 article，比较按对象条目。
3. 先给实际 interviewAnswer，再给解释，来源标记放结构化数据。
4. Schema、引用闭合、版本、必要目标覆盖、维度职责和重复检查。
5. 已知技术误区用规则+官方快照核查；可疑内容最多一次独立修复调用。
6. 有效维度可 PARTIAL 发布，关键专题/机制缺失需显式质量问题，不能只凭 JSON 合法就 READY。
7. 持有租约、再次校验 outline/inputHash 与主体存在后，原子激活新版本。

小专题优先每专题一次生成加最多一次修复；复杂专题可按 blueprint 有界分段生成，再做一次有预算的全稿去重/衔接校验。所有请求总预算显式配置；不固定所有主题都必须一次模型调用，也不按每个 putVal 等细节各发六次请求。

质量报告至少记录：missingCoreSubjects、unresolvedMemberships、covered/missingObjectives、dimensionMisplacements、duplicateExplanations、metaWritingIssues、technicalIssues、droppedClaims、modelCalls 与版本信息。技术问题和写作问题分开，不能把“来源真实”当成“解释正确”。

## 11. 前端实施细节

- `learningProjection.ts`：仅 comparison 在 active 时画第三层；其它五维只画中心与维度，不显示“3 项”拆分计数或分页控件。
- `DimensionExplorer.vue`：ARTICLE 激活发 `open-dimension`；COMPARISONS 激活切展开状态；点击已打开维度恢复/聚焦同一抽屉。五维无多余“先展开再点条目”的步骤。
- `GraphWorkspace.vue`：统一 readerTarget 判别联合，区分 SOURCE / DIMENSION / COMPARISON；不能拿 dimensionId 当知识 ID 或 itemId 调接口。
- `KnowledgeReaderDrawer.vue`：复用单个抽屉，固定标题“HashMap · 工作原理”，内容为面试回答/展开理解/追问/折叠依据。切维度更新同一抽屉，不层层叠加新抽屉。
- 学习正文用现有 `KnowledgeProse`/安全 Markdown 组件，显示 codeExamples 和必要表格，禁止模型 HTML 直插；claims 来源保持在折叠区，避免正文和“结论与依据”重复逐条输出同一段。
- 轻量章节目录点击滚动到 sectionId；从目录搜“负载因子”进入 HashMap 后打开 mechanism 的相应锚点。展开阅读不阻塞图谱交互，关闭后保留中心、缩放、筛选和滚动位置。
- `KnowledgeOutlineBranch.vue`/`KnowledgeDirectory.vue` 改用真实递归 unit，不再把多级 path 拼成一条；五个目录分组不会变成五个只有说明文字的空壳。
- 空间和知识管理默认都是专题学习；管理页提供“全部概念”次级入口供独立维护旧细节，原有 CRUD 与来源修订保留。
- 查询命中 DETAIL/SHARED 时，返回所属专题和章节路径，允许查看原子概念；不能在默认搜索结果重新把所有细节摊成平级课程。
- 快速切主体/维度使用 AbortController 或序列号隔离旧响应；关闭抽屉后请求不能重新打开它；新版本使旧摘要/条目缓存失效。GET 始终只读缓存，不现场调用模型。

## 12. 实施阶段与代码入口

按顺序实施，所有阶段仅针对 collection.md 写数据。其它文档只做不会修改数据的通用回归。

| 阶段 | 主要文件/交付物 | 完成条件 |
| --- | --- | --- |
| S0 基线与合同 | 新诊断报告、v2 schemas、目录样例、黄金文章 | 记录 HashMap 缺失、原成员 ID/关系、v1 资料、人工修订；明确本文取代的 v1 规则 |
| S1 主体修复与组织 | `extraction.py`、`knowledge_structure.py`、新增 `learning_outline.py` / `learning_outline_policy.py`、版本策略 JSON、`models.py`/迁移、`cli.py` | HashMap 有证据地幂等补入；Map 默认专题化；原 45 成员全部可追溯，无错吞共享知识 |
| S2 内容合同与生成 | `learning_schemas.py`、`learning_context.py`、`learning_generator.py`、`learning_policy.py`、新增 `learning_content_validation.py` | v2 五维整文/比较多项；生成真实面试答案，检查串题/重复/技术错；v1 可继续读取 |
| S3 存储与 API | `learning_store.py`、`learning_worker.py`、`learning_api.py`、`reference_sources.py`、`main.py` | 新旧 schema 分派、维度详情、outline/hash 失效、原子发布、失败回退、权限正确 |
| S4 前端 | `api/learning.ts`、`useKnowledgeLearning.ts`、`learningProjection.ts`、`DimensionExplorer.vue`、`GraphWorkspace.vue`、`KnowledgeReaderDrawer.vue`、目录与 Knowledge/Overview | 点工作原理一步读整篇；仅对比多节点；搜索细节定位专题章节；两页面共用内容 |
| S5 小批重生成与验收 | ArrayList、HashMap、LinkedHashMap/HashSet 等 collection 专题，覆盖及成本报告 | 先核验 ArrayList/HashMap，再回填其余主体；未完成明确报告，不删历史版本 |

预期 CLI 设计（当前不保证存在，执行者需实现参数/帮助/测试后使用）：

```text
python -m app.cli learning-outline --document-id <id> --dry-run
python -m app.cli repair-core-subjects --document-id <id> --apply
python -m app.cli learning-outline --document-id <id> --apply
python -m app.cli learning-backfill --document-id <id> --scope subjects --schema learning.v2 --max-model-calls <预算>
python -m app.cli learning-report --document-id <id>
```

新增迁移前核对 `alembic current`、`heads`；不要改已经执行的 `b7d1e4f90c26_learning_layer.py` 来偷渡结构变更。新 ADR 建议 `docs/adr/008-subject-outline-and-dimension-articles.md`，说明本文对 ADR-007 的粒度修正；同时把 ADR-007 仍称“尚未接入生成页面”的过期状态改成实际核验结果，不只改新文档。

## 13. 回填、安全与回滚

1. D 盘保存 MySQL 元数据、Neo4j 及学习版本的可恢复备份/导出，记录恢复命令；不依赖截图作备份。
2. dry-run 输出每个概念旧位置、新角色、默认专题、证据、冲突、新增核心清单；所有原成员都必须有落点，统计按唯一 knowledgeId，引用不重复计数。
3. 主体修复后记录新增知识和来源关联；只修复计划明确、证据可靠的主体，不顺手批量“纠正”所有公共事实边。
4. 新组织快照先作为待激活版本供后台生成 v2 资料。核心专题资料与新快照匹配且必要目标通过后，在一个 MySQL 事务中切换文档 active outline 与对应学习资料指针；生成失败保留旧组织和旧资料。尚未完成的非核心专题明确显示未生成，不误接到另一个 outline 的章节。读取按 outlineVersionId 校验，避免目录已经更新、正文仍定位旧章节。
5. 保留原始知识、来源、星标和关系以及旧学习版本。目录变化不等于原文知识减少，报表分开列专题数与原始概念数。
6. 人工修订冲突进入报告，不丢弃；遇到歧义不要为了全自动完成强行归类。
7. 用展示开关回退 v1/原有关联或激活旧 outline/learning version；关闭生成不影响缓存阅读和原文预览。
8. 新 HashMap 中心已被使用时不靠删节点回滚。优先回退组织/学习版本；如需撤销核心修复，必须按 repairRunId 核查引用后另行处理，不能误删复用节点。

## 14. 必须通过的验收

### 14.1 用户体验与内容成果

1. Map 默认能看到 HashMap、LinkedHashMap 等核心专题；扩容、putVal、负载因子不再作为同级独立课程平铺。
2. 搜“putVal/负载因子”能找到 HashMap 的对应章节，原始概念仍可独立管理，不能因隐藏而搜不到。
3. equals/hashCode、通用哈希冲突等有共享入口和专题引用；LinkedHashMap 不被并为 HashMap 内部方法。
4. 点击 ArrayList 的基本认识/工作原理/应用实践一步打开整维抽屉，没有第二次挑三个条目的步骤，也没有画布右侧三片叶节点。
5. 对比辨析仍可展开多个对象，LinkedList / CopyOnWriteArrayList 的核心位置保留。
6. 应用实践有真实使用场景、可运行短代码和适用条件，不再出现“常见集合类对比中的定位”这种整段比较文章。
7. 主文是完整答案，不含来源审查话术与答题指导替代正文；资料依据折叠且可查，原文详解仍能读全部内容。
8. HashMap 工作原理能连贯解释结构、put/get、键判断、扩容及冲突处理的联系。不能只因标题齐全就判覆盖通过。
9. 源 summary、学习答案、比较表没有相互矛盾的线程安全/复杂度/版本结论；至少排除第 8.4 节列出的已知错误。
10. 切中心、维度、文档和关闭阅读不会显示上一次对象的内容；关闭抽屉后浏览位置保留。

### 14.2 必要测试

| 测试类 | 覆盖内容 |
| --- | --- |
| 核心修复 | 缺主体检测；证据真实；补入幂等；跨库中断恢复；并发语义键去重；没有证据不补原文主体 |
| 组织结构 | 原 45 成员无丢失；单一默认归属/多引用不重复计数；LinkedHashMap 独立；equals/hashCode 共享；命名空间边界；星标祖先保留 |
| v2 Schema | 固定六维；ARTICLE 与 COMPARISONS 类型互斥；章节/claims 引用闭合；比较行引用；未知 schema；v1 历史读兼容 |
| 内容策划 | ArrayList/HashMap 必需目标覆盖；应用实践不得长篇比较；去重不误删合法引用；没有内容不凑数 |
| 技术质量 | 不把 ArrayList 当线程安全弱一致性容器；均摊/单次复杂度；负载因子与阈值语境；JDK7/8 隔离；正文不把引用对象当全部物理连续 |
| 版本与任务 | outline 变更失效；旧任务不能晚覆盖；人工修订保留；生成失败保留旧版；预算可停；GET 无模型调用 |
| 前端 | 五维点击直接阅读、仅比较叶节点、搜索章节锚点、代码 Markdown、抽屉单实例、竞态/关闭、空状态不伪装原关联 |
| 权限与删除 | 非 admin/未登录；版本和文档不匹配；软删除不泄露；虚拟 unitId 不能进入知识 CRUD |

针对上述逻辑编写有意义的 pytest/前端单测，不能只测试字段值等于实现常量。模型用 fake client 做稳定测试；真实生成结果另做小批验收，报告模型名、inputHash、调用数、样例覆盖、质量问题，不用“所有 Schema 通过”冒充内容正确。

### 14.3 命令与人工核验

项目根目录下 Node：`.runtime/node/node.exe`；npm：`.runtime/node/node_modules/npm/bin/npm-cli.js`；Python：`backend/.venv/Scripts/python.exe`。

在 backend 目录执行 pytest 全套并指定 D 盘临时目录；按实际 pyproject/conftest 配置执行。前端运行 `--prefix frontend test`、`--prefix frontend run build`，再 `git diff --check`。已有 Neo4j 集成测试仅清理本次生成的独立测试资源，不清用户库。

浏览器核验 1280×800、1440×900、1920×1080 桌面尺寸，检查目录、六维点击、文章代码、对比、来源折叠、原文和切换状态。性能测摘要/整维详情缓存读，页面阅读不计入模型生成耗时；摘要保持轻量，不能把所有专题正文放进首屏全量 workspace。

最终交接报告写清：新增哪些主体、保留多少原成员、生成多少 v2 专题、哪些还失败/未生成、实际模型调用与验证范围。未完成不要标成“全部修复”。

## 15. 决策取舍与风险

| 选择 | 理由 | 代价/边界 |
| --- | --- | --- |
| 保留细节实体但以专题学习 | 兼顾精确检索与整体理解 | 需要维护角色和引用，而不是删节点一了百了 |
| 五维整文、比较多项 | 减少点击碎片，保留比较对象的自然差异 | 大专题需章节锚点，不能无限长或只堆拼接文字 |
| 原文证据留在折叠区 | 正文可直接用于面试，同时保留追溯 | 需 claim 关联完整，不能只留下无法核对的出处标签 |
| v2 新合同而非前端拼 v1 | 防止重复/串题，明确阅读对象 | 需要新旧 schema 兼容和小批重生成成本 |
| 有证据地修复 HashMap | 解决缺主体根因，而不是只改目录标题 | 会新增合理实体，必须审计并保证幂等 |

不能保证一次模型生成消除所有错误。专题归属、技术事实和面试表达要分别验收；机构式表达更流畅不代表更准确。也不能为追求“面试表达”删掉必要的版本前提和性能条件。

## 16. 给下一位 AI 的直接任务指令

> 在 D:\Projects\interview-knowledge 执行本文件的 S0→S5，先读现场代码、适用 AGENTS.md 与 git 状态，不覆盖已有工作。当前系统已经有 learning.v1、四表学习层、真实生成器与页面，不要从零再建一套。先核实并有证据地修复缺失的 HashMap 主体，建立文档范围的 CORE/DETAIL/SHARED 角色和专题组织；保留原 45 个细节成员和原始证据，LinkedHashMap 不能吞并，equals/hashCode 等保持共享。将学习合同升级为 v2：五维点击直读整篇文章，只有对比辨析展开多个对象；正文提供可直接口述的面试答案、连贯解释和实际追问答案，来源审查说明移至折叠依据。修复应用实践的比较串题、跨维度重复、技术错误和 Markdown/代码展示。新旧版本兼容、任务幂等、身份/文档隔离、无感登录和原文功能必须保留。只对 collection.md 做数据修复和有预算的 v2 回填；先跑 ArrayList/HashMap 验收，再推广其它核心专题。按本文矩阵测试并实际浏览器验证，最后交付已完成/未完成、数据增量、模型成本、回滚方式和文档，不将计划或 mock 写成已经实现。

## 17. 核对依据

- 本地真实代码与数据，见第 2 节；源码现状优先于旧 ADR 中已经过期的进度描述。
- 原文 `documents/collection.md`；本地行号与上传副本可能偏移，修复证据必须从当前 Document.segments 获取，不能把本地行号假装为线上 locator。
- [Java 21 HashMap API](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/HashMap.html)：容量/负载因子、操作前提、非同步与 null 等边界。
- [Java 21 ArrayList API](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/ArrayList.html)：数组实现、均摊追加、增长策略边界及非同步语义。
- [Java 21 LinkedHashMap API](https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/LinkedHashMap.html)：独立实现语义、维护顺序及与 HashMap 的联系。

上述 API 是本轮核对参考，不代表当前文档所有历史源码都属于 Java 21。涉及 JDK 7/8 迁移与阈值时，执行者须取得对应版本源码快照并记录出处，不能拿新版 API 文档代替历史实现证据。
