"""媒体库：上传走魔数校验，删除会同时清理文件和封面引用。"""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile

from ...core.images import MAX_IMAGE_BYTES
from ...services import media

router = APIRouter(tags=["admin-media"])


@router.get("/media")
def list_media(q: str = "", page: int = 1, page_size: int = 24) -> dict:
    return media.list_media(query=q, page=page, page_size=page_size)


@router.post("/media")
async def upload_media(file: UploadFile = File(...)) -> dict:
    data = await file.read(MAX_IMAGE_BYTES + 1)
    try:
        return media.save_upload(file.filename or "image", data)
    except media.MediaError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/media/{media_id}")
def delete_media(media_id: int) -> dict:
    try:
        media.delete(media_id)
    except media.MediaError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}
