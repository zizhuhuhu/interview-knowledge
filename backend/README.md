# 知序管理端 API

FastAPI + SQLAlchemy/Alembic + MySQL + Neo4j。账号、JWT 撤销记录与文档数据保存到 MySQL，知识、关系、来源保存到 Neo4j。当前没有公开注册。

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
| app/models.py | MySQL ORM 模型 |
| app/catalog.py / app/graph.py | API 契约与 Neo4j 事务 |
| app/documents.py | 文件校验、存储、文档管理、任务请求 |
| app/worker.py | 持久队列与真实正文提取 |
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
| 知识空间 | 组合知识、关系和文档列表数据 |
| 系统 | GET /api/health；兼容 GET /health、GET /health/live |

认证以外的管理业务都要求 admin。列表响应为 `items/total/page/pageSize`；分页 `page` 从 1 开始、`pageSize` 最大 100。后端支持 q 和对应的状态、范围、类型筛选。前端现阶段按页加载小型工作区，集合超过 10000 条时明确报错，后续可把页面筛选迁移到服务端分页。

JSON 输入/输出采用 camelCase；关系端点为 `from`、`to`。PUT 为完整更新，POST 由服务端分配 UUID。知识语义标识唯一，关系端点和来源必须存在，重复关系及删除仍被引用的资源返回 409。已入库知识必须关联来源。

错误响应：

```json
{"error":{"code":"SESSION_EXPIRED","message":"登录已失效，请重新登录","requestId":"..."}}
```

客户端必须处理 401、403、409、413、422、429、503。登录返回 `accessToken`、`tokenType=bearer`、`expiresIn`；所有管理请求携带 `Authorization: Bearer <JWT>`。JWT 固定 HS256 并验证签名、到期时间、签发者、受众和用户 token_version；退出后记录当前 jti 撤销，改密后所有旧 JWT 失效。Swagger 的 Authorize 使用 Bearer JWT。不接受旧 Cookie。前端在内存及当前标签页 sessionStorage 保存 JWT，下载原文也发送 Bearer 头。

## 文档状态

`QUEUED → RUNNING → TEXT_READY` 或 `FAILED`。

上传保存原文件并自动排队。支持可提取正文的 PDF/DOCX，单文件 20 MB、PDF 最多 500 页、正文最多 300000 字符。DOCX 限制解压规模；不支持 OCR 和加密 PDF。`TEXT_READY` 只表示正文与定位片段已保存。**本次未接入模型知识抽取和自动图谱写入，不会自动创建知识或关系。**

原文件在根目录 data/uploads，HTTP 临时上传文件在 .cache/http-upload。软删除隐藏文档，保留原文件；运行中的任务不能删除。

开发默认启动单个内置 Worker。独立 Worker 模式在根目录 .env 设置 `WORKER_ENABLED=false`，重启 API 后在 backend 目录运行 `python -m app.worker`。队列使用 MySQL 行锁和 5 分钟租约，最多自动恢复 3 次中断；任务异常后可手动重新解析。

## 配置与测试

根目录 .env 继续提供数据库凭据。可选配置：`JWT_ACCESS_MINUTES=60`、`JWT_ISSUER=zhixu-api`、`JWT_AUDIENCE=zhixu-admin`、`ALLOWED_ORIGINS=["https://实际域名"]`、`WORKER_ENABLED=false`。当前服务只监听本机。

```powershell
# backend 目录，17 项检查，图谱用例只创建并清理本次随机测试资源
$env:RUN_GRAPH_TESTS='1'
.\.venv\Scripts\python.exe -m pytest -q --basetemp 'D:\Projects\interview-knowledge\.cache\pytest-admin'
.\.venv\Scripts\python.exe -m ruff check app tests --select F
.\.venv\Scripts\python.exe -m ruff format --check app tests migrations
```

不设置 RUN_GRAPH_TESTS 时跳过真实 Neo4j 集成用例，其余用例使用独立 SQLite。不要把测试库当作实际业务持久层。

OpenAPI 快照在 `../docs/openapi.json`，运行时 `/openapi.json` 为最新契约。架构与取舍见 `../docs/adr/001-admin-service.md`。
