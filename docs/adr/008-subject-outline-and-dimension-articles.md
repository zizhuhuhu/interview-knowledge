# ADR-008 核心专题与维度整文

状态：已在 collection.md 落地并验收（2026-12-10）。两页面已接入组织快照与 learning.v2；下文进度片段保留为历史记录。实际交付与边界见 [验收记录](../learning-completion-2026-12-10.md)。

日期：2026-12-08。依据：[专题组织与面试内容修复方案](../plans/2026-12-08-topic-organization-and-interview-content-repair-plan.md)：本文修正 ADR-007 的条目粒度，不推翻其证据与版本原则。

## 背景

ADR-007 把每个维度实现为「若干学习条目」，实际生成时每个教学要点都变成一个叶节点：ArrayList 的 elementData、扩容机制、HashMap 的 putVal/负载因子/树化 与核心类平级铺开，目录看不出「谁是谁的细节」。同一份内容还被拆成五个维度的独立条目，正文之间重复，应用实践里出现整段集合对比。

已核实的两个事实（`collection.md`）：HashMap 的 10 个内部细节在库里、中心概念缺失；原文为 HashMap 写了 17 个独立章节，说明这些细节本应属于同一个专题。

## 决定

采用三种粒度，各自只负责一件事：

1. **原始概念粒度**：方法、机制、参数等可定位知识继续保留为独立实体与证据，可检索、可维护，不再被迫充当课程节点。
2. **学习专题粒度**：以核心对象（ArrayList、HashMap、LinkedHashMap…）组织教学。内部细节成为该专题的章节，不再与专题平级。
3. **阅读粒度**：五个维度各是一篇可整篇阅读的文章；只有对比辨析按比较对象展开多个条目。

对应实现：

- `document_learning_outlines` 版本化 JSON 快照保存 `units[]`（GROUP/SUBJECT/SECTION）与 `memberships[]`，每个文档成员恰有一个默认归属；章节不写入 Neo4j。
- 教学角色 `CORE/DETAIL/SHARED/UNRESOLVED` 是文档学习视角的元数据，不改变知识实体的全局语义身份；`LinkedHashMap` 不会因名字含 HashMap 被并入 HashMap 命名空间。
- 缺失主体只允许用原文逐字证据补入（`repair-core-subjects`），不允许为了目录整齐伪造实体。
- `learning.v2` 用判别联合区分 `ARTICLE` 与 `COMPARISONS`：文章包含 `interviewAnswer`、有稳定 `objectiveKey` 的章节、`followUps`、`claims` 与 `relatedConcepts`；比较维度保留 peer/rows/decisionClaimIds 与实际可说的答案。
- 正文直接给出可口述的面试答案与解释；来源审查话术不写进正文，依据放在折叠区，通过 claim 追踪。
- v1 载荷继续可读；按 `schemaVersion` 分派，未知版本明确拒绝，不把旧 JSON 强行当作新结构。

## 后果

- 目录与阅读不再是「每个要点一门课」，点击维度一步读到整篇；对比仍保留对象差异。
- 需要维护角色、归属与快照版本；文本修订变化后必须重新规划，激活时校验修订哈希。
- 生成成本按专题计价而不是按细节条数计价；复杂专题允许章节锚点，但不能只堆拼接文字。
- 仍不能保证一次生成没有技术错误；技术事实、归属与表达分别验收，质量问题写入 `quality_report`。

## 未采用

- 不把全部 Map 知识合并成一个巨大 HashMap 节点，也不删除细粒度实体。
- 不通过隐藏目录条目冒充体系已建立。
- 不为每个章节新建图节点或新建课程管理系统。
- 不在本期把 v1 载荷就地改写成 v2；旧版本原样保留供回读。
