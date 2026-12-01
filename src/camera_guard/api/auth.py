from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, iterations, salt, digest = encoded.split("$")
        if algorithm != "pbkdf2_sha256" or int(iterations) < 600_000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(actual, bytes.fromhex(digest))
    except (ValueError, TypeError):
        return False


def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") != f"{request.url.scheme}://{request.headers.get('host')}":
        raise HTTPException(403, "Nguồn yêu cầu không hợp lệ")


def session(request: Request, csrf: bool = False) -> None:
    token = request.cookies.get(request.app.state.session_cookie, "")
    if not token:
        raise HTTPException(401, "Cần đăng nhập")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    store = request.app.state.guard.store
    with store.lock:
        row = store.db.execute("SELECT csrf,expires_at FROM sessions WHERE token_hash=?", (token_hash,)).fetchone()
    if not row or datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
        raise HTTPException(401, "Phiên đăng nhập đã hết hạn")
    if csrf:
        check_origin(request)
        if not hmac.compare_digest(request.headers.get("x-csrf-token", ""), row["csrf"]):
            raise HTTPException(403, "Thiếu mã bảo vệ CSRF")


def create_session(request: Request) -> tuple[str, str]:
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    store = request.app.state.guard.store
    expires = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    with store.lock:
        store.db.execute("INSERT INTO sessions(token_hash,csrf,expires_at) VALUES(?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), csrf, expires))
        store.db.execute("DELETE FROM sessions WHERE expires_at<?", (datetime.now(timezone.utc).isoformat(),))
    return token, csrf


def delete_session(request: Request) -> None:
    token = request.cookies.get(request.app.state.session_cookie, "")
    store = request.app.state.guard.store
    with store.lock:
        store.db.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(token.encode()).hexdigest(),))
