"""Resume a bounded subject-only v2 backfill; retain old versions on failure.

Run: python -m app.finish_learning --document-id ID --max-subjects 20
The report stores no credentials or full source text.
"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.backfill_all_learning_nodes import atomic_json, reusable
from app.config import PROJECT_DIR, Settings
from app.db.mysql import MySQLDatabase
from app.db.neo4j import Neo4jDatabase
from app.graph import GraphRepository
from app.learning_generator_factory import build_generator
from app.learning_outline import text_revision_hash
from app.learning_outline_store import activate, latest
from app.learning_store import (
    DEFAULT_VERSION,
    compute_input_hash,
    ensure_profile,
    fail,
    publish,
)
from app.models import Document, LearningJob, LearningProfile, LearningVersion, utcnow


def run(document_id, max_subjects=20, subject_names=None, force=False, max_workers=2):
    settings = Settings().model_copy(update={"learning_schema": "learning.v2"})
    if not settings.llm_configured:
        raise ValueError("未配置学习内容生成模型")
    sql = MySQLDatabase(settings)
    neo = Neo4jDatabase(settings)
    graph = GraphRepository(neo)
    directory = PROJECT_DIR / "outputs" / "learning-completion"
    directory.mkdir(parents=True, exist_ok=True)
    with sql.session_factory() as db:
        document = db.get(Document, document_id)
        if not document or document.deleted_at:
            raise ValueError("文档不存在")
        outline = latest(db, document_id)
        if not outline:
            raise ValueError("需先规划组织快照")
        if outline.text_revision_hash != text_revision_hash(document.segments):
            raise ValueError("正文已更新，请重新规划组织快照")
        if any(
            not unit.get("subjectKnowledgeId")
            for unit in outline.payload["units"]
            if unit["kind"] == "SUBJECT"
        ):
            raise ValueError("组织快照存在缺失主体")
        outline_id = outline.id
        revision = f"{document.sha256}:{outline.input_hash}"
        subjects = {
            u["subjectKnowledgeId"]: u["title"]
            for u in outline.payload["units"]
            if u["kind"] == "SUBJECT" and u.get("subjectKnowledgeId")
        }
        backup = {
            "documentId": document_id,
            "outlineId": document.active_learning_outline_id,
            "knowledgeIds": document.knowledge_ids,
            "relationIds": document.relation_ids,
            "profiles": [
                {"id": p.id, "versionId": p.active_version_id}
                for p in db.scalars(
                    select(LearningProfile).where(
                        LearningProfile.document_id == document_id
                    )
                )
            ],
        }
        backup_path = directory / f"before-{document_id}-{utcnow():%Y%m%d-%H%M%S}.json"
        atomic_json(backup_path, backup)
    if subject_names:
        if unknown := subject_names - set(subjects.values()):
            raise ValueError(f"未找到专题：{', '.join(sorted(unknown))}")
        subjects = {k: v for k, v in subjects.items() if v in subject_names}
    if not subjects or len(subjects) > max_subjects:
        raise ValueError("专题数量超过本次预算")

    owner = f"subject-backfill-{uuid4().hex}"

    def fingerprint(knowledge_id):
        return compute_input_hash(
            knowledge_id=knowledge_id,
            context=document_id,
            technology_version=DEFAULT_VERSION,
            document_revision=revision,
        )

    def generate(pair):
        kid, name = pair
        generator = build_generator(settings, sql, graph)
        with sql.session_factory() as db:
            profile = ensure_profile(
                db,
                knowledge_id=kid,
                document_id=document_id,
                technology_version=DEFAULT_VERSION,
            )
            old = (
                db.get(LearningVersion, profile.active_version_id)
                if profile.active_version_id
                else None
            )
            digest = fingerprint(kid)
            if not force and reusable(old, digest, outline_id):
                return {"name": name, "status": "REUSED", "versionId": old.id}
            existing = db.scalar(
                select(LearningJob.id)
                .where(
                    LearningJob.profile_id == profile.id,
                    LearningJob.status.in_(("QUEUED", "RUNNING")),
                )
                .limit(1)
            )
            if existing:
                return {
                    "name": name,
                    "status": "FAILED",
                    "error": f"已有生成任务 {existing}",
                }
            job = LearningJob(
                profile_id=profile.id,
                input_hash=digest,
                status="RUNNING",
                attempts=1,
                lease_owner=owner,
                lease_until=utcnow() + timedelta(minutes=20),
                requested_by="subject-backfill",
            )
            db.add(job)
            db.commit()
            job_id = job.id
        try:
            knowledge = graph.get("Knowledge", kid)
            if not knowledge:
                raise ValueError("专题知识节点不存在")
            payload = generator.generate(
                knowledge,
                document_id=document_id,
                technology_version=DEFAULT_VERSION,
                outline_id=outline_id,
            )
            with sql.session_factory() as db:
                job = db.get(LearningJob, job_id, with_for_update=True)
                document = db.get(Document, document_id)
                current = latest(db, document_id)
                if (
                    not document
                    or document.deleted_at
                    or not current
                    or (
                        current.id != outline_id
                        or f"{document.sha256}:{current.input_hash}" != revision
                        or current.text_revision_hash
                        != text_revision_hash(document.segments)
                    )
                ):
                    raise ValueError("组织已更新，拒绝发布过期结果")
                version = publish(
                    db,
                    job,
                    payload,
                    owner=owner,
                    model_name=settings.llm_model,
                    quality_report=generator.last_report,
                )
                db.commit()
                return {
                    "name": name,
                    "status": "DONE",
                    "versionId": version.id,
                    "modelCalls": generator.last_report.get("modelCalls"),
                }
        except Exception as exc:  # noqa: BLE001 - isolate failed subjects
            with sql.session_factory() as db:
                job = db.get(LearningJob, job_id, with_for_update=True)
                if job and job.status == "RUNNING" and job.lease_owner == owner:
                    fail(db, job, type(exc).__name__, str(exc), retry=False)
                    db.commit()
            return {"name": name, "status": "FAILED", "error": str(exc)[:800]}

    results = []
    try:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for future in as_completed(
                [pool.submit(generate, pair) for pair in subjects.items()]
            ):
                result = future.result()
                results.append(result)
                print(json.dumps(result, ensure_ascii=False), flush=True)
                atomic_json(directory / f"progress-{document_id}.json", results)
        success = all(r["status"] != "FAILED" for r in results)
        # A targeted smoke/retry run validates only its selected subjects. The
        # full outline is activated only after every subject has a matching v2.
        if success and not subject_names:
            with sql.session_factory() as db:
                document = db.get(Document, document_id)
                outline = latest(db, document_id)
                if outline.id != outline_id:
                    raise ValueError("组织已更新，拒绝激活")
                for unit in outline.payload["units"]:
                    if unit["kind"] != "SUBJECT" or not unit.get("subjectKnowledgeId"):
                        continue
                    profile = db.scalar(
                        select(LearningProfile).where(
                            LearningProfile.knowledge_id == unit["subjectKnowledgeId"],
                            LearningProfile.document_id == document_id,
                            LearningProfile.technology_version == DEFAULT_VERSION,
                        )
                    )
                    version = (
                        db.get(LearningVersion, profile.active_version_id)
                        if profile and profile.active_version_id
                        else None
                    )
                    if not reusable(
                        version, fingerprint(unit["subjectKnowledgeId"]), outline.id
                    ):
                        raise ValueError("仍有未完成专题，组织快照不激活")
                activate(db, document, outline)
                db.commit()
        print(
            json.dumps(
                {"completed": success, "subjects": len(subjects), "results": results},
                ensure_ascii=False,
            ),
            flush=True,
        )
        return 0 if success else 1
    finally:
        neo.close()
        sql.close()


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--document-id", required=True)
    parser.add_argument("--max-subjects", type=int, default=20)
    parser.add_argument("--max-workers", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--subject", action="append", help="只生成指定专题；可重复传入")
    args = parser.parse_args()
    raise SystemExit(
        run(
            args.document_id,
            args.max_subjects,
            set(args.subject) if args.subject else None,
            max_workers=args.max_workers,
        )
    )
