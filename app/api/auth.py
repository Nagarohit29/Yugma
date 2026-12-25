import hashlib
import os
import secrets
import smtplib
import ssl
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Literal
from uuid import UUID, uuid4

import jwt
import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr

router = APIRouter(responses={429: {"description": "Rate limit exceeded"}})


class RateLimitExceeded(Exception):
    """Shared token bucket is empty."""


ORIGIN = os.getenv("PUBLIC_ORIGIN", "http://localhost:3000").rstrip("/")
SECURE = ORIGIN.startswith("https://")
if not SECURE and ORIGIN not in {"http://localhost:3000", "http://127.0.0.1:3000"}:
    raise RuntimeError("HTTPS required outside local development")
COOKIE = "__Host-yugma" if SECURE else "yugma"
HASH = PasswordHasher()
DUMMY = HASH.hash(secrets.token_urlsafe(32))
LANG = Literal["Match", "English", "Telugu", "Tamil", "Hindi"]
SECRET = os.environ["JWT_SECRET"]
if len(SECRET) < 32:
    raise RuntimeError("Set a strong signing key")
oauth = OAuth()
GOOGLE = bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"))
MAIL = all(os.getenv(key) for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM"))
if GOOGLE:
    oauth.register(
        "google",
        client_id=os.environ["GOOGLE_CLIENT_ID"],
        client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )


class Email(BaseModel):
    email: EmailStr


class Login(Email):
    password: SecretStr = Field(min_length=8, max_length=128)


class Names(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(min_length=1, max_length=60)


class Signup(Login):
    first_name: str = Field(pattern=r"\S", max_length=60)
    last_name: str = Field(pattern=r"\S", max_length=60)
    language: LANG = "Match"
    accepted: Literal[True]


class Settings(Names):
    language: LANG
    theme: Literal["System default", "Light", "Dark"]
    show_code: bool


class Change(BaseModel):
    current: SecretStr = Field(max_length=128)
    password: SecretStr = Field(min_length=8, max_length=128)


class Reset(BaseModel):
    token: str = Field(min_length=32, max_length=100)
    password: SecretStr = Field(min_length=8, max_length=128)


@contextmanager
def database(uid=None):
    with psycopg.connect(os.environ["APP_DATABASE_URL"], row_factory=dict_row, connect_timeout=5) as db:
        db.execute("SET LOCAL search_path=pg_catalog,accounts")
        if uid:
            db.execute("SELECT set_config('app.user_id',%s,true)", (str(uid),))
        yield db


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def consume(key, capacity, per_minute):
    # Transaction-scoped lock coordinates workers and API replicas.
    with database() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (key,))
        row = db.execute(
            """SELECT tokens,extract(epoch FROM clock_timestamp()-updated_at) AS elapsed
                         FROM buckets WHERE key=%s""",
            (key,),
        ).fetchone()
        balance = (
            capacity
            if not row
            else min(capacity, row["tokens"] + float(row["elapsed"]) * per_minute / 60)
        )
        if balance < 1:
            raise RateLimitExceeded
        db.execute(
            """INSERT INTO buckets VALUES (%s,%s,clock_timestamp())
            ON CONFLICT(key) DO UPDATE SET tokens=excluded.tokens,updated_at=excluded.updated_at""",
            (key, balance - 1),
        )


def public(user):
    return {
        key: user[key] for key in ("first_name", "last_name", "email", "language", "theme", "show_code")
    }


def password_ok(user, password):
    try:
        return HASH.verify((user or {}).get("password_hash") or DUMMY, password.get_secret_value())
    except VerificationError:
        return False


def issue(user, response):
    sid = uuid4()
    until = datetime.now(UTC) + timedelta(hours=8)
    with database(user["id"]) as db:
        db.execute("DELETE FROM sessions WHERE expires<now()")
        db.execute("INSERT INTO sessions VALUES (%s,%s,%s)", (sid, user["id"], until))
    token = jwt.encode(
        {
            "sub": str(user["id"]),
            "jti": str(sid),
            "rev": user["revision"],
            "exp": until,
            "iat": datetime.now(UTC),
            "aud": "yugma",
        },
        SECRET,
        algorithm="HS256",
    )
    response.set_cookie(COOKIE, token, httponly=True, secure=SECURE, samesite="lax", max_age=28800)
    return public(user)


def current(request: Request):
    try:
        claims = jwt.decode(
            request.cookies.get(COOKIE, ""),
            SECRET,
            algorithms=["HS256"],
            audience="yugma",
            options={"require": ["exp", "iat", "sub", "jti", "rev"]},
        )
        uid, sid = UUID(claims["sub"]), UUID(claims["jti"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(401, "Please log in.") from None
    with database(uid) as db:
        user = db.execute(
            """SELECT u.*,s.id AS sid FROM users u JOIN sessions s ON u.id=s.user_id
                         WHERE u.id=%s AND s.id=%s AND s.expires>now() AND u.revision=%s""",
            (uid, sid, claims["rev"]),
        ).fetchone()
    if not user:
        raise HTTPException(401, "Your session has expired.")
    return user


@router.get("/options")
def options():
    return {"google": GOOGLE, "mail": MAIL, "frontier": bool(os.getenv("FRONTIER_MODEL"))}


@router.post("/signup", responses={409: {"description": "Account conflict"}})
def signup(body: Signup, response: Response):
    consume("registrations", 20, 4)
    email = body.email.lower()
    with database() as db:
        user = db.execute(
            """INSERT INTO users(email,password_hash,first_name,last_name,language)
            VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING *""",
            (
                email,
                HASH.hash(body.password.get_secret_value()),
                body.first_name.strip(),
                body.last_name.strip(),
                body.language,
            ),
        ).fetchone()
    if not user:
        raise HTTPException(409, "Account could not be created. Try logging in.")
    return issue(user, response)


@router.post("/login", responses={401: {"description": "Invalid credentials"}})
def login(body: Login, response: Response):
    email = body.email.lower()
    consume("logins", 50, 30)
    consume("login" + digest(email), 6, 2)
    with database() as db:
        user = db.execute("SELECT * FROM users WHERE email=%s", (email,)).fetchone()
    if not password_ok(user, body.password):
        raise HTTPException(401, "Email or password is incorrect.")
    return issue(user, response)


@router.get("/me")
def me(user=Depends(current)):
    return public(user)


@router.post("/logout")
def logout(response: Response, user=Depends(current)):
    with database(user["id"]) as db:
        db.execute("DELETE FROM sessions WHERE id=%s", (user["sid"],))
    response.delete_cookie(COOKIE, secure=SECURE, httponly=True, samesite="lax")
    return {"ok": True}


@router.patch("/me")
def update(body: Settings, user=Depends(current)):
    with database(user["id"]) as db:
        return public(
            db.execute(
                """UPDATE users SET first_name=%s,last_name=%s,language=%s,theme=%s,show_code=%s
            WHERE id=%s RETURNING *""",
                (body.first_name, body.last_name, body.language, body.theme, body.show_code, user["id"]),
            ).fetchone()
        )


@router.post(
    "/password",
    responses={400: {"description": "Invalid current password"}, 409: {"description": "Stale account"}},
)
def password(body: Change, response: Response, user=Depends(current)):
    consume("password" + str(user["id"]), 5, 1)
    if not password_ok(user, body.current):
        raise HTTPException(400, "Check your current password.")
    with database(user["id"]) as db:
        changed = db.execute(
            """UPDATE users SET password_hash=%s,revision=revision+1,reset_hash=NULL
                WHERE id=%s AND revision=%s RETURNING *""",
            (HASH.hash(body.password.get_secret_value()), user["id"], user["revision"]),
        ).fetchone()
        if not changed:
            raise HTTPException(409, "Log in again.")
        db.execute("DELETE FROM sessions WHERE user_id=%s", (user["id"],))
    return issue(changed, response)


def send_reset(email, token):
    message = EmailMessage()
    message["Subject"] = "Reset your Yugma password"
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = email
    message.set_content(
        f"Use this link within 15 minutes to choose a new password.\n{ORIGIN}/reset#{token}"
    )
    context = ssl.create_default_context(purpose=ssl.Purpose.SERVER_AUTH)
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], 465, context=context, timeout=10) as smtp:
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(message)


@router.post("/forgot", responses={503: {"description": "Mail unavailable"}})
def forgot(body: Email, tasks: BackgroundTasks):
    if not MAIL:
        raise HTTPException(503, "Email recovery needs SMTP configuration.")
    email = body.email.lower()
    consume("mail", 10, 1)
    consume("reset" + digest(email), 2, 0.2)
    token = secrets.token_urlsafe(40)
    with database() as db:
        if db.execute(
            """UPDATE users SET reset_hash=%s,reset_until=now()+interval '15 minutes'
                     WHERE email=%s""",
            (digest(token), email),
        ).rowcount:
            tasks.add_task(send_reset, email, token)
    return {"ok": True}


@router.post("/reset", responses={400: {"description": "Invalid reset link"}})
def reset(body: Reset):
    consume("resets", 15, 3)
    with database() as db:
        if not db.execute(
            """UPDATE users SET password_hash=%s,reset_hash=NULL,revision=revision+1
                   WHERE reset_hash=%s AND reset_until>now()""",
            (HASH.hash(body.password.get_secret_value()), digest(body.token)),
        ).rowcount:
            raise HTTPException(400, "Invalid or expired link.")
    return {"ok": True}


@router.get("/google", responses={503: {"description": "Google not configured"}})
async def google(request: Request):
    if not GOOGLE:
        raise HTTPException(503, "Google login is not configured.")
    return await oauth.google.authorize_redirect(request, ORIGIN + "/api/google/callback")


@router.get(
    "/google/callback",
    responses={
        403: {"description": "Unverified email"},
        404: {"description": "Login not enabled"},
        409: {"description": "Account conflict"},
    },
)
async def callback(request: Request):
    if not GOOGLE:
        raise HTTPException(404)
    token = await oauth.google.authorize_access_token(request)
    info = token["userinfo"]
    if not info.get("email_verified"):
        raise HTTPException(403, "Verification required.")
    with database() as db:
        user = db.execute(
            """INSERT INTO users(email,first_name,last_name,google_sub) VALUES (%s,%s,%s,%s)
              ON CONFLICT(email) DO UPDATE SET google_sub=excluded.google_sub
              WHERE users.google_sub=excluded.google_sub RETURNING *""",
            (
                info["email"].lower(),
                info.get("given_name", "User"),
                info.get("family_name", ""),
                info["sub"],
            ),
        ).fetchone()
    if not user:
        raise HTTPException(409, "Use your original sign-in method.")
    response = RedirectResponse(ORIGIN + "/app", status_code=303)
    issue(user, response)
    return response
