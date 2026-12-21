"""JWT cryptography shared by access authentication and rotating refresh grants."""

from datetime import UTC, datetime
from uuid import uuid4

import jwt
from fastapi import Request
from jwt.exceptions import ExpiredSignatureError, InvalidTokenError

from app.errors import AppError


def signing_key(request: Request) -> str:
    key = request.app.state.settings.jwt_secret.get_secret_value()
    if len(key) < 32:
        raise AppError(503, "AUTH_NOT_CONFIGURED", "请先初始化 JWT 签名密钥")
    return key


def encode_token(request, user, kind, grant_id, expires_at, jti=None) -> str:
    config = request.app.state.settings
    return jwt.encode(
        {
            "sub": user.id,
            "iat": datetime.now(UTC),
            "exp": expires_at.replace(tzinfo=UTC),
            "jti": jti or str(uuid4()),
            "iss": config.jwt_issuer,
            "aud": config.jwt_audience,
            "ver": user.token_version,
            "typ": kind,
            "sid": grant_id,
        },
        signing_key(request),
        algorithm="HS256",
    )


def decode_token(
    request: Request, token: str, kind: str, *, allow_expired=False
) -> dict:
    config = request.app.state.settings
    prefix = "REFRESH" if kind == "refresh" else "TOKEN"
    if not token or len(token) > 4096:
        raise AppError(401, f"{prefix}_INVALID", "登录凭证无效")
    try:
        claims = jwt.decode(
            token,
            signing_key(request),
            algorithms=["HS256"],
            issuer=config.jwt_issuer,
            audience=config.jwt_audience,
            options={
                "require": [
                    "sub",
                    "iat",
                    "exp",
                    "jti",
                    "iss",
                    "aud",
                    "ver",
                    "typ",
                    "sid",
                ],
                "verify_exp": not allow_expired,
            },
        )
    except ExpiredSignatureError as exc:
        raise AppError(401, f"{prefix}_EXPIRED", "登录凭证已过期") from exc
    except InvalidTokenError as exc:
        raise AppError(401, f"{prefix}_INVALID", "登录凭证无效") from exc
    if (
        claims.get("typ") != kind
        or type(claims.get("ver")) is not int
        or type(claims.get("exp")) is not int
        or type(claims.get("iat")) is not int
        or any(
            not isinstance(claims.get(key), str) or len(claims[key]) != 36
            for key in ("jti", "sid")
        )
    ):
        raise AppError(401, f"{prefix}_INVALID", "登录凭证无效")
    return claims
