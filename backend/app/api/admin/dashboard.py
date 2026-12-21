"""仪表盘：一次性把所有首屏数据带回来，前端只渲染不做拼装。"""

from __future__ import annotations

from fastapi import APIRouter

from ... import __version__
from ...services import hugo, media, posts

router = APIRouter(tags=["admin-dashboard"])


@router.get("/dashboard")
def dashboard() -> dict:
    return {"posts": posts.counts(), "media": media.usage(), "build": hugo.status(), "version": __version__}
