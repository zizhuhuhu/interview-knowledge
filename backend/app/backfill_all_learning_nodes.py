"""Safely backfill every knowledge node in one document with learning.v2.

Existing current v2 versions are reused. v1/stale/missing versions are generated
and published as immutable new versions. Previous versions remain available.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from app.config import Settings, PROJECT_DIR
from app.db.mysql import MySQLDatabase
from app.db.neo4j import Neo4jDatabase
from app.graph import GraphRepository
from app.learning_api import _context, _digest
from app.learning_generator_factory import build_generator
from app.learning_outline_store import current, latest
from app.learning_store import ensure_profile, publish
from app.models import Document, LearningJob, LearningProfile, LearningVersion, utcnow

OWNER = "all-node-learning-v2-backfill"
ACTIVE_JOB_STATES = {"QUEUED", "RUNNING", "RETRYING"}
ISSUE_KEYS = (
    "contentIssues",
    "technicalIssues",
    "dimensionMisplacements",
    "duplicateExplanations",
    "missingObjectives",
    "metaWritingIssues",
)


def has_issue(value) -> bool:
    if value is None:
        return False
    if isinstance(value, (int, float)):
        return value > 0
    return bool(value)


def reusable(version, expected_hash: str, outline_id: str) -> bool:
    if version is None or version.schema_version != "learning.v2":
        return False
    if version.input_hash != expected_hash:
        return False
    payload = version.payload or {}
    if payload.get("outlineVersionId") != outline_id:
        return False
    report = version.quality_report or {}
    if any(has_issue(report.get(key)) for key in ISSUE_KEYS):
        return False
    dimensions = payload.get("dimensions") or []
    if len(dimensions) != 6:
        return False
    has_interview_answer = False
    for dimension in dimensions:
        if dimension.get("presentation") != "ARTICLE":
            continue
        if dimension.get("state") not in {"READY", "PARTIAL"}:
            continue
        article = dimension.get("article") or {}
        answer = article.get("interviewAnswer") or {}
        if not answer.get("text") or not article.get("sections"):
            return False
        has_interview_answer = True
    return has_interview_answer


def atomic_json(path: Path, value) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    temporary.replace(path)


def run(
    document_id: str,
    max_workers: int = 2,
    force: bool = False,
    only: list[str] | None = None,
) -> int:
    settings = Settings().model_copy(update={"learning_schema": "learning.v2"})
    if not settings.llm_model or not settings.llm_api_key.get_secret_value():
        raise RuntimeError("未配置学习内容生成模型，已停止，未修改数据")

    sql = MySQLDatabase(settings)
    neo = Neo4jDatabase(settings)
    graph = GraphRepository(neo)
    output_dir = PROJECT_DIR / "outputs" / "learning-node-backfill"
    output_dir.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_dir = output_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    results: list[dict] = []

    try:
        with sql.session_factory() as session:
            document = session.get(Document, document_id)
            if document is None or document.deleted_at is not None:
                raise RuntimeError("目标文档不存在或已删除")
            outline = current(session, document) or latest(session, document.id)
            if outline is not None and document.active_learning_outline_id != outline.id:
                raise RuntimeError("目标文档没有有效的当前组织快照，已停止")
            from app.teaching_hierarchy import teaching_layout

            layout = teaching_layout(session, graph, document, outline)
            member_ids = list(document.knowledge_ids or [])
            if not member_ids:
                raise RuntimeError("目标文档没有知识节点，已停止")

            active_jobs = session.scalars(
                select(LearningJob)
                .join(LearningProfile, LearningJob.profile_id == LearningProfile.id)
                .where(
                    LearningProfile.document_id == document_id,
                    LearningJob.status.in_(ACTIVE_JOB_STATES),
                )
            ).all()
            if active_jobs:
                raise RuntimeError(
                    f"该文档已有 {len(active_jobs)} 个运行中/排队任务，避免并发冲突，已停止"
                )

            membership_by_id = {
                item["knowledgeId"]: item
                for item in layout.get("memberships", [])
            }
            units = {
                item["unitId"]: item
                for item in layout.get("units", [])
                if item.get("unitId")
            }
            nodes = []
            missing_graph_nodes = []
            for knowledge_id in member_ids:
                knowledge = graph.get("Knowledge", knowledge_id)
                if not knowledge:
                    missing_graph_nodes.append(knowledge_id)
                    continue
                membership = membership_by_id.get(knowledge_id, {})
                parent = units.get(membership.get("primaryUnitId") or "", {})
                nodes.append(
                    {
                        "id": knowledge_id,
                        "knowledge": knowledge,
                        "role": membership.get("role", "UNRESOLVED"),
                        "group": membership.get("group", ""),
                        "topic": membership.get("topic", ""),
                        "parentTitle": parent.get("title", ""),
                    }
                )
            if missing_graph_nodes:
                raise RuntimeError(
                    "以下文档成员在 Neo4j 中不存在，无法保证全量生成："
                    + ",".join(missing_graph_nodes)
                )
            if only:
                wanted = {item.casefold() for item in only}
                nodes = [
                    node for node in nodes
                    if str(node["knowledge"].get("name") or "").casefold() in wanted
                    or node["id"].casefold() in wanted
                ]
                if not nodes:
                    raise RuntimeError("--only 未匹配到任何知识节点")

            backup = {
                "runId": run_id,
                "createdAt": datetime.now(UTC).isoformat(),
                "document": {
                    "id": document.id,
                    "name": document.name,
                    "sha256": document.sha256,
                    "activeOutlineId": outline.id if outline else None,
                    "knowledgeIds": member_ids,
                },
                "profiles": [],
            }
            for node in nodes:
                profile = session.scalar(
                    select(LearningProfile).where(
                        LearningProfile.knowledge_id == node["id"],
                        LearningProfile.document_id == document_id,
                        LearningProfile.technology_version == "unspecified",
                    )
                )
                version = (
                    session.get(LearningVersion, profile.active_version_id)
                    if profile and profile.active_version_id
                    else None
                )
                backup["profiles"].append(
                    {
                        "knowledgeId": node["id"],
                        "name": node["knowledge"].get("name"),
                        "role": node["role"],
                        "profileId": profile.id if profile else None,
                        "previousActiveVersionId": profile.active_version_id
                        if profile
                        else None,
                        "previousSchemaVersion": version.schema_version
                        if version
                        else None,
                        "previousInputHash": version.input_hash if version else None,
                    }
                )
            atomic_json(run_dir / "backup.json", backup)

            outline_id = outline.id if outline else None
            outline_input_hash = outline.input_hash if outline else ""
            document_sha = document.sha256

        def generate_one(node: dict) -> dict:
            knowledge_id = node["id"]
            knowledge = node["knowledge"]
            name = str(knowledge.get("name") or knowledge_id)
            with sql.session_factory() as session:
                document = session.get(Document, document_id)
                _, revision = _context(session, graph, knowledge_id, document_id)
                expected_hash = _digest(
                    knowledge_id, document, revision, "unspecified"
                )
                profile = ensure_profile(
                    session,
                    knowledge_id=knowledge_id,
                    document_id=document_id,
                    technology_version="unspecified",
                )
                old = (
                    session.get(LearningVersion, profile.active_version_id)
                    if profile.active_version_id
                    else None
                )
                if not force and reusable(old, expected_hash, outline_id):
                    return {
                        "name": name,
                        "knowledgeId": knowledge_id,
                        "role": node["role"],
                        "status": "REUSED",
                        "versionId": old.id,
                        "modelCalls": 0,
                    }

                job = LearningJob(
                    profile_id=profile.id,
                    input_hash=expected_hash,
                    status="RUNNING",
                    attempts=1,
                    lease_owner=OWNER,
                    lease_until=utcnow() + timedelta(minutes=30),
                    requested_by="collection-md-all-node-backfill",
                )
                session.add(job)
                session.commit()
                job_id = job.id

            try:
                generator = build_generator(settings, sql, graph)
                if generator is None:
                    raise RuntimeError("学习内容生成器不可用")
                generation_knowledge = dict(knowledge)
                generation_knowledge["topic"] = " / ".join(
                    part
                    for part in (
                        str(node.get("topic") or ""),
                        f"节点角色：{node['role']}",
                        f"所属分组：{node.get('group') or ''}",
                        f"所属专题：{node.get('parentTitle') or ''}",
                    )
                    if part
                )
                payload = generator.generate(
                    generation_knowledge,
                    document_id=document_id,
                    technology_version="unspecified",
                )
                report = generator.last_report or {}
                if has_issue(report.get("contentIssues")):
                    raise RuntimeError(
                        "内容质量检查未通过：" +
                        json.dumps(report.get("contentIssues"), ensure_ascii=False)[:1200]
                    )
                if payload.schemaVersion != "learning.v2":
                    raise RuntimeError("生成结果不是 learning.v2")
                if payload.knowledgeId != knowledge_id:
                    raise RuntimeError("生成结果的知识节点 ID 不匹配")

                with sql.session_factory() as session:
                    document = session.get(Document, document_id)
                    latest_outline = current(session, document) or latest(
                        session, document_id
                    )
                    if (
                        (latest_outline.id if latest_outline else None) != outline_id
                        or (latest_outline.input_hash if latest_outline else "") != outline_input_hash
                        or document.sha256 != document_sha
                    ):
                        raise RuntimeError("文档或知识组织在生成期间发生变化，拒绝发布")
                    _, revision_now = _context(
                        session, graph, knowledge_id, document_id
                    )
                    expected_now = _digest(
                        knowledge_id, document, revision_now, "unspecified"
                    )
                    if expected_now != expected_hash:
                        raise RuntimeError("生成输入已变化，拒绝发布")
                    job = session.get(LearningJob, job_id)
                    version = publish(
                        session,
                        job,
                        payload,
                        owner=OWNER,
                        model_name=settings.llm_model,
                        quality_report=report,
                    )
                    session.commit()
                    return {
                        "name": name,
                        "knowledgeId": knowledge_id,
                        "role": node["role"],
                        "status": "DONE",
                        "versionId": version.id,
                        "modelCalls": report.get("modelCalls", 0),
                        "quality": {
                            key: report.get(key, 0)
                            for key in ISSUE_KEYS
                        },
                    }
            except Exception as exc:
                with sql.session_factory() as session:
                    job = session.get(LearningJob, job_id)
                    if job is not None and job.status == "RUNNING":
                        job.status = "FAILED"
                        job.error_code = type(exc).__name__[:50]
                        job.safe_error = str(exc)[:500]
                        job.finished_at = utcnow()
                        job.lease_owner = None
                        job.lease_until = None
                        profile = session.get(LearningProfile, job.profile_id)
                        if profile is not None and not profile.active_version_id:
                            profile.state = "FAILED"
                        session.commit()
                return {
                    "name": name,
                    "knowledgeId": knowledge_id,
                    "role": node["role"],
                    "status": "FAILED",
                    "error": str(exc)[:1000],
                    "modelCalls": getattr(locals().get("generator"), "_calls", 0),
                }

        with ThreadPoolExecutor(max_workers=max(1, min(max_workers, 3))) as pool:
            futures = [pool.submit(generate_one, node) for node in nodes]
            for future in as_completed(futures):
                result = future.result()
                results.append(result)
                results.sort(key=lambda item: next(
                    (index for index, node in enumerate(nodes)
                     if node["id"] == item["knowledgeId"]), 9999
                ))
                atomic_json(run_dir / "progress.json", results)
                print(json.dumps(result, ensure_ascii=False), flush=True)

        # Read-after-write verification: every document member must have a
        # current v2 version, and every prior version remains in history.
        verification = []
        with sql.session_factory() as session:
            document = session.get(Document, document_id)
            outline = current(session, document) or latest(session, document_id)
            for node in nodes:
                knowledge_id = node["id"]
                profile = session.scalar(
                    select(LearningProfile).where(
                        LearningProfile.knowledge_id == knowledge_id,
                        LearningProfile.document_id == document_id,
                        LearningProfile.technology_version == "unspecified",
                    )
                )
                version = (
                    session.get(LearningVersion, profile.active_version_id)
                    if profile and profile.active_version_id
                    else None
                )
                _, revision = _context(
                    session, graph, knowledge_id, document_id
                )
                expected_hash = _digest(
                    knowledge_id, document, revision, "unspecified"
                )
                ok = reusable(version, expected_hash, outline.id if outline else None)
                verification.append(
                    {
                        "knowledgeId": knowledge_id,
                        "name": node["knowledge"].get("name"),
                        "role": node["role"],
                        "schema": version.schema_version if version else None,
                        "freshness": "CURRENT"
                        if version and version.input_hash == expected_hash
                        else "STALE_OR_MISSING",
                        "verified": ok,
                        "versionId": version.id if version else None,
                    }
                )

        counts = {}
        for result in results:
            counts[result["status"]] = counts.get(result["status"], 0) + 1
        final = {
            "runId": run_id,
            "documentId": document_id,
            "outlineId": outline_id,
            "totalNodes": len(nodes),
            "counts": counts,
            "modelCalls": sum(int(item.get("modelCalls") or 0) for item in results),
            "verificationPassed": sum(1 for item in verification if item["verified"]),
            "verificationFailed": [
                item for item in verification if not item["verified"]
            ],
            "results": results,
            "verification": verification,
            "backup": str(run_dir / "backup.json"),
        }
        atomic_json(run_dir / "final-report.json", final)
        atomic_json(output_dir / "latest-report.json", final)
        print(json.dumps({
            "runId": run_id,
            "counts": counts,
            "modelCalls": final["modelCalls"],
            "verificationPassed": final["verificationPassed"],
            "verificationFailed": len(final["verificationFailed"]),
            "report": str(run_dir / "final-report.json"),
        }, ensure_ascii=False), flush=True)
        return 0 if not final["verificationFailed"] and counts.get("FAILED", 0) == 0 else 1
    finally:
        neo.close()
        sql.close()


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--document-id", required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--only", action="append", help="仅处理指定名称或 knowledge ID，可重复传入")
    args = parser.parse_args()
    raise SystemExit(run(args.document_id, args.workers, args.force, args.only))
