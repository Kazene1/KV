#!/usr/bin/env python3
"""把旧站 blog-l-ui 的内容迁移到 KV。

旧站是 FastAPI + SQLite（``/opt/myblog/data/blog.db``），新站把文章与评论存在
``/opt/kv/data/kv.db``。两种数据模型差别不大，这里做一次性搬运：

    sudo -u kv env KV_HOME=/opt/kv /opt/kv/.venv/bin/python \
        /opt/kv/scripts/import-blog-l-ui.py --db /opt/myblog/data/blog.db

默认只读取旧库（以只读方式打开），不修改旧站。迁移范围：

* posts（含标签、置顶、发布状态）→ posts + post_tags
* comments（全部状态）→ comments
* 站点标题等文本设置需要到后台「站点设置」里重新填

不迁移：媒体二进制（旧站可能在 Telegram 或 data/localmedia）、管理员账号与密码、
访客日志、IP 封禁。文章里引用旧 ``/media/<id>`` 的地址需要重新上传图片后替换。
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import clock, db
from app.services import posts


def open_old(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise SystemExit(f"找不到旧数据库：{path}")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return (
        conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
        is not None
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="从 blog-l-ui 迁移内容")
    parser.add_argument("--db", required=True, help="旧站数据库路径，如 /opt/myblog/data/blog.db")
    parser.add_argument("--dry-run", action="store_true", help="只统计，不写入")
    args = parser.parse_args()

    old = open_old(Path(args.db))
    if not table_exists(old, "posts"):
        raise SystemExit("旧数据库里没有 posts 表，路径可能不对")

    old_posts = old.execute("SELECT * FROM posts ORDER BY id").fetchall()
    old_tags: dict[int, list[str]] = {}
    if table_exists(old, "post_tags"):
        for row in old.execute("SELECT post_id, tag FROM post_tags"):
            old_tags.setdefault(int(row["post_id"]), []).append(str(row["tag"]))
    old_comments = (
        old.execute("SELECT * FROM comments ORDER BY id").fetchall() if table_exists(old, "comments") else []
    )

    print(f"旧站：{len(old_posts)} 篇内容，{len(old_comments)} 条评论")
    if args.dry_run:
        for row in old_posts[:10]:
            print(" -", row["title"])
        return 0

    db.init_db()
    now = clock.iso_now()
    posts_imported = comments_imported = skipped = 0

    for row in old_posts:
        title = (row["title"] or "").strip() or "未命名"
        slug = posts.unique_slug(row["slug"] or title)
        if db.query_one("SELECT id FROM posts WHERE slug = ?", (slug,)):
            skipped += 1
            continue
        status = "published" if row["status"] == "published" else "draft"
        published_at = (row["published_at"] or row["created_at"] or now)[:19]
        post_id = db.execute(
            "INSERT INTO posts (kind, title, slug, summary, content, category, status, pinned,"
            " created_at, updated_at, published_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "post",
                title[:200],
                slug,
                (row["excerpt"] or "")[:300],
                row["content_md"] or "",
                "",
                status,
                1 if row["pinned_at"] else 0,
                (row["created_at"] or now)[:19],
                (row["updated_at"] or now)[:19],
                published_at if status == "published" else None,
            ),
        )
        tags = [tag[:32] for tag in old_tags.get(int(row["id"]), [])][:20]
        if tags:
            db.executemany(
                "INSERT OR IGNORE INTO post_tags (post_id, tag) VALUES (?, ?)",
                [(post_id, tag) for tag in tags],
            )
        posts_imported += 1

    for row in old_comments:
        status = row["status"] if row["status"] in ("pending", "approved", "spam") else "approved"
        db.execute(
            "INSERT INTO comments (post_slug, author, email, body, status, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                (row["post_slug"] or "")[:120],
                (row["author"] or "访客")[:40],
                (row["email"] or "")[:120] if "email" in row else "",
                (row["body"] or "")[:2000],
                status,
                (row["created_at"] or now)[:19],
                now,
            ),
        )
        comments_imported += 1

    print(f"完成：导入 {posts_imported} 篇内容、{comments_imported} 条评论，跳过 {skipped} 篇同名文章。")
    print("接下来：后台 → 设置 → 保存并重新构建；并把文章里的旧图片地址换成 /media/<新编号>。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
