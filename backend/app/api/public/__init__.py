"""公开接口聚合：Hugo 站点使用，不需要登录。"""

from __future__ import annotations

from fastapi import APIRouter

from . import health, media

router = APIRouter()
router.include_router(media.router)
router.include_router(health.router)
