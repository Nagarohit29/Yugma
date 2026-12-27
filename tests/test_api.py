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
