"""站点与域名：编辑访问地址、应用 Caddy 配置、手动重建 Hugo。"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ... import settings
from ...deploy import caddy
from ...services import hugo

router = APIRouter(tags=["admin-site"])

HOST_RE = re.compile(r"^(?=.{1,253}$)([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$")
_apply_lock = threading.Lock()
APPLY_CMD = os.environ.get("KV_SITE_APPLY_CMD", "/usr/local/bin/kv-site-apply")


class SiteBody(BaseModel):
    blog_host: Optional[str] = None
    admin_host: Optional[str] = None
    https: Optional[bool] = None
    tls_mode: Optional[str] = None
    blog_public_scheme: Optional[str] = None
    admin_public_scheme: Optional[str] = None
    blog_origin_tls: Optional[str] = None
    admin_origin_tls: Optional[str] = None
    blog_origin_port: Optional[int] = Field(default=None, ge=0, le=65535)
    admin_origin_port: Optional[int] = Field(default=None, ge=0, le=65535)
    email: Optional[str] = None


def _clean_host(value: str, label: str) -> str:
    host = (value or "").strip().lower().rstrip(".")
    if host and not HOST_RE.match(host):
        raise HTTPException(status_code=400, detail=f"{label}不是合法域名，例如 blog.example.com")
    return host


def _apply() -> dict:
    """调用 root 助手重写 Caddyfile。没有 sudo 权限时返回可读的提示。"""
    helper = Path(APPLY_CMD)
    if not helper.exists():
        return {"ok": False, "message": "尚未安装 kv-site-apply，请重新运行安装脚本"}
    if shutil.which("sudo") is None:
        return {"ok": False, "message": "服务器没有 sudo，请以 root 手动运行 kv-site-apply"}
    try:
        proc = subprocess.run(
            ["sudo", "-n", str(helper)],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "message": f"执行失败：{exc}"}
    message = (proc.stdout or proc.stderr or "").strip()[-800:]
    return {"ok": proc.returncode == 0, "message": message or "已执行"}


@router.get("/site")
def get_site() -> dict:
    cfg = settings.config()
    return {
        "blog_host": cfg.blog_host,
        "admin_host": cfg.admin_host,
        "app_port": cfg.app_port,
        "https": cfg.https,
        "tls_mode": cfg.tls_mode,
        "blog_public_scheme": cfg.blog_public_scheme,
        "admin_public_scheme": cfg.admin_public_scheme,
        "blog_origin_tls": cfg.blog_origin_tls,
        "admin_origin_tls": cfg.admin_origin_tls,
        "blog_origin_port": cfg.blog_origin_port,
        "admin_origin_port": cfg.admin_origin_port,
        "email": cfg.email,
        "blog_url": cfg.blog_url,
        "admin_url": cfg.admin_url,
        "public_dir": str(settings.SITE_PUBLIC_DIR),
    }


@router.get("/site/caddyfile")
def preview_caddyfile() -> dict:
    return {"text": caddy.render()}


@router.put("/site")
def update_site(body: SiteBody) -> dict:
    with _apply_lock:
        return _update_site(body)


def _update_site(body: SiteBody) -> dict:
    changes = {}
    if body.blog_host is not None:
        changes["blog_host"] = _clean_host(body.blog_host, "博客域名")
    if body.admin_host is not None:
        changes["admin_host"] = _clean_host(body.admin_host, "后台域名")
    if body.https is not None:
        changes["https"] = bool(body.https)
    if body.tls_mode is not None:
        if body.tls_mode not in ("auto", "internal", "off"):
            raise HTTPException(status_code=400, detail="TLS 模式只能是 auto / internal / off")
        changes["tls_mode"] = body.tls_mode
    for field in ("blog_public_scheme", "admin_public_scheme"):
        scheme = getattr(body, field)
        if scheme is not None:
            if scheme not in settings.PUBLIC_SCHEMES:
                raise HTTPException(status_code=400, detail="无效的公开访问协议")
            changes[field] = scheme
    for field in ("blog_origin_tls", "admin_origin_tls"):
        mode = getattr(body, field)
        if mode is not None:
            if mode not in settings.ORIGIN_TLS_MODES:
                raise HTTPException(status_code=400, detail="无效的源站 TLS 模式")
            changes[field] = mode
    for field in ("blog_origin_port", "admin_origin_port"):
        port = getattr(body, field)
        if port is not None:
            changes[field] = port
    if body.email is not None:
        email = body.email.strip()
        if email and not re.fullmatch(r"[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+", email):
            raise HTTPException(status_code=400, detail="邮箱格式不正确")
        changes["email"] = email[:120]

    # 先校验再落盘：只写一半配置会让后台把自己锁在门外。
    current = settings.config()
    blog_host = changes.get("blog_host", current.blog_host)
    admin_host = changes.get("admin_host", current.admin_host)
    if admin_host and admin_host == blog_host:
        raise HTTPException(status_code=400, detail="后台域名不能与博客域名相同")

    if not admin_host and "admin_origin_tls" in changes and changes["admin_origin_tls"] != "inherit":
        raise HTTPException(status_code=400, detail="独立配置后台回源前，请先设置后台域名")
    if not admin_host:
        if changes.get("admin_origin_port"):
            raise HTTPException(status_code=400, detail="配置后台回源端口前，请先设置后台域名")
        if changes.get("admin_public_scheme", "inherit") != "inherit":
            raise HTTPException(status_code=400, detail="独立设置后台访问协议前，请先设置后台域名")
        changes["admin_public_scheme"] = "inherit"
        changes["admin_origin_tls"] = "inherit"
        changes["admin_origin_port"] = 0
    if not blog_host and (
        changes.get("blog_origin_tls", current.blog_origin_tls) != "inherit"
        or changes.get("blog_origin_port", current.blog_origin_port)
        or changes.get("blog_public_scheme", current.blog_public_scheme) != "inherit"
    ):
        raise HTTPException(status_code=400, detail="独立配置博客回源前，请先设置博客域名")

    settings.save_config(**changes)
    applied = _apply()
    if applied["ok"]:
        hugo.build_async("site")
    else:
        settings.save_config(**current.as_dict())
    return {"config": get_site(), "apply": applied}


@router.post("/site/apply")
def apply_site() -> dict:
    with _apply_lock:
        return _apply()
