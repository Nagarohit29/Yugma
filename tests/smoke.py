"""End-to-end exercise against an isolated Compose deployment."""

import os
import secrets
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx

ORIGIN = os.getenv("PUBLIC_ORIGIN", "http://localhost:3000")


def client():
    return httpx.Client(
        base_url=ORIGIN + "/api/", headers={"Origin": ORIGIN}, timeout=45, trust_env=False
    )


def account(c):
    body = {
        "email": uuid.uuid4().hex + "@example.org",
        "first_name": "Test",
        "last_name": "User",
        "password": secrets.token_urlsafe(24),
        "accepted": True,
    }
    res = c.post("signup", json=body)
    res.raise_for_status()
    assert "httponly" in res.headers["set-cookie"].lower()
    return {k: body[k] for k in ("email", "password")}


def chat_controls(a, b, thread, path):
    endpoint = "chats/" + thread
    assert a.patch(endpoint, json={"title": "   "}).status_code == 422
    assert a.patch(endpoint, json={"title": "  Annual report  ", "pinned": True}).is_success
    assert b.patch(endpoint, json={"title": "Wrong account"}).status_code == 404
    assert b.post(endpoint + "/delete", json={}).status_code == 404
    chats = a.get("history").json()["chats"]
    assert len(chats) == 1
    assert chats[0]["title"] == "Annual report"
    assert chats[0]["pinned"] is True
    assert a.patch(endpoint, json={"pinned": False}).is_success
    assert a.get(path).json()["question"] == "How many orders?"


def remove_account(c):
    for word in ("delete", "DELETE ", " DELETE", ""):
        assert c.post("me/delete", json={"confirmation": word}).status_code == 422
    assert c.get("me").is_success
    assert c.post("me/delete", json={"confirmation": "DELETE"}).is_success
    assert c.get("me").status_code == 401


def main():
    with client() as a, client() as b:
        assert a.get("history").status_code == 401
        creds = account(a)
        account(b)
        assert a.post("query", json={}, headers={"Origin": "https://invalid.example"}).status_code == 403
        thread = str(uuid.uuid4())

        def ask(question):
            response = a.post("query", json={"thread_id": thread, "question": question})
            response.raise_for_status()
            return response.json()

        entry = ask("How many orders?")
        assert entry["result"]["status"] == "Verified"
        path = "history/" + entry["id"]
        assert a.get(path).is_success and b.get(path).status_code == 404
        assert b.post(path + "/flag", json={}).status_code == 404
        assert a.post(path + "/flag", json={}).json()["flagged"]
        assert a.get("history").json()["stats"]["flagged"] == 1
        assert not b.get("history").json()["history"]
        prefs = {**a.get("me").json(), "theme": "Dark", "language": "Tamil"}
        assert a.patch("me", json=prefs).json()["theme"] == "Dark"
        assert ask("What about 2018?")["result"]["language"] == "Tamil"
        turns = a.get(path + "/thread").json()
        assert [turn["question"] for turn in turns] == ["How many orders?", "What about 2018?"]
        assert turns[0]["flagged"]
        assert b.get(path + "/thread").status_code == 404
        chat_controls(a, b, thread, path)
        sales = ask("Top 5 products on 2018-01-15")["result"]
        assert sales["status"] == "Verified" and sales["parts"][0]["sql"][0]["revenue"] > 0
        assert ask("Revenue by state in Q1 2018")["result"]["status"] == "Verified"
        assert ask("Revenue in 2018 vs 2017")["result"]["difference"]
        assert ask("yesterday")["result"]["status"] == "Clarification"
        assert a.post("logout", json={}).is_success and a.get("me").status_code == 401
        assert a.post("login", json=creds).is_success
        assert ask("What about 2018?")["result"]["status"] == "Clarification"
        new = secrets.token_urlsafe(24)
        assert a.post("password", json={"current": creds["password"], "password": new}).is_success
        assert a.get("me").is_success

        # Denied concurrent requests should cost no inference calls.
        def request(_):
            return b.post("query", json={"thread_id": thread, "question": "yesterday"}).status_code

        with ThreadPoolExecutor(max_workers=5) as pool:
            statuses = list(pool.map(request, range(14)))
        assert 429 in statuses and set(statuses) == {200, 429}, statuses
        assert b.get(path + "/thread").status_code == 404
        assert len(a.get(path + "/thread").json()) == 7
        assert a.post("chats/" + thread + "/delete", json={}).is_success
        assert a.get(path).status_code == 404
        assert not a.get("history").json()["history"]
        assert b.get("history").json()["history"]
        remove_account(a)
        assert b.get("me").is_success
        remove_account(b)
    print(
        "Account deletion, chat controls, history isolation, settings, session and rate limits passed."
    )


if __name__ == "__main__":
    main()
