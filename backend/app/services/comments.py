"""评论：公开提交/列表 + 后台审核。

匿名评论的防线：蜜罐字段、频率限制、长度与格式校验、可选人工审核、
URL 数量启发式判断垃圾评论。不存储明文 IP，只存 HMAC 指纹用于去重排查。
"""

from __future__ import annotations

import hashlib
import hmac
import re
from typing import Any, Dict, Iterable, Optional

from .. import clock, db, settings
from ..core import limits

STATUSES = ("pending", "approved", "spam")
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,120}\.[^@\s]{2,}$")
_URL_RE = re.compile(r"https?://", re.I)


class CommentError(Exception):
    pass


def _ip_hash(ip: str) -> str:
    return hmac.new(settings.secret_key().encode(), (ip or "").encode(), hashlib.sha256).hexdigest()[:32]


def _serialize(row, include_email: bool = False) -> Dict[str, Any]:
    data = {
        "id": row["id"],
        "post_slug": row["post_slug"],
        "author": row["author"],
        "body": row["body"],
        "status": row["status"],
        "created_at": row["created_at"],
    }
    if include_email:
        data["email"] = row["email"]
    return data


def public_list(slug: str, page: int = 1, page_size: Optional[int] = None) -> Dict[str, Any]:
    """已通过的评论，按时间正序（先老后新），配合前端「加载更多」。"""
    size = max(1, min(50, int(page_size or settings_page_size())))
    page = max(1, page)
    total = int(
        db.query_one(
            "SELECT COUNT(*) AS n FROM comments WHERE post_slug = ? AND status = 'approved'", (slug,)
        )["n"]
    )
    rows = db.query(
        "SELECT * FROM comments WHERE post_slug = ? AND status = 'approved' ORDER BY id ASC LIMIT ? OFFSET ?",
        (slug, size, (page - 1) * size),
    )
    return {
        "items": [_serialize(row) for row in rows],
        "total": total,
        "page": page,
        "has_more": page * size < total,
    }


def settings_page_size() -> int:
    from . import site_settings

    return int(site_settings.get("comments_page_size") or 20)


def create(payload: Dict[str, Any], ip: str) -> Dict[str, Any]:
    from . import posts, site_settings

    if not site_settings.get("comments_enabled"):
        raise CommentError("评论功能已关闭")

    slug = str(payload.get("post") or "").strip()[:120]
    if not slug:
        raise CommentError("缺少文章标识")
    post = posts.get_by_slug(slug)
    if post is None or post["status"] != "published" or post["kind"] != "post":
        raise CommentError("文章不存在或尚未发布")

    if str(payload.get("website") or "").strip():
        # 蜜罐被填写：按垃圾评论静默丢弃，不告诉机器人哪里失败。
        raise CommentError("提交失败")

    author = str(payload.get("author") or "").strip()
    body = str(payload.get("body") or "").strip()
    email = str(payload.get("email") or "").strip()
    if not author or len(author) > 40:
        raise CommentError("昵称需要 1–40 个字符")
    if not body or len(body) > 2000:
        raise CommentError("评论内容需要 1–2000 个字符")
    if body.count("\n") > 60:
        raise CommentError("评论内容换行过多")
    if email and not _EMAIL_RE.match(email):
        raise CommentError("邮箱格式不正确")

    allowed, _ = limits.window.hit(f"comment:{ip}", limit=5, window_seconds=600)
    if not allowed:
        raise limits.RateLimited(limits.window.retry_after(f"comment:{ip}", 600), "评论太频繁了，先喝口水吧")

    review = bool(site_settings.get("comments_review"))
    spammy = len(_URL_RE.findall(body)) >= 4
    status = "pending" if review else ("spam" if spammy else "approved")
    now = clock.iso_now()
    comment_id = db.execute(
        "INSERT INTO comments (post_slug, author, email, body, status, ip_hash, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (slug, author, email, body, status, _ip_hash(ip), now, now),
    )
    return {"id": comment_id, "status": status}


def admin_list(*, status: str = "", query: str = "", page: int = 1, page_size: int = 20) -> Dict[str, Any]:
    where = []
    params: list[Any] = []
    if status in STATUSES:
        where.append("status = ?")
        params.append(status)
    if query.strip():
        where.append("(author LIKE ? OR body LIKE ? OR post_slug LIKE ?)")
        needle = f"%{query.strip()[:80]}%"
        params.extend([needle, needle, needle])
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    total = int(db.query_one(f"SELECT COUNT(*) AS n FROM comments {clause}", params)["n"])
    page_size = max(1, min(100, page_size))
    pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, pages))
    rows = db.query(
        f"SELECT * FROM comments {clause} ORDER BY id DESC LIMIT ? OFFSET ?",
        [*params, page_size, (page - 1) * page_size],
    )
    return {
        "items": [_serialize(row, include_email=True) for row in rows],
        "total": total,
        "page": page,
        "pages": pages,
        "page_size": page_size,
    }


def set_status(comment_id: int, status: str) -> Dict[str, Any]:
    if status not in STATUSES:
        raise CommentError("未知状态")
    if db.query_one("SELECT id FROM comments WHERE id = ?", (comment_id,)) is None:
        raise CommentError("评论不存在")
    db.execute(
        "UPDATE comments SET status = ?, updated_at = ? WHERE id = ?",
        (status, clock.iso_now(), comment_id),
    )
    row = db.query_one("SELECT * FROM comments WHERE id = ?", (comment_id,))
    return _serialize(row, include_email=True)


def delete(comment_id: int) -> None:
    db.execute("DELETE FROM comments WHERE id = ?", (comment_id,))


def bulk(action: str, ids: Iterable[int]) -> int:
    cleaned = [int(i) for i in ids][:500]
    if not cleaned:
        return 0
    marks = ",".join("?" * len(cleaned))
    if action in ("approve", "spam", "pending"):
        status = {"approve": "approved", "spam": "spam", "pending": "pending"}[action]
        cur = db.connect().execute(
            f"UPDATE comments SET status = ?, updated_at = ? WHERE id IN ({marks})",
            [status, clock.iso_now(), *cleaned],
        )
        db.connect().commit()
        return cur.rowcount
    if action == "delete":
        cur = db.connect().execute(f"DELETE FROM comments WHERE id IN ({marks})", cleaned)
        db.connect().commit()
        return cur.rowcount
    raise CommentError("未知批量操作")


def counts() -> dict:
    rows = db.query("SELECT status, COUNT(*) AS n FROM comments GROUP BY status")
    data = {row["status"]: int(row["n"]) for row in rows}
    return {key: data.get(key, 0) for key in STATUSES}


def recent(limit: int = 5) -> list[dict]:
    rows = db.query("SELECT * FROM comments ORDER BY id DESC LIMIT ?", (limit,))
    return [_serialize(row, include_email=True) for row in rows]
