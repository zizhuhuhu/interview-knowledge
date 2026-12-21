import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from fastapi import APIRouter, Depends, Request, Response, Query
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select, func, or_, delete, update
from app.auth import (
    Admin,
    AuthView as BaseAuthView,
    UserView as BaseUserView,
    MeView as BaseMeView,
    bearer_scheme,
    password_hash,
    dummy_hash,
    origin_check,
)
from app.dependencies import Db
from app.errors import AppError
from app.jwt_tokens import encode_token, decode_token
from app.refresh_tokens import cookie_request_check
from app.member_mail import Address, verify, limit, send_code
from app.models import Member, MemberGrant, AuditLog, utcnow, uid

path = "/api/v1/user/auth"
cookie = "zhixu_member_refresh"
router = APIRouter(tags=["用户账户"])
router.post(path + "/code")(send_code)


class Code(Address):
    code: str = Field(pattern=r"^[0-9]{6}$")


class Reset(Code):
    password: SecretStr = Field(min_length=10, max_length=128)


class Register(Reset):
    displayName: str = Field(min_length=1, max_length=64, pattern=r"\S")


class Login(Address):
    password: SecretStr = Field(min_length=1, max_length=128)


class Toggle(BaseModel):
    active: bool


class MemberView(BaseUserView):
    avatarVersion: str | None = None


class MeView(BaseMeView):
    user: MemberView


class AuthView(BaseAuthView):
    user: MemberView


def view(user):
    return MemberView(
        id=user.id,
        username=user.email,
        role="user",
        displayName=user.display_name,
        avatarVersion=hashlib.sha256(user.avatar_key.encode()).hexdigest()[:24]
        if user.avatar_key
        else None,
    )


def issue(request, response, db, user, grant=None):
    cfg = request.app.state.settings
    now = utcnow()
    if grant is None:
        user.last_login = now
        db.execute(delete(MemberGrant).where(MemberGrant.expires_at <= now))
        grant = MemberGrant(
            id=uid(),
            user_id=user.id,
            expires_at=now + timedelta(days=cfg.jwt_refresh_days),
        )
        db.add(grant)
    jti = uid()
    grant.current_jti_hash = hashlib.sha256(jti.encode()).hexdigest()
    refresh = encode_token(
        request, user, "user_refresh", grant.id, grant.expires_at, jti
    )
    access = encode_token(
        request,
        user,
        "user_access",
        grant.id,
        now + timedelta(minutes=cfg.jwt_access_minutes),
    )
    seconds = int((grant.expires_at - now).total_seconds())
    response.set_cookie(
        cookie,
        refresh,
        path=path,
        httponly=True,
        secure=cfg.auth_cookie_secure,
        samesite="strict",
        max_age=seconds,
    )
    db.commit()
    return AuthView(
        user=view(user),
        accessToken=access,
        expiresIn=cfg.jwt_access_minutes * 60,
        refreshExpiresIn=seconds,
    )


def lookup(db, email):
    return db.scalar(select(Member).where(Member.email == email).with_for_update())


@router.post(path + "/register", status_code=201)
def register(
    payload: Register, request: Request, response: Response, db: Db
) -> AuthView:
    origin_check(request)
    verify(db, request, payload.email, "register", payload.code)
    if lookup(db, payload.email):
        db.commit()
        raise AppError(409, "EXISTS", "邮箱已注册，请登录或找回密码")
    user = Member(
        email=payload.email,
        display_name=payload.displayName.strip(),
        password_hash=password_hash.hash(payload.password.get_secret_value()),
    )
    db.add(user)
    db.flush()
    return issue(request, response, db, user)


@router.post(path + "/login")
def login(
    payload: Login | Code, request: Request, response: Response, db: Db
) -> AuthView:
    origin_check(request)
    if isinstance(payload, Code):
        verify(db, request, payload.email, "login", payload.code)
    else:
        ip_limit = limit(db, "ip:" + request.client.host, 40, 900)
        account_limit = limit(db, "account:" + payload.email, 8, 900)
    user = lookup(db, payload.email)
    valid = isinstance(payload, Code) or password_hash.verify(
        payload.password.get_secret_value(), user.password_hash if user else dummy_hash
    )
    if not user or not valid or not user.is_active:
        db.commit()
        # Only disclose registration status after verifying mailbox ownership.
        if isinstance(payload, Code):
            if not user:
                raise AppError(
                    401,
                    "NOT_REGISTERED",
                    "该邮箱尚未注册，请点击“注册账号”并重新获取注册验证码",
                )
            raise AppError(403, "ACCOUNT_DISABLED", "账号已禁用，请联系管理员")
        raise AppError(401, "INVALID_LOGIN", "登录失败，请检查账号、密码或账户状态")
    if isinstance(payload, Login):
        ip_limit.attempts -= 1
        account_limit.attempts = 0
    return issue(request, response, db, user)


def invalidate(db, user):
    user.token_version += 1
    db.execute(
        update(MemberGrant)
        .where(MemberGrant.user_id == user.id, MemberGrant.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


@router.post(path + "/reset", status_code=204)
def reset(payload: Reset, request: Request, db: Db) -> None:
    origin_check(request)
    verify(db, request, payload.email, "reset", payload.code)
    user = lookup(db, payload.email)
    if user and user.is_active:
        user.password_hash = password_hash.hash(payload.password.get_secret_value())
        invalidate(db, user)
    db.commit()


def session_for(db, claims, lock=False):
    user = db.get(Member, claims["sub"], with_for_update=lock)
    grant = db.get(MemberGrant, claims["sid"], with_for_update=lock)
    if (
        not user
        or not user.is_active
        or user.token_version != claims["ver"]
        or not grant
        or grant.user_id != user.id
        or grant.revoked_at
        or grant.expires_at <= utcnow()
    ):
        raise AppError(401, "REVOKED", "登录已失效")
    return user, grant


def current_member(
    request: Request,
    db: Db,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> Member:
    claims = decode_token(
        request, credentials.credentials if credentials else "", "user_access"
    )
    return session_for(db, claims)[0]


@router.get(path + "/me")
def me(user: Annotated[Member, Depends(current_member)]) -> MeView:
    return MeView(user=view(user))


class ProfileUpdate(BaseModel):
    displayName: str = Field(min_length=1, max_length=64, pattern=r"\S")


class MemberPassword(BaseModel):
    currentPassword: SecretStr = Field(min_length=1, max_length=128)
    newPassword: SecretStr = Field(min_length=10, max_length=128)


@router.patch("/api/v1/user/profile")
def update_profile(
    payload: ProfileUpdate,
    request: Request,
    db: Db,
    user: Annotated[Member, Depends(current_member)],
) -> MeView:
    origin_check(request)
    row = db.get(Member, user.id, with_for_update=True)
    if not row or not row.is_active:
        raise AppError(401, "REVOKED", "登录已失效")
    row.display_name = payload.displayName.strip()
    result = MeView(user=view(row))
    db.commit()
    return result


@router.post("/api/v1/user/profile/password", status_code=204)
def change_member_password(
    payload: MemberPassword,
    request: Request,
    response: Response,
    db: Db,
    user: Annotated[Member, Depends(current_member)],
) -> None:
    origin_check(request)
    row = db.get(Member, user.id, with_for_update=True)
    if not row or not row.is_active:
        raise AppError(401, "REVOKED", "登录已失效")
    ip_limit = limit(db, "password-change:" + row.id, 8, 900)
    if not password_hash.verify(
        payload.currentPassword.get_secret_value(), row.password_hash
    ):
        db.commit()
        raise AppError(400, "PASSWORD_INCORRECT", "当前密码错误")
    row.password_hash = password_hash.hash(payload.newPassword.get_secret_value())
    ip_limit.attempts = 0
    invalidate(db, row)
    db.commit()
    response.delete_cookie(
        cookie,
        path=path,
        httponly=True,
        secure=request.app.state.settings.auth_cookie_secure,
        samesite="strict",
    )


@router.post(path + "/refresh")
def refresh(request: Request, response: Response, db: Db) -> AuthView:
    origin_check(request)
    cookie_request_check(request)
    claims = decode_token(request, request.cookies.get(cookie, ""), "user_refresh")
    user, grant = session_for(db, claims, True)
    if not secrets.compare_digest(
        grant.current_jti_hash, hashlib.sha256(claims["jti"].encode()).hexdigest()
    ):
        grant.revoked_at = utcnow()
        db.commit()
        raise AppError(401, "REFRESH_REUSED", "登录已失效")
    return issue(request, response, db, user, grant)


@router.post(path + "/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    db: Db,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> None:
    origin_check(request)
    cookie_request_check(request)
    for token, kind in [
        (request.cookies.get(cookie, ""), "user_refresh"),
        (credentials.credentials if credentials else "", "user_access"),
    ]:
        try:
            claims = decode_token(request, token, kind, allow_expired=True)
        except AppError as exc:
            if exc.status != 401:
                raise
            continue
        db.execute(
            update(MemberGrant)
            .where(
                MemberGrant.id == claims["sid"], MemberGrant.user_id == claims["sub"]
            )
            .values(revoked_at=utcnow())
        )
    db.commit()
    response.delete_cookie(cookie, path=path)


class Row(BaseModel):
    id: str
    email: str
    displayName: str
    active: bool
    createdAt: datetime
    lastLogin: datetime | None


class Page(BaseModel):
    items: list[Row]
    total: int


@router.get("/api/v1/admin/users")
def users(
    admin: Admin,
    db: Db,
    q: str = Query("", max_length=254),
    active: bool | None = None,
    page: int = Query(1, ge=1),
) -> Page:
    query = select(Member)
    if q.strip():
        query = query.where(
            or_(
                Member.email.contains(q.strip(), autoescape=True),
                Member.display_name.contains(q.strip(), autoescape=True),
            )
        )
    if active is not None:
        query = query.where(Member.is_active == active)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(
        query.order_by(Member.created_at.desc(), Member.id.desc())
        .limit(12)
        .offset((page - 1) * 12)
    )
    return Page(
        total=total,
        items=[
            Row(
                id=u.id,
                email=u.email,
                displayName=u.display_name,
                active=u.is_active,
                createdAt=u.created_at.replace(tzinfo=UTC),
                lastLogin=u.last_login.replace(tzinfo=UTC) if u.last_login else None,
            )
            for u in rows
        ],
    )


@router.patch("/api/v1/admin/users/{user_id}", status_code=204)
def toggle(user_id: str, payload: Toggle, admin: Admin, db: Db) -> None:
    user = db.get(Member, user_id, with_for_update=True)
    if not user:
        raise AppError(404, "NOT_FOUND", "用户不存在")
    if user.is_active != payload.active:
        user.is_active = payload.active
        invalidate(db, user)
        db.add(
            AuditLog(
                actor_id=admin.user.id,
                action="user.enable" if payload.active else "user.disable",
                resource_id=user.id,
            )
        )
        db.commit()
