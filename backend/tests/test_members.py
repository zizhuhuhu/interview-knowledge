from tests.conftest import login
from app import member_mail

base = "/api/v1/user/auth/"
headers = {"X-Zhixu-Auth": "1"}
email = "student@example.test"
password = "member-password"


def setup(client, monkeypatch):
    sent = []

    def deliver(config, address, purpose, code):
        sent.append(code)
        return "smtp"

    monkeypatch.setattr(member_mail, "deliver", deliver)
    res = client.post(base + "code", json={"email": email, "purpose": "register"})
    assert res.status_code == 200 and sent[0] not in res.text
    return sent[0]


def register(client, code):
    return client.post(
        base + "register",
        json=dict(
            email=email.upper(),
            password=password,
            displayName="同学",
            code=code,
            role="admin",
        ),
    )


def bearer(res):
    return {"Authorization": "Bearer " + res.json()["accessToken"]}


def test_members_and_admin(api, monkeypatch):
    c, db, cfg = api
    code = setup(c, monkeypatch)
    result = register(c, code)
    assert result.status_code == 201, result.text
    assert register(c, code).status_code == 400
    user = bearer(result)
    assert c.get(base + "me", headers=user).json()["user"]["username"] == email
    assert c.get("/api/v1/admin/users", headers=user).status_code in (401, 403)
    assert c.get("/api/v1/admin/documents", headers=user).status_code in (401, 403)
    assert (
        c.post(base + "login", json={"email": email, "password": "wrong"}).status_code
        == 401
    )
    assert (
        c.post(base + "login", json={"email": email, "password": password}).status_code
        == 200
    )
    new = c.post(base + "refresh", headers=headers)
    assert new.status_code == 200
    login(c)
    assert c.get(base + "me").status_code == 401
    rows = c.get("/api/v1/admin/users?q=student&active=true").json()
    assert rows["total"] == 1 and rows["items"][0]["email"] == email
    url = "/api/v1/admin/users/" + rows["items"][0]["id"]
    assert c.patch(url, json={"active": False}).status_code == 204
    assert c.get(base + "me", headers=bearer(new)).status_code == 401
    assert c.post(base + "refresh", headers=headers).status_code == 401
    assert (
        c.post(base + "login", json={"email": email, "password": password}).status_code
        == 401
    )
    assert c.patch(url, json={"active": True}).status_code == 204
    assert c.get(base + "me", headers=user).status_code == 401


def test_unregistered_email_after_verification(api, monkeypatch):
    client, _, _ = api
    codes = []
    monkeypatch.setattr(member_mail, "deliver", lambda *args: codes.append(args[-1]) or "smtp")
    client.post(base + "code", json={"email": email, "purpose": "login"})
    payload = {"email": email, "code": codes[0]}
    result = client.post(base + "login", json=payload)
    assert result.json()["error"]["code"] == "NOT_REGISTERED"
    assert client.post(base + "login", json=payload).json()["error"]["code"] == "INVALID_CODE"


def test_codes(api, monkeypatch):
    c, db, cfg = api
    code = setup(c, monkeypatch)
    assert (
        c.post(base + "code", json={"email": email, "purpose": "register"}).status_code
        == 429
    )
    assert (
        c.post(base + "login", json={"email": email, "code": code}).status_code == 400
    )
    for _ in range(5):
        assert (
            register(c, "111111" if code != "111111" else "222222").status_code == 400
        )
    assert register(c, code).status_code == 400


def test_reset_and_logout(api, monkeypatch):
    from app.models import LoginThrottle
    from sqlalchemy import delete

    c, db, cfg = api

    def send(purpose):
        with db.session_factory() as session:
            session.execute(delete(LoginThrottle))
            session.commit()
        codes = []
        monkeypatch.setattr(
            member_mail,
            "deliver",
            lambda config, address, purpose, code: codes.append(code) or "smtp",
        )
        assert (
            c.post(base + "code", json={"email": email, "purpose": purpose}).status_code
            == 200
        )
        return codes[0]

    original = register(c, send("register"))
    assert register(c, send("register")).status_code == 409
    new = c.post(base + "login", json={"email": email, "code": send("login")})
    assert new.status_code == 200
    assert (
        c.post(
            base + "reset",
            json={"email": email, "code": send("reset"), "password": "new-password"},
        ).status_code
        == 204
    )
    for res in (original, new):
        assert c.get(base + "me", headers=bearer(res)).status_code == 401
    assert (
        c.post(base + "login", json={"email": email, "password": password}).status_code
        == 401
    )
    signed = c.post(base + "login", json={"email": email, "password": "new-password"})
    assert signed.status_code == 200
    assert c.post(base + "logout", headers=headers).status_code == 204
    assert c.get(base + "me", headers=bearer(signed)).status_code == 401
