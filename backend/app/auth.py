import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import uuid4

import jwt
from jwt.exceptions import InvalidTokenError, ExpiredSignatureError
from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, select

from app.dependencies import Db
from app.errors import AppError
from app.models import AdminUser, AuditLog, LoginThrottle, RevokedToken, utcnow

password_hash = PasswordHash.recommended()
dummy_hash = password_hash.hash(secrets.token_urlsafe(24))
router = APIRouter(prefix="/api/v1/auth", tags=["认证"])
bearer_scheme = HTTPBearer(auto_error=False, bearerFormat="JWT")


class LoginInput(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=128)


class UserView(BaseModel):
    id: str
    username: str
    displayName: str
    role: str


class MeView(BaseModel):
    user: UserView


class AuthView(MeView):
    accessToken: str
    tokenType: str = "bearer"
    expiresIn: int


class PasswordInput(BaseModel):
    currentPassword: SecretStr = Field(min_length=1, max_length=128)
    newPassword: SecretStr = Field(min_length=12, max_length=128)


@dataclass
class Principal:
    user: AdminUser
    claims: dict


def origin_check(request: Request) -> None:
    origin = request.headers.get("origin")
    if (
        origin and origin not in request.app.state.settings.allowed_origins
    ) or request.headers.get("sec-fetch-site") == "cross-site":
        raise AppError(403, "ORIGIN_DENIED", "请求来源不被允许")


def signing_key(request: Request) -> str:
    key = request.app.state.settings.jwt_secret.get_secret_value()
    if len(key) < 32:
        raise AppError(503, "AUTH_NOT_CONFIGURED", "请先初始化 JWT 签名密钥")
    return key


def user_view(user: AdminUser) -> UserView:
    return UserView(
        id=user.id,
        username=user.username,
        displayName=user.display_name,
        role=user.role,
    )


def issue_token(request: Request, user: AdminUser) -> AuthView:
    config = request.app.state.settings
    now = datetime.now(timezone.utc)
    claims = {
        "sub": user.id,
        "iat": now,
        "exp": now + timedelta(minutes=config.jwt_access_minutes),
        "jti": str(uuid4()),
        "iss": config.jwt_issuer,
        "aud": config.jwt_audience,
        "ver": user.token_version,
        "typ": "access",
    }
    token = jwt.encode(claims, signing_key(request), algorithm="HS256")
    return AuthView(
        user=user_view(user),
        accessToken=token,
        expiresIn=config.jwt_access_minutes * 60,
    )


def current_principal(
    request: Request,
    db: Db,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> Principal:
    if (
        not credentials
        or credentials.scheme.lower() != "bearer"
        or len(credentials.credentials) > 4096
    ):
        raise AppError(401, "UNAUTHENTICATED", "请先登录")
    config = request.app.state.settings
    try:
        claims = jwt.decode(
            credentials.credentials,
            signing_key(request),
            algorithms=["HS256"],
            issuer=config.jwt_issuer,
            audience=config.jwt_audience,
            options={
                "require": ["sub", "iat", "exp", "jti", "iss", "aud", "ver", "typ"]
            },
        )
    except ExpiredSignatureError as exc:
        raise AppError(401, "TOKEN_EXPIRED", "登录凭证已过期，请重新登录") from exc
    except InvalidTokenError as exc:
        raise AppError(401, "TOKEN_INVALID", "登录凭证无效，请重新登录") from exc
    if (
        claims.get("typ") != "access"
        or not isinstance(claims.get("jti"), str)
        or len(claims["jti"]) != 36
        or type(claims.get("ver")) is not int
    ):
        raise AppError(401, "TOKEN_INVALID", "登录凭证无效")
    user = db.get(AdminUser, claims["sub"])
    if (
        not user
        or not user.is_active
        or user.token_version != claims["ver"]
        or db.get(RevokedToken, claims["jti"])
    ):
        raise AppError(401, "TOKEN_REVOKED", "登录凭证已失效，请重新登录")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin_check(request)
    return Principal(user, claims)


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]


def require_admin(principal: CurrentPrincipal) -> Principal:
    if principal.user.role != "admin":
        raise AppError(403, "ADMIN_REQUIRED", "当前账号没有管理权限")
    return principal


Admin = Annotated[Principal, Depends(require_admin)]


@router.post("/login")
def login(
    payload: LoginInput, request: Request, response: Response, db: Db
) -> AuthView:
    origin_check(request)
    signing_key(request)
    now = utcnow()
    ip = request.client.host if request.client else "unknown"
    username = payload.username.strip().lower()
    throttles = []
    for identity, limit in ((f"ip:{ip}", 25), (f"account:{ip}:{username}", 5)):
        key = hashlib.sha256(identity.encode()).hexdigest()
        row = db.scalar(
            select(LoginThrottle).where(LoginThrottle.key == key).with_for_update()
        )
        if row is None:
            row = LoginThrottle(key=key, attempts=0, window_start=now)
            db.add(row)
            db.flush()
        elif row.window_start + timedelta(minutes=15) <= now:
            row.attempts, row.window_start = 0, now
        if row.attempts >= limit:
            raise AppError(429, "LOGIN_RATE_LIMITED", "登录尝试过多，请稍后再试")
        throttles.append(row)
    user = db.scalar(select(AdminUser).where(AdminUser.username == username))
    valid = password_hash.verify(
        payload.password.get_secret_value(), user.password_hash if user else dummy_hash
    )
    if not user or not valid or not user.is_active:
        for row in throttles:
            row.attempts += 1
        db.commit()
        raise AppError(401, "INVALID_CREDENTIALS", "账号或密码错误")
    throttles[-1].attempts = 0
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at <= now))
    db.add(AuditLog(actor_id=user.id, action="auth.login", resource_id=user.id))
    db.commit()
    # Remove legacy cookies; they are never accepted by JWT authentication.
    response.delete_cookie("zhixu_session", path="/")
    return issue_token(request, user)


@router.get("/me")
def me(principal: CurrentPrincipal) -> MeView:
    return MeView(user=user_view(principal.user))


@router.post("/logout", status_code=204)
def logout(db: Db, principal: CurrentPrincipal) -> None:
    db.add(
        RevokedToken(
            jti=principal.claims["jti"],
            expires_at=datetime.fromtimestamp(
                principal.claims["exp"], timezone.utc
            ).replace(tzinfo=None),
        )
    )
    db.add(
        AuditLog(
            actor_id=principal.user.id,
            action="auth.logout",
            resource_id=principal.user.id,
        )
    )
    db.commit()


@router.post("/password", status_code=204)
def change_password(
    payload: PasswordInput, db: Db, principal: CurrentPrincipal
) -> None:
    if not password_hash.verify(
        payload.currentPassword.get_secret_value(), principal.user.password_hash
    ):
        raise AppError(400, "PASSWORD_INCORRECT", "当前密码错误")
    principal.user.password_hash = password_hash.hash(
        payload.newPassword.get_secret_value()
    )
    principal.user.token_version += 1
    db.add(
        AuditLog(
            actor_id=principal.user.id,
            action="auth.password_changed",
            resource_id=principal.user.id,
        )
    )
    db.commit()
