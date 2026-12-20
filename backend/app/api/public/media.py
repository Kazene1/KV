"""媒体文件读取：支持缩略图参数与长缓存。"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response

from ...services import media

router = APIRouter(tags=["public-media"])


def _etag(path: Path) -> str:
    stat = path.stat()
    return f'"{int(stat.st_mtime)}-{stat.st_size}"'


@router.get("/media/{media_id}")
def get_media(
    media_id: int,
    request: Request,
    thumb: int = Query(default=0, ge=0, le=1),
) -> Response:
    item = media.get(media_id)
    if item is None:
        raise HTTPException(status_code=404, detail="文件不存在")
    source = media.path_of(media_id)
    if source is None:
        raise HTTPException(status_code=404, detail="文件不存在")

    target = media.thumbnail(media_id, source) if thumb else None
    path = target if target is not None else source
    etag = _etag(path)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304)

    media_type = "image/jpeg" if target is not None else item["mime"]
    filename = quote(item["filename"], safe="")
    return FileResponse(
        path,
        media_type=media_type,
        headers={
            "ETag": etag,
            "Cache-Control": "public, max-age=31536000, immutable",
            "Content-Disposition": f"inline; filename*=UTF-8''{filename}",
        },
    )
