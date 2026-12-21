"""应用组装入口：``uvicorn app.main:app --host 127.0.0.1 --port 8080``。

这里只做三件事：挂中间件、挂路由、提供后台单页应用的静态文件。
所有业务逻辑都在 ``services``，HTTP 细节都在 ``api``。
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, db, settings
from .api import admin, public
from .core import sessions
from .middleware import (
    BanGuardMiddleware,
    BodyLimitMiddleware,
    HostGuardMiddleware,
    SecurityHeadersMiddleware,
)
from .services import hugo, stats

log = logging.getLogger("kv")
ADMIN_STATIC_DIR = Path(__file__).with_name("static") / "admin"
MAINTENANCE_SECONDS = 6 * 3600


def _run_maintenance() -> None:
    sessions.prune()
    stats.prune_visits()


async def _maintenance_loop() -> None:
    while True:
        await asyncio.sleep(MAINTENANCE_SECONDS)
        try:
            await asyncio.to_thread(_run_maintenance)
        except Exception:  # pragma: no cover - 维护失败不应拖垮服务
            log.exception("定期维护失败")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    _run_maintenance()
    auto_build = os.environ.get("KV_SKIP_AUTOBUILD") != "1"
    if auto_build and not (settings.SITE_PUBLIC_DIR / "index.html").exists():
        hugo.build_async("startup")
    task = asyncio.create_task(_maintenance_loop())
    try:
        yield
    finally:
        task.cancel()
        db.close_thread_connection()


def create_app() -> FastAPI:
    app = FastAPI(
        title="KV",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    # 后添加的在外层：安全头最外，其次是请求体上限、封禁、主机守卫。
    app.add_middleware(HostGuardMiddleware)
    app.add_middleware(BanGuardMiddleware)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    app.include_router(public.router)
    app.include_router(admin.router, prefix="/api/admin")

    # 后台 SPA：独立后台域名时挂在根路径，单域名部署时同时可用 /admin/。
    @app.get("/admin", include_in_schema=False)
    def admin_entry() -> RedirectResponse:
        # Relative redirect retains the public HTTPS scheme on HTTP CDN origins.
        return RedirectResponse("/admin/")

    app.mount("/admin", StaticFiles(directory=ADMIN_STATIC_DIR, html=True), name="admin")
    app.mount("/", StaticFiles(directory=ADMIN_STATIC_DIR, html=True), name="root")

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(part) for part in first.get("loc", []) if part != "body")
        message = first.get("msg", "参数不合法")
        return JSONResponse(
            status_code=422,
            content={"detail": f"{field}: {message}" if field else message},
        )

    return app


app = create_app()
