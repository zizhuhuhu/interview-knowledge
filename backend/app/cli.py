"""Explicit local initialization. Never create public registration or weak defaults."""

import argparse
import getpass
import secrets

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.auth import password_hash
from app.config import BACKEND_DIR, PROJECT_DIR, get_settings
from app.db.mysql import MySQLDatabase
from app.db.neo4j import Neo4jDatabase
from app.graph import GraphRepository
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init", "reset-password"])
    parser.add_argument("--username", default="admin")
    args = parser.parse_args()
    if args.command == "init":
        initialize(args.username)
    else:
        reset_password(args.username)
