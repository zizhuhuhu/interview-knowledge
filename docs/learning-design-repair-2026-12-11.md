# 比较对象与关联节点修复（2026-12-11）

## 方案与边界

采用“文档事实提取 + 课程规划 + 整篇讲解 + 少量关联概念”的组织方式。原文不是比较对象的唯一来源；同章共现、依赖、组成关系不能自动作为比较关系。

1. 常见面试主题配置核心比较对象和比较轴。核心对象遗漏时阻止发布，最多一次正文修复。
2. 未配置主题增加一次语义规划，要求明确共同问题、区别和比较轴；只接受备选方案、容易混淆的概念、模式实现方式。无合适对象需说明原因。
3. 五个文章维度仍是完整讲解。重要关联概念每维度最多4个，点击后展开，保留阅读整篇入口；不把章节、参数、代码步骤拆成节点。
4. 独立入口复用当前文档已有 SUBJECT 节点，不伪造实体 ID，不把教学导航写成原文事实边。文档之外的比较对象可作为比较条目，但不会自动创建公共知识实体。
5. 原始来源与系统补充继续分离；质量检查只是门槛，不是全部技术事实正确的证明。

## 本次数据修复

javathread.md 的协程、线程、单例模式、CompletableFuture、Future、弱引用、乐观锁已发布新版本，历史版本保留。

- 协程：线程、Java虚拟线程；区分平台线程与虚拟线程。
- 单例：饿汉、双重检查懒汉、静态内部类、枚举实现。
- CompletableFuture：ExecutorService.submit / Future、Spring @Async、Future，说明编排与执行资源的层次及组合。
- 弱引用：强引用、软引用，明确弱可达条件。
- 乐观锁应用：真实 CAS 节点，可跳转为中心，并沿已有层级继续学习。

此次没有全量重生成所有文档的旧版本。新生成走新策略；旧版本仍可读，策略变化会标记过期。

## 实现位置

- backend/app/learning_design.py：语义规划与候选约束。
- backend/app/learning_policies/java_interview_design.json：关键面试对照。
- backend/app/learning_generator_v2.py：生成、核心覆盖、技术条件检查、关联入口。
- backend/app/learning_links.py：文档内真实 SUBJECT 入口投影。
- frontend/src/utils/learningProjection.ts、components/DimensionExplorer.vue：整篇阅读与关联展开。
- backend/app/backfill_all_learning_nodes.py：支持无持久目录快照的文档回填，发布前检查输入，保留旧版本。

## 验证与回滚

全量后端216 passed / 1 skipped；前端45 passed；Vue类型检查与Vite构建通过。追加技术规则后的相关回归27 passed。
浏览器验证了乐观锁 → 应用实践 → CAS 展开及中心跳转。
回填记录与旧版本指针：outputs/learning-node-backfill/20261211-074213 和 20261211-081451。可用已有版本激活接口恢复 backup.json 中的 previousActiveVersionId。

## 技术依据

- https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/lang/ref/package-summary.html
- https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/CompletableFuture.html
- https://docs.spring.io/spring-framework/reference/integration/scheduling.html
