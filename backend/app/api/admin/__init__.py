"""后台 API 聚合：``/api/admin/*``。

``auth`` 与其余路由分开：登录/初始化必须允许匿名访问，其他路由统一挂登录依赖。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..deps import require_admin, same_origin
from . import accounts, auth, backup, cloudflare, comments, dashboard, media, posts, settings, site, visitors

router = APIRouter()
router.include_router(auth.router)

protected = APIRouter(dependencies=[Depends(require_admin), Depends(same_origin)])
for module in (dashboard, posts, media, comments, visitors, settings, site, backup, accounts, cloudflare):
    protected.include_router(module.router)
router.include_router(protected)
