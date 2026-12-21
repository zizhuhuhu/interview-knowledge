"""Explicit local initialization. Never create public registration or weak defaults."""

import argparse
import getpass
import secrets
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.auth import password_hash
from app.config import BACKEND_DIR, PROJECT_DIR, get_settings
from app.db.mysql import MySQLDatabase
from app.db.neo4j import Neo4jDatabase
from app.graph import GraphRepository
from app.llm import ChatModel, ModelOutputError, ModelUnavailable
from app.models import AdminUser


def initialize(username: str):
    env_path = PROJECT_DIR / ".env"
    text = env_path.read_text(encoding="utf-8")
    entries = [
        line for line in text.splitlines() if line.strip().startswith("JWT_SECRET=")
    ]
    if not entries or len(entries[-1].split("=", 1)[1].strip().strip("\"'")) < 32:
        replacement = "JWT_SECRET=" + secrets.token_urlsafe(48)
        lines = [
            line
            for line in text.splitlines()
            if not line.strip().startswith("JWT_SECRET=")
        ]
        env_path.write_text(
            "\n".join(lines) + "\n" + replacement + "\n", encoding="utf-8"
        )
    get_settings.cache_clear()
    settings = get_settings()
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    graph_db = Neo4jDatabase(settings)
    try:
        GraphRepository(graph_db).initialize()
    finally:
        graph_db.close()
    database = MySQLDatabase(settings)
    try:
        with database.session_factory() as db:
            existing = db.scalar(select(AdminUser).where(AdminUser.role == "admin"))
            if existing:
                print("Administrator already exists; no credentials changed.")
                return
            password = "admin"
            db.add(
                AdminUser(
                    username=username.lower(),
                    password_hash=password_hash.hash(password),
                    display_name="管理员",
                    role="admin",
                )
            )
            credentials = PROJECT_DIR / ".secrets" / "admin-initial.txt"
            credentials.parent.mkdir(exist_ok=True)
            # Never overwrite an earlier recovery file on repeated initialization.
            with credentials.open("x", encoding="utf-8") as stream:
                stream.write(
                    f"URL: http://127.0.0.1:5173/login\nUsername: {username.lower()}\nPassword: {password}\n"
                )
            db.commit()
            print("Administrator created. Initial credentials: " + str(credentials))
    finally:
        database.close()


def reset_password(username: str):
    password = getpass.getpass("New password (12+ characters): ")
    if len(password) < 12 or len(password) > 128:
        raise SystemExit("Password must be between 12 and 128 characters.")

    database = MySQLDatabase(get_settings())
    try:
        with database.session_factory() as db:
            user = db.scalar(
                select(AdminUser).where(AdminUser.username == username.lower())
            )
            if not user:
                raise SystemExit("User does not exist.")
            user.password_hash = password_hash.hash(password)
            user.token_version += 1
            db.commit()
        print("Password changed; prior JWTs revoked.")
    finally:
        database.close()


def check_model() -> int:
    """Verify the configured endpoint before uploading a document."""
    settings = get_settings()
    if not settings.llm_configured:
        print("未配置模型：请在根目录 .env 设置 LLM_BASE_URL、LLM_API_KEY、LLM_MODEL。")
        return 1
    print(f"地址   : {settings.llm_base_url.rstrip('/')}/chat/completions")
    print(f"模型   : {settings.llm_model}")
    print(f"JSON模式: {'on' if settings.llm_json_mode else 'off'}")
    print(f"思考模式: {settings.llm_thinking}")
    print(f"最大输出: {settings.llm_max_tokens} tokens")
    started = time.monotonic()
    try:
        result = ChatModel(settings).complete_json(
            "只输出一个 json 对象，不要解释，不要 Markdown 代码块。",
            '把句子中的技术名词放进 concepts，输出 {"concepts":[{"name":""}]} 这样的 json。'
            "句子：HashMap 基于哈希表实现。",
        )
    except (ModelUnavailable, ModelOutputError) as exc:
        print(f"调用失败：{exc}")
        if settings.llm_json_mode:
            print(
                "若服务端不支持 response_format，请在 .env 设置 LLM_JSON_MODE=false 后重试。"
            )
        return 1
    elapsed = time.monotonic() - started
    names = [
        str(item.get("name"))
        for item in result.get("concepts") or []
        if isinstance(item, dict) and item.get("name")
    ]
    print(f"耗时   : {elapsed:.1f}s")
    print(f"返回字段: {', '.join(result) or '(空)'}")
    print(f"概念   : {', '.join(names) or '(空)'}")
    print("模型连通。上传文档后会自动生成知识候选。")
    return 0


def learning_baseline(output: str = "") -> int:
    """Write a read-only diagnostics snapshot for the learning-layer migration."""

    from app.learning_baseline import DEFAULT_OUTPUT, write

    path = write(Path(output) if output else DEFAULT_OUTPUT)
    print(f"基线已写入: {path}")
    return 0




def _learning_stack():
    """Build the services a backfill needs; returns (settings, mysql, graph, generator)."""
    from app.config import get_settings
    from app.db.mysql import MySQLDatabase
    from app.db.neo4j import Neo4jDatabase
    from app.graph import GraphRepository
    from app.learning_generator_factory import build_generator

    settings = get_settings()
    mysql = MySQLDatabase(settings)
    neo4j = Neo4jDatabase(settings)
    graph = GraphRepository(neo4j)
    generator = build_generator(settings, mysql, graph)
    return settings, mysql, neo4j, graph, generator


def learning_backfill(document_id: str, dry_run: bool = False, max_jobs: int = 5, max_model_calls: int = 10) -> int:
    """Queue (and optionally run) learning generation for one document's knowledge."""

    from sqlalchemy import select

    from app.learning_store import compute_input_hash, document_revision, enqueue, ensure_profile
    from app.models import Document, LearningProfile

    _settings, mysql, neo4j, graph, generator = _learning_stack()
    try:
        with mysql.session_factory() as session:
            document = session.get(Document, document_id)
            if document is None or document.deleted_at is not None:
                print(f"文档不存在: {document_id}")
                return 1
            knowledge_ids = list(document.knowledge_ids or [])
            revision = document_revision(session, document)
            pending, ready, ambiguous = [], 0, 0
            for knowledge_id in knowledge_ids:
                profile = session.scalar(
                    select(LearningProfile).where(
                        LearningProfile.knowledge_id == knowledge_id,
                        LearningProfile.context_key == document.id,
                        LearningProfile.technology_version == "unspecified",
                    )
                )
                if profile is None or not profile.active_version_id:
                    if graph.get("Knowledge", knowledge_id):
                        pending.append(knowledge_id)
                    else:
                        ambiguous += 1
                else:
                    ready += 1
            print(f"文档      : {document.name} ({document.id})")
            print(f"知识总数  : {len(knowledge_ids)}")
            print(f"已有内容  : {ready}")
            print(f"待生成    : {len(pending)}")
            print(f"图上缺失  : {ambiguous}")
            print(f"预计调用  : ~{len(pending)} 次（含少量修复）")
            if dry_run:
                print("dry-run：不创建任务、不调用模型。")
                return 0
            if generator is None:
                print("未配置模型，无法回填。")
                return 1

            queued = 0
            job_ids: list[str] = []
            for knowledge_id in pending[:max_jobs]:
                profile = ensure_profile(
                    session,
                    knowledge_id=knowledge_id,
                    document_id=document.id,
                    technology_version="unspecified",
                )
                digest = compute_input_hash(
                    knowledge_id=knowledge_id,
                    context=document.id,
                    technology_version="unspecified",
                    document_revision=revision,
                )
                job, _created = enqueue(session, profile, digest, requested_by="backfill")
                job_ids.append(job.id)
                queued += 1
            session.commit()
            print(f"已排队    : {queued}")

        # Generation is owned by the background worker; report and exit instead of
        # blocking a terminal for minutes. Run learning-report later for coverage.
        print(f"已入队    : {queued} 个任务，后台 worker 会继续处理")
        print("查看进度  : python -m app.cli learning-report --document-id " + document_id)
        return 0
    finally:
        neo4j.close()
        mysql.close()


def learning_report(document_id: str = "") -> int:
    """Coverage and cost report for the learning layer."""

    from sqlalchemy import select

    from app.models import Document, LearningJob, LearningProfile, LearningVersion

    _settings, mysql, neo4j, graph, _generator = _learning_stack()
    del graph
    try:
        with mysql.session_factory() as session:
            documents = (
                [session.get(Document, document_id)]
                if document_id
                else session.scalars(select(Document).order_by(Document.created_at)).all()
            )
            for document in documents:
                if document is None:
                    continue
                knowledge_ids = set(document.knowledge_ids or [])
                profiles = session.scalars(
                    select(LearningProfile).where(LearningProfile.document_id == document.id)
                ).all()
                ready = sum(1 for profile in profiles if profile.active_version_id)
                versions = session.scalars(
                    select(LearningVersion).where(
                        LearningVersion.profile_id.in_([p.id for p in profiles] or [""])
                    )
                ).all()
                calls = sum(int((v.quality_report or {}).get("modelCalls", 0)) for v in versions)
                attempts = [int((v.quality_report or {}).get("attempts", 0)) for v in versions]
                jobs = session.scalars(
                    select(LearningJob).where(
                        LearningJob.profile_id.in_([p.id for p in profiles] or [""])
                    )
                ).all()
                status: dict[str, int] = {}
                for job in jobs:
                    status[job.status] = status.get(job.status, 0) + 1
                print(f"\n{document.name}")
                print(f"  知识 {len(knowledge_ids)} · 已有内容 {ready} · 覆盖率 {(ready / len(knowledge_ids) * 100 if knowledge_ids else 0):.1f}%")
                print(f"  版本 {len(versions)} · 模型调用 {calls} · 平均尝试 {(sum(attempts) / len(attempts) if attempts else 0):.2f}")
                print(f"  任务 {status or '{}'}")
        return 0
    finally:
        neo4j.close()
        mysql.close()

def learning_outline(
    document_id: str,
    output: str = "",
    apply_writes: bool = False,
    activate: bool = False,
) -> int:
    """Read-only topic organization, optionally persisted as a versioned snapshot."""

    from app.learning_outline import run

    if not document_id:
        print("需要 --document-id")
        return 2
    return run(document_id, output, apply_writes, activate)


def repair_core_subjects(
    document_id: str,
    subjects: list[str] | None = None,
    apply_writes: bool = False,
    output: str = "",
) -> int:
    """Plan (and optionally write) repair candidates for missing core subjects."""

    from app.repair_core_subjects import run

    if not document_id:
        print("需要 --document-id")
        return 2
    return run(document_id, subjects or (), apply_writes, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=[
            "init",
            "reset-password",
            "check-model",
            "learning-baseline",
            "learning-backfill",
            "learning-report",
            "learning-outline",
            "repair-core-subjects",
        ],
    )
    parser.add_argument("--username", default="admin")
    parser.add_argument("--output", default="")
    parser.add_argument("--document-id", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--max-jobs", type=int, default=5)
    parser.add_argument("--max-model-calls", type=int, default=10)
    parser.add_argument("--subject", action="append", default=[])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--activate", action="store_true")
    args = parser.parse_args()
    if args.command == "init":
        initialize(args.username)
    elif args.command == "check-model":
        raise SystemExit(check_model())
    elif args.command == "learning-baseline":
        raise SystemExit(learning_baseline(args.output))
    elif args.command == "learning-backfill":
        raise SystemExit(
            learning_backfill(
                args.document_id, args.dry_run, args.max_jobs, args.max_model_calls
            )
        )
    elif args.command == "learning-report":
        raise SystemExit(learning_report(args.document_id))
    elif args.command == "learning-outline":
        raise SystemExit(
            learning_outline(args.document_id, args.output, args.apply, args.activate)
        )
    elif args.command == "repair-core-subjects":
        raise SystemExit(
            repair_core_subjects(
                args.document_id, args.subject, args.apply, args.output
            )
        )
    else:
        reset_password(args.username)
