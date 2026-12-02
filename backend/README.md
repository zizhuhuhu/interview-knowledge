# 知序管理端 API

FastAPI + SQLAlchemy/Alembic + MySQL + Neo4j。账号、JWT 撤销记录、文档与知识候选保存到 MySQL，知识、关系、来源保存到 Neo4j。当前没有公开注册。

文档支持 PDF、DOCX、PPTX、XLSX、TXT、Markdown、CSV、TSV、JSON、HTML/XML、RTF、YAML、LOG 共十三类格式；正文提取后可由大语言模型抽取知识候选，候选必须经管理员确认才会写入公共图谱。

在项目根目录依次运行：

```powershell
docker compose up -d --wait
.\setup-backend.ps1
.\init-admin.ps1
.\start-backend.ps1 -Reload
```

另开终端运行前端：`.\start-frontend.ps1`。登录地址为 <http://127.0.0.1:5173/login>，接口文档为 <http://127.0.0.1:8000/docs>。

初始化只创建缺失的结构和首个管理员，重复运行不会覆盖管理员。初始账号 `admin`，初始密码为用户指定的 `admin`（仅适合本地开发），凭据保存在根目录 `.secrets/admin-initial.txt`，PowerShell 初始化脚本将文件权限限制为当前用户和 SYSTEM。JWT_SECRET 自动写入被 Git 忽略的根目录 `.env`。

可在系统页修改密码；如果忘记密码，在 backend 目录运行：

```powershell
.\.venv\Scripts\python.exe -m app.cli reset-password --username admin
```

新密码在终端隐藏输入。修改密码会撤销所有已有 JWT。

## 模块

| 文件 | 职责 |
| --- | --- |
| app/main.py | 应用工厂、资源生命周期、健康检查 |
| app/auth.py | 密码哈希、登录、角色、JWT 凭证、CSRF、登录限流 |
| app/models.py | MySQL ORM 模型（含知识候选） |
| app/catalog.py / app/graph.py | API 契约与 Neo4j 事务 |
| app/extractors.py | 多格式正文提取、容器校验、编码识别 |
| app/llm.py | OpenAI 兼容客户端与 JSON 解析 |
| app/extraction.py | 提示词、证据校验、候选归一化与落库 |
| app/review.py | 候选审批，唯一写入公共图谱的路径 |
| app/candidates.py | 候选查询、确认、驳回接口 |
| app/tasks.py | 文本/模型两类持久任务的入队 |
| app/documents.py | 文件校验、存储、文档管理、任务请求 |
| app/worker.py | 持久队列、正文提取与模型抽取执行 |
| app/errors.py | 错误封装、请求编号和敏感输入脱敏 |
| migrations/versions | 数据库版本迁移 |

## 接口与前端对应

| 页面 | 接口 |
| --- | --- |
| 登录/退出/账号 | POST /api/v1/auth/login、POST /logout、GET /me、POST /password |
| 知识 | GET/POST /api/v1/admin/knowledge，GET/PUT/DELETE /knowledge/{id} |
| 关系 | GET/POST /api/v1/admin/relations，GET/PUT/DELETE /relations/{id} |
| 来源 | GET/POST /api/v1/admin/sources，GET/PUT/DELETE /sources/{id} |
| 文档 | GET/POST /api/v1/admin/documents，GET/DELETE /documents/{id} |
| 文档原文/任务 | GET /documents/{id}/file、GET /segments、GET /tasks、POST /parse，均接在文档 id 路径之后 |
| 知识抽取 | POST /documents/{id}/extract，GET /documents/{id}/candidates |
| 候选确认 | POST /candidates/{id}/approve、POST /candidates/{id}/reject、POST /documents/{id}/candidates/approve |
| 知识空间 | 组合知识、关系和文档列表数据 |
| 系统 | GET /api/health；兼容 GET /health、GET /health/live |

认证以外的管理业务都要求 admin。列表响应为 `items/total/page/pageSize`；分页 `page` 从 1 开始、`pageSize` 最大 100。后端支持 q 和对应的状态、范围、类型筛选。前端现阶段按页加载小型工作区，集合超过 10000 条时明确报错，后续可把页面筛选迁移到服务端分页。

JSON 输入/输出采用 camelCase；关系端点为 `from`、`to`。PUT 为完整更新，POST 由服务端分配 UUID。知识语义标识唯一，关系端点和来源必须存在，重复关系及删除仍被引用的资源返回 409。已入库知识必须关联来源。

错误响应：

```json
{"error":{"code":"SESSION_EXPIRED","message":"登录已失效，请重新登录","requestId":"..."}}
```

客户端必须处理 401、403、409、413、422、429、503。登录返回 `accessToken`、`tokenType=bearer`、`expiresIn`；所有管理请求携带 `Authorization: Bearer <JWT>`。JWT 固定 HS256 并验证签名、到期时间、签发者、受众和用户 token_version；退出后记录当前 jti 撤销，改密后所有旧 JWT 失效。Swagger 的 Authorize 使用 Bearer JWT。不接受旧 Cookie。前端在内存及当前标签页 sessionStorage 保存 JWT，下载原文也发送 Bearer 头。

## 文档格式与状态

| 格式 | 解析器 | 位置标识 |
| --- | --- | --- |
| PDF | pypdf | 第 N 页 |
| DOCX | python-docx | 第 N 段 / 表格 N |
| PPTX | python-pptx | 第 N 页幻灯片 |
| XLSX | openpyxl | 工作表名 + 起始行 |
| TXT / MD / LOG / YAML | 内置文本读取 | 起始行号 |
| CSV / TSV | csv | 起始行 |
| JSON | json | 整体 |
| HTML / XML | BeautifulSoup | 第 N 个段落 |
| RTF | striprtf | 起始行号 |

文本格式按 UTF-8 优先、失败后在检测编码与 GB18030 之间选择中文占比最高者。上传统一限制 20 MB、正文 30 万字符、单文档 4000 片段；PDF 最多 500 页；ZIP 容器最多 3000 条目、解压不超过 80 MB。旧版 DOC 不做解析，提示另存为 DOCX。

正文状态：`QUEUED → RUNNING → TEXT_READY` 或 `FAILED`。
抽取状态：`NOT_RUN → QUEUED → RUNNING → READY`，异常为 `FAILED`，未配置模型为 `UNAVAILABLE`。

上传保存原文件并自动排队。原文件在根目录 data/uploads，HTTP 临时上传文件在 .cache/http-upload。软删除隐藏文档，保留原文件；运行中的任务不能删除。重新解析会清除未确认候选，已确认或已驳回的保留。

文档列表不加载正文片段：`segments` 单个文档可达数百 KB，列表改用 `segment_count`，正文只在 `GET /documents/{id}/segments` 按需读取。否则 MySQL 排序这些大字段会触发 `Out of sort memory`（错误 1038），表现为列表接口 503。

开发默认启动单个内置 Worker。独立 Worker 模式在根目录 .env 设置 `WORKER_ENABLED=false`，重启 API 后在 backend 目录运行 `python -m app.worker`。队列使用 MySQL 行锁和 5 分钟租约，最多自动恢复 3 次中断；任务异常后可手动重新解析。

## 模型知识抽取

配置 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` 三项后，正文就绪会自动排队抽取；未配置时文档标记"未配置模型"，不产生候选。

DeepSeek 示例（API 的模型名是 `deepseek-flash`，`deepseek-v4-flash` 为兼容旧名，`deepseek-v4.1-flash` 不是合法模型名）：

```ini
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
LLM_API_KEY=sk-...
LLM_THINKING=disabled
```

DeepSeek 默认开启思考模式，该模式忽略 `temperature` 且显著增加耗时与费用，抽取场景应设为 `disabled`；换成不认这个字段的服务商时改为 `auto`，客户端就不会发送该参数。JSON 模式要求提示词包含小写 `json`，客户端已满足，并会为被截断的空白返回重试一次。

接入真实模型后先自检，不需要上传文档：

```powershell
# backend 目录；只读取当前配置，不写数据库、不写图谱
.\.venv\Scripts\python.exe -m app.cli check-model
```

自检会打印实际请求地址、模型名、JSON 模式、思考模式、最大输出、耗时和模型返回的概念。失败时区分"未配置"、"无法连接/HTTP 错误（附服务端 message）"和"返回的不是 JSON"，并提示是否应关闭 `LLM_JSON_MODE`。

抽取把正文片段编号后送入模型，要求返回概念与关系的 JSON。写库前逐条校验：概念名与别名必须出现在原文，引文必须能在某个片段中逐字找到，关系类型限定 IS_A/PART_OF/USES/REQUIRES/CONTRASTS_WITH，端点必须是本轮候选或图谱已有节点。不满足的条目直接丢弃。

概念带 `importance`（0–1），由模型按校招面试权重判断，服务端钳制到区间内；候选列表按重要度排序，界面把 ≥0.75 标为"核心"。关系端点按**全篇概念集**校验而不是当前块，因此「X 使用 Y」写在第 3 块、Y 的定义在第 1 块时关系仍能建立；引文仍必须落在当前块内。

抽取完成后做**语义扩展**：以重要度最高的若干概念为种子，逐层询问模型「这些概念与已抽取的其他概念是什么关系」，深度上限 2 层；结束后再对仍然孤立的概念做一次反向补充（让孤点去连已有节点）。扩展关系标记 `origin=EXPAND` 并记录层级，界面上与原文关系分开呈现，**批量确认不会包含它们**——这类关系依据的是概念定义而不是原文逐字陈述，必须逐条确认。

超长文档按块处理：每块受 `LLM_MAX_PROMPT_CHARS`（默认 24000 字符）与 `LLM_MAX_SEGMENTS`（默认 400 段）双重约束，整篇最多 `LLM_MAX_CHUNKS` 块（默认 20）。块结果按知识名称合并，同一知识出现在多块时合并为一条候选并保留多份证据；两端分处不同块的关系不会生成。超过块数上限时只处理前面的部分，界面提示"共 X 段，本次处理前 Y 段"。中途某块失败时，已完成块的结果会保留，文档标记失败并注明第几块出错，而不是整篇作废。

分块期间每个块边界会续租任务并写回进度，因此大文档不会因超过 5 分钟租约被其他 Worker 抢走。

候选保存在 MySQL `knowledge_candidates`，带原文引文、片段位置和命中的已有节点。管理员在文档检查器中逐条或批量确认；确认即入库（写为已入库状态），不再有独立的发布步骤。确认概念时按需创建文档对应的来源节点，确认关系要求两端知识已存在，否则返回 409 并提示缺失的端点。模型不会自动写入 Neo4j 的公共图谱。

确认是幂等的：语义标识已被别的节点占用时，候选合并到该节点并把自身名称补为别名，而不是重复建点；与已有关系完全相同的候选会被自动驳回并注明原因；同一文档的来源节点按 locator 复用，不会重复创建。批量确认按候选逐条提交，单条失败只记入 `blocked`，不会回滚整批。

成本控制：单次最多 60 个片段（约 24000 字符）与 60 个概念，超出截断。

## 配置与测试

根目录 .env 继续提供数据库凭据。可选配置：`JWT_ACCESS_MINUTES=60`、`JWT_ISSUER=zhixu-api`、`JWT_AUDIENCE=zhixu-admin`、`ALLOWED_ORIGINS=["https://实际域名"]`、`WORKER_ENABLED=false`，以及抽取相关 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`、`LLM_THINKING`、`LLM_TIMEOUT_SECONDS`、`LLM_MAX_SEGMENTS`、`LLM_MAX_CONCEPTS`、`LLM_MAX_PROMPT_CHARS`、`LLM_MAX_CHUNKS`、`LLM_MAX_TOKENS`、`LLM_JSON_MODE`，扩展相关 `LLM_EXPANSION_ENABLED`、`LLM_EXPANSION_DEPTH`、`LLM_EXPANSION_SEEDS`、`LLM_EXPANSION_MAX_RELATIONS`、`LLM_EXPANSION_SEED_IMPORTANCE`。当前服务只监听本机。

```powershell
# backend 目录，43 项检查；图谱用例只创建并清理本次随机测试资源
$env:RUN_GRAPH_TESTS='1'
.\.venv\Scripts\python.exe -m pytest -q --basetemp 'D:\Projects\interview-knowledge\.cache\pytest-admin'
.\.venv\Scripts\python.exe -m ruff check app tests --select F
.\.venv\Scripts\python.exe -m ruff format --check app tests migrations
```

不设置 RUN_GRAPH_TESTS 时跳过真实 Neo4j 集成用例，其余用例使用独立 SQLite。模型抽取用例使用注入的假客户端，不需要真实模型额度。不要把测试库当作实际业务持久层。

OpenAPI 快照在 `../docs/openapi.json`，运行时 `/openapi.json` 为最新契约。架构与取舍见 `../docs/adr/001-admin-service.md` 与 `../docs/adr/003-model-extraction.md`。
