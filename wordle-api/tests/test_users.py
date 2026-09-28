"""회원가입 / 로그인 API 테스트."""

from sqlalchemy import select

from app.models.user import User


def register(client, credentials, **overrides):
    return client.post("/users/register", json={**credentials, **overrides})


def test_register_returns_created_user(client, credentials):
    response = register(client, credentials)
    assert response.status_code == 201

    body = response.json()
    assert body["username"] == credentials["username"]
    assert body["email"] == credentials["email"]
    assert body["user_id"] > 0
    # 비밀번호는 어떤 형태로도 응답에 나가지 않는다.
    assert "password" not in body


def test_password_is_stored_hashed(client, credentials, session_factory):
    register(client, credentials)
    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == credentials["username"]))
        assert user.password != credentials["password"]
        assert user.password.startswith("$2")  # bcrypt 해시


def test_duplicate_username_is_rejected(client, credentials):
    register(client, credentials)
    assert register(client, credentials, email="other@example.com").status_code == 409


def test_duplicate_email_is_rejected(client, credentials):
    register(client, credentials)
    assert register(client, credentials, username="player2").status_code == 409


def test_short_password_is_rejected_by_schema(client, credentials):
    assert register(client, credentials, password="short").status_code == 422


def test_malformed_email_is_rejected_by_schema(client, credentials):
    assert register(client, credentials, email="not-an-email").status_code == 422


def test_login_succeeds_with_correct_password(client, credentials):
    register(client, credentials)
    response = client.post(
        "/users/login",
        json={"username": credentials["username"], "password": credentials["password"]},
    )
    assert response.status_code == 200
    assert response.json()["user_id"] > 0


def test_login_fails_with_wrong_password(client, credentials):
    register(client, credentials)
    response = client.post(
        "/users/login",
        json={"username": credentials["username"], "password": "wrongpassword"},
    )
    assert response.status_code == 401


def test_login_fails_for_unknown_user(client, credentials):
    response = client.post(
        "/users/login", json={"username": "nobody", "password": credentials["password"]}
    )
    assert response.status_code == 401


def test_me_requires_header(client):
    assert client.get("/users/me").status_code == 401


def test_me_rejects_unknown_user_id(client):
    assert client.get("/users/me", headers={"X-User-Id": "9999"}).status_code == 401


def test_me_returns_current_user(client, auth_headers, credentials):
    response = client.get("/users/me", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["username"] == credentials["username"]
