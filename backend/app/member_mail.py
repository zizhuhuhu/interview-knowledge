import hashlib
import hmac
import re
import secrets
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete

from app.auth import origin_check
from app.config import PROJECT_DIR
from app.dependencies import Db
from app.errors import AppError
from app.jwt_tokens import signing_key
from app.models import EmailChallenge, LoginThrottle, utcnow


class Address(BaseModel):
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize(cls, value):
        value = value.strip().lower()
        local, _, domain = value.partition("@")
        if (
            not re.fullmatch(r"[a-z0-9_+%-]+(?:\.[a-z0-9_+%-]+)*", local)
            or len(local) > 64
            or "." not in domain
            or not all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in domain.split(".")
            )
        ):
            raise ValueError("邮箱格式错误")
        return value


class Challenge(Address):
    purpose: Literal["register", "login", "reset"]


def limit(db, identity, maximum, seconds):
    key = hashlib.sha256(("member:" + identity).encode()).hexdigest()
    row = db.get(LoginThrottle, key, with_for_update=True)
    now = utcnow()
    if not row:
        row = LoginThrottle(key=key, attempts=0, window_start=now)
        db.add(row)
    elif row.window_start + timedelta(seconds=seconds) <= now:
        row.attempts, row.window_start = 0, now
    if row.attempts >= maximum:
        raise AppError(429, "TOO_FREQUENT", "操作过于频繁，请稍后再试")
    row.attempts += 1
    db.flush()
    return row


def deliver(config, email, purpose, code):
    action = {"register": "注册", "login": "登录", "reset": "重置密码"}[purpose]
    body = f"你的知序{action}验证码为 {code}，5 分钟内有效。请勿转发。"
    if not config.smtp_host:
        if not config.local_mailbox:
            raise AppError(503, "MAIL_DISABLED", "邮件服务尚未配置")
        if not email.endswith(".test"):
            raise AppError(
                503, "LOCAL_MAIL_ONLY", "本机调试仅支持 .test 邮箱，真实邮箱需配置 SMTP"
            )
        folder = PROJECT_DIR / ".secrets" / "mailbox"
        folder.mkdir(parents=True, exist_ok=True)
        (
            folder / f"{purpose}-{hashlib.sha256(email.encode()).hexdigest()[:16]}.txt"
        ).write_text(f"{email}\n{body}", encoding="utf-8")
        return "local"
    msg = EmailMessage()
    msg["From"] = config.smtp_from or config.smtp_user
    msg["To"] = email
    msg["Subject"] = f"知序 · {action}验证码"
    msg.set_content(body)
    context = ssl.create_default_context()
    args = (config.smtp_host, config.smtp_port)
    secure = config.smtp_port == 465
    with (
        smtplib.SMTP_SSL(*args, timeout=10, context=context)
        if secure
        else smtplib.SMTP(*args, timeout=10)
    ) as smtp:
        if not secure:
            smtp.starttls(context=context)
        smtp.login(config.smtp_user, config.smtp_password.get_secret_value())
        smtp.send_message(msg)
    return "smtp"


def challenge_key(email, purpose):
    return hashlib.sha256(f"{purpose}:{email}".encode()).hexdigest()


def digest(request, key, code):
    return hmac.new(
        signing_key(request).encode(), (key + code).encode(), "sha256"
    ).hexdigest()


def send_code(payload: Challenge, request: Request, db: Db) -> dict[str, str]:
    origin_check(request)
    email = payload.email
    limit(db, "send:" + request.client.host, 50, 3600)
    limit(db, "minute:" + email, 1, 60)
    limit(db, "day:" + email, 10, 86400)
    key = challenge_key(email, payload.purpose)
    code = f"{secrets.randbelow(1000000):06d}"
    db.execute(delete(EmailChallenge).where(EmailChallenge.expires_at <= utcnow()))
    db.merge(
        EmailChallenge(
            key=key,
            digest=digest(request, key, code),
            attempts=0,
            expires_at=utcnow() + timedelta(minutes=5),
        )
    )
    db.flush()
    try:
        channel = deliver(request.app.state.settings, email, payload.purpose, code)
    except (OSError, ValueError) as exc:
        raise AppError(503, "MAIL_FAILED", "验证码发送失败，请检查邮件服务") from exc
    db.commit()
    return {"channel": channel}


def verify(db, request, email, purpose, code):
    key = challenge_key(email, purpose)
    row = db.get(EmailChallenge, key, with_for_update=True)
    if (
        not row
        or row.attempts >= 5
        or row.expires_at <= utcnow()
        or not secrets.compare_digest(row.digest, digest(request, key, code))
    ):
        if row and row.attempts < 5:
            row.attempts += 1
        db.commit()
        raise AppError(400, "INVALID_CODE", "验证码错误或已失效")
    db.delete(row)
    db.flush()
