"""站点设置：保存后立即异步重建 Hugo 站点。"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ...services import hugo, site_settings

router = APIRouter(tags=["admin-settings"])


class SettingsBody(BaseModel):
    values: Dict[str, Any]


@router.get("/settings")
def get_settings() -> dict:
    return {
        "values": site_settings.load(),
        "languages": list(site_settings.LANGUAGES),
        "build": hugo.status(),
    }


@router.put("/settings")
def update_settings(body: SettingsBody) -> dict:
    unknown = [key for key in body.values if key not in site_settings.FIELDS]
    if unknown:
        raise HTTPException(status_code=400, detail=f"未知设置项：{', '.join(unknown[:5])}")
    try:
        values = site_settings.save(body.values)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    hugo.build_async("settings")
    return {"values": values}
