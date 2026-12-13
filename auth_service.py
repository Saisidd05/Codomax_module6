"""Lightweight SQLite authentication and session service for Nexa AI."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent


def _default_db_path() -> str:
    """Use Vercel's only writable directory when no managed database is configured."""
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        return str(Path(tempfile.gettempdir()) / "nexa_users.db")
    return str(BASE_DIR / "nexa_users.db")


DB_PATH = Path(os.getenv("AUTH_DB_PATH", _default_db_path()))
AUTH_SECRET = (os.getenv("AUTH_SECRET") or os.getenv("GEMINI_API_KEY") or "nexa-ai-dev-secret").encode("utf-8")
SESSION_COOKIE_NAME = "nexa_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
DB_TIMEOUT_SECONDS = 10


class SignupRequest(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    city: str = Field(default="", max_length=80)
    role: str = Field(default="", max_length=60)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    name: str = Field(default="", max_length=60)
    role: str = Field(default="", max_length=60)
    city: str = Field(default="", max_length=80)
    color: str = Field(default="#6b7280", max_length=20)


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _connect() -> sqlite3.Connection:
    # A web app may receive sign-ups concurrently.  Give SQLite time to wait for
    # a short write lock instead of failing an otherwise valid account request.
    conn = sqlite3.connect(DB_PATH, timeout=DB_TIMEOUT_SECONDS)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_auth_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT '',
                city TEXT NOT NULL DEFAULT '',
                color TEXT NOT NULL DEFAULT '#1d4ed8',
                created_at INTEGER NOT NULL
            )
            """
        )
        conn.commit()


def _normalize_email(email: str) -> str:
    cleaned = email.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
        raise AuthError("Please enter a valid email address.", status_code=422)
    return cleaned


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${digest.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(digest.hex(), expected_hex)


def _row_to_user(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "role": row["role"],
        "city": row["city"],
        "color": row["color"],
    }


def create_session_token(user_id: int, email: str) -> str:
    payload = {
        "uid": user_id,
        "email": email,
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    sig = hmac.new(AUTH_SECRET, encoded.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{encoded}.{sig}"


def verify_session_token(token: str) -> dict[str, Any] | None:
    if not token or "." not in token:
        return None
    try:
        encoded, sig = token.split(".", 1)
        expected_sig = hmac.new(AUTH_SECRET, encoded.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload = json.loads(base64.urlsafe_b64decode(encoded.encode("ascii")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def signup_user(req: SignupRequest) -> dict[str, Any]:
    init_auth_db()
    email = _normalize_email(req.email)
    name = req.name.strip()
    if len(name) < 2:
        raise AuthError("Display name must be at least 2 characters.", status_code=422)

    pw_hash = _hash_password(req.password)
    now = int(time.time())
    try:
        with _connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO users (name, email, password_hash, role, city, color, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (name, email, pw_hash, req.role.strip(), req.city.strip(), "#1d4ed8", now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM users WHERE id = ?", (cursor.lastrowid,)).fetchone()
    except sqlite3.IntegrityError as exc:
        raise AuthError("An account with this email already exists. Try signing in instead.", status_code=409) from exc
    except sqlite3.OperationalError as exc:
        raise AuthError(
            "Account storage is temporarily busy. Please try creating your account again.",
            status_code=503,
        ) from exc

    assert row is not None
    return _row_to_user(row)


def authenticate_user(req: LoginRequest) -> dict[str, Any]:
    init_auth_db()
    email = _normalize_email(req.email)
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if row is None or not _verify_password(req.password, row["password_hash"]):
        raise AuthError("Invalid email or password.", status_code=401)
    return _row_to_user(row)


def get_user_by_token(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    payload = verify_session_token(token)
    if not payload:
        return None
    init_auth_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (payload["uid"],)).fetchone()
    return _row_to_user(row) if row else None


def update_user_profile(user_id: int, req: ProfileUpdateRequest) -> dict[str, Any]:
    init_auth_db()
    with _connect() as conn:
        existing = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if existing is None:
            raise AuthError("User account not found.", status_code=404)
        new_name = req.name.strip() or existing["name"]
        conn.execute(
            """
            UPDATE users
            SET name = ?, role = ?, city = ?, color = ?
            WHERE id = ?
            """,
            (new_name, req.role.strip(), req.city.strip(), req.color.strip() or "#1d4ed8", user_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    assert updated is not None
    return _row_to_user(updated)
