from io import BytesIO

from docx import Document as DocxDocument
from sqlalchemy import select

from app import member_mail
from app.models import ResumeAnalysis, ResumeParseTask
from app.resume_matching import match_resume_knowledge
from app.resume_redaction import redact_resume_segments
from app.resume_worker import ResumeParseWorker


def _resume_docx(paragraphs: list[str]) -> bytes:
    out = BytesIO()
    doc = DocxDocument()
    for text in paragraphs:
        doc.add_paragraph(text)
    doc.save(out)
    return out.getvalue()


def _register_member(client, monkeypatch, email: str) -> dict[str, str]:
    codes: list[str] = []
    monkeypatch.setattr(
        member_mail, "deliver", lambda *args: codes.append(args[-1]) or "smtp"
    )
    assert (
        client.post(
            "/api/v1/user/auth/code", json={"email": email, "purpose": "register"}
        ).status_code
        == 200
    )
    res = client.post(
        "/api/v1/user/auth/register",
        json={
            "email": email,
            "password": "member-password-123",
            "displayName": "Resume Tester",
            "code": codes[-1],
        },
    )
    assert res.status_code == 201, res.text
    return {"Authorization": "Bearer " + res.json()["accessToken"]}


class _FakeGraph:
    def __init__(self, nodes: list[dict], relations: list[dict]):
        self._nodes = nodes
        self._relations = relations

    def list_nodes(
        self,
        label: str,
        page: int,
        page_size: int,
        q="",
        status="",
        scope="",
        ids=None,
        missing=False,
    ):
        rows = list(self._nodes)
        if status:
            rows = [r for r in rows if r.get("status") == status]
        if ids is not None:
            wanted = set(ids)
            rows = [r for r in rows if r.get("id") in wanted]
        return rows, len(rows)

    def list_relations(self, page: int, page_size: int):
        return list(self._relations), len(self._relations)


def _seed_public_knowledge(client) -> dict[str, str]:
    now = "2026-12-17T00:00:00Z"
    nodes = [
        {
            "id": "k-redis",
            "name": "Redis",
            "semanticKey": "redis",
            "aliases": "Redis缓存",
            "topic": "缓存",
            "scope": "Redis",
            "summary": "高性能内存键值数据库。",
            "status": "PUBLISHED",
            "updatedAt": now,
        },
        {
            "id": "k-dlock",
            "name": "分布式锁",
            "semanticKey": "distributed-lock",
            "aliases": "Redisson,Redis分布式锁",
            "topic": "分布式系统",
            "scope": "Redis",
            "summary": "在分布式环境下协调互斥访问的机制。",
            "status": "PUBLISHED",
            "updatedAt": now,
        },
        {
            "id": "k-mvcc",
            "name": "MVCC",
            "semanticKey": "mvcc",
            "aliases": "多版本并发控制",
            "topic": "数据库",
            "scope": "MySQL",
            "summary": "InnoDB 实现快照读并发控制的核心机制。",
            "status": "PUBLISHED",
            "updatedAt": now,
        },
        {
            "id": "k-pool",
            "name": "线程池",
            "semanticKey": "thread-pool",
            "aliases": "ThreadPoolExecutor",
            "topic": "并发编程",
            "scope": "Java",
            "summary": "复用线程资源控制并发度的执行框架。",
            "status": "PUBLISHED",
            "updatedAt": now,
        },
    ]
    relations = [
        {
            "id": "r-dlock-redis",
            "from": "k-dlock",
            "to": "k-redis",
            "type": "USES",
            "explanation": "分布式锁常基于 Redis 实现。",
            "sourceId": "src-redis",
            "status": "PUBLISHED",
            "updatedAt": now,
        }
    ]
    client.app.state.graph = _FakeGraph(nodes, relations)
    return {item["name"]: item["id"] for item in nodes}


def test_pii_redaction_and_sectioning():
    raw = [
        {
            "locator": "第 1 页",
            "text": "\n".join(
                [
                    "张小明",
                    "手机：138-1234-5678 | 邮箱：xiaoming@example.com | 微信：wx_secret99",
                    "身份证：11010119990101123X | 现居地：北京市海淀区",
                    "GitHub: https://github.com/xiaoming-dev/demo",
                    "专业技能",
                    "熟悉 Java、Spring Boot、Redis 与 MySQL MVCC 原理。",
                    "项目经历",
                    "高并发秒杀系统",
                    "使用 Redisson 分布式锁和 Redis 缓存防超卖。",
                ]
            ),
        }
    ]
    result = redact_resume_segments(raw)
    joined = "\n".join(seg["text"] for seg in result.segments)

    # Sensitive values must never remain in redacted output or summary.
    for secret in (
        "张小明",
        "138-1234-5678",
        "xiaoming@example.com",
        "wx_secret99",
        "11010119990101123X",
        "北京市海淀区",
        "xiaoming-dev",
    ):
        assert secret not in joined
        assert secret not in str(result.summary)

    assert "[已脱敏:姓名]" in joined
    assert "[已脱敏:手机号]" in joined
    assert "[已脱敏:邮箱]" in joined
    assert "[已脱敏:身份证号]" in joined
    assert "[已脱敏:社交账号]" in joined
    assert "[已脱敏:个人链接]" in joined
    assert result.summary["total"] >= 6
    assert result.summary["redactedBeforeLlm"] is True

    sections = {seg["section"] for seg in result.segments}
    assert {"SKILLS", "PROJECTS"} <= sections


def test_knowledge_matching_cascade():
    catalog = [
        {"id": "k1", "name": "Redis", "semanticKey": "redis", "aliases": "Redis缓存", "topic": "缓存"},
        {"id": "k2", "name": "分布式锁", "semanticKey": "dlock", "aliases": "Redisson", "topic": "分布式"},
        {"id": "k3", "name": "B+树", "semanticKey": "bplustree", "aliases": "B+Tree", "topic": "数据库"},
    ]
    points = [
        {"id": "1", "name": "Redis", "category": "缓存"},
        {"id": "2", "name": "Redisson", "category": "缓存"},
        {"id": "3", "name": "Redis分布式锁", "category": "分布式"},
        {"id": "4", "name": "Rust Tokio", "category": "系统编程"},
    ]
    res = match_resume_knowledge(points, catalog)
    by_name = {item["name"]: item for item in res.skills}
    assert by_name["Redis"]["matchType"] == "EXACT"
    assert by_name["Redis"]["matchedKnowledgeId"] == "k1"
    assert by_name["Redisson"]["matchType"] == "ALIAS"
    assert by_name["Redisson"]["matchedKnowledgeId"] == "k2"
    assert by_name["Redis分布式锁"]["matchType"] in {"ALIAS", "SEMANTIC"}
    assert by_name["Redis分布式锁"]["matchedKnowledgeId"] == "k2"
    assert by_name["Rust Tokio"]["matchType"] == "UNMATCHED"
    assert res.matched_knowledge_ids == ["k1", "k2"]
    assert len(res.unmatched_skills) == 1


def test_knowledge_matching_avoids_false_substrings_and_maps_threadlocal():
    catalog = [
        {"id": "k-thread", "name": "线程", "semanticKey": "juc:thread", "aliases": "thread", "topic": "基础"},
        {"id": "k-tl", "name": "threadLocals", "semanticKey": "juc:threadlocals", "aliases": "", "topic": "ThreadLocal"},
        {"id": "k-redis", "name": "Redis", "semanticKey": "redis:redis", "aliases": "", "topic": "基础"},
        {"id": "k-rset", "name": "Redis Set", "semanticKey": "redis:set", "aliases": "集合,Redis Set", "topic": "基础"},
        {"id": "k-setnx", "name": "SETNX", "semanticKey": "redis:setnx", "aliases": "SET key value NX", "topic": "Redis 应用"},
        {"id": "k-nx", "name": "NX", "semanticKey": "redis:set-nx", "aliases": "", "topic": "基础"},
        {"id": "k-lua", "name": "Lua 脚本", "semanticKey": "redis:lua", "aliases": "Lua", "topic": "Redis 应用"},
        {"id": "k-dlock", "name": "分布式锁", "semanticKey": "redis:dlock", "aliases": "", "topic": "Redis 应用"},
        {"id": "k-ask", "name": "ASK 重定向", "semanticKey": "redis:ask", "aliases": "ASK", "topic": "高可用"},
        {"id": "k-stream", "name": "Stream", "semanticKey": "java:stream", "aliases": "Stream 流", "topic": "JDK1.8 新特性"},
        {"id": "k-socket", "name": "Socket", "semanticKey": "net:socket", "aliases": "", "topic": "网络"},
        {"id": "k-mysql", "name": "MySQL", "semanticKey": "mysql:mysql", "aliases": "", "topic": "基础"},
        {"id": "k-idx", "name": "索引", "semanticKey": "mysql:index", "aliases": "", "topic": "索引"},
        {"id": "k-mvcc", "name": "MVCC", "semanticKey": "mysql:mvcc", "aliases": "", "topic": "事务"},
        {"id": "k-slowsql", "name": "慢 SQL", "semanticKey": "mysql:slow-sql", "aliases": "", "topic": "SQL 优化"},
        {"id": "k-pen", "name": "缓存穿透", "semanticKey": "redis:penetration", "aliases": "", "topic": "缓存设计"},
        {"id": "k-brk", "name": "缓存击穿", "semanticKey": "redis:breakdown", "aliases": "", "topic": "缓存设计"},
        {"id": "k-ava", "name": "缓存雪崩", "semanticKey": "redis:avalanche", "aliases": "", "topic": "缓存设计"},
    ]
    points = [
        {"id": "1", "name": "ThreadLocal + Redis 二级缓存"},
        {"id": "2", "name": "Redis SETNX + Lua 分布式锁"},
        {"id": "3", "name": "@Async 上下文传递 (TaskDecorator)"},
        {"id": "4", "name": "Spring Cloud Stream + Kafka 异步消息"},
        {"id": "5", "name": "WebSocket 流式推送"},
        {"id": "6", "name": "MySQL 索引、MVCC 与慢 SQL 优化"},
        {"id": "7", "name": "Redis 缓存穿透/击穿/雪崩"},
    ]
    res = match_resume_knowledge(points, catalog)
    by_name = {item["name"]: item for item in res.skills}

    tl_hits = {n["name"] for n in by_name["ThreadLocal + Redis 二级缓存"]["matchedNodes"]}
    assert "threadLocals" in tl_hits
    assert "Redis" in tl_hits
    assert "线程" not in tl_hits

    lock_hits = {n["name"] for n in by_name["Redis SETNX + Lua 分布式锁"]["matchedNodes"]}
    assert {"SETNX", "Lua 脚本", "分布式锁", "Redis"} <= lock_hits
    assert "Redis Set" not in lock_hits
    assert "NX" not in lock_hits

    mysql_hits = {n["name"] for n in by_name["MySQL 索引、MVCC 与慢 SQL 优化"]["matchedNodes"]}
    assert {"MySQL", "索引", "MVCC", "慢 SQL"} <= mysql_hits

    cache_hits = {n["name"] for n in by_name["Redis 缓存穿透/击穿/雪崩"]["matchedNodes"]}
    assert {"Redis", "缓存穿透", "缓存击穿", "缓存雪崩"} <= cache_hits

    assert by_name["@Async 上下文传递 (TaskDecorator)"]["matchType"] == "UNMATCHED"
    assert by_name["Spring Cloud Stream + Kafka 异步消息"]["matchType"] == "UNMATCHED"
    assert by_name["WebSocket 流式推送"]["matchType"] == "UNMATCHED"


def test_resume_parse_pipeline_isolation_and_graph(api, monkeypatch):
    client, db, cfg = api
    known_ids = _seed_public_knowledge(client)

    user_a = _register_member(client, monkeypatch, "resume-a@example.test")
    user_b = _register_member(client, monkeypatch, "resume-b@example.test")

    body = _resume_docx(
        [
            "李华",
            "电话：13900001111 邮箱：lihua@test.cn",
            "专业技能",
            "熟练掌握 Java、线程池、MySQL MVCC 以及 Redis 缓存设计。",
            "项目经历",
            "校招面试知识平台",
            "基于 Redisson 实现分布式锁，使用 Redis 加速热点查询，并通过 Kafka 异步削峰。",
        ]
    )
    uploaded = client.post(
        "/api/v1/user/documents",
        headers=user_a,
        files={"file": ("campus-resume.docx", body)},
    )
    assert uploaded.status_code == 201, uploaded.text
    resume_id = uploaded.json()["id"]
    # Uploading a resume automatically queues background parsing.
    assert uploaded.json()["parseStatus"] == "QUEUED"

    # Before worker completes, graph explicitly reports QUEUED.
    pre_graph = client.get(f"/api/v1/user/space/resumes/{resume_id}/graph", headers=user_a)
    assert pre_graph.status_code == 200
    assert pre_graph.json()["status"] == "QUEUED"

    # User B cannot trigger parse, read analysis, or read graph.
    assert client.post(f"/api/v1/user/documents/{resume_id}/parse", headers=user_b).status_code == 404
    assert client.get(f"/api/v1/user/documents/{resume_id}/analysis", headers=user_b).status_code == 404
    assert client.get(f"/api/v1/user/space/resumes/{resume_id}/graph", headers=user_b).status_code == 404

    # Re-calling /parse while already queued is idempotent.
    queued = client.post(f"/api/v1/user/documents/{resume_id}/parse", headers=user_a)
    assert queued.status_code == 202, queued.text
    assert queued.json()["parseStatus"] == "QUEUED"

    # Run worker once.
    worker = ResumeParseWorker(db, cfg, client.app.state.graph)
    assert worker.process_once() is True

    # Verify structured analysis, PII redaction, tech recognition, and matching.
    analysis_resp = client.get(
        f"/api/v1/user/documents/{resume_id}/analysis", headers=user_a
    )
    assert analysis_resp.status_code == 200, analysis_resp.text
    analysis = analysis_resp.json()
    assert analysis["parseStatus"] == "PARSED"
    assert analysis["extractionMode"] == "RULE_ONLY"
    assert analysis["redactionSummary"]["total"] >= 3
    all_redacted = "\n".join(s["text"] for s in analysis["redactedSegments"])
    assert "13900001111" not in all_redacted
    assert "lihua@test.cn" not in all_redacted
    assert "李华" not in all_redacted

    matched_ids = set(analysis["matchedKnowledgeIds"])
    assert {known_ids["Redis"], known_ids["分布式锁"], known_ids["MVCC"], known_ids["线程池"]} <= matched_ids
    assert any(item["name"] == "Kafka" for item in analysis["unmatchedSkills"])

    # Verify personal resume graph contains matched public nodes and their relations.
    graph_resp = client.get(
        f"/api/v1/user/space/resumes/{resume_id}/graph", headers=user_a
    )
    assert graph_resp.status_code == 200, graph_resp.text
    graph_data = graph_resp.json()
    assert graph_data["status"] == "PARSED"
    node_ids = {n["id"] for n in graph_data["knowledge"]}
    assert {known_ids["Redis"], known_ids["分布式锁"]} <= node_ids
    matched_graph_ids = set(graph_data["matchedIds"])
    context_graph_ids = set(graph_data["contextIds"])
    assert matched_graph_ids | context_graph_ids == node_ids
    assert not matched_graph_ids & context_graph_ids
    assert graph_data["analysisSummary"]["matchedCount"] == len(matched_graph_ids)
    # Every relation touches at least one resume hit; context nodes never float alone.
    assert graph_data["relations"]
    for rel in graph_data["relations"]:
        assert rel["from"] in matched_graph_ids or rel["to"] in matched_graph_ids
    for ctx in context_graph_ids:
        assert any(ctx in (rel["from"], rel["to"]) for rel in graph_data["relations"])

    # Space listing reflects parsed status and matched count.
    space = client.get("/api/v1/user/space", headers=user_a).json()
    resume_card = next(r for r in space["resumes"] if r["id"] == resume_id)
    assert resume_card["parseStatus"] == "PARSED"
    assert resume_card["matchedKnowledgeCount"] >= 4

    # Deleting resume cleans up ResumeAnalysis and ResumeParseTask.
    assert client.delete(f"/api/v1/user/documents/{resume_id}", headers=user_a).status_code == 204
    with db.session_factory() as session:
        assert session.scalar(select(ResumeAnalysis).where(ResumeAnalysis.resume_id == resume_id)) is None
        assert session.scalar(select(ResumeParseTask).where(ResumeParseTask.resume_id == resume_id)) is None


def test_resume_parse_llm_mode_filters_hallucinations(api, monkeypatch):
    client, db, cfg = api
    known_ids = _seed_public_knowledge(client)
    user_a = _register_member(client, monkeypatch, "llm-resume@example.test")

    body = _resume_docx(
        [
            "姓名：王五 手机：13711112222",
            "项目经历",
            "订单服务重构",
            "使用 Redis 缓存热点订单，并通过 MVCC 保证读一致性。",
        ]
    )
    resume_id = client.post(
        "/api/v1/user/documents",
        headers=user_a,
        files={"file": ("llm.docx", body)},
    ).json()["id"]

    captured_prompts: list[str] = []

    class FakeModel:
        model = "fake-llm-v1"

        def complete_json(self, system: str, user: str) -> dict:
            captured_prompts.append(user)
            return {
                "summary": "具备 Redis 与 MySQL 后端项目经验。",
                "skills": [{"category": "存储", "items": ["Redis", "MySQL"]}],
                "projects": [
                    {
                        "name": "订单服务重构",
                        "role": "后端开发",
                        "period": "2026.03-2026.06",
                        "summary": "热点缓存与事务优化",
                        "highlights": ["使用 Redis 缓存热点订单"],
                        "techStack": ["Redis", "MVCC"],
                        "locator": "第 3 段",
                    }
                ],
                "experiences": [],
                "techPoints": [
                    {
                        "name": "Redis",
                        "category": "缓存",
                        "contextType": "PROJECT",
                        "projectName": "订单服务重构",
                        "evidenceQuote": "使用 Redis 缓存热点订单",
                        "evidenceLocator": "第 4 段",
                        "confidence": 0.96,
                    },
                    {
                        # Hallucinated technology not present in resume text at all
                        "name": "Kubernetes Operator",
                        "category": "云原生",
                        "contextType": "PROJECT",
                        "projectName": "订单服务重构",
                        "evidenceQuote": "自研 Kubernetes Operator 管理集群",
                        "evidenceLocator": "第 4 段",
                        "confidence": 0.91,
                    },
                ],
            }

    worker = ResumeParseWorker(db, cfg, client.app.state.graph, model=FakeModel())
    assert worker.process_once() is True

    # Ensure raw PII was redacted BEFORE calling the LLM.
    assert len(captured_prompts) == 1
    assert "王五" not in captured_prompts[0]
    assert "13711112222" not in captured_prompts[0]

    analysis = client.get(
        f"/api/v1/user/documents/{resume_id}/analysis", headers=user_a
    ).json()
    assert analysis["extractionMode"] == "LLM+RULE"
    assert analysis["modelName"] == "fake-llm-v1"
    skill_names = {s["name"] for s in analysis["extractedSkills"]}
    assert "Redis" in skill_names
    assert "MVCC" in skill_names
    assert "Kubernetes Operator" not in skill_names
    assert {known_ids["Redis"], known_ids["MVCC"]} <= set(analysis["matchedKnowledgeIds"])


def test_graph_aware_disambiguation_prefers_authoritative_hub_and_context():
    catalog = [
        {
            "id": "k-kafka-rocketmq",
            "name": "Kafka",
            "aliases": "",
            "scope": "消息队列",
            "topic": "基础",
            "sourceDocumentName": "rocketmq.md",
            "degree": 1,
            "learningReady": True,
            "readingMode": "BRIEF",
            "summary": "在 RocketMQ 对比中简单提及 Kafka。",
            "neighborNames": ["RocketMQ"],
        },
        {
            "id": "k-apache-kafka",
            "name": "Apache Kafka",
            "aliases": "Kafka",
            "scope": "消息队列",
            "topic": "基本简介",
            "sourceDocumentName": "kafka.md",
            "degree": 10,
            "learningReady": True,
            "readingMode": "TOPIC",
            "summary": "高吞吐分布式发布订阅消息队列系统。",
            "neighborNames": ["分区", "Broker", "消费者组", "位移"],
        },
        {
            "id": "k-offset-mysql",
            "name": "OFFSET",
            "aliases": "",
            "scope": "MySQL",
            "topic": "SQL优化",
            "sourceDocumentName": "mysql.md",
            "degree": 1,
            "learningReady": True,
            "readingMode": "TOPIC",
            "summary": "LIMIT OFFSET 深分页偏移量。",
            "neighborNames": ["索引"],
        },
        {
            "id": "k-offset-kafka",
            "name": "位移",
            "aliases": "Offset",
            "scope": "消息队列",
            "topic": "位移提交",
            "sourceDocumentName": "kafka.md",
            "degree": 4,
            "learningReady": True,
            "readingMode": "TOPIC",
            "summary": "Kafka 消费者记录分区消费进度的偏移量。",
            "neighborNames": ["Apache Kafka", "分区", "消费者组"],
        },
        {
            "id": "k-linux-chmod",
            "name": "chmod",
            "aliases": "",
            "scope": "linux",
            "topic": "Linux 常用命令",
            "sourceDocumentName": "linux.md",
            "degree": 7,
            "learningReady": True,
            "readingMode": "TOPIC",
            "summary": "修改 Linux 文件权限命令。",
            "neighborNames": ["top", "ps"],
        },
        {
            "id": "k-linux-top",
            "name": "top",
            "aliases": "",
            "scope": "linux",
            "topic": "Linux 常用命令",
            "sourceDocumentName": "linux.md",
            "degree": 6,
            "learningReady": True,
            "readingMode": "TOPIC",
            "summary": "实时查看 Linux 进程资源占用。",
            "neighborNames": ["ps", "kill"],
        },
    ]

    result = match_resume_knowledge(
        [
            {
                "id": "s1",
                "name": "Kafka",
                "evidenceQuote": "使用 Kafka 实现异步消息削峰与解耦",
            },
            {
                "id": "s2",
                "name": "Offset",
                "evidenceQuote": "基于 Kafka 消费者组手动提交 Offset 防止消息丢失",
            },
            {
                "id": "s3",
                "name": "Linux",
                "evidenceQuote": "熟悉 Linux 常用命令与线上排查",
            },
            {
                "id": "s4",
                "name": "Elasticsearch",
                "evidenceQuote": "使用 Elasticsearch 构建全文检索",
            },
        ],
        catalog,
    )
    by_name = {s["name"]: s for s in result.skills}

    # Apache Kafka (kafka.md, deg=10, TOPIC) must beat Kafka (rocketmq.md, deg=1, BRIEF).
    assert by_name["Kafka"]["matchedKnowledgeId"] == "k-apache-kafka"
    assert by_name["Kafka"]["matchedKnowledgeName"] == "Apache Kafka"

    # Context co-occurrence disambiguates Offset -> 位移 (kafka.md), not OFFSET (mysql.md).
    assert by_name["Offset"]["matchedKnowledgeId"] == "k-offset-kafka"

    # Broad scope hub fallback links Linux -> linux.md top hubs while truly missing tech stays UNMATCHED.
    assert by_name["Linux"]["matchType"] == "SEMANTIC"
    assert by_name["Linux"]["matchedKnowledgeId"] in {"k-linux-chmod", "k-linux-top"}
    assert by_name["Elasticsearch"]["matchType"] == "UNMATCHED"
