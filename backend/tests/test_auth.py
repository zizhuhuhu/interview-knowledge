from datetime import datetime, timedelta, timezone
import jwt
from app.models import AdminUser, RevokedToken
from conftest import PASSWORD, login


def issue(client, username="admin"):
    response = client.post(
        "/api/v1/auth/login", json={"username": username, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()["accessToken"]


def claims(token, settings):
    return jwt.decode(
        token,
        settings.jwt_secret.get_secret_value(),
        algorithms=["HS256"],
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
    )


def test_anonymous_non_admin_and_legacy_cookie_rejected(api):
    client, _, _ = api
    client.cookies.set("zhixu_session", "old-session-cookie-value-which-is-long-enough")
    assert client.get("/api/v1/admin/documents").status_code == 401
    login(client, "viewer")
    assert client.get("/api/v1/auth/me").status_code == 200
    for path in ["documents", "knowledge", "sources", "relations"]:
        assert client.get("/api/v1/admin/" + path).status_code == 403


def test_jwt_claims_bearer_and_logout_revocation(api):
    client, db, settings = api
    token = issue(client)
    payload = claims(token, settings)
    assert (
        payload["sub"] == "test-admin"
        and payload["typ"] == "access"
        and payload["ver"] == 0
    )
    assert "password" not in str(payload).lower()
    assert client.get("/api/v1/auth/me").status_code == 401
    headers = {"Authorization": "Bearer " + token}
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    with db.session_factory() as session:
        assert session.get(RevokedToken, payload["jti"]) is not None


def test_expired_tampered_wrong_algorithm_and_missing_claims(api):
    client, _, settings = api
    token = issue(client)
    payload = claims(token, settings)
    key = settings.jwt_secret.get_secret_value()
    cases = [token + "broken"]
    expired = dict(
        payload,
        iat=int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
        exp=int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
    )
    cases.append(jwt.encode(expired, key, algorithm="HS256"))
    cases.append(
        jwt.encode(dict(payload, aud="wrong-audience"), key, algorithm="HS256")
    )
    cases.append(jwt.encode(payload, key, algorithm="HS512"))
    cases.append(jwt.encode(payload, key + "different", algorithm="HS256"))
    no_exp = dict(payload)
    no_exp.pop("exp")
    cases.append(jwt.encode(no_exp, key, algorithm="HS256"))
    for value in cases:
        assert (
            client.get(
                "/api/v1/auth/me", headers={"Authorization": "Bearer " + value}
            ).status_code
            == 401
        )


def test_password_change_revokes_all_prior_jwts(api):
    client, _, _ = api
    one, two = issue(client), issue(client)
    headers = {"Authorization": "Bearer " + one}
    new = "new-test-password-strong"
    assert (
        client.post(
            "/api/v1/auth/password",
            json={"currentPassword": "wrong", "newPassword": new},
            headers=headers,
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/auth/password",
            json={"currentPassword": PASSWORD, "newPassword": new},
            headers=headers,
        ).status_code
        == 204
    )
    for token in (one, two):
        assert (
            client.get(
                "/api/v1/auth/me", headers={"Authorization": "Bearer " + token}
            ).status_code
            == 401
        )
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": new}
        ).status_code
        == 200
    )


def test_disabled_account_and_live_role_check(api):
    client, database, _ = api
    token = issue(client)
    headers = {"Authorization": "Bearer " + token}
    with database.session_factory() as db:
        user = db.get(AdminUser, "test-admin")
        user.role = "viewer"
        db.commit()
    assert client.get("/api/v1/admin/documents", headers=headers).status_code == 403
    with database.session_factory() as db:
        db.get(AdminUser, "test-admin").is_active = False
        db.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_login_throttle_and_secret_redaction(api):
    client, _, _ = api
    secret = "sensitive-password-that-must-not-leak"
    for _ in range(5):
        result = client.post(
            "/api/v1/auth/login", json={"username": "unknown", "password": secret}
        )
        assert result.status_code == 401 and secret not in result.text
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "unknown", "password": secret}
        ).status_code
        == 429
    )
    result = client.post(
        "/api/v1/auth/login", json={"username": "a" * 100, "password": secret}
    )
    assert result.status_code == 422 and secret not in result.text


def test_origin_and_error_format(api):
    client, _, _ = api
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": PASSWORD},
            headers={"Origin": "null"},
        ).status_code
        == 403
    )
    response = client.get("/api/v1/auth/me")
    assert (
        response.status_code == 401
        and response.json()["error"]["requestId"] == response.headers["x-request-id"]
    )
    assert client.get("/api/v1/does-not-exist").json()["error"]["code"] == "HTTP_404"
