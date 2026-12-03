from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import bcrypt
from fastapi import HTTPException, Request, status

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_USERS_DB = BACKEND_DIR / "data" / "users.db"
DEFAULT_SECRET_FILE = BACKEND_DIR / "data" / ".auth_secret"
SESSION_COOKIE_NAME = "roadster_session"
TOKEN_TTL_SECONDS = 60 * 60 * 12  # 12 hours


@dataclass(frozen=True)
class AuthenticatedUser:
    user_name: str
    desk_ids: list[int]
    desk_ids_str: str


def get_users_db_path() -> Path:
    raw = os.environ.get("USERS_DB_PATH", "").strip()
    if raw:
        p = Path(raw)
        return p if p.is_absolute() else (BACKEND_DIR / p)
    return DEFAULT_USERS_DB


def _get_signing_secret() -> bytes:
    env_secret = os.environ.get("AUTH_SECRET_KEY", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")
    DEFAULT_SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    if DEFAULT_SECRET_FILE.exists():
        return DEFAULT_SECRET_FILE.read_text(encoding="utf-8").strip().encode("utf-8")
    generated = secrets.token_urlsafe(32)
    DEFAULT_SECRET_FILE.write_text(generated, encoding="utf-8")
    os.chmod(DEFAULT_SECRET_FILE, 0o600)
    return generated.encode("utf-8")


def _connect_users_db() -> sqlite3.Connection:
    path = get_users_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _parse_desk_csv(desk_csv: str) -> list[int]:
    ids: list[int] = []
    for part in desk_csv.split(","):
        token = part.strip()
        if token and (token.lstrip("-").isdigit()):
            ids.append(int(token))
    return ids or [-1]


def init_users_db(*, seed_defaults: bool = True) -> None:
    with _connect_users_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_name TEXT UNIQUE NOT NULL,
                enc_password TEXT NOT NULL,
                desk_ids TEXT NOT NULL,
                active INTEGER DEFAULT 1
            )
            """
        )
        if seed_defaults:
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count == 0:
                defaults = [
                    ("admin", "admin123", "1,22"),
                    ("ct_analyst", "ct123", "1"),
                    ("national_analyst", "nat123", "22"),
                ]
                for uname, pw, desks in defaults:
                    hashed = bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt(rounds=10)).decode("utf-8")
                    conn.execute(
                        "INSERT INTO users (user_name, enc_password, desk_ids, active) VALUES (?, ?, ?, 1)",
                        (uname, hashed, desks),
                    )
        conn.commit()


def register_user(user_name: str, plain_password: str, desk_ids: str) -> bool:
    init_users_db(seed_defaults=False)
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")
    with _connect_users_db() as conn:
        existing = conn.execute("SELECT 1 FROM users WHERE user_name = ?", (user_name,)).fetchone()
        if existing:
            return False
        conn.execute(
            "INSERT INTO users (user_name, enc_password, desk_ids, active) VALUES (?, ?, ?, 1)",
            (user_name, hashed, desk_ids),
        )
        conn.commit()
    return True


def verify_user_credentials(user_name: str, plain_password: str) -> AuthenticatedUser | None:
    init_users_db()
    with _connect_users_db() as conn:
        row = conn.execute(
            "SELECT user_name, enc_password, desk_ids FROM users WHERE user_name = ? AND active = 1",
            (user_name.strip(),),
        ).fetchone()
    if not row:
        return None
    stored_hash = str(row["enc_password"]).encode("utf-8")
    if not bcrypt.checkpw(plain_password.encode("utf-8"), stored_hash):
        return None
    parsed = _parse_desk_csv(str(row["desk_ids"]))
    return AuthenticatedUser(
        user_name=str(row["user_name"]),
        desk_ids=parsed,
        desk_ids_str=",".join(str(d) for d in parsed),
    )


def create_session_token(user: AuthenticatedUser) -> str:
    payload = {
        "sub": user.user_name,
        "desk_ids": user.desk_ids,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(_get_signing_secret(), b64_payload.encode("ascii"), hashlib.sha256).digest()
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{b64_payload}.{b64_sig}"


def decode_session_token(token: str) -> AuthenticatedUser:
    try:
        b64_payload, b64_sig = token.split(".", 1)
    except ValueError as exc:
        raise ValueError("Malformed session token.") from exc

    expected_sig = hmac.new(_get_signing_secret(), b64_payload.encode("ascii"), hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
    if not hmac.compare_digest(b64_sig, expected_b64):
        raise ValueError("Invalid session signature.")

    padded = b64_payload + "=" * (-len(b64_payload) % 4)
    payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("Session expired.")

    desk_ids = [int(d) for d in payload.get("desk_ids", [])] or [-1]
    return AuthenticatedUser(
        user_name=str(payload["sub"]),
        desk_ids=desk_ids,
        desk_ids_str=",".join(str(d) for d in desk_ids),
    )


def get_current_user(request: Request) -> AuthenticatedUser:
    token: str | None = None
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[len("Bearer ") :].strip()
    if not token:
        token = request.cookies.get(SESSION_COOKIE_NAME)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        return decode_session_token(token)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
