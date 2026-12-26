"""In-process integration on MySQL. Replace only the external mail and Google transports."""

import secrets
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api import auth
from app.api.main import app
from tests.smoke import account, remove_account


def login_client():
    return TestClient(
        app, base_url=auth.ORIGIN + "/api/", headers={"Origin": auth.ORIGIN}, follow_redirects=False
    )


def recovery(a, b, creds):
    email = {"email": creds["email"]}
    assert b.post("login", json=creds).is_success
    with patch.object(auth, "MAIL", True), patch.object(auth, "send_reset") as send:
        missing = a.post("forgot", json={"email": f"{uuid4()}@example.org"})
        send.assert_not_called()
        response = a.post("forgot", json=email)
        assert response.status_code == missing.status_code == 200
        assert response.json() == missing.json() == {"ok": True}
        token = send.call_args.args[1]
        with auth.database() as db:
            db.execute(
                "UPDATE users SET reset_until=NOW()-INTERVAL 1 MINUTE WHERE email=%s", (email["email"],)
            )
        password = secrets.token_urlsafe(22)
        assert a.post("reset", json={"token": token, "password": password}).status_code == 400
        assert a.post("forgot", json=email).is_success
        reset = {"token": send.call_args.args[1], "password": password}
        assert a.post("reset", json=reset).is_success
        assert a.post("reset", json=reset).status_code == 400
    assert a.get("me").status_code == 401
    assert b.get("me").status_code == 401
    assert b.post("login", json=creds).status_code == 401
    assert b.post("login", json={**email, "password": password}).is_success


def google(a, existing):
    info = {"sub": uuid4().hex, "email_verified": False, "email": existing}
    provider = MagicMock()
    provider.google.authorize_access_token = AsyncMock(return_value={"userinfo": info})
    with patch.object(auth, "GOOGLE", True), patch.object(auth, "oauth", provider):

        def callback():
            response = a.get("google/callback")
            assert response.status_code == 303
            return response.headers["location"]

        assert callback().endswith("error=verify")
        info["email_verified"] = True
        assert callback().endswith("error=conflict")
        assert a.get("me").status_code == 401
        info["email"] = f"{uuid4()}@example.org"
        assert callback().endswith("/app")
        assert a.get("me").json()["email"] == info["email"]
        assert a.post("logout", json={}).is_success
        assert callback().endswith("/app")
        remove_account(a)


def main():
    with login_client() as a, login_client() as b:
        creds = account(a)
        recovery(a, b, creds)
        google(a, creds["email"])
        remove_account(b)
    print("MySQL password expiry, replay, revocation and Google account handling passed.")


if __name__ == "__main__":
    main()
