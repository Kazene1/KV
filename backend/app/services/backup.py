"""备份与恢复：JSON 内容导出/导入 + 数据库快照。

包含：设置、文章/页面（含标签）、评论。
不包含：媒体二进制（在 data/media，直接 rsync/打包即可）、账号与会话
（避免备份文件变成凭据泄露渠道；恢复后重新初始化或由管理员改密）。
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any, Dict

from .. import clock, db, settings
from . import comments, posts, site_settings

FORMAT = "kv-backup"
VERSION = 1
MAX_ITEMS = 5000


class BackupError(Exception):
    pass


def export_payload() -> Dict[str, Any]:
    return {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": clock.iso_now(),
        "settings": site_settings.load(),
        "posts": [
            {
                "kind": post["kind"],
                "title": post["title"],
                "slug": post["slug"],
                "summary": post["summary"],
                "content": post["content"],
                "category": post["category"],
                "status": post["status"],
                "tags": post["tags"],
                "pinned": post["pinned"],
                "created_at": post["created_at"],
                "published_at": post["published_at"],
            }
            for post in posts.published() + _drafts()
        ],
        "comments": [
            {
                "post_slug": row["post_slug"],
                "author": row["author"],
                "email": row["email"],
                "body": row["body"],
                "status": row["status"],
                "created_at": row["created_at"],
            }
            for row in db.query("SELECT * FROM comments ORDER BY id")
        ],
    }


def _drafts() -> list[dict]:
    rows = db.query("SELECT * FROM posts WHERE status = 'draft' ORDER BY id")
    return [posts.serialize(row) for row in rows]


def export_bytes() -> bytes:
    return json.dumps(export_payload(), ensure_ascii=False, indent=2).encode("utf-8")


def _check(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise BackupError("这不是 KV 的备份文件")
    if int(payload.get("version") or 0) > VERSION:
        raise BackupError("备份文件版本高于当前程序，请先升级")
    items = payload.get("posts")
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise BackupError("备份里的文章数据不合法")
    return payload


def import_payload(payload: Any, mode: str = "merge") -> Dict[str, int]:
    """导入备份。``mode='replace'`` 会先清空现有文章与评论。"""
    data = _check(payload)
    if mode not in ("merge", "replace"):
        raise BackupError("导入模式只能是 merge 或 replace")
    posts_in = data.get("posts", [])
    comments_in = data.get("comments", [])
    if not isinstance(comments_in, list) or len(comments_in) > MAX_ITEMS * 4:
        raise BackupError("备份里的评论数据不合法")

    if mode == "replace":
        save_pre_import_snapshot()

    imported_posts = imported_comments = 0
    with db.transaction() as conn:
        if mode == "replace":
            conn.execute("DELETE FROM posts")
            conn.execute("DELETE FROM comments")
            conn.execute("DELETE FROM post_tags")

        for item in posts_in:
            if not isinstance(item, dict):
                continue
            slug = posts.slugify(str(item.get("slug") or item.get("title") or ""))
            now = clock.iso_now()
            existing = conn.execute("SELECT id FROM posts WHERE slug = ?", (slug,)).fetchone()
            values = (
                str(item.get("kind") if item.get("kind") in posts.KINDS else "post"),
                str(item.get("title") or "未命名")[:200],
                slug,
                str(item.get("summary") or "")[:300],
                str(item.get("content") or "")[: posts.MAX_CONTENT],
                str(item.get("category") or "")[:40],
                "published" if item.get("status") == "published" else "draft",
                1 if item.get("pinned") else 0,
                str(item.get("created_at") or now)[:19],
                now,
                (str(item.get("published_at") or now)[:19] if item.get("status") == "published" else None),
            )
            if existing:
                post_id = int(existing["id"])
                conn.execute(
                    "UPDATE posts SET kind = ?, title = ?, slug = ?, summary = ?, content = ?,"
                    " category = ?, status = ?, pinned = ?, created_at = ?, updated_at = ?,"
                    " published_at = ? WHERE id = ?",
                    (*values, post_id),
                )
            else:
                cur = conn.execute(
                    "INSERT INTO posts (kind, title, slug, summary, content, category, status,"
                    " pinned, created_at, updated_at, published_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    values,
                )
                post_id = int(cur.lastrowid)
            tags = [str(tag)[:32] for tag in (item.get("tags") or []) if str(tag).strip()][:20]
            conn.execute("DELETE FROM post_tags WHERE post_id = ?", (post_id,))
            conn.executemany(
                "INSERT OR IGNORE INTO post_tags (post_id, tag) VALUES (?, ?)",
                [(post_id, tag) for tag in tags],
            )
            imported_posts += 1

        if mode == "replace":
            for item in comments_in:
                if not isinstance(item, dict):
                    continue
                status = item.get("status") if item.get("status") in comments.STATUSES else "approved"
                conn.execute(
                    "INSERT INTO comments (post_slug, author, email, body, status, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        str(item.get("post_slug") or "")[:120],
                        str(item.get("author") or "")[:40] or "访客",
                        str(item.get("email") or "")[:120],
                        str(item.get("body") or "")[:2000],
                        status,
                        str(item.get("created_at") or clock.iso_now())[:19],
                        clock.iso_now(),
                    ),
                )
                imported_comments += 1

    if data.get("settings"):
        with suppress(TypeError, ValueError):
            site_settings.save(
                {key: value for key, value in data["settings"].items() if key in site_settings.FIELDS}
            )
    return {"posts": imported_posts, "comments": imported_comments}


def pre_import_snapshot_path() -> Path:
    return settings.DATA_DIR / "before-replace.db"


def save_pre_import_snapshot() -> None:
    """Retain one local recovery point and leave the previous one intact on failure."""
    path = db_snapshot(directory=settings.DATA_DIR)
    try:
        path.replace(pre_import_snapshot_path())
    except OSError as exc:
        raise BackupError("无法保存替换前快照，已中止导入") from exc
    finally:
        path.unlink(missing_ok=True)


def db_snapshot(directory: Path | None = None) -> Path:
    """Create a consistent SQLite snapshot; the caller owns the temporary file."""
    path = None
    try:
        # A private directory keeps SQLite's output inaccessible before chmod.
        with tempfile.TemporaryDirectory(prefix="kv-snapshot-", dir=directory) as scratch:
            staging = Path(scratch) / "snapshot.db"
            conn = sqlite3.connect(settings.DB_PATH)
            try:
                conn.execute("VACUUM INTO ?", (str(staging),))
            finally:
                conn.close()
            staging.chmod(0o600)
            fd, name = tempfile.mkstemp(prefix="kv-backup-", suffix=".db", dir=directory)
            path = Path(name)
            os.close(fd)
            staging.replace(path)
    except (OSError, sqlite3.Error) as exc:
        if path is not None:
            path.unlink(missing_ok=True)
        raise BackupError("生成数据库快照失败") from exc
    return path
