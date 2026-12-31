import hashlib
import math
import os
import secrets
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from authlib.integrations.base_client.errors import OAuthError
from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, SecretStr
from pydantic_core import PydanticCustomError
from pymysql.err import IntegrityError

from app.database import database

router = APIRouter(responses={429: {"description": "Rate limit exceeded"}})
PASSWORD_BUSY = {
    "description": "Password processing is busy.",
    "headers": {
        "Retry-After": {"description": "Seconds before retrying", "schema": {"type": "integer"}}
    },
}


class PasswordError(Exception):
    def __init__(self, field: Literal["current", "password"], message: str):
        self.field = field
        super().__init__(message)


class RateLimitExceeded(Exception):
    """Shared token bucket is empty."""

    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__(retry_after)


ORIGIN = os.getenv("PUBLIC_ORIGIN", "http://localhost:3000").rstrip("/")
SECURE = ORIGIN.startswith("https://")
if not SECURE and ORIGIN not in {"http://localhost:3000", "http://127.0.0.1:3000"}:
    raise RuntimeError("HTTPS required outside local development")
COOKIE = "__Host-yugma" if SECURE else "yugma"
HASH = PasswordHasher()
# One API process per 1 GiB container. Four 64 MiB operations leave room for requests.
PASSWORD_SLOTS = BoundedSemaphore(4)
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
        client_kwargs={"scope": "openid email profile", "code_challenge_method": "S256"},
    )


def sample_signup():
    return not SECURE and not MAIL and os.getenv("SAMPLE_DATA") == "true"


def password_policy(value: SecretStr) -> SecretStr:
    text = value.get_secret_value()
    folded = "".join(c for c in text.casefold() if c.isalnum())
    common = {
        "password",
        "passw0rd",
        "qwerty",
        "qwertyuiop",
        "letmein",
        "iloveyou",
        "welcome",
        "yugma",
        "administrator",
        "correcthorsebatterystaple",
        "thisismypassword",
        "thisisapassword",
        "changeme",
        "abcdefghijklmno",
    }
    if (
        len(text) < 8
        or len(text) > 128
        or folded.rstrip("0123456789") in common
        or folded in "1234567890" * 14
        or folded in "0987654321" * 14
        or folded in "abcdefghijklmnopqrstuvwxyz" * 5
        or any(text == text[:n] * (len(text) // n) for n in range(1, len(text) // 2 + 1))
    ):
        raise PydanticCustomError("weak_password", "Choose a longer, less predictable password.")
    return value


NewPassword = Annotated[SecretStr, AfterValidator(password_policy)]


class Email(BaseModel):
    email: EmailStr


class Login(Email):
    # Older accounts can still authenticate with their original password.
    password: SecretStr = Field(min_length=6, max_length=128)


class Names(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(max_length=60)


class Signup(Email):
    token: str | None = Field(default=None, min_length=32, max_length=100)
    password: NewPassword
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
    password: NewPassword


class Reset(BaseModel):
    token: str = Field(min_length=32, max_length=100)
    password: NewPassword


class Deletion(BaseModel):
    confirmation: Literal["DELETE"]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def consume(key, capacity, per_minute):
    # Acquire an InnoDB row lock even for the first use of a bucket.
    with database() as db:
        db.execute(
            """INSERT INTO buckets (bucket_key,tokens,updated_at) VALUES(%s,%s,NOW(6))
                      ON DUPLICATE KEY UPDATE bucket_key=bucket_key""",
            (key, capacity),
        )
        row = db.execute(
            """SELECT tokens,TIMESTAMPDIFF(MICROSECOND,updated_at,NOW(6))/1000000 AS elapsed
                         FROM buckets WHERE bucket_key=%s FOR UPDATE""",
            (key,),
        ).fetchone()
        elapsed = float(row["elapsed"])
        balance = min(capacity, row["tokens"] + elapsed * per_minute / 60)
        if balance < 1:
            # Match MySQL's microsecond precision before rounding up to whole seconds.
            wait = (1 - row["tokens"]) * 60 / per_minute - elapsed
            raise RateLimitExceeded(max(1, math.ceil(round(wait, 6))))
        db.execute(
            "UPDATE buckets SET tokens=%s,updated_at=NOW(6) WHERE bucket_key=%s", (balance - 1, key)
        )


def public(user):
    profile = {
        key: user[key] for key in ("first_name", "last_name", "email", "language", "theme", "show_code")
    }

    profile["google_account"] = bool(user.get("google_sub"))
    return profile


def password_work(operation, *args):
    if not PASSWORD_SLOTS.acquire(timeout=0.5):
        raise HTTPException(503, "Please try again shortly.", headers={"Retry-After": "1"})
    try:
        return operation(*args)
    finally:
        PASSWORD_SLOTS.release()


def password_ok(user, password):
    try:
        return password_work(
            HASH.verify, (user or {}).get("password_hash") or DUMMY, password.get_secret_value()
        )
    except VerificationError:
        return False


def issue(user, response):
    sid = uuid4()
    until = datetime.now(UTC) + timedelta(hours=8)
    with database() as db:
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
    with database() as db:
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
    return {
        "google": GOOGLE,
        "mail": MAIL,
        "sample_signup": sample_signup(),
        "frontier": bool(os.getenv("FRONTIER_MODEL")),
    }


@router.post("/signup/request", responses={503: {"description": "Mail unavailable"}})
def request_signup(body: Email, tasks: BackgroundTasks):
    if not MAIL:
        raise HTTPException(503, "Email signup needs SMTP configuration.")
    email = body.email.lower()
    key = digest(email)
    consume("mail", 10, 1)
    consume("signup" + key, 2, 0.2)
    token = secrets.token_urlsafe(40)
    with database() as db:
        db.execute("DELETE FROM signup_tokens WHERE expires<=NOW(6)")
    with database() as db:
        if not db.execute("SELECT id FROM users WHERE email=%s", (email,)).fetchone():
            db.execute(
                """INSERT INTO signup_tokens VALUES(%s,%s,DATE_ADD(NOW(6),INTERVAL 15 MINUTE))
                   ON DUPLICATE KEY UPDATE token_hash=%s,expires=DATE_ADD(NOW(6),INTERVAL 15 MINUTE)""",
                (key, digest(token), digest(token)),
            )
            tasks.add_task(send_link, email, token, "verify")
    return {"ok": True}


INVALID_SIGNUP = "Check your address and open the latest signup link, or log in."


def verify_signup(db, email, token):
    if sample_signup() and email.endswith("@example.org"):
        return
    if (
        not token
        or db.execute(
            "DELETE FROM signup_tokens WHERE email_hash=%s AND token_hash=%s AND expires>NOW(6)",
            (digest(email), digest(token)),
        ).rowcount
        != 1
    ):
        raise HTTPException(400, INVALID_SIGNUP)


@router.post("/signup", responses={400: {"description": "Invalid signup link"}, 503: PASSWORD_BUSY})
def signup(body: Signup, response: Response):
    consume("registrations", 20, 4)
    email = body.email.lower()
    uid = uuid4()
    try:
        with database() as db:
            verify_signup(db, email, body.token)
            db.execute(
                """INSERT INTO users(id,email,password_hash,first_name,last_name,language)
                   VALUES(%s,%s,%s,%s,%s,%s)""",
                (
                    uid,
                    email,
                    password_work(HASH.hash, body.password.get_secret_value()),
                    body.first_name.strip(),
                    body.last_name.strip(),
                    body.language,
                ),
            )
            user = read_user(db, uid)
    except IntegrityError:
        raise HTTPException(400, INVALID_SIGNUP) from None
    return issue(user, response)


def read_user(db, uid):
    return db.execute("SELECT * FROM users WHERE id=%s", (uid,)).fetchone()


@router.post("/login", responses={401: {"description": "Invalid credentials"}, 503: PASSWORD_BUSY})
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
    with database() as db:
        db.execute("DELETE FROM sessions WHERE id=%s AND user_id=%s", (user["sid"], user["id"]))
    return sign_out(response)


def sign_out(response):
    response.delete_cookie(COOKIE, secure=SECURE, httponly=True, samesite="lax")
    return {"ok": True}


@router.patch("/me")
def update(body: Settings, user=Depends(current)):
    with database() as db:
        db.execute(
            """UPDATE users SET first_name=%s,last_name=%s,language=%s,theme=%s,show_code=%s
            WHERE id=%s""",
            (body.first_name, body.last_name, body.language, body.theme, body.show_code, user["id"]),
        )
        return public(read_user(db, user["id"]))


@router.post("/me/delete", responses={409: {"description": "Session changed"}})
def delete_account(body: Deletion, response: Response, user=Depends(current)):
    with database() as db:
        removed = db.execute(
            "DELETE FROM users WHERE id=%s AND revision=%s", (user["id"], user["revision"])
        )
        if removed.rowcount != 1:
            raise HTTPException(409, "Sign in again to delete your account.")
        uid = str(user["id"])
        db.execute("DELETE FROM buckets WHERE bucket_key IN (%s,%s)", ("query" + uid, "password" + uid))
    return sign_out(response)


def rotate_password(db, user, password):
    """Both callers hold the user row lock until history and session changes commit."""
    uid = user["id"]
    previous = db.execute(
        """SELECT revision,password_hash FROM password_history
           WHERE user_id=%s ORDER BY revision DESC LIMIT 3""",
        (uid,),
    ).fetchall()
    if any(password_ok(entry, password) for entry in (user, *previous)):
        raise PasswordError(
            "password", "Choose a password different from your current and last three passwords."
        )

    new_hash = password_work(HASH.hash, password.get_secret_value())
    db.execute(
        "INSERT INTO password_history (user_id,revision,password_hash) VALUES (%s,%s,%s)",
        (uid, user["revision"], user["password_hash"]),
    )
    if len(previous) == 3:
        db.execute(
            "DELETE FROM password_history WHERE user_id=%s AND revision<=%s",
            (uid, previous[-1]["revision"]),
        )
    db.execute(
        """UPDATE users SET password_hash=%s,reset_hash=NULL,reset_until=NULL,
           revision=revision+1 WHERE id=%s""",
        (new_hash, uid),
    )
    db.execute("DELETE FROM sessions WHERE user_id=%s", (uid,))


@router.post(
    "/password",
    responses={
        400: {"description": "Invalid current password or password reuse"},
        409: {"description": "Stale account"},
        503: PASSWORD_BUSY,
    },
)
def password(body: Change, response: Response, user=Depends(current)):
    consume("password" + str(user["id"]), 5, 1)
    if not password_ok(user, body.current):
        raise PasswordError("current", "Your current password is incorrect.")
    with database() as db:
        locked = db.execute(
            """SELECT id,revision,password_hash FROM users WHERE id=%s AND revision=%s
               AND password_hash IS NOT NULL FOR UPDATE""",
            (user["id"], user["revision"]),
        ).fetchone()
        if not locked:
            raise HTTPException(409, "Log in again.")
        rotate_password(db, locked, body.password)
        updated = read_user(db, user["id"])
    return issue(updated, response)


def send_reset(email, token):
    send_link(email, token, "reset")


def send_link(email, token, purpose: Literal["reset", "verify"]):
    message = EmailMessage()
    message["Subject"] = "Reset your Yugma password" if purpose == "reset" else "Verify your Yugma email"
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = email
    message.set_content(
        f"Use this link within 15 minutes to choose your password.\n{ORIGIN}/{purpose}#{token}\nIf you did not request this, ignore this message."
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
            """UPDATE users SET reset_hash=%s,reset_until=DATE_ADD(NOW(6),INTERVAL 15 MINUTE)
                     WHERE email=%s AND password_hash IS NOT NULL""",
            (digest(token), email),
        ).rowcount:
            tasks.add_task(send_reset, email, token)
    return {"ok": True}


@router.post(
    "/reset",
    responses={400: {"description": "Invalid reset link or password reuse"}, 503: PASSWORD_BUSY},
)
def reset(body: Reset):
    consume("resets", 15, 3)
    with database() as db:
        user = db.execute(
            """SELECT id,revision,password_hash FROM users WHERE reset_hash=%s AND reset_until>NOW(6)
                    AND password_hash IS NOT NULL FOR UPDATE""",
            (digest(body.token),),
        ).fetchone()
        if not user:
            raise HTTPException(400, "Invalid or expired link. Request a new one.")
        rotate_password(db, user, body.password)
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
    try:
        token = await oauth.google.authorize_access_token(request)
    except OAuthError:
        return login_error("google")
    info = token.get("userinfo") or {}
    if info.get("email_verified") is not True or not info.get("sub") or not info.get("email"):
        return login_error("verify")
    try:
        user = google_account(info)
    except IntegrityError:
        return login_error("conflict")
    response = RedirectResponse(ORIGIN + "/app", status_code=303)
    issue(user, response)
    return response


def login_error(reason):
    return RedirectResponse(ORIGIN + "/login?error=" + reason, status_code=303)


def google_account(info):
    # Identity is the verified Google subject. Never link accounts based only on email.
    with database() as db:
        user = db.execute("SELECT * FROM users WHERE google_sub=%s", (info["sub"],)).fetchone()
        if user:
            return user
        uid = uuid4()
        db.execute(
            """INSERT INTO users(id,email,first_name,last_name,google_sub)
               VALUES(%s,%s,%s,%s,%s)""",
            (
                uid,
                info["email"].lower(),
                (info.get("given_name") or "User")[:60],
                (info.get("family_name") or "")[:60],
                info["sub"],
            ),
        )
        return read_user(db, uid)
