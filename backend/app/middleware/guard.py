"""主机隔离与 IP 封禁。

* 配置了独立后台域名时，后台页面/接口只在后台域名下可达；博客域名访问
  ``/admin`` 或 ``/api/admin`` 直接 404，避免后台暴露在访客入口。
* 封禁 IP 在进入路由前就被 403 拦掉，连静态文件也不给。
"""

from __future__ import annotations

from starlette.responses import JSONResponse, PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .. import settings
from ..core import ips
from ..services import stats


def _header(scope: Scope, name: bytes) -> str:
    for key, value in scope.get("headers") or []:
        if key == name:
            return value.decode("latin-1")
    return ""


def _host(scope: Scope) -> str:
    raw = _header(scope, b"x-forwarded-host") or _header(scope, b"host")
    return raw.split(",")[0].strip().lower().split(":")[0]


class HostGuardMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cfg = settings.config()
        path = scope.get("path", "") or ""
        host = _host(scope)
        is_admin_path = path == "/admin" or path.startswith(("/admin/", "/api/admin"))
        # 应急入口：直接在本机访问 127.0.0.1:<端口>/admin/ 时不做域名隔离。
        if host in {"127.0.0.1", "localhost", "::1", "[::1]"}:
            await self.app(scope, receive, send)
            return
        if cfg.admin_host and is_admin_path and host != cfg.admin_host.lower():
            await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, send)
            return
        await self.app(scope, receive, send)


class BanGuardMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        peer = (scope.get("client") or ("", 0))[0]
        forwarded = _header(scope, b"x-forwarded-for")
        ip = peer
        if peer in ips.TRUSTED_PEERS and forwarded:
            ip = forwarded.split(",")[-1].strip() or peer
        if ip and stats.is_banned(ip):
            await PlainTextResponse("403 Forbidden：该 IP 已被站点封禁", status_code=403)(
                scope, receive, send
            )
            return
        await self.app(scope, receive, send)
