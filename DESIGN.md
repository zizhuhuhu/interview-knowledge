# 知序 · 知识工作室

## 场景与设计方向

管理 Java 后端校招知识库，主要任务为导入文档、查看解析结果、维护知识与关系。
面向管理员，桌面优先，同时支持手机。

关键词：简洁、直观、精确、轻盈。视觉核心：内容、关联、秩序。
采用白色编辑工作室方向；科技感来自实际知识节点、贝塞尔连线和交互反馈。
参考 Neo4j Bloom 的节点与检查器联动，以及 Graph Builder 的文档结果浏览。
用户明确要求结构重构，本版本替换上一版侧栏、统计卡片与说明区域。

## 页面结构

| 页面 | 核心结构 | 主要操作 |
| --- | --- | --- |
| 知识空间 | 可选节点的图谱画布 + 定义检查器 + 最近文档 | 添加文档 |
| 文档 | 文件目录 + 解析结果与候选审阅检查器 | 添加文档 |
| 添加文档 | 文件选择后显示名称，更多属性折叠 | 选择文件 |
| 知识 | 分类目录 + 条目列表 + 定义/关联/来源检查器 | 新建知识 |
| 关系 | 端点与方向连线目录 + 关系检查器 | 新建关系 |
| 来源 | 两列资料目录，支持编辑及原文访问 | 登记来源 |
| 系统 | 三项连接状态 + 工作空间配置 | 检查连接 |

- 无页面副标题、无教学流程、无全局说明条。
- 已接入真实服务：导航显示当前管理员，提供退出入口。未登录时仅展示登录表单。
- 列表只显示识别和选择所需的字段；详细信息按选择或展开呈现。
- 手机上目录和检查器互换，具有返回操作和键盘焦点恢复。
- 管理数据来自 MySQL/Neo4j；浏览器旧示例不导入。保留表单校验与文档到图谱的产品流程。
- 文档上传支持 PDF、Word、PPT、Excel、纯文本、Markdown、CSV、JSON、HTML、XML、RTF 等十三类格式。
- 正文就绪后由模型产出知识候选，候选带原文位置与逐字引文，确认前不等于知识入库。

## 字体、颜色与尺度

正文 IBM Plex Sans；数字与标识 IBM Plex Mono；中文微软雅黑。
已有本地字体包，IBM 字体 OFL。基准 14px，字阶比例约 1.2。
六级字阶：12 / 14 / 17 / 20 / 24 / 29px，正文行高 1.6，定义 1.9。

白色表面、冷灰画布、墨色文字、青色主操作。蓝色辅助区分公共基础节点。
状态色带中文标签，不能仅靠颜色区分。
关键对比沿用已测配色：正文/白底 12.95:1、次级字/冷灰 5.02:1、青色/浅青 4.60:1、白字/青色 5.07:1。
颜色集中为 OKLCH 语义变量，保留十六进制后备值。代码 token 表见本文末尾。

4px 间距基准，间距使用 4 / 8 / 12 / 16 / 20 / 24 / 32 / 40 / 48px。
圆角为 4px、8px，圆形仅用于节点标记。边界负责结构；本版本不使用表面投影。
不使用渐变、玻璃、发光、装饰网格、虚构增长或自动播放的活动信号。

## 组件与动效

- 一个页面一个主操作；实心青色主按钮，边界次按钮，文字链接。
- 图谱按主题分组：每个主题占一块区域，区域面积随该组知识点数量分配，组内单独做力导向布局；区域标题显示主题名与数量。
- 跨主题的连线是噪声的主要来源，默认不画，选中节点后才显示它与外组的连线（虚线）。
- 没有任何关系的节点单独排在下方区域并标注「未关联知识点」，不与连线网络混在一起；同一对节点之间的多条关系只画一条线。
- 缩放作用于 SVG 分组而不是 CSS 变换，放大后节点与文字仍是矢量，不会糊。
- 选择节点高亮其边界与关联连线，并弱化无关节点，便于从核心向外查看。
- 新视图 180ms 透明度/8px 位移，退出 120ms 淡出，不拖延筛选或输入。
- 按压 scale=.96，150ms ease-out；禁用按钮不缩放。
- 上传线稿在悬停时轻移 6px，提示可交互区域，无连续漂浮。
- 移动偏好下禁用位移/缩放，保留透明度切换。
- 悬停规则只用于 hover-capable pointers，抽屉和弹窗限制滚动链。
- 图标 Lucide，统一 1.7px 描边、currentColor。装饰图标对辅助技术隐藏。
- 深色模式不在本次范围内；不增加主题切换。

## 知识候选审阅

候选是模型输出到公共图谱之间唯一的缓冲，界面必须让"依据"先于"结论"出现。

- 候选只出现在文档检查器内，不进入知识页目录；未确认的条目在列表中以"候选就绪"标注。
- 每条候选依次呈现：名称与类型标记（新建 / 已有节点）、一句话定义、原文位置与逐字引文、确认与驳回。
- 关系候选额外显示 from → to 与类型，端点未确认时由后端返回需补全的端点名称。
- 批量确认是独立操作，勾选"确认后直接入库"才写入已入库状态，默认写入未入库。
- 抽取状态用文字与标签表达：未抽取、排队中、识别中、候选就绪、失败、未配置模型，不只靠颜色。
- 知识点按重要度排序，≥0.75 标为「核心」，其余显示两位小数分值，避免上百个条目等权呈现。
- 确认即入库：审核与发布是同一个动作，界面不提供额外的入库开关；未确认的候选不进入知识目录。
- 检查器先放待确认候选，已确认内容折叠成一行摘要并给出"在知识页查看全部"，避免长列表把候选压到页面下方。
- 文档与关系页采用窄目录 + 宽检查器两列布局；窄屏切换为单列，选择条目后显示检查器。
- 原文关系与语义扩展分开成组：扩展组前置一句"由模型依据概念定义推断，不是原文逐字陈述"，条目显示类型与层级（1 层/2 层/补充），批量确认不包含它们。
- 抽取进行中显示进度与"第 N/M 块"，不提前展示未完成的结论。
- 处理范围不足全文时，候选区顶部用警示条写明"共 X 段，本次处理前 Y 段"并给出可调参数。
- 未配置模型时说明缺哪个配置项，而不是显示空列表；失败时给出原因与"重新抽取"。

## 实现与边界

Vue 3 Composition API + TypeScript + Element Plus，不引入新的动效或组件库。
App 管导航与全局搜索，GraphWorkspace 管图谱选择，DocumentInspector 管结果呈现，useInspectorNavigation 管小屏焦点切换；各页面管筛选与编辑状态。

项目文件与测试夹具均在 D 盘。重构前的界面快照已清理，历史版本由 Git 仓库保存。

## 验证记录

2026-12-02：已检查七个页面，375px 无页面横向溢出。桌面检查图谱、目录、来源和上传阶段。
已验证节点选择、知识分类及编辑打开/取消、失败文档切换、文件选择/自动名称/移除、全局搜索、手机检查器返回及焦点恢复。
浏览器检查无脚本警告或错误。关键表单继续使用既有校验。
尚未执行读屏软件审计、系统级 reduced-motion 偏好切换及 DevTools 动画 10% 慢速回放；不声明完整无障碍合规。

2026-12-02（多格式与候选审阅）：上传页格式提示与文档检查器的候选面板已通过类型检查与生产构建。接口侧用独立库加本地模型桩完成端到端验证：上传 Markdown → 正文 3 段 → 模型给 3 概念 2 关系 → 仅 2 概念 1 关系通过证据校验 → 确认后写入图谱并清理。本轮未做浏览器视觉回归与 375px 复检，候选面板密度与长引文换行仍需在浏览器中确认。

2026-12-02（长文档分块）：用真实模型与真实 18.4 万字 MySQL 资料验证，正文 2268 段分 8 块，97 秒处理完全部段落，产出 188 个知识、109 个关系，41 个知识在多个块命中并合并证据；中途失败一次（输出被截断）时保留已完成块的结果。候选面板的进度条与范围警示条只经过构建校验，未做浏览器目视确认。

2026-12-02（重要度与跨块关联）：同一篇资料重跑，概念数不变（186），关系由 98 增至 140，孤立概念由 68 降为 44（36% → 23%），平均度数 1.05 → 3.01；102 个概念达到核心阈值，重要度中位数 0.75，核心项为 MVCC、InnoDB、B+树、redo log、binlog 等高频题。剩余孤立点属于跨段落才有依据的弱关联，留给后续扩展阶段。

2026-12-02（分层扩展）：再加语义扩展与孤点回连后，同一篇资料关系增至 268 条（原文 152 + 扩展 116），孤立概念 44 → 0，平均度数 3.01 → 5.39，扩展中 98 条来自第一层、18 条来自第二层、其余为孤点补充。注意扩展关系是模型依据定义推断的，条目更多但强度弱于原文关系，因此界面分组呈现且不参与批量确认。

## 去模板化检查

原来的侧栏与指标卡片布局已移除。各页采用任务所需的不同结构，说明性段落只出现在必要的错误或数据内容中。
签名设计为可选节点和有方向的知识连线；不用装饰性科技素材充当实际数据。
自检：结构、内容优先级、键盘操作及静态状态均具备；动效仅增强静态反馈。

## 变更记录

2026-12-02：依据用户最新要求及 frontend-design-deslop、ui-ux-pro-max、better-ui 重构全部管理页。
2026-12-02：上传支持十三类文档格式，文档检查器新增知识候选审阅（证据在前、确认才入库）；新增 ADR-003。

## Token 表

```css
/* Design source: /DESIGN.md. All product colors and dimensional scales live here. */
:root {
  --font-body: 'IBM Plex Sans', 'Microsoft YaHei', sans-serif;
  --font-display: 'IBM Plex Mono', 'Microsoft YaHei', sans-serif;
  --font-mono: 'IBM Plex Mono', 'Microsoft YaHei', monospace;
  --fs-xs: 12px; --fs-sm: 13px; --fs-base: 14px; --fs-md: 17px;
  --fs-lg: 20px; --fs-xl: 24px; --fs-display: 29px;
  --s1: 4px; --s2: 8px; --s3: 12px; --s4: 16px; --s5: 20px;
  --s6: 24px; --s8: 32px; --s10: 40px; --s12: 48px; --s16: 64px;
  --radius-sm: 4px; --radius: 8px;
  --sidebar-width: 224px; --topbar-height: 64px; --control-height: 36px;
  --fast: 120ms; --normal: 180ms; --ease-out: cubic-bezier(.2,.7,.2,1);
  --ground: #f3f6f8; --surface: #fff; --raised: #f8fafb;
  --text: #203342; --muted: #586c7a; --border: #dce5eb; --rule: #e9eef2;
  --control: #8496a2; --accent: #087e8b; --accent-hover: #086875;
  --accent-fg: #fff; --active: #eaf6f6; --nav: #152b3a;
  --nav-text: #b8cbd6; --nav-muted: #97aebb; --nav-active: #234657;
  --nav-hover: #1c394b; --nav-accent: #7cd4d5;
  --success: #24714f; --success-bg: #ecf5ef; --warning: #8a5b13;
  --warning-bg: #fff5e4; --error: #b14238; --error-bg: #fdf0ee;
  --graph-blue: #3b6e98; --graph-blue-bg: #edf3f9; --graph-line: #7b929f;
  --scrim: rgb(15 32 44 / .35);
}
@supports (color: oklch(0 0 0)) {
  :root {
    --ground: oklch(0.97 0.005 235); --surface: oklch(1 0 0); --raised: oklch(0.982 0.003 235);
    --text: oklch(0.313 0.037 241); --muted: oklch(0.52 0.031 237);
    --border: oklch(0.916 0.013 237); --rule: oklch(0.946 0.007 237);
    --control: oklch(0.66 0.027 237); --accent: oklch(0.53 0.092 208);
    --accent-hover: oklch(0.473 0.08 211); --accent-fg: oklch(1 0 0);
    --active: oklch(0.965 0.014 194); --nav: oklch(0.277 0.039 239);
    --nav-text: oklch(0.83 0.025 235); --nav-muted: oklch(0.735 0.032 235);
    --nav-active: oklch(0.371 0.046 230); --nav-hover: oklch(0.326 0.043 238);
    --nav-accent: oklch(0.814 0.083 195); --success: oklch(0.496 0.091 158);
    --success-bg: oklch(0.962 0.014 152); --warning: oklch(0.508 0.104 75);
    --warning-bg: oklch(0.973 0.025 85); --error: oklch(0.536 0.15 29);
    --error-bg: oklch(0.966 0.015 28); --graph-blue: oklch(0.527 0.086 245);
    --graph-blue-bg: oklch(0.962 0.011 249); --graph-line: oklch(0.647 0.032 231);
  }
}
:root {
  font-family: var(--font-body); font-size: var(--fs-base); color: var(--text); background: var(--ground);
  font-synthesis: none; text-rendering: optimizeLegibility; -webkit-font-smoothing: antialiased;
  --el-font-family: var(--font-body); --el-font-size-base: var(--fs-base);
  --el-color-primary: var(--accent); --el-color-primary-dark-2: var(--accent-hover);
  --el-color-primary-light-3: color-mix(in srgb, var(--accent) 75%, white);
  --el-color-primary-light-5: color-mix(in srgb, var(--accent) 50%, white);
  --el-color-primary-light-7: color-mix(in srgb, var(--accent) 30%, white);
  --el-color-primary-light-8: color-mix(in srgb, var(--accent) 20%, white);
  --el-color-primary-light-9: var(--active);
  --el-text-color-primary: var(--text); --el-text-color-regular: var(--muted);
  --el-text-color-secondary: var(--muted); --el-text-color-placeholder: var(--muted);
  --el-border-color: var(--control); --el-border-color-light: var(--border);
  --el-border-color-lighter: var(--rule); --el-border-radius-base: var(--radius-sm);
  --el-border-radius-small: var(--radius-sm); --el-fill-color-blank: var(--surface);
  --el-fill-color-light: var(--raised); --el-color-success: var(--success);
  --el-color-warning: var(--warning); --el-color-danger: var(--error);
  --el-disabled-text-color: var(--muted); --el-disabled-bg-color: var(--rule);
  --el-disabled-border-color: var(--border); --el-box-shadow-light: none;
}

```

## 服务接入，2026-12-02
登录页沿用工作室令牌，账号密码采用可见标签和浏览器自动填充。保存按钮包含加载态；失败保留表单内容。会话失效清空管理数据并回到登录页。系统页支持修改密码，移除示例重置功能。

JWT 接入更新：登录恢复及原文件下载使用 Bearer JWT，令牌过期或退出清除当前标签页身份和管理数据。
