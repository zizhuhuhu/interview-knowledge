"""Refresh JWTs rotate under a database row lock. Only JTI hashes are retained."""

import hashlib
import secrets
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select

from app.errors import AppError
from app.jwt_tokens import decode_token, encode_token
from app.models import AdminUser, RefreshGrant, utcnow

COOKIE_NAME = "zhixu_refresh"
COOKIE_PATH = "/api/v1/auth"


def cookie_request_check(request):
    if request.headers.get("x-zhixu-auth") != "1":
        raise AppError(403, "AUTH_HEADER_REQUIRED", "请求缺少认证保护标识")


def clear_refresh_cookie(request, response):
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.auth_cookie_secure,
    )
    response.headers["Cache-Control"] = "no-store"


def set_refresh_cookie(request, response, token, expires_at):
    response.set_cookie(
        COOKIE_NAME,
        token,
        path=COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.auth_cookie_secure,
        max_age=max(0, int((expires_at - utcnow()).total_seconds())),
    )
    response.headers["Cache-Control"] = "no-store"


def new_grant(request, db, user):
    grant = RefreshGrant(
        id=str(uuid4()),
        user_id=user.id,
        current_jti_hash="",
        expires_at=utcnow()
        + timedelta(days=request.app.state.settings.jwt_refresh_days),
    )
    db.add(grant)
    return grant


def issue_refresh(request, response, grant, user):
    jti = str(uuid4())
    grant.current_jti_hash = hashlib.sha256(jti.encode()).hexdigest()
    token = encode_token(request, user, "refresh", grant.id, grant.expires_at, jti)
    set_refresh_cookie(request, response, token, grant.expires_at)


def rotate_grant(request, db):
    claims = decode_token(request, request.cookies.get(COOKIE_NAME, ""), "refresh")
    grant = db.scalar(
        select(RefreshGrant).where(RefreshGrant.id == claims["sid"]).with_for_update()
    )
    if (
        not grant
        or grant.revoked_at
        or grant.expires_at <= utcnow()
        or grant.user_id != claims["sub"]
    ):
        raise AppError(401, "REFRESH_REVOKED", "登录已失效，请重新登录")
    user = db.get(AdminUser, grant.user_id)
    if not user or not user.is_active or user.token_version != claims["ver"]:
        grant.revoked_at = utcnow()
        db.commit()
        raise AppError(401, "REFRESH_REVOKED", "登录已失效，请重新登录")
    if not secrets.compare_digest(
        grant.current_jti_hash, hashlib.sha256(claims["jti"].encode()).hexdigest()
    ):
        grant.revoked_at = utcnow()
        db.commit()  # Keep replay revocation even when the request fails.
        raise AppError(401, "REFRESH_REUSED", "登录凭证已失效，请重新登录")
    return grant, user
