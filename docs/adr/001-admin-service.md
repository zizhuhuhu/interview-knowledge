# ADR-001 管理端服务边界

状态：认证决策已被 ADR-002 取代，其余服务边界保留。

## 需求

管理员登录、退出与密码修改；保护管理接口；文档上传/正文提取任务；知识、关系、来源维护；现有 Vue 管理页接入真实数据。项目文件保存在 D 盘，保留自动入库的产品方向，不设置人工审核。

## 结构

```mermaid
flowchart LR
  Vue[Vue 管理端] -->|同源 /api| API[FastAPI 管理服务]
  API --> Auth[认证与角色依赖]
  Auth --> SQL[(MySQL 账号与会话)]
  API --> Docs[文档与任务服务]
  Docs --> SQL
  Docs --> Disk[D盘原文件]
  Worker[可恢复正文任务 Worker] --> SQL
  Worker --> Disk
  API --> Catalog[知识库服务]
  Catalog --> Neo[(Neo4j 知识/关系/来源)]
```

## 决策与替代方案

1. 模块化单体。路由、模型、认证依赖、图谱事务、文档服务及 Worker 分开；不拆微服务，避免单人毕设承担网关与分布式部署成本。
2. 浏览器使用随机不透明会话 Cookie，MySQL 仅保存会话摘要，服务端支持失效、闲置过期、退出撤销。相较浏览器持久存储 JWT，登出和密码修改的撤销语义更直接；代价是每次请求查会话。
3. Cookie 为 HttpOnly、SameSite=Strict，写请求验证 CSRF 与 Origin；本地 HTTP 开发关闭 Secure，HTTPS 部署必须启用 COOKIE_SECURE。密码使用 pwdlib 的 Argon2。
4. MySQL 保存账号、会话、限流、文档、任务和相关审计；Neo4j 是知识、关系和来源的唯一业务存储。图谱变更与图谱审计在同一事务中提交，不对同一知识资源做跨库双写。
5. 文件使用服务器 UUID 命名，保存到项目 data/uploads；校验扩展名、实际容器、字节大小和 DOCX 解压规模。首期不增加 MinIO，后续可替换文件存储适配。
6. 任务持久化到 MySQL，领取使用行锁和租约，重启后可恢复；开发环境同进程单 Worker，部署可 WORKER_ENABLED=false 后单独运行 python -m app.worker。正文提取成功为 TEXT_READY，不等同于图谱入库。
7. 本次不向外部模型发送文档。模型抽取和自动图谱写入需单独接入并测试，当前不会伪造知识或关系。

## 接口约定

- /api/v1/auth：login、me、logout、password。
- /api/v1/admin：knowledge、relations、sources、documents。
- 列表使用 items/total/page/pageSize；输入限制、唯一标识、来源和关系端点由后端校验。
- 错误使用 error.code/message/requestId，422 不回显输入值；日志不记录密码、Cookie、数据库凭据。
- 无公开注册，初始化命令生成一次性初始凭据，不覆盖已有管理员。
- 当前所有管理业务路由需要 admin 角色；非管理员即使已登录也返回 403。

## 运行边界

管理员内容是公共知识库，没有引入多租户。认证读写测试使用独立 SQLite；真实图谱测试仅使用带随机测试前缀的资源并明确清理。文件采用软删除，运行中任务禁止删除，磁盘清理由后续维护策略处理。图谱删除会阻止仍有引用的资源。

## 主要风险

正文解析属于不可信输入处理，已限制大小/页数/正文长度/解压规模；更高风险部署应将 Worker 放入独立资源受限容器。登录限流依赖数据库，单次认证仍有 Argon2 成本。需要公网部署时再配置 HTTPS、可信反代和进程级资源限制。本次不自动开放公网端口。

参考：[FastAPI 密码哈希](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/)、[OWASP 会话](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)、[OWASP CSRF](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)。
