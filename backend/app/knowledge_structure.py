"""Document-local learning paths; shared graph identities never carry a foreign taxonomy."""

import re
import unicodedata

from sqlalchemy import or_, select
from sqlalchemy.orm import defer

from app.models import Document, KnowledgeCandidate
from app.outline import classify_concepts

# A small, explicit Redis curriculum. Rules group existing concepts, never create facts.
REDIS_MODULES = [
    ("基础认知", ["概念与定位", "产品对比"]),
    ("数据类型与命令", ["基础数据类型", "统计类型", "地理空间", "常用命令"]),
    (
        "执行模型与底层结构",
        ["线程模型", "IO 多路复用", "字符串与链表", "字典与哈希", "跳表", "紧凑编码"],
    ),
    ("持久化", ["持久化概览", "RDB 快照", "AOF 日志", "混合持久化", "数据恢复"]),
    ("复制与高可用", ["主从复制", "哨兵与故障转移", "集群与分片"]),
    (
        "缓存设计",
        [
            "缓存异常",
            "一致性与更新",
            "布隆过滤器",
            "缓存工具与多级缓存",
            "热 Key 与大 Key",
            "预热与容量",
        ],
    ),
    ("内存与运维", ["过期策略", "内存淘汰", "性能诊断", "客户端与连接"]),
    ("事务与原子操作", ["事务命令", "Lua 脚本", "Pipeline"]),
    ("业务应用", ["使用场景", "消息队列", "分布式锁", "限流与秒杀"]),
]


def compact(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()


def redis_path(name: str, source_section: str, source_topic: str) -> list[str]:
    """Exact concept names outrank incidental source mentions; headings provide fallback."""
    key, section = compact(name), compact(source_section)
    exact_modules = {
        "rdb": ["持久化", "RDB 快照"],
        "aof": ["持久化", "AOF 日志"],
        "listpack": ["执行模型与底层结构", "紧凑编码"],
        "quicklist": ["执行模型与底层结构", "紧凑编码"],
        "连锁更新": ["执行模型与底层结构", "紧凑编码"],
        "整数集合": ["执行模型与底层结构", "紧凑编码"],
        "字典": ["执行模型与底层结构", "字典与哈希"],
        "sds": ["执行模型与底层结构", "字符串与链表"],
        "rratelimiter": ["业务应用", "限流与秒杀"],
        "消息队列": ["业务应用", "消息队列"],
        "延迟双删": ["缓存设计", "一致性与更新"],
        "pub/sub机制": ["缓存设计", "一致性与更新"],
        "数据一致性": ["缓存设计", "一致性与更新"],
    }
    if key in exact_modules:
        return exact_modules[key]
    aliases = [
        (("Redis",), ["基础认知", "概念与定位"]),
        (
            (
                "字符串",
                "String",
                "列表",
                "List",
                "哈希",
                "Hash",
                "集合",
                "有序集合",
                "zset",
            ),
            ["数据类型与命令", "基础数据类型"],
        ),
        (("Bitmap", "HyperLogLog"), ["数据类型与命令", "统计类型"]),
        (("GEO", "Geohash"), ["数据类型与命令", "地理空间"]),
        (
            (
                "Guava Cache",
                "Caffeine",
                "Memcached",
                "Ehcache",
                "CacheManager",
                "本地缓存",
                "二级缓存",
            ),
            ["缓存设计", "缓存工具与多级缓存"],
        ),
        (("持久化",), ["持久化", "持久化概览"]),
        (("内存淘汰策略", "LRU", "LFU"), ["内存与运维", "内存淘汰"]),
        (("Lua 脚本",), ["事务与原子操作", "Lua 脚本"]),
        (("Pipeline",), ["事务与原子操作", "Pipeline"]),
        (
            ("布隆过滤器", "哈希函数", "位数组", "计数布隆过滤器", "误判"),
            ["缓存设计", "布隆过滤器"],
        ),
        (
            ("限流", "令牌桶算法", "滑动窗口限流", "固定窗口限流", "秒杀", "削峰"),
            ["业务应用", "限流与秒杀"],
        ),
    ]
    for names, path in aliases:
        if key in {compact(n) for n in names}:
            return path
    rules = [
        (r"lua", ["事务与原子操作", "Lua 脚本"]),
        (r"pipeline|管道", ["事务与原子操作", "Pipeline"]),
        (r"分布式锁|redisson|看门狗|redlock|setnx", ["业务应用", "分布式锁"]),
        (
            r"支持事务|事务的原理|事务有|事务为什么|事务满足|事务的acid",
            ["事务与原子操作", "事务命令"],
        ),
        (r"限流|秒杀|削峰", ["业务应用", "限流与秒杀"]),
        (r"消息队列", ["业务应用", "消息队列"]),
        (r"缓存数据库|本地缓存|多级缓存|二级缓存", ["缓存设计", "缓存工具与多级缓存"]),
        (r"布隆过滤器", ["缓存设计", "布隆过滤器"]),
        (r"一致性|删除缓存|更新缓存", ["缓存设计", "一致性与更新"]),
        (r"缓存击穿|缓存穿透|缓存雪崩", ["缓存设计", "缓存异常"]),
        (r"热key|大key", ["缓存设计", "热 Key 与大 Key"]),
        (r"预热|无底洞", ["缓存设计", "预热与容量"]),
        (r"内存淘汰|lru|lfu|内存不足", ["内存与运维", "内存淘汰"]),
        (r"过期策略|过期机制", ["内存与运维", "过期策略"]),
        (r"客户端宕机|keepalive|连接池", ["内存与运维", "客户端与连接"]),
        (r"发生阻塞|全部找出来|qps", ["内存与运维", "性能诊断"]),
        (r"混合持久化", ["持久化", "混合持久化"]),
        (r"恢复数据", ["持久化", "数据恢复"]),
        (r"aof|刷盘|fsync", ["持久化", "AOF 日志"]),
        (r"rdb|快照", ["持久化", "RDB 快照"]),
        (r"持久化", ["持久化", "持久化概览"]),
        (r"哨兵|选举|主节点.*挑选", ["复制与高可用", "哨兵与故障转移"]),
        (r"主从|同步|脑裂", ["复制与高可用", "主从复制"]),
        (r"集群|cluster|分区|分片", ["复制与高可用", "集群与分片"]),
        (r"跳表|span", ["执行模型与底层结构", "跳表"]),
        (r"字典|哈希冲突|rehash", ["执行模型与底层结构", "字典与哈希"]),
        (
            r"listpack|ziplist|quicklist|压缩列表|连锁更新|lzf",
            ["执行模型与底层结构", "紧凑编码"],
        ),
        (r"原生字符串|sds|链表", ["执行模型与底层结构", "字符串与链表"]),
        (r"io多路|select|epoll|poll", ["执行模型与底层结构", "IO 多路复用"]),
        (r"单线程|多线程|为什么快", ["执行模型与底层结构", "线程模型"]),
        (r"数据类型|介绍下geo", ["数据类型与命令", "基础数据类型"]),
        (r"常用命令|set命令|incr命令|sadd命令", ["数据类型与命令", "常用命令"]),
        (r"可以用来干什么|哪里用到了redis", ["业务应用", "使用场景"]),
    ]
    for pattern, path in rules:
        if re.search(pattern, section):
            return path
    fallback = {
        "基础": ["基础认知", "概念与定位"],
        "底层结构": ["执行模型与底层结构", "字符串与链表"],
    }
    return fallback.get(source_topic, [source_topic or "待归类"])


def structure_path(node, document, concept):
    source_section = concept.get("sectionPath", "")
    topic = concept.get("topic") or node.get("topic") or "待归类"
    is_redis = "redis" in compact(document.scope) or bool(
        re.search(r"(^|[\W_])redis([\W_]|$)", document.original_name.casefold())
    )
    reference = bool(
        node.get("sourceId") and node.get("sourceId") != document.source_id
    )
    if reference:
        path = ["关联基础", node.get("scope") or "其他文档"]
        order = [999, 0]
    elif is_redis:
        path = redis_path(node["name"], source_section, topic)
        roots = [root for root, _ in REDIS_MODULES]
        root_order = roots.index(path[0]) if path[0] in roots else 998
        modules = REDIS_MODULES[root_order][1] if root_order < len(roots) else []
        order = [
            root_order,
            modules.index(path[1]) if len(path) > 1 and path[1] in modules else 0,
        ]
    else:
        path, order = [topic], [concept.get("topicOrder", 10000)]
    # Core concepts precede implementation parameters within a learning module.
    core = {
        "持久化",
        "rdb",
        "aof",
        "混合持久化",
        "单线程",
        "io多路复用",
        "字典",
        "压缩列表",
        "quicklist",
        "listpack",
        "哨兵",
        "rediscluster",
        "布隆过滤器",
        "缓存击穿",
        "cacheaside",
        "本地缓存",
        "内存淘汰策略",
        "分布式锁",
        "限流",
        "lua脚本",
        "pipeline",
    }
    basics = {
        "字符串": 0,
        "列表": 1,
        "哈希": 2,
        "集合": 3,
        "zset": 4,
        "bitmap": 0,
        "hyperloglog": 1,
        "geo": 0,
        "geohash": 1,
    }
    order.append(
        basics.get(compact(node["name"]), 0 if compact(node["name"]) in core else 1000)
    )
    return {
        "documentId": document.id,
        "documentName": document.name,
        "scope": document.scope,
        "path": path,
        "order": order,
        "sourceSection": source_section,
        "reference": reference,
    }


def knowledge_paths(db, nodes: list[dict], document_id=""):
    ids = {n["id"] for n in nodes}
    if not ids:
        return {}
    query = (
        select(KnowledgeCandidate, Document)
        .options(defer(Document.segments))
        .join(Document, Document.id == KnowledgeCandidate.document_id)
        .where(
            KnowledgeCandidate.kind == "CONCEPT",
            KnowledgeCandidate.status == "APPROVED",
            or_(
                KnowledgeCandidate.created_knowledge_id.in_(ids),
                KnowledgeCandidate.matched_id.in_(ids),
            ),
            Document.deleted_at.is_(None),
        )
    )
    if document_id:
        query = query.where(Document.id == document_id)
    records = db.execute(query).all()
    grouped = {}
    documents = {}
    for candidate, document in records:
        identifier = candidate.created_knowledge_id or candidate.matched_id
        if identifier not in (document.knowledge_ids or []):
            continue
        documents[document.id] = document
        grouped.setdefault((document.id, identifier), []).extend(
            candidate.evidence or []
        )
    # Include explicit graph members without concept candidates as reference entries.
    membership_query = (
        select(Document)
        .options(defer(Document.segments))
        .where(Document.deleted_at.is_(None))
    )
    if document_id:
        membership_query = membership_query.where(Document.id == document_id)
    for document in db.scalars(membership_query):
        if document_id and document.id != document_id:
            continue
        members = ids.intersection(document.knowledge_ids or [])
        if members:
            documents[document.id] = document
            for identifier in members:
                grouped.setdefault((document.id, identifier), [])
    result = {}
    for doc_id, document in documents.items():
        concepts = [
            {
                "id": n["id"],
                "name": n["name"],
                "topic": "",
                "evidence": grouped[(doc_id, n["id"])],
            }
            for n in nodes
            if (doc_id, n["id"]) in grouped
        ]
        classify_concepts(
            concepts,
            document.segments or [],
            getattr(document, "original_name", "") or getattr(document, "name", ""),
        )
        by_id = {n["id"]: n for n in nodes}
        for concept in concepts:
            result.setdefault(concept["id"], []).append(
                structure_path(by_id[concept["id"]], document, concept)
            )
    return result
