"""HTTP boundary tests without network services. Real sessions run in tests.smoke."""

import secrets
import ssl
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(48))
    from app.api import auth, main

    with TestClient(main.app, headers={"Origin": auth.ORIGIN}) as client:
        yield client, auth, main


def test_http_policy(api):
    client, _, _ = api
    assert client.get("/api/me").status_code == 401
    assert (
        client.post("/api/signup", json={}, headers={"origin": "https://other.example"}).status_code
        == 403
    )
    assert client.post("/api/signup", content="text").status_code == 403
    assert client.post("/api/signup", json={"first_name": "x" * 16384}).status_code == 413
    response = client.post("/api/signup", json={"password": "short"})
    assert response.status_code == 422
    assert "short" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_session_cookie(api, monkeypatch):
    client, auth, _ = api
    monkeypatch.setenv("SAMPLE_DATA", "true")
    monkeypatch.setattr(auth, "MAIL", False)
    account = {
        "email": "test@example.org",
        "first_name": "Test",
        "last_name": "User",
        "language": "Match",
        "theme": "Light",
        "show_code": True,
        "revision": 1,
        "id": uuid4(),
    }
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = account
    monkeypatch.setattr(auth, "database", MagicMock(return_value=MagicMock(__enter__=lambda _: db)))
    monkeypatch.setattr(auth, "consume", MagicMock())
    body = {k: account[k] for k in ("email", "first_name", "last_name")}
    body.update(password=secrets.token_urlsafe(18), accepted=True)
    response = client.post("/api/signup", json=body)
    assert response.status_code == 200
    assert "password" not in response.text
    assert client.get("/api/me").json()["language"] == "Match"
    assert "httponly" in response.headers["set-cookie"].lower()
    db.execute.return_value.fetchone.return_value = None
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize(
    ("path", "balances", "seconds"),
    [
        ("login", [(0, 0)], 2),
        ("login", [(1, 0), (0, 0)], 30),
        ("forgot", [(1, 0), (0, 0)], 300),
        ("forgot", [(1, 0), (0.5, 34.25)], 116),
        ("forgot", [(1, 0), (0, 299.9)], 1),
    ],
)
def test_throttling(api, monkeypatch, path, balances, seconds):
    client, auth, _ = api
    connection = MagicMock()
    db = connection.return_value.__enter__.return_value
    db.execute.return_value.fetchone.side_effect = [
        {"tokens": tokens, "elapsed": elapsed} for tokens, elapsed in balances
    ]
    monkeypatch.setattr(auth, "database", connection)
    monkeypatch.setattr(auth, "MAIL", True)
    body = {"email": "test@example.org"}
    if path == "login":
        body["password"] = secrets.token_urlsafe(20)
    response = client.post("/api/" + path, json=body)
    assert response.status_code == 429
    assert response.headers["retry-after"] == str(seconds)
    assert str(seconds) in response.json()["detail"]
    assert body["email"] not in response.text


def test_mail_requires_verified_tls(api, monkeypatch):
    _, auth, _ = api
    for key in ("SMTP_HOST", "SMTP_FROM", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.setenv(key, "test@example.org")
    smtp = MagicMock()
    monkeypatch.setattr(auth.smtplib, "SMTP_SSL", smtp)
    auth.send_reset("test@example.org", secrets.token_urlsafe())
    context = smtp.call_args.kwargs["context"]
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    smtp.return_value.__enter__.return_value.send_message.assert_called_once()


def test_secure_registration_default(api, monkeypatch):
    client, auth, _ = api
    monkeypatch.delenv("SAMPLE_DATA", raising=False)
    monkeypatch.setattr(auth, "MAIL", False)
    monkeypatch.setattr(auth, "consume", MagicMock())
    database = MagicMock()
    monkeypatch.setattr(auth, "database", database)
    address = {"email": "test@example.org"}
    assert client.post("/api/signup/request", json=address).status_code == 503
    body = {
        **address,
        "first_name": "Test",
        "last_name": "Case",
        "accepted": True,
        "password": secrets.token_urlsafe(24),
    }
    assert client.post("/api/signup", json=body).status_code == 400
    monkeypatch.setenv("SAMPLE_DATA", "true")
    monkeypatch.setattr(auth, "SECURE", True)
    assert not auth.sample_signup()
    monkeypatch.setattr(auth, "SECURE", False)
    assert client.post("/api/signup", json={**body, "email": "user@example.com"}).status_code == 400
    monkeypatch.setattr(auth, "MAIL", True)
    response = client.post("/api/signup", json=body)
    assert response.status_code == 400
    assert auth.COOKIE not in response.cookies
    database.return_value.__enter__.return_value.execute.assert_not_called()


def test_password_policy_and_legacy_login(api):
    client, auth, _ = api
    from pydantic import ValidationError

    sample = secrets.token_hex(3) + "G!"
    for password in (
        sample[1:],
        sample[2:],
        "a" * 20,
        "password123456789",
        "1234567890123456",
        "z" * 129,
    ):
        response = client.post(
            "/api/signup",
            json={
                "email": "test@example.org",
                "first_name": "Test",
                "last_name": "Case",
                "password": password,
                "accepted": True,
            },
        )
        assert response.status_code == 422
        assert password not in response.text
        with pytest.raises(ValidationError):
            auth.Change(current=secrets.token_urlsafe(), password=password)
        with pytest.raises(ValidationError):
            auth.Reset(token=secrets.token_urlsafe(), password=password)
    assert len(sample) == 8
    assert auth.Login(email="test@example.org", password=sample[2:])
    assert auth.Login(email="test@example.org", password=sample)
    assert auth.Signup(
        email="test@example.org", first_name="Test", last_name="Case", accepted=True, password=sample
    )
    assert auth.Change(current=secrets.token_urlsafe(), password=sample)
    assert auth.Reset(token=secrets.token_urlsafe(), password=sample)
    assert auth.Change(current=secrets.token_urlsafe(), password=secrets.token_hex(8))


def test_change_errors_identify_the_field_without_echoing_credentials(api, monkeypatch):
    client, auth, main = api
    current = secrets.token_urlsafe(20)
    proposed = secrets.token_urlsafe(20)
    user = {"id": uuid4(), "revision": 1, "password_hash": auth.HASH.hash(current)}
    monkeypatch.setitem(main.app.dependency_overrides, auth.current, lambda: user)
    monkeypatch.setattr(auth, "consume", MagicMock())
    database = MagicMock()
    monkeypatch.setattr(auth, "database", database)
    db = database.return_value.__enter__.return_value
    db.execute.return_value.fetchone.return_value = user
    db.execute.return_value.fetchall.return_value = []
    for entered, new, status, field, message in (
        (current[:7], proposed, 400, "current", "current password is incorrect"),
        (current, current, 400, "password", "last three"),
        (current, proposed[:7], 422, "password", "8 to 128"),
    ):
        response = client.post("/api/password", json={"current": entered, "password": new})
        assert response.status_code == status
        assert response.json()["field"] == field
        assert message in response.json()["detail"]
        assert entered not in response.text
        assert new not in response.text
        assert response.headers["cache-control"] == "no-store"
    assert all(sql.args[0].startswith("SELECT") for sql in db.execute.call_args_list)


@pytest.mark.parametrize(("elapsed", "delay"), [(4.999999, 41), (5, 40), (5.000001, 40)])
def test_password_retry_stops_before_checking_or_changing_credentials(api, monkeypatch, elapsed, delay):
    client, auth, main = api
    monkeypatch.setitem(main.app.dependency_overrides, auth.current, lambda: {"id": uuid4()})
    connection = MagicMock()
    db = connection.return_value.__enter__.return_value
    db.execute.return_value.fetchone.return_value = {"tokens": 0.25, "elapsed": elapsed}
    monkeypatch.setattr(auth, "database", connection)
    check = MagicMock()
    rotate = MagicMock()
    monkeypatch.setattr(auth, "password_ok", check)
    monkeypatch.setattr(auth, "rotate_password", rotate)
    response = client.post(
        "/api/password",
        json={"current": secrets.token_urlsafe(20), "password": secrets.token_urlsafe(20)},
    )
    assert response.status_code == 429
    assert response.headers["retry-after"] == str(delay)
    check.assert_not_called()
    rotate.assert_not_called()


def test_shared_password_limit(api, monkeypatch):
    _, auth, _ = api
    from threading import BoundedSemaphore

    from fastapi import HTTPException
    from pydantic import SecretStr

    slot = BoundedSemaphore(1)
    monkeypatch.setattr(auth, "PASSWORD_SLOTS", slot)
    with slot, pytest.raises(HTTPException) as busy:
        auth.password_ok(None, SecretStr(secrets.token_urlsafe()))
    assert busy.value.status_code == 503
    assert busy.value.headers["Retry-After"] == "1"
    with pytest.raises(ValueError):
        auth.password_work(MagicMock(side_effect=ValueError))
    assert auth.password_work(lambda: True)


def test_disconnected_services(api, monkeypatch):
    client, auth, main = api
    monkeypatch.setattr(auth, "GOOGLE", False)
    monkeypatch.setattr(auth, "MAIL", False)
    assert client.get("/api/google").status_code == 503
    assert client.post("/api/forgot", json={"email": "test@example.org"}).status_code == 503
    main.app.dependency_overrides[auth.current] = lambda: {
        "id": uuid4(),
        "sid": uuid4(),
        "language": "Match",
    }
    monkeypatch.setattr(main, "consume", MagicMock())
    monkeypatch.setattr(main, "database", MagicMock())
    monkeypatch.setattr(main, "tools", MagicMock(side_effect=OSError("internal failure")))
    try:
        response = client.post("/api/query", json={"thread_id": str(uuid4()), "question": "Orders"})
        assert response.status_code == 503
        assert "internal failure" not in response.text
    finally:
        main.app.dependency_overrides.clear()
