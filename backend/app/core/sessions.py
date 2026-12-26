"""后台会话：随机令牌 + 数据库哈希，Cookie 里只放令牌。"""

from __future__ import annotations

import hashlib
import secrets
from typing import Optional

from fastapi import Request, Response

from .. import clock, db, settings

COOKIE_NAME = "kv_session"
SESSION_DAYS = 7


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(user_id: int, ua: str = "", ip: str = "") -> str:
    token = secrets.token_urlsafe(40)
    db.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, ua, ip)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (_hash(token), user_id, clock.iso_now(), clock.iso_in(days=SESSION_DAYS), ua[:200], ip[:64]),
    )
    return token


def resolve(token: str) -> Optional[dict]:
    if not token:
        return None
    row = db.query_one(
        "SELECT u.id, u.username, u.disabled, s.token_hash, s.expires_at, s.created_at"
        " FROM sessions s JOIN users u ON u.id = s.user_id"
        " WHERE s.token_hash = ?",
        (_hash(token),),
    )
    if row is None:
        return None
    if row["expires_at"] <= clock.iso_now() or row["disabled"]:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (row["token_hash"],))
        return None
    return dict(row)


def current_token(request: Request) -> str:
    return request.cookies.get(COOKIE_NAME, "").strip()


def revoke(token: str) -> None:
    if token:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash(token),))


def revoke_hash(token_hash: str) -> None:
    db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


def revoke_all(user_id: int, keep: str = "") -> int:
    if keep:
        cur = db.connect().execute(
            "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
            (user_id, _hash(keep)),
        )
        db.connect().commit()
        return cur.rowcount
    cur = db.connect().execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    db.connect().commit()
    return cur.rowcount


def prune() -> None:
    db.execute("DELETE FROM sessions WHERE expires_at <= ?", (clock.iso_now(),))


def _secure(request: Request | None) -> bool:
    if settings.config().public_scheme("admin") == "https":
        return True
    if request is not None:
        proto = request.headers.get("x-forwarded-proto", "")
        if proto.split(",")[0].strip() == "https":
            return True
    return False


def set_cookie(response: Response, token: str, request: Request | None = None) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_DAYS * 24 * 3600,
        httponly=True,
        samesite="strict",
        secure=_secure(request),
        path="/",
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")
