"""Explicit local initialization. Never create public registration or weak defaults."""

import argparse
import getpass
import secrets
import time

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init", "reset-password", "check-model"])
    parser.add_argument("--username", default="admin")
    args = parser.parse_args()
    if args.command == "init":
        initialize(args.username)
    elif args.command == "check-model":
        raise SystemExit(check_model())
    else:
        reset_password(args.username)
