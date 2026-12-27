"""后台登录相关接口（未登录也可访问，写操作仍做同源校验）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ... import settings
from ...core import http as http_core
from ...core import ips, limits, sessions
from ...services import auth
from .. import deps

router = APIRouter(tags=["admin-auth"])


class SetupBody(BaseModel):
    setup_token: str = Field(min_length=1, max_length=128)
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=8, max_length=256)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


@router.get("/status")
def status(request: Request) -> dict:
    """未登录可读的最小状态：前端据此决定显示「初始化」还是「登录」。"""
    cfg = settings.config()
    user = deps.optional_user(request)
    return {
        "setup_required": auth.setup_required(),
        "authenticated": user is not None,
        "user": user,
        "blog_host": cfg.blog_host,
        "blog_url": cfg.blog_url,
        "admin_host": cfg.admin_host,
    }


@router.post("/setup", dependencies=[Depends(http_core.require_same_origin)])
def setup(body: SetupBody, request: Request, response: Response) -> dict:
    try:
        result = auth.setup(body.setup_token, body.username, body.password)
    except auth.AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sessions.set_cookie(response, result["token"], request)
    return {"user": result["user"]}


@router.post("/login", dependencies=[Depends(http_core.require_same_origin)])
def login(body: LoginBody, request: Request, response: Response) -> dict:
    try:
        result = auth.authenticate(
            body.username,
            body.password,
            ip=ips.client_ip(request),
            ua=http_core.user_agent(request),
        )
    except limits.RateLimited as exc:
        raise HTTPException(
            status_code=429,
            detail=exc.message,
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except auth.AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    sessions.set_cookie(response, result["token"], request)
    return {"user": result["user"]}


@router.post("/logout", dependencies=[Depends(http_core.require_same_origin)])
def logout(request: Request, response: Response) -> dict:
    sessions.revoke(sessions.current_token(request))
    sessions.clear_cookie(response)
    return {"ok": True}
