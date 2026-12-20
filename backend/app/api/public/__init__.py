"""公开接口聚合：Hugo 站点与评论组件使用，不需要登录。"""

from __future__ import annotations

from fastapi import APIRouter

from . import comments, media, stats

router = APIRouter()
router.include_router(media.router)
router.include_router(comments.router)
router.include_router(stats.router)
