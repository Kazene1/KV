"""路由共用的依赖：登录校验、同源校验、错误映射。"""

from __future__ import annotations

from fastapi import HTTPException, Request

from ..core import http as http_core
from ..services import auth


def current_user(request: Request) -> dict:
    user = auth.current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="请先登录")
    return user


def require_admin(request: Request) -> dict:
    """后台路由的统一依赖：必须已登录。"""
    return current_user(request)


def same_origin(request: Request) -> None:
    """写请求必须来自本站页面（防 CSRF）。GET/HEAD 直接放行。"""
    http_core.require_same_origin(request)
