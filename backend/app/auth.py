import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, select, update

from app.dependencies import Db
from app.errors import AppError
from app.jwt_tokens import decode_token, encode_token, signing_key
from app.models import (
    AdminUser,
    AuditLog,
    LoginThrottle,
    RefreshGrant,
    RevokedToken,
    utcnow,
)
from app.refresh_tokens import (
    COOKIE_NAME,
    clear_refresh_cookie,
    cookie_request_check,
    issue_refresh,
    new_grant,
    rotate_grant,
)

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
    refreshExpiresIn: int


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


def user_view(user: AdminUser) -> UserView:
    return UserView(
        id=user.id,
        username=user.username,
        displayName=user.display_name,
        role=user.role,
    )


def issue_tokens(
    request: Request, response: Response, user: AdminUser, grant: RefreshGrant
) -> AuthView:
    config = request.app.state.settings
    token = encode_token(
        request,
        user,
        "access",
        grant.id,
        utcnow() + timedelta(minutes=config.jwt_access_minutes),
    )
    issue_refresh(request, response, grant, user)
    return AuthView(
        user=user_view(user),
        accessToken=token,
        expiresIn=config.jwt_access_minutes * 60,
        refreshExpiresIn=max(0, int((grant.expires_at - utcnow()).total_seconds())),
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
    claims = decode_token(request, credentials.credentials, "access")
    user = db.get(AdminUser, claims["sub"])
    grant = db.get(RefreshGrant, claims["sid"])
    if (
        not user
        or not user.is_active
        or user.token_version != claims["ver"]
        or db.get(RevokedToken, claims["jti"])
        or not grant
        or grant.user_id != user.id
        or grant.revoked_at
        or grant.expires_at <= utcnow()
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
    db.execute(delete(RefreshGrant).where(RefreshGrant.expires_at <= now))
    grant = new_grant(request, db, user)
    result = issue_tokens(request, response, user, grant)
    db.add(AuditLog(actor_id=user.id, action="auth.login", resource_id=user.id))
    db.commit()
    # Remove legacy cookies; they are never accepted by JWT authentication.
    response.delete_cookie("zhixu_session", path="/")
    return result


@router.post(
    "/refresh",
    description="使用 HttpOnly Cookie 中的 Refresh JWT 轮换双 Token；需要 X-Zhixu-Auth: 1。",
)
def refresh(request: Request, response: Response, db: Db) -> AuthView:
    origin_check(request)
    cookie_request_check(request)
    grant, user = rotate_grant(request, db)
    result = issue_tokens(request, response, user, grant)
    db.commit()
    return result


@router.get("/me")
def me(principal: CurrentPrincipal) -> MeView:
    return MeView(user=user_view(principal.user))


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    db: Db,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> None:
    origin_check(request)
    if not credentials:
        cookie_request_check(request)
    tokens = [(request.cookies.get(COOKIE_NAME, ""), "refresh")]
    if credentials and credentials.scheme.lower() == "bearer":
        tokens.append((credentials.credentials, "access"))
    for token, kind in tokens:
        try:
            claims = decode_token(request, token, kind, allow_expired=True)
        except AppError as exc:
            if exc.status != 401:
                raise
            continue
        grant = db.scalar(
            select(RefreshGrant)
            .where(RefreshGrant.id == claims["sid"])
            .with_for_update()
        )
        if grant and grant.user_id == claims["sub"] and not grant.revoked_at:
            grant.revoked_at = utcnow()
            db.add(
                AuditLog(
                    actor_id=grant.user_id, action="auth.logout", resource_id=grant.id
                )
            )
        if (
            kind == "access"
            and claims["exp"] > datetime.now(UTC).timestamp()
            and not db.get(RevokedToken, claims["jti"])
        ):
            db.add(
                RevokedToken(
                    jti=claims["jti"],
                    expires_at=datetime.fromtimestamp(claims["exp"], UTC).replace(
                        tzinfo=None
                    ),
                )
            )
    db.commit()
    clear_refresh_cookie(request, response)


@router.post("/password", status_code=204)
def change_password(
    payload: PasswordInput,
    db: Db,
    principal: CurrentPrincipal,
    request: Request,
    response: Response,
) -> None:
    if not password_hash.verify(
        payload.currentPassword.get_secret_value(), principal.user.password_hash
    ):
        raise AppError(400, "PASSWORD_INCORRECT", "当前密码错误")
    principal.user.password_hash = password_hash.hash(
        payload.newPassword.get_secret_value()
    )
    principal.user.token_version += 1
    db.execute(
        update(RefreshGrant)
        .where(
            RefreshGrant.user_id == principal.user.id, RefreshGrant.revoked_at.is_(None)
        )
        .values(revoked_at=utcnow())
    )
    db.add(
        AuditLog(
            actor_id=principal.user.id,
            action="auth.password_changed",
            resource_id=principal.user.id,
        )
    )
    db.commit()
    clear_refresh_cookie(request, response)
