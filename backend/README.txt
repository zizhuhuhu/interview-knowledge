后端开发与运行说明

位置：D:\Projects\interview-knowledge\backend
技术：Python 3.12、FastAPI、SQLAlchemy 2.0、PyMySQL、Neo4j Python Driver 5、Alembic。
Python 运行时在项目 .runtime/python 下，虚拟环境在 backend/.venv 下，uv 缓存在 .cache/uv 下。
项目使用 uv.lock 固定具体依赖版本。

配置

数据库密码读取项目根目录 ../.env，无须复制到 Python 源码。
backend/.env 配置本机连接地址；它可以覆盖根目录同名设置。
操作系统环境变量优先级高于两个 .env 文件。
backend/.env.example 仅包含本机开发连接地址，没有真实密码。
根目录 .env.example 是初次初始化示例，已有数据时不要覆盖实际 .env。
代码从绝对文件位置定位配置，不依赖启动时的终端目录。

安装

在项目根目录运行：
.\setup-backend.ps1

脚本只为本项目安装 Python 3.12，不修改系统默认 Python 或注册表。
初次下载或安装需要网络。
如果 PowerShell 执行策略阻止脚本，可以在当前终端临时执行：
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
然后重试脚本；不需要修改整台机器的执行策略。

启动

先启动数据库，在项目根目录运行：
docker compose up -d --wait --wait-timeout 240
.\start-backend.ps1

需要保存代码后自动重启时运行：
.\start-backend.ps1 -Reload

同一端口只运行一个后端实例，前台运行时使用 Ctrl+C 停止。
若8000已经有后端运行，直接访问其接口，无须再次启动。
本次由助手启动的实例输出保留在运行会话中，进程号记录于 logs/backend/server.pid。

接口

http://127.0.0.1:8000/docs：Swagger 接口文档
http://127.0.0.1:8000/health/live：仅检查 API 进程存活
http://127.0.0.1:8000/health：实际执行 SELECT 1 和 RETURN 1
两个数据库均正常时返回 HTTP 200：
{"status":"ok","checks":{"mysql":"ok","neo4j":"ok"}}
任一数据库不可用时返回 HTTP 503，失败项为 unavailable。
接口和健康检查日志不会输出密码、完整数据库连接串或原始异常内容。
同步数据库查询由 FastAPI 在线程池中执行，配置了连接及查询等待限制。

数据库访问

MySQL 使用连接池；未来业务代码应为每个请求或任务创建独立 Session，显式提交/回滚。
Neo4j 复用 Driver、为每次查询创建独立 Session。
应用退出时关闭 Driver 并释放 SQLAlchemy 连接池。
当前健康检查仅做查询，不创建业务表或知识节点。

迁移

已准备 Alembic 配置和 migrations/versions 目录，尚无业务表及迁移版本。
在 backend 目录执行：
.\.venv\Scripts\python.exe -m alembic current

后续建立 ORM 模型后，在 migrations/env.py 中导入相应模型，再创建迁移：
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe change"
检查生成脚本后执行：
.\.venv\Scripts\python.exe -m alembic upgrade head

验证

在 backend 目录执行：
.\.venv\Scripts\python.exe -m pytest -q
测试覆盖双库正常、任一库失败时的503、故障信息保密、独立存活检查及连接资源释放。
测试使用替身，不会停止真实数据库或修改其中的数据。

官方资料
https://fastapi.tiangolo.com/tutorial/first-steps/
https://docs.sqlalchemy.org/en/20/dialects/mysql.html
https://neo4j.com/docs/python-manual/current/connect/
https://docs.astral.sh/uv/guides/projects/