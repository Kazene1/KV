"""仪表盘：一次性把所有首屏数据带回来，前端只渲染不做拼装。"""

from __future__ import annotations

from fastapi import APIRouter

from ... import __version__
from ...services import hugo, stats

router = APIRouter(tags=["admin-dashboard"])


@router.get("/dashboard")
def dashboard() -> dict:
    data = stats.dashboard()
    data["build"] = hugo.status()
    data["version"] = __version__
    return data
