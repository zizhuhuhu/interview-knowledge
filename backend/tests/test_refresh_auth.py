import hashlib
from datetime import timedelta

import jwt
from app.models import AdminUser, RefreshGrant, utcnow
from app.refresh_tokens import COOKIE_NAME, COOKIE_PATH
from conftest import PASSWORD

PATH = "/api/v1/auth"
REFRESH_HEADERS = {"X-Zhixu-Auth": "1"}


def login_pair(client):
    response = client.post(
        PATH + "/login", json={"username": "admin", "password": PASSWORD}
    )
    assert response.status_code == 200
    return response, response.json()["accessToken"], client.cookies.get(COOKIE_NAME)


def decode(token, settings):
    return jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=["HS256"],
        audience=settings.jwt_audience,
        issuer=settings.jwt_issuer,
    )


def refresh(client, token=None):
    headers = dict(REFRESH_HEADERS)
    if token is not None:
        headers["Cookie"] = f"{COOKIE_NAME}={token}"
    return client.post(PATH + "/refresh", headers=headers)


def test_dual_jwt_cookie_contract_types_and_hashed_storage(api):
    client, database, settings = api
    response, access, token = login_pair(client)
    cookie = next(
        h
        for h in response.headers.get_list("set-cookie")
        if h.startswith(COOKIE_NAME + "=")
    )
    assert (
        "HttpOnly" in cookie
        and "SameSite=strict" in cookie
        and f"Path={COOKIE_PATH}" in cookie
    )
    assert "Max-Age=" in cookie and "Secure" not in cookie
    assert response.headers["cache-control"] == "no-store"
    assert "refreshToken" not in response.json()
    a, r = decode(access, settings), decode(token, settings)
    assert a["typ"] == "access" and r["typ"] == "refresh" and a["sid"] == r["sid"]
    assert a["exp"] - a["iat"] == settings.jwt_access_minutes * 60
    assert r["exp"] - r["iat"] <= settings.jwt_refresh_days * 86400
    assert (
        client.get(
            PATH + "/me", headers={"Authorization": "Bearer " + token}
        ).status_code
        == 401
    )
    assert refresh(client, access).status_code == 401
    with database.session_factory() as db:
        grant = db.get(RefreshGrant, r["sid"])
        assert grant.current_jti_hash == hashlib.sha256(r["jti"].encode()).hexdigest()
        assert token not in grant.current_jti_hash


def test_refresh_rotates_without_extending_absolute_lifetime_and_recovers_expired_access(
    api,
):
    client, _, settings = api
    _, access, original = login_pair(client)
    claims = decode(access, settings)
    claims.update(
        iat=int((utcnow() - timedelta(hours=2)).timestamp()),
        exp=int((utcnow() - timedelta(hours=1)).timestamp()),
    )
    expired = jwt.encode(
        claims, settings.jwt_secret.get_secret_value(), algorithm="HS256"
    )
    assert (
        client.get(PATH + "/me", headers={"Authorization": "Bearer " + expired}).json()[
            "error"
        ]["code"]
        == "TOKEN_EXPIRED"
    )
    response = refresh(client)
    assert response.status_code == 200
    current = client.cookies.get(COOKIE_NAME)
    assert current != original and response.json()["accessToken"] != access
    assert decode(current, settings)["exp"] == decode(original, settings)["exp"]
    assert (
        client.get(
            PATH + "/me",
            headers={"Authorization": "Bearer " + response.json()["accessToken"]},
        ).status_code
        == 200
    )


def test_reusing_a_consumed_refresh_revokes_its_family_but_not_other_logins(api):
    client, _, _ = api
    _, independent, _ = login_pair(client)
    _, old_access, old_refresh = login_pair(client)
    rotated = refresh(client)
    new_access = rotated.json()["accessToken"]
    current_refresh = client.cookies.get(COOKIE_NAME)
    replay = refresh(client, old_refresh)
    assert (
        replay.status_code == 401 and replay.json()["error"]["code"] == "REFRESH_REUSED"
    )
    assert refresh(client, current_refresh).status_code == 401
    for token in [old_access, new_access]:
        assert (
            client.get(
                PATH + "/me", headers={"Authorization": "Bearer " + token}
            ).status_code
            == 401
        )
    assert (
        client.get(
            PATH + "/me", headers={"Authorization": "Bearer " + independent}
        ).status_code
        == 200
    )


def test_refresh_denies_missing_invalid_expired_and_cross_origin_credentials(api):
    client, database, settings = api
    assert refresh(client).status_code == 401
    _, _, token = login_pair(client)
    assert client.post(PATH + "/refresh").status_code == 403
    for headers in [
        {**REFRESH_HEADERS, "Origin": "https://evil.example"},
        {**REFRESH_HEADERS, "Sec-Fetch-Site": "cross-site"},
    ]:
        assert client.post(PATH + "/refresh", headers=headers).status_code == 403
    assert refresh(client, token + "broken").status_code == 401
    claims = decode(token, settings)
    claims.update(
        iat=int((utcnow() - timedelta(days=9)).timestamp()),
        exp=int((utcnow() - timedelta(days=8)).timestamp()),
    )
    expired = jwt.encode(
        claims, settings.jwt_secret.get_secret_value(), algorithm="HS256"
    )
    assert refresh(client, expired).json()["error"]["code"] == "REFRESH_EXPIRED"
    # Failed origin/CSRF/invalid-token requests do not consume the legitimate token.
    assert refresh(client, token).status_code == 200
    with database.session_factory() as db:
        db.get(RefreshGrant, claims["sid"]).expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert refresh(client).status_code == 401


def test_logout_works_without_access_and_revokes_all_rotated_access_tokens(api):
    client, _, _ = api
    _, first, _ = login_pair(client)
    second = refresh(client).json()["accessToken"]
    assert client.post(PATH + "/logout", headers=REFRESH_HEADERS).status_code == 204
    assert COOKIE_NAME not in client.cookies
    for token in [first, second]:
        assert (
            client.get(
                PATH + "/me", headers={"Authorization": "Bearer " + token}
            ).status_code
            == 401
        )
    assert refresh(client).status_code == 401
    assert client.post(PATH + "/logout", headers=REFRESH_HEADERS).status_code == 204


def test_password_change_and_disabled_account_revoke_refresh(api):
    client, database, _ = api
    _, access, old = login_pair(client)
    _, _, other = login_pair(client)
    response = client.post(
        PATH + "/password",
        headers={"Authorization": "Bearer " + access},
        json={"currentPassword": PASSWORD, "newPassword": "new-test-password-strong"},
    )
    assert response.status_code == 204 and COOKIE_NAME not in client.cookies
    for token in [old, other]:
        assert refresh(client, token).status_code == 401
    # Separate account lifecycle also prevents refresh after disabling it.
    response = client.post(
        PATH + "/login",
        json={"username": "admin", "password": "new-test-password-strong"},
    )
    assert response.status_code == 200
    with database.session_factory() as db:
        db.get(AdminUser, "test-admin").is_active = False
        db.commit()
    assert refresh(client).status_code == 401


def test_https_cookie_security_is_configurable(api):
    client, _, settings = api
    settings.auth_cookie_secure = True
    response, _, _ = login_pair(client)
    assert any(
        h.startswith(COOKIE_NAME + "=") and "Secure" in h
        for h in response.headers.get_list("set-cookie")
    )
