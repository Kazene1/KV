"""访客记录与 IP 封禁。"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ...services import stats

router = APIRouter(tags=["admin-visitors"])


class BanBody(BaseModel):
    cidr: str = Field(min_length=3, max_length=64)
    reason: str = Field(default="", max_length=120)
    expires_at: Optional[str] = None


@router.get("/visits")
def list_visits(day: str = "", q: str = "", page: int = 1, page_size: int = 30) -> dict:
    return stats.list_visits(day=day, query=q, page=page, page_size=page_size)


@router.get("/visits/series")
def series(days: int = 14) -> dict:
    return {"series": stats.visit_days(max(2, min(90, days))), "top_paths": stats.top_paths()}


@router.get("/bans")
def list_bans() -> dict:
    return {"items": stats.list_bans()}


@router.post("/bans")
def add_ban(body: BanBody) -> dict:
    try:
        return stats.add_ban(body.cidr, body.reason, body.expires_at)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/bans/{ban_id}")
def delete_ban(ban_id: int) -> dict:
    stats.delete_ban(ban_id)
    return {"ok": True}
