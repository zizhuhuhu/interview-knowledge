"""Multi-stage hybrid entity linking and graph-aware knowledge matching.

Matches recognized resume technologies against ``PUBLISHED`` public ``Knowledge``
nodes using an explainable four-stage pipeline:
1. **Multi-Candidate Recall**: builds multi-valued inverted indices over node
   names, un-namespaced semantic keys, aliases, singular/plural variants,
   curated synonyms, and domain/topic hub groups (never dropping collisions
   via ``setdefault``).
2. **Graph-Aware Entity Disambiguation**: when multiple public nodes share a
   surface form (e.g. ``Apache Kafka`` in ``kafka.md`` with alias ``Kafka`` and
   degree 10 vs a passing mention ``Kafka`` in ``rocketmq.md`` with degree 1),
   ranks candidates using a four-factor score combining:
   - Lexical fidelity (``S_lex``)
   - Graph centrality & document/scope authority (``S_auth``)
   - Learning profile readiness & depth (``S_rich``)
   - Resume context co-occurrence (``S_ctx``)
3. **Hybrid Semantic Fallback**: strict ASCII word-boundary whole-term matching,
   lightweight BM25 + bigram Jaccard similarity, and domain/topic hub fallback
   for broad technologies (e.g. ``Linux``, ``Git``, ``HTTP``).
4. **Catalog-Aware Auto-Sync**: lightweight ``catalog_signature`` + fast
   in-place re-matching when the public knowledge base grows, without re-calling
   the LLM for resume extraction.
"""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select

from app.models import Document, LearningProfile, LearningVersion, ResumeAnalysis, utcnow

logger = logging.getLogger(__name__)

MATCHER_VERSION = "hybrid-kg-v2.3"

SYNONYM_MAP: dict[str, list[str]] = {
    "springboot": ["spring boot", "springboot"],
    "springcloud": ["spring cloud", "springcloud"],
    "springmvc": ["spring mvc", "springmvc"],
    "springrediscache": ["spring cache", "redis"],
    "jmm": ["java内存模型", "java 内存模型", "jmm"],
    "gc": ["垃圾回收", "垃圾收集", "garbage collection", "gc"],
    "b+树": ["b+tree", "bplus树", "b+树索引", "b+树"],
    "cas": ["compare and swap", "无锁", "cas"],
    "aqs": ["abstractqueuedsynchronizer", "aqs"],
    "mvcc": ["多版本并发控制", "mvcc"],
    "k8s": ["kubernetes", "k8s"],
    "es": ["elasticsearch", "es"],
    "mq": ["消息队列", "mq"],
    "kafka": ["apache kafka", "kafka"],
    "rocketmq": ["apache rocketmq", "rocketmq"],
    "redis分布式锁": ["分布式锁", "redisson", "redis 分布式锁"],
    "线程池": ["threadpoolexecutor", "java线程池", "线程池"],
    "concurrenthashmap": ["concurrent hashmap", "concurrenthashmap"],
    "hashmap": ["hash map", "hashmap"],
    "threadlocal": ["threadlocal", "threadlocals", "threadlocalmap"],
    "threadlocals": ["threadlocal", "threadlocals", "threadlocalmap"],
    "synchronized": ["悲观锁", "对象锁", "synchronized"],
    "volatile": ["可见性", "内存屏障", "volatile"],
    "rdb": ["redis持久化", "rdb快照", "rdb"],
    "aof": ["redis持久化", "aof日志", "aof"],
    "lua": ["lua脚本", "lua"],
    "二级缓存": ["本地缓存", "caffeine"],
    "布隆过滤器": ["布隆过滤器", "bloomfilter"],
    "rag": ["rag", "检索增强生成"],
    "向量检索": ["向量数据库", "rag"],
    "ioc": ["ioc", "控制反转"],
    "aop": ["aop", "面向切面编程"],
    "jwt": ["jwt", "token"],
    "http": ["http", "http协议是无状态的", "http/1.1", "http/2.0", "http/3.0"],
    "tcp": ["tcp", "tcp三次握手"],
    "aiagent": ["agent", "ai agent"],
}

# Short/ambiguous English words that must NEVER match via loose containment
# inside a longer unrelated phrase (e.g. "Spring Cloud Stream" != Java 8 Stream,
# "Plan-and-Execute" != Redis execute, "Map-Reduce" != Java Reduce).
STRICT_EXACT_ONLY_TERMS = {
    "stream",
    "set",
    "map",
    "list",
    "reduce",
    "exec",
    "execute",
    "socket",
    "ask",
    "multi",
    "thread",
    "key",
    "value",
    "lock",
    "cache",
    "index",
    "sql",
    "io",
    "gc",
    "cas",
}

_SPLIT_COMPOSITE_RE = re.compile(r"\s*(?:[+＋/、,&]|与|和)\s*")
_PAREN_RE = re.compile(r"[（(]([^()（）]{1,40})[）)]")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_TOPIC_SUFFIX_RE = re.compile(r"(?:常用命令|系统管理|基础|进阶|原理|简介|概念|应用|机制)$")


def normalize_key(text: str) -> str:
    return re.sub(r"[\s\-_./（）()【】\[\]·:：,，]+", "", (text or "").strip().lower())


def _singular_variants(norm: str) -> list[str]:
    variants = [norm]
    if len(norm) >= 5 and norm.isascii():
        if norm.endswith("s") and not norm.endswith("ss"):
            variants.append(norm[:-1])
        else:
            variants.append(norm + "s")
    return variants


def _split_aliases(raw) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return [part.strip() for part in re.split(r"[,，;；/]", str(raw)) if part.strip()]


def _ngrams(text: str) -> set[str]:
    norm = normalize_key(text)
    if not norm:
        return set()
    if len(norm) <= 2:
        return {norm}
    return {norm[i : i + 2] for i in range(len(norm) - 1)}


def _word_tokens(text: str) -> list[str]:
    return re.findall(
        r"[a-z0-9]+(?:[+.#][a-z0-9]+)*|[\u4e00-\u9fff]{2,}", (text or "").lower()
    )


def _context_tokens(text: str) -> set[str]:
    raw_tokens = _word_tokens(text)
    tokens: set[str] = set()
    for tok in raw_tokens:
        norm = normalize_key(tok)
        if len(norm) >= 2:
            tokens.add(norm)
        if _CJK_RE.search(tok) and len(tok) > 2:
            for i in range(len(tok) - 1):
                tokens.add(tok[i : i + 2])
    return tokens


def _contains_whole_term(haystack: str, needle: str) -> bool:
    """Check whether ``needle`` appears in ``haystack`` respecting ASCII boundaries.

    Prevents ``thread`` matching ``ThreadLocal``, ``Redis Set`` matching
    ``Redis SETNX``, ``ASK`` matching ``TaskDecorator``, and ``Socket``
    matching ``WebSocket``.
    """
    clean_needle = needle.strip()
    clean_hay = haystack.strip()
    if not clean_needle or not clean_hay:
        return False
    if clean_needle.lower() not in clean_hay.lower() and (
        " " not in clean_needle
        or normalize_key(clean_needle) not in normalize_key(clean_hay)
    ):
        return False
    escaped = re.escape(clean_needle)
    escaped = re.sub(r"\\\s+", r"\\s+", escaped)
    starts_ascii = clean_needle[0].isascii() and clean_needle[0].isalnum()
    ends_ascii = clean_needle[-1].isascii() and clean_needle[-1].isalnum()
    prefix = r"(?<![A-Za-z0-9_])" if starts_ascii else ""
    suffix = r"(?![A-Za-z0-9_])" if ends_ascii else ""
    return bool(re.search(prefix + escaped + suffix, clean_hay, re.IGNORECASE))


def _split_candidate_parts(query: str) -> list[str]:
    """Extract atomic sub-phrases from composite tech labels like 'ThreadLocal + Redis 二级缓存'."""
    parts: list[str] = []
    seen: set[str] = set()

    def add(piece: str) -> None:
        cleaned = piece.strip(" -–—·:：,，")
        key = normalize_key(cleaned)
        if len(key) >= 2 and key not in seen:
            seen.add(key)
            parts.append(cleaned)

    add(query)
    # Expand shared-prefix CJK slash lists like "缓存穿透/击穿/雪崩" -> "缓存击穿", "缓存雪崩".
    for m in re.finditer(
        r"([\u4e00-\u9fff]{2})([\u4e00-\u9fff]{2})((?:\s*[/、]\s*[\u4e00-\u9fff]{2})+)",
        query,
    ):
        prefix = m.group(1)
        tail_items = re.findall(r"[\u4e00-\u9fff]{2}", m.group(3))
        for item in tail_items:
            add(prefix + item)

    for match in _PAREN_RE.findall(query):
        add(match)
    without_parens = _PAREN_RE.sub(" ", query).strip()
    if without_parens and without_parens != query:
        add(without_parens)

    for chunk in _SPLIT_COMPOSITE_RE.split(without_parens):
        add(chunk)
        tokens = _word_tokens(chunk)
        if len(tokens) >= 2:
            for tok in tokens:
                add(tok)

    return parts


def _semantic_score(query: str, target_terms: list[str]) -> float:
    q_norm = normalize_key(query)
    if len(q_norm) < 2:
        return 0.0
    q_grams = _ngrams(query)
    q_tokens = set(_word_tokens(query))
    best = 0.0

    for term in target_terms:
        t_clean = term.strip()
        t_norm = normalize_key(t_clean)
        if len(t_norm) < 2:
            continue

        if t_norm in STRICT_EXACT_ONLY_TERMS and q_norm != t_norm:
            continue

        if _contains_whole_term(query, t_clean) and (
            len(t_norm) >= 3 or bool(_CJK_RE.search(t_norm))
        ):
            ratio = min(len(t_norm), len(q_norm)) / max(len(t_norm), len(q_norm))
            specificity = min(1.0, len(t_norm) / 6.0)
            score = 0.76 + 0.12 * ratio + 0.04 * specificity
            best = max(best, score)

        if (
            q_norm not in STRICT_EXACT_ONLY_TERMS
            and _contains_whole_term(t_clean, query)
            and (len(q_norm) >= 3 or bool(_CJK_RE.search(q_norm)))
        ):
            ratio = min(len(t_norm), len(q_norm)) / max(len(t_norm), len(q_norm))
            if ratio >= 0.45:
                score = 0.76 + 0.14 * ratio
                best = max(best, score)

        t_grams = _ngrams(t_clean)
        if q_grams and t_grams and min(len(q_norm), len(t_norm)) >= 4:
            union = q_grams | t_grams
            jaccard = len(q_grams & t_grams) / len(union)
            if jaccard >= 0.58:
                score = 0.70 + 0.22 * jaccard
                best = max(best, score)

        t_tokens = set(_word_tokens(t_clean))
        if q_tokens and t_tokens and len(t_tokens) >= 2:
            overlap = len(q_tokens & t_tokens) / max(len(q_tokens), len(t_tokens))
            if overlap >= 0.6:
                score = 0.74 + 0.16 * overlap
                best = max(best, score)

    return round(min(best, 0.91), 2)


class _BM25Index:
    """Lightweight BM25 lexical index over public node titles, aliases, and topics."""

    def __init__(self, entries: list[tuple[dict, list[str]]], k1: float = 1.4, b: float = 0.65):
        self.entries = entries
        self.k1 = k1
        self.b = b
        self.doc_freqs: Counter[str] = Counter()
        self.term_freqs: list[Counter[str]] = []
        self.doc_lens: list[int] = []
        for node, terms in entries:
            toks: list[str] = []
            for t in terms:
                toks.extend(_word_tokens(t))
            topic = str(node.get("topic") or "")
            scope = str(node.get("scope") or "")
            if topic:
                toks.extend(_word_tokens(topic))
            if scope:
                toks.extend(_word_tokens(scope))
            tf = Counter(toks)
            self.term_freqs.append(tf)
            self.doc_lens.append(sum(tf.values()))
            for tok in tf:
                self.doc_freqs[tok] += 1
        self.n_docs = len(entries)
        self.avg_dl = (sum(self.doc_lens) / self.n_docs) if self.n_docs else 1.0

    def search(self, query: str, *, top_k: int = 5) -> list[tuple[dict, float]]:
        q_tokens = [
            t for t in _word_tokens(query) if normalize_key(t) not in STRICT_EXACT_ONLY_TERMS
        ]
        if not q_tokens or not self.n_docs:
            return []
        q_set = set(q_tokens)
        scored: list[tuple[dict, float]] = []
        max_possible = 0.0
        for tok in q_set:
            df = self.doc_freqs.get(tok, 0)
            if df == 0:
                continue
            idf = math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))
            max_possible += idf * (self.k1 + 1.0)
        if max_possible <= 0:
            return []

        for idx, (node, terms) in enumerate(self.entries):
            tf = self.term_freqs[idx]
            matched_toks = q_set & tf.keys()
            if not matched_toks:
                continue
            # Require meaningful term overlap with the node's own name/aliases (not only scope).
            name_tokens = set()
            for t in terms:
                name_tokens.update(_word_tokens(t))
            if not (matched_toks & name_tokens):
                continue
            dl = self.doc_lens[idx] or 1
            raw = 0.0
            for tok in matched_toks:
                df = self.doc_freqs[tok]
                idf = math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))
                freq = tf[tok]
                raw += idf * (freq * (self.k1 + 1.0)) / (
                    freq + self.k1 * (1.0 - self.b + self.b * dl / self.avg_dl)
                )
            norm_score = raw / max_possible
            coverage = len(matched_toks & name_tokens) / max(len(q_set), 1)
            combined = 0.55 * norm_score + 0.45 * coverage
            if combined >= 0.62:
                scored.append((node, round(min(0.89, 0.72 + 0.22 * combined), 2)))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]


@dataclass(frozen=True)
class KnowledgeMatchResult:
    skills: list[dict]
    matched_knowledge_ids: list[str]
    unmatched_skills: list[dict]


def _authority_score(node: dict, q_norm: str, max_degree: int) -> float:
    degree = int(node.get("degree") or 0)
    if max_degree > 0:
        deg_score = math.log1p(degree) / math.log1p(max_degree)
    else:
        deg_score = 0.5

    bonus = 0.0
    doc_name = str(node.get("sourceDocumentName") or "").strip()
    doc_stem = normalize_key(Path(doc_name).stem) if doc_name else ""
    scope_norm = normalize_key(str(node.get("scope") or ""))
    topic_norm = normalize_key(str(node.get("topic") or ""))
    if q_norm and (
        (doc_stem and (doc_stem == q_norm or q_norm in doc_stem or doc_stem in q_norm and len(doc_stem) >= 4))
        or (scope_norm and scope_norm == q_norm)
        or (topic_norm and topic_norm == q_norm)
    ):
        bonus = 0.35
    return min(1.0, deg_score + bonus)


def _richness_score(node: dict) -> float:
    if "learningReady" not in node and "readingMode" not in node:
        return 0.5
    ready = bool(node.get("learningReady"))
    mode = str(node.get("readingMode") or "").upper()
    if ready and mode == "BRIEF":
        return 0.45
    if ready:
        return 1.0
    return 0.15


def _context_score(node: dict, skill_ctx_tokens: set[str]) -> float:
    if not skill_ctx_tokens:
        return 0.0
    node_ctx_parts = [
        str(node.get("scope") or ""),
        str(node.get("topic") or ""),
        str(node.get("sourceDocumentName") or ""),
        str(node.get("summary") or "")[:180],
    ]
    neighbors = node.get("neighborNames") or []
    if isinstance(neighbors, list) and neighbors:
        node_ctx_parts.append(" ".join(str(x) for x in neighbors[:12]))
    node_tokens = _context_tokens(" ".join(node_ctx_parts))
    if not node_tokens:
        return 0.0
    overlap = len(skill_ctx_tokens & node_tokens)
    denom = max(1, min(len(skill_ctx_tokens), 8))
    return min(1.0, overlap / denom)


def _disambiguate_candidates(
    candidates: list[tuple[dict, str, float]],
    *,
    q_norm: str,
    skill_ctx_tokens: set[str],
    max_degree: int,
) -> tuple[dict, str, float, float]:
    """Select the single best authoritative node among colliding candidates.

    Combines lexical fidelity, graph centrality & document authority,
    learning profile depth, and resume context co-occurrence:
        rank = 0.40 * S_lex + 0.30 * S_auth + 0.15 * S_rich + 0.15 * S_ctx
    """
    best_item: tuple[dict, str, float, float] | None = None
    for node, mtype, lex_score in candidates:
        s_auth = _authority_score(node, q_norm, max_degree)
        s_rich = _richness_score(node)
        s_ctx = _context_score(node, skill_ctx_tokens)
        rank = 0.38 * lex_score + 0.22 * s_auth + 0.13 * s_rich + 0.27 * s_ctx
        tie_breaker = (
            rank,
            int(node.get("degree") or 0),
            lex_score,
            len(normalize_key(str(node.get("name") or ""))),
        )
        if best_item is None or tie_breaker > (
            best_item[3],
            int(best_item[0].get("degree") or 0),
            best_item[2],
            len(normalize_key(str(best_item[0].get("name") or ""))),
        ):
            best_item = (node, mtype, lex_score, round(rank, 4))
    assert best_item is not None
    return best_item


def _match_single_part(
    part: str,
    exact_index: dict[str, list[dict]],
    alias_index: dict[str, list[dict]],
    node_terms: list[tuple[dict, list[str]]],
    bm25: _BM25Index,
    *,
    allow_strict_exact: bool,
    skill_ctx_tokens: set[str],
    max_degree: int,
) -> tuple[dict | None, str, float]:
    norm = normalize_key(part)
    if not norm:
        return None, "UNMATCHED", 0.0

    if not allow_strict_exact and norm in STRICT_EXACT_ONLY_TERMS:
        return None, "UNMATCHED", 0.0

    # Pool exact-name, exact-alias, and curated synonym hits together so context
    # disambiguation compares e.g. "二级缓存" -> "earlySingletonObjects" (Spring)
    # vs "本地缓存" (Redis) instead of blindly locking onto the first alias hit.
    direct_pool: list[tuple[dict, str, float]] = []
    seen_ids: set[str] = set()
    has_exact = False
    for node in exact_index.get(norm, []):
        nid = str(node["id"])
        if nid not in seen_ids:
            seen_ids.add(nid)
            has_exact = True
            direct_pool.append((node, "EXACT", 1.0))
    for node in alias_index.get(norm, []):
        nid = str(node["id"])
        if nid not in seen_ids:
            seen_ids.add(nid)
            direct_pool.append((node, "ALIAS", 0.98))
    if not has_exact:
        for syn in SYNONYM_MAP.get(norm, []):
            syn_norm = normalize_key(syn)
            for node in exact_index.get(syn_norm, []):
                nid = str(node["id"])
                if nid not in seen_ids:
                    seen_ids.add(nid)
                    direct_pool.append((node, "ALIAS", 0.95))
            for node in alias_index.get(syn_norm, []):
                nid = str(node["id"])
                if nid not in seen_ids:
                    seen_ids.add(nid)
                    direct_pool.append((node, "ALIAS", 0.93))

    if direct_pool:
        disambig_ctx = (skill_ctx_tokens - _context_tokens(part)) or skill_ctx_tokens
        node, mtype, lex_score, _ = _disambiguate_candidates(
            direct_pool,
            q_norm=norm,
            skill_ctx_tokens=disambig_ctx,
            max_degree=max_degree,
        )
        # Keep display score crisp: 1.0 for EXACT, 0.95 for ALIAS.
        display_score = 1.0 if mtype == "EXACT" else 0.95
        return node, mtype, display_score

    # Singular/plural variants and curated domain synonyms.
    variant_pool: list[tuple[dict, str, float]] = []
    for variant in _singular_variants(norm)[1:]:
        for node in exact_index.get(variant, []):
            nid = str(node["id"])
            if nid not in seen_ids:
                seen_ids.add(nid)
                variant_pool.append((node, "ALIAS", 0.94))
        for node in alias_index.get(variant, []):
            nid = str(node["id"])
            if nid not in seen_ids:
                seen_ids.add(nid)
                variant_pool.append((node, "ALIAS", 0.93))

    for syn in SYNONYM_MAP.get(norm, []):
        syn_norm = normalize_key(syn)
        for node in exact_index.get(syn_norm, []):
            nid = str(node["id"])
            if nid not in seen_ids:
                seen_ids.add(nid)
                variant_pool.append((node, "ALIAS", 0.94))
        for node in alias_index.get(syn_norm, []):
            nid = str(node["id"])
            if nid not in seen_ids:
                seen_ids.add(nid)
                variant_pool.append((node, "ALIAS", 0.92))

    if variant_pool:
        node, mtype, lex_score, _ = _disambiguate_candidates(
            variant_pool,
            q_norm=norm,
            skill_ctx_tokens=skill_ctx_tokens,
            max_degree=max_degree,
        )
        return node, mtype, lex_score

    # Semantic recall: whole-term boundary + bigram Jaccard + BM25.
    semantic_pool: list[tuple[dict, str, float]] = []
    if node_terms:
        for node, terms in node_terms:
            score = _semantic_score(part, terms)
            if score >= 0.76:
                nid = str(node["id"])
                if nid not in seen_ids:
                    seen_ids.add(nid)
                    semantic_pool.append((node, "SEMANTIC", score))

    if not semantic_pool and len(norm) >= 3:
        for node, bm_score in bm25.search(part, top_k=4):
            nid = str(node["id"])
            if nid not in seen_ids:
                seen_ids.add(nid)
                semantic_pool.append((node, "SEMANTIC", bm_score))

    if semantic_pool:
        node, mtype, lex_score, _ = _disambiguate_candidates(
            semantic_pool,
            q_norm=norm,
            skill_ctx_tokens=skill_ctx_tokens,
            max_degree=max_degree,
        )
        return node, mtype, lex_score

    return None, "UNMATCHED", 0.0


def _record_hit(
    sub_matches: list[tuple[dict, str, float]],
    seen_sub_ids: set[str],
    node: dict,
    mtype: str,
    mscore: float,
) -> None:
    nid = str(node["id"])
    if nid not in seen_sub_ids:
        seen_sub_ids.add(nid)
        sub_matches.append((node, mtype, mscore))


def _dedupe_colliding_sub_hits(
    hits: list[tuple[dict, str, float]],
    *,
    q_norm: str,
    skill_ctx_tokens: set[str],
    max_degree: int,
) -> list[tuple[dict, str, float]]:
    """Collapse duplicate-concept hits (e.g. two '分布式锁' nodes) to the best hub."""
    groups: dict[str, list[tuple[dict, str, float]]] = {}
    for hit in hits:
        node = hit[0]
        canonical = normalize_key(str(node.get("name") or ""))
        groups.setdefault(canonical, []).append(hit)
    deduped: list[tuple[dict, str, float]] = []
    for group in groups.values():
        if len(group) == 1:
            deduped.append(group[0])
        else:
            best_node, best_type, best_lex, _ = _disambiguate_candidates(
                group,
                q_norm=q_norm,
                skill_ctx_tokens=skill_ctx_tokens,
                max_degree=max_degree,
            )
            deduped.append((best_node, best_type, best_lex))
    return deduped


def match_resume_knowledge(
    tech_points: list[dict], catalog_nodes: list[dict]
) -> KnowledgeMatchResult:
    """Match recognized tech points against PUBLISHED public knowledge nodes."""
    exact_index: dict[str, list[dict]] = {}
    alias_index: dict[str, list[dict]] = {}
    scope_topic_index: dict[str, list[dict]] = {}
    node_terms: list[tuple[dict, list[str]]] = []
    max_degree = max((int(n.get("degree") or 0) for n in catalog_nodes), default=0)

    for node in catalog_nodes:
        node_id = str(node.get("id") or "").strip()
        name = str(node.get("name") or "").strip()
        if not node_id or not name:
            continue
        sem_key = str(node.get("semanticKey") or "").strip()
        aliases = _split_aliases(node.get("aliases"))
        name_norm = normalize_key(name)
        if name_norm:
            exact_index.setdefault(name_norm, []).append(node)
        if sem_key and ":" not in sem_key:
            sem_norm = normalize_key(sem_key)
            if sem_norm:
                exact_index.setdefault(sem_norm, []).append(node)
        for alias in aliases:
            norm = normalize_key(alias)
            if norm:
                alias_index.setdefault(norm, []).append(node)

        # Build domain/topic hub index for broad skills like "Linux", "Git", "HTTP".
        scope_norm = normalize_key(str(node.get("scope") or ""))
        if scope_norm and len(scope_norm) >= 2:
            scope_topic_index.setdefault(scope_norm, []).append(node)
        doc_name = str(node.get("sourceDocumentName") or "").strip()
        if doc_name:
            doc_stem = normalize_key(Path(doc_name).stem)
            if doc_stem and len(doc_stem) >= 3:
                scope_topic_index.setdefault(doc_stem, []).append(node)
        topic_raw = str(node.get("topic") or "").strip()
        if topic_raw:
            topic_norm = normalize_key(topic_raw)
            if topic_norm and len(topic_norm) >= 2:
                scope_topic_index.setdefault(topic_norm, []).append(node)
            stripped = normalize_key(_TOPIC_SUFFIX_RE.sub("", topic_raw))
            if stripped and len(stripped) >= 2 and stripped != topic_norm:
                scope_topic_index.setdefault(stripped, []).append(node)

        node_terms.append((node, [name, *aliases]))

    bm25 = _BM25Index(node_terms)

    enriched: list[dict] = []
    matched_ids: list[str] = []
    seen_matched: set[str] = set()
    unmatched: list[dict] = []

    for point in tech_points:
        name = str(point.get("name") or "").strip()
        q_norm = normalize_key(name)
        skill_ctx = " ".join(
            [
                name,
                str(point.get("evidenceQuote") or ""),
                str(point.get("projectName") or ""),
                str(point.get("category") or ""),
            ]
        )
        skill_ctx_tokens = _context_tokens(skill_ctx)

        # 1. Direct match on the full skill name first (multi-candidate disambiguated).
        primary_node, match_type, match_score = _match_single_part(
            name,
            exact_index,
            alias_index,
            node_terms,
            bm25,
            allow_strict_exact=True,
            skill_ctx_tokens=skill_ctx_tokens,
            max_degree=max_degree,
        )

        sub_matches: list[tuple[dict, str, float]] = []
        seen_sub_ids: set[str] = set()

        if primary_node is not None and match_type in {"EXACT", "ALIAS"}:
            _record_hit(sub_matches, seen_sub_ids, primary_node, match_type, match_score)
        else:
            # 2. Decompose composite skills into atomic sub-parts and disambiguate each.
            parts = _split_candidate_parts(name)
            for part in parts[1:]:
                p_node, p_type, p_score = _match_single_part(
                    part,
                    exact_index,
                    alias_index,
                    node_terms,
                    bm25,
                    allow_strict_exact=False,
                    skill_ctx_tokens=skill_ctx_tokens,
                    max_degree=max_degree,
                )
                if p_node is not None and p_type in {"EXACT", "ALIAS"}:
                    _record_hit(sub_matches, seen_sub_ids, p_node, p_type, p_score)

            # 3. Whole-term boundary scan against composite skills (grouped & disambiguated
            # per matched term so duplicate nodes never both flood the same skill).
            term_hits: dict[str, list[tuple[dict, str, float]]] = {}
            for node, terms in node_terms:
                for idx, term in enumerate(terms):
                    t_norm = normalize_key(term)
                    if (
                        len(t_norm) < 2
                        or t_norm in STRICT_EXACT_ONLY_TERMS
                        or (t_norm.isascii() and len(t_norm) < 3)
                    ):
                        continue
                    if _contains_whole_term(name, term):
                        term_hits.setdefault(t_norm, []).append(
                            (
                                node,
                                "EXACT" if idx == 0 else "ALIAS",
                                0.98 if idx == 0 else 0.95,
                            )
                        )
                        break
            for t_norm, cand_list in term_hits.items():
                # Include synonym peers in the same disambiguation pool when the matched term
                # is an alias/synonym (e.g. "二级缓存" -> Redis 本地缓存 vs Spring earlySingletonObjects).
                if t_norm in SYNONYM_MAP:
                    existing_cids = {str(n["id"]) for n, _, _ in cand_list}
                    for syn in SYNONYM_MAP[t_norm]:
                        syn_norm = normalize_key(syn)
                        for syn_node in exact_index.get(syn_norm, []):
                            if str(syn_node["id"]) not in existing_cids:
                                existing_cids.add(str(syn_node["id"]))
                                cand_list.append((syn_node, "ALIAS", 0.94))
                disambig_ctx = (skill_ctx_tokens - _context_tokens(t_norm)) or skill_ctx_tokens
                best_node, best_type, best_lex, _ = _disambiguate_candidates(
                    cand_list,
                    q_norm=t_norm,
                    skill_ctx_tokens=disambig_ctx,
                    max_degree=max_degree,
                )
                _record_hit(sub_matches, seen_sub_ids, best_node, best_type, best_lex)

            # 4. Domain / topic hub fallback when a broad technology matches an uploaded
            # document's scope or topic cleanly (e.g. "Linux", "Git", "HTTP").
            if not sub_matches and q_norm in scope_topic_index:
                hub_candidates = [
                    (node, "SEMANTIC", 0.85) for node in scope_topic_index[q_norm]
                ]
                ranked_hubs = sorted(
                    hub_candidates,
                    key=lambda item: (
                        _authority_score(item[0], q_norm, max_degree),
                        _richness_score(item[0]),
                        int(item[0].get("degree") or 0),
                    ),
                    reverse=True,
                )
                for hub_node, hub_type, hub_score in ranked_hubs[:2]:
                    _record_hit(sub_matches, seen_sub_ids, hub_node, hub_type, hub_score)

            # 5. Semantic fallback on whole phrase or composite segments.
            if not sub_matches and primary_node is not None:
                _record_hit(
                    sub_matches, seen_sub_ids, primary_node, match_type, match_score
                )
            elif not sub_matches:
                for chunk in _SPLIT_COMPOSITE_RE.split(_PAREN_RE.sub(" ", name)):
                    c_clean = chunk.strip()
                    if not c_clean or normalize_key(c_clean) == q_norm:
                        continue
                    c_node, c_type, c_score = _match_single_part(
                        c_clean,
                        exact_index,
                        alias_index,
                        node_terms,
                        bm25,
                        allow_strict_exact=False,
                        skill_ctx_tokens=skill_ctx_tokens,
                        max_degree=max_degree,
                    )
                    if c_node is not None:
                        _record_hit(sub_matches, seen_sub_ids, c_node, c_type, c_score)

        sub_matches = _dedupe_colliding_sub_hits(
            sub_matches,
            q_norm=q_norm,
            skill_ctx_tokens=skill_ctx_tokens,
            max_degree=max_degree,
        )

        # Sort hits: higher score, then higher authority/degree, then specificity.
        sub_matches.sort(
            key=lambda hit: (
                hit[2],
                int(hit[0].get("degree") or 0),
                len(normalize_key(str(hit[0].get("name") or ""))),
            ),
            reverse=True,
        )

        if sub_matches:
            best_node, best_type, best_score = sub_matches[0]
        else:
            best_node, best_type, best_score = None, "UNMATCHED", 0.0

        matched_nodes_payload = [
            {
                "id": str(n["id"]),
                "name": str(n["name"]),
                "topic": str(n.get("topic") or n.get("scope") or ""),
                "matchType": mt,
                "matchScore": ms,
            }
            for n, mt, ms in sub_matches[:6]
        ]

        item = {
            **point,
            "matchedKnowledgeId": str(best_node["id"]) if best_node else None,
            "matchedKnowledgeName": str(best_node["name"]) if best_node else None,
            "matchedKnowledgeTopic": (
                str(best_node.get("topic") or best_node.get("scope") or "")
                if best_node
                else None
            ),
            "matchedNodes": matched_nodes_payload,
            "matchType": best_type,
            "matchScore": best_score,
        }
        enriched.append(item)

        if matched_nodes_payload:
            for hit in matched_nodes_payload:
                nid = hit["id"]
                if nid not in seen_matched:
                    seen_matched.add(nid)
                    matched_ids.append(nid)
        else:
            unmatched.append(
                {
                    "id": item.get("id", ""),
                    "name": name,
                    "category": item.get("category", "技术知识"),
                    "contextType": item.get("contextType", "SKILL"),
                    "projectName": item.get("projectName", ""),
                    "evidenceQuote": item.get("evidenceQuote", ""),
                    "evidenceLocator": item.get("evidenceLocator", "正文"),
                }
            )

    return KnowledgeMatchResult(
        skills=enriched,
        matched_knowledge_ids=matched_ids,
        unmatched_skills=unmatched,
    )


def catalog_signature(db) -> str:
    """Cheap fingerprint of the active public knowledge catalog + matcher version."""
    doc_count, max_updated = db.execute(
        select(func.count(Document.id), func.max(Document.updated_at)).where(
            Document.deleted_at.is_(None),
            Document.uploaded_by.is_not(None),
        )
    ).one()
    ready_profiles = (
        db.scalar(
            select(func.count(LearningProfile.id)).where(
                LearningProfile.active_version_id.is_not(None)
            )
        )
        or 0
    )
    ts = max_updated.isoformat() if max_updated is not None else "none"
    return f"{MATCHER_VERSION}:{int(doc_count or 0)}:{int(ready_profiles)}:{ts}"


def load_enriched_catalog(db, graph) -> list[dict]:
    """Load PUBLISHED nodes enriched with graph centrality, neighbors, source doc, and learning depth."""
    if graph is None:
        return []
    try:
        rows, _ = graph.list_nodes("Knowledge", 1, 10000, status="PUBLISHED")
    except Exception as exc:
        logger.warning("Failed to load public knowledge catalog (%s)", type(exc).__name__)
        return []
    if not rows:
        return []

    id_to_name = {str(r.get("id") or ""): str(r.get("name") or "") for r in rows}
    degrees: Counter[str] = Counter()
    neighbors: dict[str, list[str]] = {}
    try:
        relations, _ = graph.list_relations(1, 50000)
        for rel in relations:
            if rel.get("status") != "PUBLISHED":
                continue
            src = str(rel.get("from") or "")
            dst = str(rel.get("to") or "")
            if src in id_to_name and dst in id_to_name:
                degrees[src] += 1
                degrees[dst] += 1
                if len(neighbors.setdefault(src, [])) < 12:
                    neighbors[src].append(id_to_name[dst])
                if len(neighbors.setdefault(dst, [])) < 12:
                    neighbors[dst].append(id_to_name[src])
    except Exception as exc:
        logger.warning("Failed to load relations for catalog enrichment (%s)", type(exc).__name__)

    doc_by_kid: dict[str, str] = {}
    ready_mode_by_kid: dict[str, tuple[bool, str]] = {}
    if db is not None:
        docs = db.scalars(
            select(Document).where(
                Document.deleted_at.is_(None),
                Document.uploaded_by.is_not(None),
            )
        ).all()
        for doc in docs:
            for kid in (doc.knowledge_ids or []):
                # Prefer the document whose filename stem matches the node's scope/name.
                if kid not in doc_by_kid:
                    doc_by_kid[kid] = doc.name

        profiles = db.execute(
            select(
                LearningProfile.knowledge_id,
                LearningProfile.active_version_id,
                LearningVersion.payload,
            )
            .outerjoin(
                LearningVersion,
                LearningProfile.active_version_id == LearningVersion.id,
            )
            .where(LearningProfile.active_version_id.is_not(None))
        ).all()
        for kid, active_ver, payload in profiles:
            if not active_ver:
                continue
            mode = ""
            if isinstance(payload, dict):
                mode = str(payload.get("readingMode") or "").upper()
            prev = ready_mode_by_kid.get(kid)
            # TOPIC takes precedence over BRIEF if a node has multiple profiles.
            if prev is None or (prev[1] == "BRIEF" and mode != "BRIEF"):
                ready_mode_by_kid[kid] = (True, mode or "TOPIC")

    enriched_nodes: list[dict] = []
    for row in rows:
        nid = str(row.get("id") or "")
        ready, mode = ready_mode_by_kid.get(nid, (False, ""))
        enriched_nodes.append(
            {
                **row,
                "degree": degrees.get(nid, 0),
                "neighborNames": neighbors.get(nid, []),
                "sourceDocumentName": doc_by_kid.get(nid, ""),
                "learningReady": ready,
                "readingMode": mode,
            }
        )
    return enriched_nodes


def sync_resume_analysis_if_stale(db, graph, analysis: ResumeAnalysis | None) -> bool:
    """Fast in-place re-matching when the public knowledge base has updated.

    Avoids re-calling the LLM; re-runs only Stage 2-3 matching on existing
    ``extracted_skills`` when ``catalogSignature`` differs from the live catalog.
    """
    if analysis is None or graph is None or not analysis.extracted_skills:
        return False
    current_sig = catalog_signature(db)
    summary = dict(analysis.redaction_summary or {})
    if summary.get("catalogSignature") == current_sig:
        return False

    catalog_nodes = load_enriched_catalog(db, graph)
    if not catalog_nodes:
        return False

    # Strip previous match fields before re-running matching cleanly.
    raw_points = [
        {
            k: v
            for k, v in skill.items()
            if k
            not in {
                "matchedKnowledgeId",
                "matchedKnowledgeName",
                "matchedKnowledgeTopic",
                "matchedNodes",
                "matchType",
                "matchScore",
            }
        }
        for skill in (analysis.extracted_skills or [])
        if isinstance(skill, dict)
    ]
    matched = match_resume_knowledge(raw_points, catalog_nodes)
    summary["catalogSignature"] = current_sig
    summary["matcherVersion"] = MATCHER_VERSION
    analysis.redaction_summary = summary
    analysis.extracted_skills = matched.skills
    analysis.matched_knowledge_ids = matched.matched_knowledge_ids
    analysis.unmatched_skills = matched.unmatched_skills
    analysis.updated_at = utcnow()
    db.commit()
    return True
