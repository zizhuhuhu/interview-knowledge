from conftest import PASSWORD


def test_login_returns_jwt_without_session_cookie(api):
    client, _, settings = api
    response = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
    )
    assert response.status_code == 200
    value = response.json()
    assert (
        value["tokenType"] == "bearer"
        and value["expiresIn"] == settings.jwt_access_minutes * 60
    )
    assert len(value["accessToken"].split(".")) == 3
    assert "csrfToken" not in value
    assert "zhixu_session" not in client.cookies
