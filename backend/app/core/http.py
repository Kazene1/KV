"""HTTP 辅助：UA 截断、安全方法判断、同源校验。"""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from .. import settings

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def user_agent(request: Request, limit: int = 200) -> str:
    return (request.headers.get("user-agent") or "")[:limit]


def request_host(request: Request) -> str:
    """请求的对外主机名（反代后的 Host 头优先）。"""
    raw = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    return raw.split(",")[0].strip().lower()


def _hostname(value: str) -> str:
    try:
        return (urlsplit(value).hostname or "").lower()
    except ValueError:
        return ""


def _known_hosts() -> set[str]:
    cfg = settings.config()
    hosts = {h.lower() for h in (cfg.blog_host, cfg.admin_host) if h}
    hosts.update({"127.0.0.1", "localhost", "0.0.0.0"})
    return hosts


def same_origin(request: Request) -> bool:
    """POST/PUT/DELETE 是否来自本站页面（防 CSRF）。

    浏览器对这些方法一定会带 ``Origin``（隐私模式下可能只有 ``Referer``）。
    校验只在主机名层面做：反向代理后 scheme 可能是 http，严格比 scheme 会误伤。
    """
    host = request_host(request).split(":")[0]
    allowed = _known_hosts() | {host}
    for header in ("origin", "referer"):
        value = request.headers.get(header)
        if not value:
            continue
        origin_host = _hostname(value)
        if origin_host and origin_host in allowed:
            return True
    # 没有 Origin/Referer 的写请求：只有非浏览器客户端会这样，直接拒绝更安全。
    return False


def require_same_origin(request: Request) -> None:
    if request.method.upper() in SAFE_METHODS:
        return
    if same_origin(request):
        return
    raise HTTPException(status_code=403, detail="请求来源校验失败，请刷新页面后重试")


def safe_next_path(raw: str) -> str:
    """只允许站内相对路径作为登录后跳转目标。"""
    value = (raw or "").strip()
    if not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    return value[:512]
