"""媒体库：本地磁盘存储 + 魔数校验 + 缩略图。

存储约定：
* 文件放在 ``data/media``，文件名取内容哈希前缀（天然去重、天然防路径穿越）。
* 数据库只记录元数据；``stored_name`` 永远由服务端生成，不采信上传文件名。
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any, Dict, Optional

from .. import clock, db, settings
from ..core import images

MAX_PAGE = 100


class MediaError(Exception):
    pass


def _insert(filename: str, mime: str, size: int, sha: str, stored: str, dims: tuple) -> int:
    return db.execute(
        "INSERT INTO media (filename, mime, size, sha256, stored_name, width, height, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (filename[:200], mime, size, sha, stored, dims[0], dims[1], clock.iso_now()),
    )


def save_upload(filename: str, data: bytes) -> Dict[str, Any]:
    if not data:
        raise MediaError("空文件")
    if len(data) > images.MAX_IMAGE_BYTES:
        raise MediaError(f"图片不能超过 {images.MAX_IMAGE_BYTES // (1024 * 1024)} MB")
    mime = images.sniff_mime(data[:32])
    if mime is None:
        raise MediaError("只支持 JPEG / PNG / GIF / WebP / AVIF 图片")
    sha = hashlib.sha256(data).hexdigest()
    existing = db.query_one("SELECT * FROM media WHERE sha256 = ?", (sha,))
    if existing:
        return _serialize(existing)

    stored = f"{sha[:20]}{images.extension_for(mime)}"
    target = settings.MEDIA_DIR / stored
    if not target.exists():
        fd, tmp_name = tempfile.mkstemp(prefix=".upload.", dir=str(settings.MEDIA_DIR))
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(tmp_name, target)
        finally:
            Path(tmp_name).unlink(missing_ok=True)
        with suppress(OSError):
            os.chmod(target, 0o640)
    dims = images.probe_size(data)
    media_id = _insert(Path(filename or "image").name, mime, len(data), sha, stored, dims)
    row = db.query_one("SELECT * FROM media WHERE id = ?", (media_id,))
    return _serialize(row)


def _serialize(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "filename": row["filename"],
        "mime": row["mime"],
        "size": row["size"],
        "width": row["width"],
        "height": row["height"],
        "created_at": row["created_at"],
        "url": f"/media/{row['id']}",
        "thumb_url": f"/media/{row['id']}?thumb=1",
    }


def get(media_id: int) -> Optional[Dict[str, Any]]:
    row = db.query_one("SELECT * FROM media WHERE id = ?", (media_id,))
    return _serialize(row) if row else None


def path_of(media_id: int) -> Optional[Path]:
    row = db.query_one("SELECT stored_name FROM media WHERE id = ?", (media_id,))
    if row is None:
        return None
    return settings.media_path(row["stored_name"])


def list_media(*, query: str = "", page: int = 1, page_size: int = 24) -> Dict[str, Any]:
    where = ""
    params: list[Any] = []
    if query.strip():
        where = "WHERE filename LIKE ?"
        params.append(f"%{query.strip()[:80]}%")
    total = int(db.query_one(f"SELECT COUNT(*) AS n FROM media {where}", params)["n"])
    page_size = max(1, min(MAX_PAGE, page_size))
    pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, pages))
    rows = db.query(
        f"SELECT * FROM media {where} ORDER BY id DESC LIMIT ? OFFSET ?",
        [*params, page_size, (page - 1) * page_size],
    )
    return {
        "items": [_serialize(row) for row in rows],
        "total": total,
        "page": page,
        "pages": pages,
        "page_size": page_size,
    }


def delete(media_id: int) -> None:
    row = db.query_one("SELECT * FROM media WHERE id = ?", (media_id,))
    if row is None:
        raise MediaError("媒体不存在")
    db.execute("UPDATE posts SET cover_media_id = NULL WHERE cover_media_id = ?", (media_id,))
    db.execute("DELETE FROM media WHERE id = ?", (media_id,))
    for path in (
        settings.media_path(row["stored_name"]),
        settings.THUMBS_DIR / f"{media_id}.jpg",
    ):
        if path is not None:
            with suppress(OSError):
                path.unlink(missing_ok=True)


def thumbnail(media_id: int, source: Path) -> Optional[Path]:
    """返回 480px 宽的缓存缩略图；Pillow 缺失或非位图时返回 None。"""
    cached = settings.THUMBS_DIR / f"{media_id}.jpg"
    if cached.is_file():
        return cached
    try:
        from PIL import Image
    except Exception:  # pragma: no cover - 取决于安装环境
        return None
    try:
        with Image.open(source) as opened:
            image = opened.convert("RGB")
            image.thumbnail((480, 480))
            settings.THUMBS_DIR.mkdir(parents=True, exist_ok=True)
            image.save(cached, "JPEG", quality=78, optimize=True)
        return cached
    except Exception:
        return None


def usage() -> dict:
    row = db.query_one("SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS bytes FROM media")
    return {"count": int(row["n"]), "bytes": int(row["bytes"])}
