"""文章与页面：CRUD、标签、发布状态、后台搜索。

``kind='post'`` 会成为 Hugo 的 ``content/posts/<slug>.md``，出现在首页列表；
``kind='page'`` 写成 ``content/<slug>.md``，是独立页面（关于、友链等）。
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from typing import Any, Dict, Iterable, Optional

from .. import clock, db

KINDS = ("post", "page")
STATUSES = ("draft", "published")
MAX_CONTENT = 400_000
_SLUG_RE = re.compile(r"[^0-9a-z\u4e00-\u9fff-]+")


class PostError(Exception):
    """可展示给用户的校验错误。"""


def slugify(text: str) -> str:
    value = unicodedata.normalize("NFKC", (text or "").strip().lower())
    value = re.sub(r"\s+", "-", value)
    value = _SLUG_RE.sub("", value).strip("-")
    value = re.sub(r"-{2,}", "-", value)
    return value[:80] or "post"


def _validate_slug(raw: str) -> str:
    slug = (raw or "").strip()
    if not slug:
        raise PostError("slug 不能为空")
    if len(slug) > 80:
        raise PostError("slug 不能超过 80 个字符")
    if _SLUG_RE.search(slug) or slug.startswith("-") or slug.endswith("-"):
        raise PostError("slug 只能包含小写字母、数字、中文和连字符")
    return slug


def unique_slug(base: str, exclude_id: int = 0) -> str:
    candidate = _validate_slug(slugify(base))
    suffix = 1
    while True:
        row = db.query_one("SELECT id FROM posts WHERE slug = ? AND id != ?", (candidate, exclude_id))
        if row is None:
            return candidate
        suffix += 1
        candidate = f"{_validate_slug(slugify(base))}-{suffix}"


def _tags_of(post_id: int) -> list[str]:
    return [
        row["tag"] for row in db.query("SELECT tag FROM post_tags WHERE post_id = ? ORDER BY tag", (post_id,))
    ]


def serialize(row: sqlite3.Row, with_content: bool = True) -> Dict[str, Any]:
    data = {
        "id": row["id"],
        "kind": row["kind"],
        "title": row["title"],
        "slug": row["slug"],
        "summary": row["summary"],
        "category": row["category"],
        "status": row["status"],
        "cover_media_id": row["cover_media_id"],
        "pinned": bool(row["pinned"]),
        "views": row["views"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "published_at": row["published_at"],
        "tags": _tags_of(int(row["id"])),
    }
    if with_content:
        data["content"] = row["content"]
    return data


def get(post_id: int) -> Optional[Dict[str, Any]]:
    row = db.query_one("SELECT * FROM posts WHERE id = ?", (post_id,))
    return serialize(row) if row else None


def get_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    row = db.query_one("SELECT * FROM posts WHERE slug = ?", (slug,))
    return serialize(row) if row else None


def list_posts(
    *,
    kind: str = "",
    status: str = "",
    query: str = "",
    tag: str = "",
    page: int = 1,
    page_size: int = 20,
) -> Dict[str, Any]:
    where: list[str] = []
    params: list[Any] = []
    if kind in KINDS:
        where.append("kind = ?")
        params.append(kind)
    if status in STATUSES:
        where.append("status = ?")
        params.append(status)
    if query.strip():
        where.append("(title LIKE ? OR content LIKE ? OR slug LIKE ?)")
        needle = f"%{query.strip()[:80]}%"
        params.extend([needle, needle, needle])
    if tag.strip():
        where.append("id IN (SELECT post_id FROM post_tags WHERE tag = ?)")
        params.append(tag.strip())
    clause = f"WHERE {' AND '.join(where)}" if where else ""

    total = int(db.query_one(f"SELECT COUNT(*) AS n FROM posts {clause}", params)["n"])
    page_size = max(1, min(100, page_size))
    pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, pages))
    rows = db.query(
        f"SELECT * FROM posts {clause}"
        " ORDER BY pinned DESC, COALESCE(published_at, created_at) DESC, id DESC LIMIT ? OFFSET ?",
        [*params, page_size, (page - 1) * page_size],
    )
    return {
        "items": [serialize(row, with_content=False) for row in rows],
        "total": total,
        "page": page,
        "pages": pages,
        "page_size": page_size,
    }


def _clean(payload: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    base = existing or {}
    kind = str(payload.get("kind", base.get("kind", "post"))).strip()
    if kind not in KINDS:
        raise PostError("文章类型只能是 post 或 page")
    title = str(payload.get("title", base.get("title", ""))).strip()
    if not title:
        raise PostError("标题不能为空")
    if len(title) > 200:
        raise PostError("标题不能超过 200 个字符")
    content = str(payload.get("content", base.get("content", "")))
    if len(content) > MAX_CONTENT:
        raise PostError("正文过长")
    summary = str(payload.get("summary", base.get("summary", ""))).strip()
    if len(summary) > 300:
        raise PostError("摘要不能超过 300 个字符")
    category = str(payload.get("category", base.get("category", ""))).strip()[:40]
    status = str(payload.get("status", base.get("status", "draft"))).strip()
    if status not in STATUSES:
        raise PostError("状态只能是 draft 或 published")
    tags = payload.get("tags", base.get("tags", []))
    if not isinstance(tags, list):
        raise PostError("标签必须是数组")
    clean_tags: list[str] = []
    for raw_tag in tags[:20]:
        tag = str(raw_tag).strip()[:32]
        if tag and tag.casefold() not in {item.casefold() for item in clean_tags}:
            clean_tags.append(tag)
    cover = payload.get("cover_media_id", base.get("cover_media_id"))
    cover_id: Optional[int] = None
    if cover not in (None, "", 0, "0"):
        try:
            cover_id = int(cover)
        except (TypeError, ValueError):
            raise PostError("封面必须是媒体编号") from None
        if db.query_one("SELECT id FROM media WHERE id = ?", (cover_id,)) is None:
            raise PostError("封面媒体不存在")
    return {
        "kind": kind,
        "title": title,
        "content": content,
        "summary": summary,
        "category": category,
        "status": status,
        "tags": clean_tags,
        "cover_media_id": cover_id,
        "pinned": bool(payload.get("pinned", base.get("pinned", False))),
    }


def _write_tags(post_id: int, tags: Iterable[str]) -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))
        conn.executemany(
            "INSERT OR IGNORE INTO post_tags (post_id, tag) VALUES (?, ?)",
            [(post_id, tag) for tag in tags],
        )


def create(payload: Dict[str, Any]) -> Dict[str, Any]:
    data = _clean(payload)
    raw_slug = str(payload.get("slug") or "").strip()
    slug = unique_slug(_validate_slug(raw_slug) if raw_slug else data["title"])
    now = clock.iso_now()
    post_id = db.execute(
        "INSERT INTO posts (kind, title, slug, summary, content, category, status,"
        " cover_media_id, pinned, created_at, updated_at, published_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            data["kind"],
            data["title"],
            slug,
            data["summary"],
            data["content"],
            data["category"],
            data["status"],
            data["cover_media_id"],
            1 if data["pinned"] else 0,
            now,
            now,
            now if data["status"] == "published" else None,
        ),
    )
    _write_tags(post_id, data["tags"])
    return get(post_id)  # type: ignore[return-value]


def update(post_id: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    existing = get(post_id)
    if existing is None:
        raise PostError("文章不存在")
    data = _clean(payload, existing)
    slug = existing["slug"]
    raw_slug = str(payload.get("slug") or "").strip()
    if raw_slug and raw_slug != slug:
        slug = unique_slug(_validate_slug(raw_slug), exclude_id=post_id)
    published_at = existing["published_at"]
    if data["status"] == "published" and not published_at:
        published_at = clock.iso_now()
    db.execute(
        "UPDATE posts SET kind = ?, title = ?, slug = ?, summary = ?, content = ?, category = ?,"
        " status = ?, cover_media_id = ?, pinned = ?, updated_at = ?, published_at = ?"
        " WHERE id = ?",
        (
            data["kind"],
            data["title"],
            slug,
            data["summary"],
            data["content"],
            data["category"],
            data["status"],
            data["cover_media_id"],
            1 if data["pinned"] else 0,
            clock.iso_now(),
            published_at,
            post_id,
        ),
    )
    _write_tags(post_id, data["tags"])
    return get(post_id)  # type: ignore[return-value]


def set_status(post_id: int, status: str) -> Dict[str, Any]:
    if status not in STATUSES:
        raise PostError("状态只能是 draft 或 published")
    row = db.query_one("SELECT published_at FROM posts WHERE id = ?", (post_id,))
    if row is None:
        raise PostError("文章不存在")
    published_at = row["published_at"] or (clock.iso_now() if status == "published" else None)
    if status == "draft":
        published_at = None
    db.execute(
        "UPDATE posts SET status = ?, published_at = ?, updated_at = ? WHERE id = ?",
        (status, published_at, clock.iso_now(), post_id),
    )
    return get(post_id)  # type: ignore[return-value]


def set_pinned(post_id: int, pinned: bool) -> Dict[str, Any]:
    db.execute(
        "UPDATE posts SET pinned = ?, updated_at = ? WHERE id = ?",
        (1 if pinned else 0, clock.iso_now(), post_id),
    )
    post = get(post_id)
    if post is None:
        raise PostError("文章不存在")
    return post


def delete(post_id: int) -> None:
    db.execute("DELETE FROM posts WHERE id = ?", (post_id,))


def tags() -> list[dict]:
    return [
        dict(row)
        for row in db.query(
            "SELECT t.tag AS name, COUNT(*) AS count FROM post_tags t"
            " JOIN posts p ON p.id = t.post_id GROUP BY t.tag COLLATE NOCASE ORDER BY count DESC, name"
        )
    ]


def published(kind: str = "") -> list[Dict[str, Any]]:
    """Hugo 导出用：全部已发布内容（带正文）。"""
    clause = "WHERE status = 'published'"
    params: list[Any] = []
    if kind in KINDS:
        clause += " AND kind = ?"
        params.append(kind)
    rows = db.query(f"SELECT * FROM posts {clause} ORDER BY COALESCE(published_at, created_at) ASC", params)
    return [serialize(row) for row in rows]


def counts() -> dict:
    row = db.query_one(
        "SELECT SUM(kind = 'post') AS posts, SUM(kind = 'page') AS pages,"
        " SUM(kind = 'post' AND status = 'published') AS published,"
        " SUM(kind = 'post' AND status = 'draft') AS drafts,"
        " SUM(pinned = 1) AS pinned FROM posts"
    )
    return {key: int(row[key] or 0) for key in ("posts", "pages", "published", "drafts", "pinned")}
