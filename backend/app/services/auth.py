"""账号与会话：首次初始化、登录、改密、多账号管理。"""

from __future__ import annotations

import hmac
from typing import Optional

from fastapi import Request

from .. import clock, db, settings
from ..core import limits, passwords, sessions


class AuthError(Exception):
    """登录/初始化失败，消息可直接展示给用户。"""


def user_count() -> int:
    row = db.query_one("SELECT COUNT(*) AS n FROM users")
    return int(row["n"]) if row else 0


def setup_required() -> bool:
    return user_count() == 0


def _setup_token_ok(token: str) -> bool:
    expected = settings.config().setup_token
    if not expected:
        return False
    return hmac.compare_digest(token.strip(), expected)


def setup(token: str, username: str, password: str) -> dict:
    """首次初始化管理员。成功后清除 config.json 里的一次性授权码。"""
    if not setup_required():
        raise AuthError("站点已经初始化过了，请直接登录")
    if not _setup_token_ok(token):
        raise AuthError("授权码不正确。它由安装脚本输出，也可以在服务器的 config.json 里查看")
    problem = passwords.password_problem(password)
    if problem:
        raise AuthError(problem)
    username = username.strip()
    if not username or len(username) > 32:
        raise AuthError("用户名需要 1–32 个字符")
    now = clock.iso_now()
    db.execute(
        "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
        (username, passwords.hash_password(password), now),
    )
    db.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES ('installed_at', ?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (now, now),
    )
    settings.save_config(setup_token="")
    return authenticate(username, password, ip="", ua="", check_limit=False)


def _log_attempt(username: str, ip: str, ok: bool, reason: str) -> None:
    db.execute(
        "INSERT INTO login_log (ts, username, ip, ok, reason) VALUES (?, ?, ?, ?, ?)",
        (clock.iso_now(), username[:64], ip[:64], 1 if ok else 0, reason[:80]),
    )


def authenticate(
    username: str,
    password: str,
    *,
    ip: str,
    ua: str,
    check_limit: bool = True,
) -> dict:
    """校验用户名密码并签发会话，返回 ``{"token", "user"}``。"""
    username = (username or "").strip()
    key = f"login:{ip}:{username.lower()}"
    if check_limit:
        allowed, _ = limits.window.hit(key, limit=8, window_seconds=300)
        if not allowed:
            _log_attempt(username, ip, False, "rate-limited")
            raise limits.RateLimited(limits.window.retry_after(key, 300), "登录尝试过于频繁，请 5 分钟后再试")

    row = db.query_one("SELECT * FROM users WHERE username = ?", (username,))
    stored = row["password_hash"] if row else passwords.DUMMY_HASH
    ok = passwords.verify_password(password, stored)
    if row is None or not ok:
        _log_attempt(username, ip, False, "bad-credentials")
        raise AuthError("用户名或密码不正确")
    if row["disabled"]:
        _log_attempt(username, ip, False, "disabled")
        raise AuthError("该账号已被停用")

    token = sessions.create(int(row["id"]), ua=ua, ip=ip)
    db.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (clock.iso_now(), row["id"]))
    _log_attempt(username, ip, True, "")
    limits.window.reset(key)
    return {"token": token, "user": {"id": row["id"], "username": row["username"]}}


def current_user(request: Request) -> Optional[dict]:
    token = sessions.current_token(request)
    return sessions.resolve(token)


def logout(request: Request) -> None:
    sessions.revoke(sessions.current_token(request))


def change_password(user: dict, old_password: str, new_password: str) -> None:
    problem = passwords.password_problem(new_password)
    if problem:
        raise AuthError(problem)
    row = db.query_one("SELECT password_hash FROM users WHERE id = ?", (user["id"],))
    if row is None or not passwords.verify_password(old_password, row["password_hash"]):
        raise AuthError("当前密码不正确")
    db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (passwords.hash_password(new_password), user["id"]),
    )


def list_users() -> list[dict]:
    return [
        dict(row)
        for row in db.query("SELECT id, username, disabled, created_at, last_login_at FROM users ORDER BY id")
    ]


def create_user(username: str, password: str) -> dict:
    username = username.strip()
    if not username or len(username) > 32:
        raise AuthError("用户名需要 1–32 个字符")
    problem = passwords.password_problem(password)
    if problem:
        raise AuthError(problem)
    if db.query_one("SELECT id FROM users WHERE username = ?", (username,)):
        raise AuthError("用户名已存在")
    db.execute(
        "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
        (username, passwords.hash_password(password), clock.iso_now()),
    )
    return {"username": username}


def set_disabled(user_id: int, disabled: bool, actor_id: int) -> None:
    if user_id == actor_id and disabled:
        raise AuthError("不能停用当前登录的账号")
    db.execute("UPDATE users SET disabled = ? WHERE id = ?", (1 if disabled else 0, user_id))
    if disabled:
        db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def delete_user(user_id: int, actor_id: int) -> None:
    if user_id == actor_id:
        raise AuthError("不能删除当前登录的账号")
    if user_count() <= 1:
        raise AuthError("至少保留一个管理员账号")
    db.execute("DELETE FROM users WHERE id = ?", (user_id,))


def reset_password(user_id: int, new_password: str) -> None:
    problem = passwords.password_problem(new_password)
    if problem:
        raise AuthError(problem)
    db.execute(
        "UPDATE users SET password_hash = ? WHERE id = ?",
        (passwords.hash_password(new_password), user_id),
    )
    db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def list_sessions(user_id: int) -> list[dict]:
    return [
        dict(row)
        for row in db.query(
            "SELECT token_hash, created_at, expires_at, ua, ip FROM sessions"
            " WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        )
    ]


def login_history(limit: int = 30) -> list[dict]:
    return [
        dict(row)
        for row in db.query(
            "SELECT ts, username, ip, ok, reason FROM login_log ORDER BY id DESC LIMIT ?",
            (limit,),
        )
    ]
