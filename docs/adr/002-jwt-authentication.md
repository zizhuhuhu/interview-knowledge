# ADR-002 JWT 管理端鉴权

状态：按用户要求实施，取代 ADR-001 的 Cookie Session 方案。

2026-12-05：下述单 Token 有效期、存储及退出策略已由 [ADR-005 双 JWT 与无感刷新](005-dual-jwt-refresh.md) 替代；本文件保留初始决策记录。

- 登录返回 HS256 签名的 JWT，携带 sub、iat、exp、jti、iss、aud、ver、typ。
- 所有管理 API 从 Authorization: Bearer 接收 JWT，不读取认证 Cookie，不使用服务端登录 Session 表。
- 校验固定签名算法、签名、到期、签发者、受众与必需声明。角色和账号状态从当前用户记录判断。
- MySQL 仅保存退出时的 JWT 撤销 jti，以及用户 token_version；没有每次登录的 Session 记录。退出单个 JWT 即失效，改密递增版本使旧 JWT 全部失效。
- JWT_SECRET 自动生成，默认有效期 60 分钟；无自动刷新令牌，过期后重新登录。
- 前端在内存及标签页 sessionStorage 中持有 JWT；刷新恢复，关闭标签页后移除。由于采用显式 Bearer 头，不使用 Cookie CSRF Token。
- 文件下载通过带 Bearer 头的请求取得 Blob；不把 JWT 放进下载 URL。
- 已迁移移除旧 admin_sessions 表，旧 Cookie 不被接受。
- 管理员密码按用户明确要求设为 admin，仍以 Argon2 哈希保存；仅作为本地开发凭据。初始化不覆盖已有账号。

参考：[FastAPI JWT 文档](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/)。
