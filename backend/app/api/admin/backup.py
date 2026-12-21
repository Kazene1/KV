"""备份与恢复。"""

from __future__ import annotations

import json

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from starlette.background import BackgroundTask

from ...services import backup

router = APIRouter(tags=["admin-backup"])

MAX_IMPORT_BYTES = 32 * 1024 * 1024


@router.get("/backup/export")
def export_backup() -> Response:
    payload = backup.export_bytes()
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="kv-backup.json"'},
    )


@router.post("/backup/import")
def import_backup(
    file: UploadFile = File(...),
    mode: str = Query(default="merge", pattern="^(merge|replace)$"),
) -> dict:
    raw = file.file.read(MAX_IMPORT_BYTES + 1)
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="备份文件过大（上限 32 MB）")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="备份文件不是合法 JSON") from exc
    try:
        return backup.import_payload(payload, mode=mode)
    except backup.BackupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/backup/database")
def download_database() -> FileResponse:
    try:
        path = backup.db_snapshot()
    except backup.BackupError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename="kv.db",
        background=BackgroundTask(path.unlink, missing_ok=True),
    )


@router.get("/backup/before-replace")
def download_pre_import_snapshot() -> FileResponse:
    path = backup.pre_import_snapshot_path()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="还没有替换导入前的数据库快照")
    return FileResponse(path, media_type="application/octet-stream", filename="kv-before-replace.db")
