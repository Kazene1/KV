"""页面浏览打点与健康检查。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ... import __version__
from ...core import http as http_core
from ...core import ips, limits
from ...services import site_settings, stats

router = APIRouter(tags=["public-stats"])


class VisitBody(BaseModel):
    path: str = Field(min_length=1, max_length=300)


@router.post("/api/visit", status_code=204, dependencies=[Depends(http_core.require_same_origin)])
def record_visit(body: VisitBody, request: Request) -> None:
    if (
        not site_settings.get("visits_enabled")
        or request.headers.get("sec-gpc") == "1"
        or request.headers.get("dnt") == "1"
    ):
        return
    path = body.path.split("?", 1)[0].split("#", 1)[0]
    if (
        not path.startswith("/")
        or path.startswith("//")
        or path == "/admin"
        or path.startswith(("/admin/", "/api/", "/media/", "/assets/"))
        or any(char.isspace() or ord(char) < 32 or char == "\\" for char in path)
    ):
        return
    ip = ips.client_ip(request)
    allowed, _ = limits.window.hit(f"visit-api:{ip}", limit=30, window_seconds=60)
    if allowed:
        stats.record_visit(path, ip, http_core.user_agent(request))


@router.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__}
