知序管理端

目录 D:\Projects\interview-knowledge\frontend
启动 在项目根目录执行 .\start-frontend.ps1
登录 http://127.0.0.1:5173/login
后端说明 backend/README.md

前端已接入 /api/v1/auth 和 /api/v1/admin。
登录、退出、JWT 恢复、密码修改、401 跳转及管理页路由守卫已实现。
账号使用 JWT Bearer；JWT 保存到内存及当前标签页 sessionStorage，不使用 Cookie Session。原文件下载同样携带 Authorization。初始账号/密码为 admin/admin。
知识、关系、来源读取并写入 Neo4j；文档、任务读取并写入 MySQL。
原有示例浏览器缓存不再参与页面数据，也不会自动导入数据库。

文档上传后保存原文件，自动提取正文，完成为“正文就绪”。
支持 PDF、DOCX、PPTX、XLSX、TXT、Markdown、CSV、TSV、JSON、HTML/XML、RTF、YAML、LOG，单个文件最大 20 MB。
原文预览最多 100 段，可下载完整原文件。

配置模型后（根目录 .env 的 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL），正文就绪会自动生成知识候选。
候选带原文位置与逐字引文，在文档检查器中逐条或批量确认后才写入公共图谱；未确认的候选不进入知识目录。
未配置模型时文档标记“未配置模型”，正文提取照常可用，页面不会显示虚假的抽取结果。

集合 API 提供分页，当前小型工作区适配器按页获取内容供筛选和选择器使用，最大 10000 条。
后续数据量变大时，改为页面直接调用服务端分页和筛选。

设计规范 DESIGN.md；令牌 src/tokens.css；API 请求 src/api/client.ts；身份状态 src/stores/auth.ts。
