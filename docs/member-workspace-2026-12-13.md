# 用户端工作空间调整（2026-12-13）

## 页面
- /user/home：首页，沿用现有个人简历上传、预览、下载、删除能力。
- /user/space：同时展示管理员上传的公共知识文档和当前登录用户自己的简历。
- /user/learning?document={id}：打开指定公共知识文档的图谱学习界面。
- /user/learning?resume={id}：打开当前用户简历的学习入口；当前解析管线未完成，页面明确显示待解析状态。
- /user/profile：账户设置；顶栏使用 public/avatar-default.svg 默认头像，旁边展示昵称。

## 后端路由边界
- 管理端文档、知识、学习路由仍在 /api/v1/admin/...
- 用户知识空间使用 /api/v1/user/space/...
- 用户学习/原文读取使用 /api/v1/user/knowledge/...、/api/v1/user/documents/.../learning-outline 和 /api/v1/user/learning-profiles/...
- 用户路由使用 current_member，不能访问管理员接口；共享学习和原文读取业务函数，不复用管理员认证依赖。
- 用户知识空间只能读取管理员上传且未删除的知识文档；个人简历列表和简历图谱入口严格按 user_id 隔离。

## 关键文件
- frontend/src/views/Member.vue
- frontend/src/components/MemberHome.vue
- frontend/src/components/MemberSpace.vue
- frontend/src/components/MemberLearning.vue
- frontend/src/components/GraphWorkspace.vue
- frontend/src/api/learning.ts
- backend/app/user_space.py
- backend/app/user_learning.py

## 未完成边界
当前 UserDocument 仅存储原始简历文件和基础元数据，没有结构化解析状态、解析任务、脱敏后的正文片段或个人知识映射。因此简历图谱页显示 NOT_PARSED，不能将“已上传”误标成“已解析”。下一阶段再实现简历正文抽取、PII 脱敏、技术概念识别、已知知识匹配和个人子图。

## 验证
- 后端全量测试：232 passed，2 skipped。
- 前端测试：51 passed；vue-tsc -b 与 Vite build 通过。
- 浏览器冒烟：登录后首页、上传列表、知识空间、公共文档图谱、个人简历待解析页；无页面异常。
- /health 返回 ok；运行中的 OpenAPI 已包含新增用户路由。
