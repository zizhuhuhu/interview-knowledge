本地数据库启动说明

项目目录：D:\Projects\interview-knowledge
配置、数据库数据及 Neo4j 日志均保存于此目录。
Docker 镜像、引擎虚拟磁盘和运行缓存仍由 Docker Desktop 全局管理；未修改其存储位置。

先释放内存，保持旧 MySQL 容器停止。在 PowerShell 中逐步执行：

Set-Location 'D:\Projects\interview-knowledge'
Copy-Item .env.example .env
notepad .env

将三个示例密码改成各不相同、至少12位的字母数字组合，保存并关闭。
首次创建 .env 后，后续启动不用再次复制，以免覆盖密码。

启动与检查：
docker compose config -q
docker compose up -d --wait --wait-timeout 240
docker compose ps

首次启动会下载镜像并初始化数据库；两个服务应显示 healthy。
若失败：docker compose logs --tail 80 mysql neo4j

MySQL 验证：
docker compose exec mysql mysql -u interview_app -p interview_knowledge
提示时输入 .env 中 MYSQL_PASSWORD 的值，然后执行：
SELECT VERSION(), DATABASE();
SHOW VARIABLES LIKE 'character_set_database';
exit

Neo4j 验证：
浏览器打开 http://localhost:7474
连接 bolt://localhost:7687，用户名 neo4j，密码为 .env 中 NEO4J_PASSWORD 的值。
执行 RETURN 1 AS ok; 应返回1。

本机后端的连接参数：
MySQL：127.0.0.1:3307，库 interview_knowledge，用户 interview_app。
Neo4j：bolt://127.0.0.1:7687，用户 neo4j。

数据目录：
data/mysql：MySQL 数据
data/neo4j：Neo4j 数据
logs/neo4j：Neo4j 日志
数据库自身的事务日志也保存在其数据目录中。

暂停：docker compose stop
继续：docker compose start
删除本项目容器及网络：docker compose down
重建：docker compose up -d --wait --wait-timeout 240
数据通过 D 盘目录挂载，以上 down 命令不会删除这些目录。
不要手动删除 data 目录；数据库运行时不要移动或直接编辑其中的文件。
数据已初始化后，修改 .env 不会直接修改数据库中的账号密码。

旧 MySQL 容器也映射3307，新旧容器不能同时占用该端口。
两个服务内存上限合计3GB，宿主机还需额外可用内存。
配置已通过 Compose 静态校验，尚未启动容器或验证数据库与持久化。
镜像固定在计划指定的版本系列，正式交付时可进一步锁定镜像摘要。

官方参考：
https://neo4j.com/docs/operations-manual/current/docker/introduction/
https://neo4j.com/docs/operations-manual/current/docker/configuration/
https://docs.docker.com/compose/how-tos/use-secrets/

管理端启动：在项目根目录执行 .\start-frontend.ps1，访问 http://127.0.0.1:5173。详细范围见 frontend/README.txt。

管理端服务已接入：账号初始化运行 .\init-admin.ps1；后端运行 .\start-backend.ps1 -Reload；前端运行 .\start-frontend.ps1。
登录 http://127.0.0.1:5173/login。初始凭据在 .secrets/admin-initial.txt。
服务/API/任务说明见 backend/README.md，OpenAPI 见 http://127.0.0.1:8000/docs。

文档上传支持 PDF、DOCX、PPTX、XLSX、TXT、Markdown、CSV、TSV、JSON、HTML/XML、RTF、YAML、LOG，单个文件最大 20 MB。
模型抽取：在根目录 .env 增加 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL 后重启后端，正文就绪会自动生成知识候选；
候选需在文档检查器确认后才写入图谱，未确认不进入知识目录。未配置模型时正文提取照常可用。
模型接口需为 OpenAI 兼容的 /chat/completions 形态，示例配置见 .env.example。
