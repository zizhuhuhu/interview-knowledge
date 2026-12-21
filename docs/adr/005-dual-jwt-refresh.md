# ADR-005：双 JWT 与无感刷新

2026-12-05，已实施，替代 ADR-002 中的单 Token 生命周期。

## 问题与决策

原 Access JWT 到期直接清空前端登录态，长时间阅读、编辑或上传会被登录页打断。

- Access JWT 默认 15 分钟，继续通过 Authorization: Bearer 访问管理 API。
- Refresh JWT 默认绝对有效期 7 天，置于 HttpOnly、SameSite=Strict、Path=/api/v1/auth Cookie；前端不读取或保存刷新凭证。HTTPS 部署开启 AUTH_COOKIE_SECURE。
- POST /auth/refresh 需要 X-Zhixu-Auth: 1，并检查 Origin/Sec-Fetch-Site。Cookie 不可直接用于管理 API 鉴权，不恢复 Cookie Session。
- MySQL jwt_refresh_grants 保存授权族、当前刷新 JTI 的 SHA-256、到期和撤销时间。刷新在 FOR UPDATE 行锁内校验、轮换、提交；旧凭证重用即撤销整族，相关 Access JWT 也立即失效。刷新不会滚动延长 7 天上限。
- 登录生成一组凭证；退出撤销当前授权族并删除 Cookie，过期 Access 也可退出。改密撤销该用户所有授权族，禁用账号或改变 token_version 同样阻止刷新。
- 增量迁移 e6a2b8c10d45 仅增加刷新授权表及索引，不触及业务数据。

## 前端生命周期

authTransport 独立管理令牌和 HTTP；Pinia 管用户和页面登录状态。Access JWT 留在内存及当前标签页 sessionStorage。页面启动时通过 /auth/me 恢复，没有 Access 时可用 Cookie 自动刷新。请求发现 Access 剩余不足 30 秒时先刷新；收到 401 时刷新并重试原请求至多一次。403 不刷新。

同一标签页共用一个刷新 Promise；延迟返回的旧 401 使用已更新的令牌；Web Locks 串行协调同源标签页的登录、刷新和退出，避免并发消费同一 Cookie。取消一个请求不取消其他请求依赖的刷新。退出/重新登录通过身份版本屏障阻止晚返回结果覆盖身份；BroadcastChannel 同步其他标签页退出。

网络异常和 5xx 保留凭证，不作为登录失效处理。启动恢复失败显示原地重试。文件上传、原文预览和下载复用同一请求层。当前桌面 Chrome/Edge 和 localhost/HTTPS 支持 Web Locks；无 Web Locks 的浏览器仅保证单标签页去重，跨标签页竞争可能触发服务端复用保护。

## 边界与验证

升级前单 Token 登录没有 Refresh JWT，升级后需登录一次以建立刷新凭证。刷新凭证到期、退出、改密、账号禁用或复用检测仍要求重新登录，不承诺永不过期。

前端并发测试覆盖单次刷新、延迟 401、失败重试、网络失败、403、请求取消、FormData/二进制响应、退出竞争和多标签页锁。后端覆盖类型隔离、轮换、旧 Token 复用、绝对有效期、Origin/保护头、撤销、改密和 Cookie 属性。

依据：[RFC 9700 §4.14.2 刷新凭证保护](https://www.rfc-editor.org/rfc/rfc9700.html#section-4.14.2)、[FastAPI Response Cookies](https://fastapi.tiangolo.com/advanced/response-cookies/)。
