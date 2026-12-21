"""Cloudflare management for the configured blog and admin domains only."""

import ipaddress
import os
import re
import tempfile
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, SecretStr

from ... import settings
from ...deploy.caddy import origin_config
from ...services import cloudflare as cf
from .site import _clean_host

router = APIRouter(prefix="/cf", tags=["admin-cloudflare"])
Role = Literal["blog", "admin"]


def _hosts():
    cfg = settings.config()
    return {role: host for role, host in (("blog", cfg.blog_host), ("admin", cfg.admin_host)) if host}


def _token_path():
    return settings.DATA_DIR / "cloudflare-token"


def _token():
    try:
        return _token_path().read_text().strip()
    except FileNotFoundError:
        return ""


class TokenBody(BaseModel):
    token: SecretStr


class Binding(BaseModel):
    role: Role
    target: str = Field(max_length=253)
    proxied: bool = True
    ssl_mode: Literal["", "off", "flexible", "full", "strict"] = ""
    always_https: bool | None = None


class BindBody(BaseModel):
    hosts: list[Binding] = Field(min_length=1, max_length=2)
    confirm_zone_settings: bool = False


@router.get("/token")
def token_info():
    token = _token()
    return {"token_set": bool(token), "token_masked": cf.mask(token)}


@router.put("/token")
async def save_token(body: TokenBody):
    token = body.token.get_secret_value().strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,200}", token):
        raise HTTPException(400, "Cloudflare Token 格式不正确")
    try:
        verified = await cf.verify_token(token)
    except cf.CFError:
        raise HTTPException(400, "Token 校验失败，请检查权限和网络") from None
    if verified.get("status") != "active":
        raise HTTPException(400, "Cloudflare Token 未激活")
    with tempfile.NamedTemporaryFile(mode="w", dir=settings.DATA_DIR, delete=False) as tmp:
        path = settings.DATA_DIR / os.path.basename(tmp.name)
        try:
            tmp.write(token)
            tmp.close()
            path.replace(_token_path())
        finally:
            path.unlink(missing_ok=True)
    return token_info()


@router.delete("/token")
def delete_token():
    _token_path().unlink(missing_ok=True)
    return token_info()


@router.get("/ip")
async def public_ip():
    ip = await cf.detect_public_ip()
    return {"ok": bool(ip), "ip": ip}


@router.get("/status")
async def status(key: Role | None = None):
    hosts = _hosts()
    return await cf.status([host for role, host in hosts.items() if key is None or role == key], _token())


@router.post("/bind")
async def bind(body: BindBody):
    token = _token()
    if not token:
        raise HTTPException(400, "请先保存 Cloudflare Token")
    configured = _hosts()
    roles = [item.role for item in body.hosts]
    if len(set(roles)) != len(roles) or any(role not in configured for role in roles):
        raise HTTPException(400, "只能绑定已配置的博客与后台域名，每个域名只能提交一次")
    plans = []
    zone_changes: dict[str, dict[str, str]] = {}
    try:
        zones = await cf.list_zones(token)
        for item in body.hosts:
            host = configured[item.role]
            target = item.target.strip().lower().rstrip(".")
            try:
                ipaddress.ip_address(target)
                if "%" in target:
                    raise HTTPException(400, "IP 不能包含接口标识")
            except ValueError:
                target = _clean_host(target, "CNAME 目标")
            if not target or target == host:
                raise HTTPException(400, "回源目标不能为空，也不能指向自身")
            zone = cf.match_zone(host, zones)
            if not zone:
                raise HTTPException(400, f"找不到 {host} 所属的 Cloudflare Zone")
            zone_id = zone["id"]
            plans.append((item, host, zone_id, target))
            if not item.proxied:
                continue
            https, origin_mode = origin_config(settings.config(), item.role)
            if (
                (item.ssl_mode == "flexible" and https)
                or (item.ssl_mode in ("full", "strict") and not https)
                or (item.ssl_mode == "strict" and origin_mode == "internal")
            ):
                raise HTTPException(400, f"{host} 的 Cloudflare SSL 模式与 Caddy 回源配置不匹配")
            values = {"ssl": item.ssl_mode}
            if item.always_https is not None:
                values["always_use_https"] = "on" if item.always_https else "off"
            for key, value in values.items():
                if not value:
                    continue
                if not body.confirm_zone_settings:
                    raise HTTPException(400, "请显式确认修改 Zone 全局设置")
                bucket = zone_changes.setdefault(zone_id, {})
                if key in bucket and bucket[key] != value:
                    raise HTTPException(409, f"同一个 Zone（{zone['name']}）不能设置两个不同的 {key} 值")
                bucket[key] = value
    except cf.CFError as exc:
        raise HTTPException(502, str(exc)) from exc

    results = []
    for item, host, zone_id, target in plans:
        try:
            result = await cf.upsert_record(token, zone_id, host, target, item.proxied)
            results.append({"host": host, "ok": True, **result})
        except cf.CFError as exc:
            results.append({"host": host, "ok": False, "error": str(exc)})
    applied = []
    if all(result["ok"] for result in results):
        for zone_id, values in zone_changes.items():
            for key, value in values.items():
                try:
                    applied.append(
                        {
                            "zone": zone_id,
                            "key": key,
                            "value": await cf.set_zone_setting(token, zone_id, key, value),
                            "ok": True,
                        }
                    )
                except cf.CFError as exc:
                    applied.append({"zone": zone_id, "key": key, "error": str(exc), "ok": False})
    return {"ok": all(result["ok"] for result in results + applied), "hosts": results, "zones": applied}
