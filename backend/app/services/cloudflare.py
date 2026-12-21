"""Cloudflare DNS, Zone settings and read-only origin diagnostics (adapted from blog-l-ui)."""

from __future__ import annotations

import ipaddress
from typing import Optional

CF_API = "https://api.cloudflare.com/client/v4"
SSL_MODES = ("off", "flexible", "full", "strict")


class CFError(Exception):
    def __init__(self, message: str, status_code: int = 0):
        super().__init__(message)
        self.status_code = status_code


def _http_client():
    # Existing deployments may have updated source before syncing dependencies.
    try:
        import httpx
    except ImportError as exc:
        raise CFError("缺少 Cloudflare 客户端依赖，请更新 KV 的 Python 依赖") from exc
    return httpx


async def _request(
    method: str, path: str, token: str, *, params=None, json_body=None, timeout: float = 15.0
) -> dict:
    if not token:
        raise CFError("还没有填写 Cloudflare API Token")
    httpx = _http_client()
    url = f"{CF_API}{path}"
    headers = {
        "Authorization": f"Bearer {token.strip()}",
        "Content-Type": "application/json",
        "User-Agent": "kv-cloudflare",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=8.0)) as client:
            resp = await client.request(method, url, headers=headers, params=params, json=json_body)
    except httpx.HTTPError as e:
        raise CFError("连不上 Cloudflare API") from e
    try:
        data = resp.json()
    except Exception as e:
        raise CFError(f"Cloudflare 返回了非 JSON 响应（HTTP {resp.status_code}）") from e
    if resp.status_code in (401, 403):
        raise CFError(
            "Token 无效或权限不足（需要 Zone:Read + DNS:Edit + Zone Settings:Edit）", resp.status_code
        )
    if not isinstance(data, dict):
        raise CFError(f"Cloudflare 返回了非预期格式（HTTP {resp.status_code}）", resp.status_code)
    if not data.get("success", False):
        errors = data.get("errors") or []
        msg = (
            "；".join(f"{e.get('code', '')} {e.get('message', '')}".strip() for e in errors)
            or f"HTTP {resp.status_code}"
        )
        raise CFError(f"Cloudflare 拒绝了请求：{msg.replace(token, '[已隐藏]')}", resp.status_code)
    return data.get("result")


async def verify_token(token: str) -> dict:
    result = await _request("GET", "/user/tokens/verify", token)
    return {"status": result.get("status", ""), "id": result.get("id", "")}


async def list_zones(token: str) -> list[dict]:
    zones: list[dict] = []
    for page in range(1, 6):
        result = await _request("GET", "/zones", token, params={"page": page, "per_page": 50})
        if not isinstance(result, list) or not result:
            break
        for z in result:
            zones.append(
                {
                    "id": z.get("id", ""),
                    "name": (z.get("name") or "").lower(),
                    "status": z.get("status", ""),
                    "paused": bool(z.get("paused")),
                }
            )
        if len(result) < 50:
            break
    zones.sort(key=lambda z: len(z["name"]), reverse=True)
    return zones


def match_zone(host: str, zones: list[dict]) -> Optional[dict]:
    host = (host or "").lower().strip(".")
    for zone in zones:
        name = zone.get("name") or ""
        if name and (host == name or host.endswith("." + name)):
            return zone
    return None


async def list_records(token: str, zone_id: str, name: str) -> list[dict]:
    result = await _request(
        "GET", f"/zones/{zone_id}/dns_records", token, params={"name": name, "per_page": 100}
    )
    out = []
    for r in result or []:
        if r.get("name", "").lower() != name:
            continue
        out.append(
            {
                "id": r.get("id", ""),
                "type": r.get("type", ""),
                "name": r.get("name", ""),
                "content": r.get("content", ""),
                "proxied": bool(r.get("proxied")),
                "ttl": r.get("ttl", 1),
            }
        )
    return out


def _record_payload(name: str, target: str, proxied: bool) -> dict:
    target = (target or "").strip().rstrip(".")
    if not target:
        raise CFError("目标地址不能为空")
    try:
        ip = ipaddress.ip_address(target)
    except ValueError:
        # 不是 IP 就当作 CNAME 目标
        return {"type": "CNAME", "name": name, "content": target, "proxied": bool(proxied), "ttl": 1}
    return {
        "type": "AAAA" if ip.version == 6 else "A",
        "name": name,
        "content": str(ip),
        "proxied": bool(proxied),
        "ttl": 1,
    }


async def upsert_record(token: str, zone_id: str, name: str, target: str, proxied: bool) -> dict:
    payload = _record_payload(name, target, proxied)
    existing = await list_records(token, zone_id, name)
    same = [r for r in existing if r["type"] in ("A", "AAAA", "CNAME")]
    if len(same) > 1:
        raise CFError("发现多条同名地址记录；请先在 Cloudflare 确认保留哪一条，KV 不会自动删除")
    if same:
        current = same[0]
        action = "unchanged"
        if (
            current["content"] != payload["content"]
            or current["type"] != payload["type"]
            or current["proxied"] != payload["proxied"]
        ):
            await _request("PUT", f"/zones/{zone_id}/dns_records/{current['id']}", token, json_body=payload)
            action = "updated"
        others = [r for r in same[1:]]
        return {"action": action, "record": payload, "extra_same_name": len(others)}
    await _request("POST", f"/zones/{zone_id}/dns_records", token, json_body=payload)
    return {"action": "created", "record": payload, "extra_same_name": 0}


async def zone_setting(token: str, zone_id: str, name: str) -> str:
    result = await _request("GET", f"/zones/{zone_id}/settings/{name}", token)
    return str((result or {}).get("value", ""))


async def set_zone_setting(token: str, zone_id: str, name: str, value: str) -> str:
    result = await _request("PATCH", f"/zones/{zone_id}/settings/{name}", token, json_body={"value": value})
    return str((result or {}).get("value", value))


async def origin_rules(token: str, zone_id: str) -> dict:
    """读取 Zone 的 Origin Rules（回源端口改写），读不到时返回 error 而不影响其它设置。"""
    try:
        result = await _request(
            "GET", f"/zones/{zone_id}/rulesets/phases/http_request_origin/entrypoint", token
        )
    except CFError as e:
        if getattr(e, "status_code", 0) == 404:
            return {"rules": [], "error": ""}
        return {"rules": [], "error": str(e)}
    rules = []
    for r in (result or {}).get("rules") or []:
        if r.get("enabled") is False:
            continue
        params = r.get("action_parameters") or {}
        origin = params.get("origin") or {}
        try:
            port = int(origin.get("port"))
        except (TypeError, ValueError):
            continue
        if not (1 <= port <= 65535):
            continue
        rules.append(
            {
                "id": r.get("id", ""),
                "expression": r.get("expression", ""),
                "description": r.get("description", ""),
                "port": port,
            }
        )
    return {"rules": rules, "error": ""}


async def detect_public_ip() -> str:
    """探测服务器公网出口 IP：先问 ipify，再退到 Cloudflare trace。"""
    try:
        httpx = _http_client()
    except CFError:
        return ""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(6.0, connect=4.0)) as client:
            r = await client.get("https://api.ipify.org")
        ip = (r.text or "").strip()
        ipaddress.ip_address(ip)
        return ip
    except Exception:
        pass
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(6.0, connect=4.0)) as client:
            r = await client.get("https://1.1.1.1/cdn-cgi/trace")
        for line in (r.text or "").splitlines():
            if line.startswith("ip="):
                ip = line[3:].strip()
                ipaddress.ip_address(ip)
                return ip
    except Exception:
        pass
    return ""


def mask(token: str) -> str:
    return f"••••{token[-4:]}" if token else ""


async def status(hosts: list[str], token: str) -> dict:
    """体检：Token 是否有效、每个域名落在哪个 Zone、现有 DNS 记录、SSL 模式、始终 HTTPS。"""
    out: dict = {
        "token_set": bool(token),
        "token_masked": mask(token),
        "token_ok": False,
        "token_status": "",
        "api_base": CF_API,
        "zones": [],
        "hosts": [],
        "error": "",
    }
    if not token:
        out["error"] = "还没有填写 Cloudflare API Token"
        return out
    try:
        info = await verify_token(token)
        out["token_ok"] = info.get("status") == "active"
        out["token_status"] = info.get("status", "")
        zones = await list_zones(token)
    except CFError as e:
        out["error"] = str(e)
        return out
    out["zones"] = zones
    zone_settings: dict[str, dict] = {}
    zone_origins: dict[str, dict] = {}
    for host in hosts:
        if not host:
            continue
        entry: dict = {
            "host": host,
            "zone": None,
            "records": [],
            "ok": False,
            "proxied": None,
            "record": None,
            "detail": "",
        }
        zone = match_zone(host, zones)
        if not zone:
            entry["detail"] = (
                "这个域名不在当前账号的任何 Zone 里（可以先在 Cloudflare 添加站点，或换一个有权限的 Token）"
            )
            out["hosts"].append(entry)
            continue
        entry["zone"] = {
            "id": zone["id"],
            "name": zone["name"],
            "status": zone["status"],
            "paused": zone.get("paused", False),
        }
        if zone["id"] not in zone_settings:
            try:
                zone_settings[zone["id"]] = {
                    "ssl": await zone_setting(token, zone["id"], "ssl"),
                    "always_use_https": await zone_setting(token, zone["id"], "always_use_https"),
                }
            except CFError as e:
                zone_settings[zone["id"]] = {"ssl": "", "always_use_https": "", "settings_error": str(e)}
        entry["zone"].update(zone_settings[zone["id"]])
        if zone["id"] not in zone_origins:
            zone_origins[zone["id"]] = await origin_rules(token, zone["id"])
        entry["zone"]["origin_rules"] = zone_origins[zone["id"]].get("rules", [])
        entry["zone"]["origin_rules_error"] = zone_origins[zone["id"]].get("error", "")
        try:
            entry["records"] = await list_records(token, zone["id"], host)
        except CFError as e:
            entry["detail"] = f"读取 DNS 记录失败：{e}"
            out["hosts"].append(entry)
            continue
        usable = [r for r in entry["records"] if r["type"] in ("A", "AAAA", "CNAME")]
        if entry["zone"].get("paused"):
            entry["detail"] = "Zone 处于「暂停」状态：Cloudflare 不会代理，DNS 只按普通解析走"
        elif entry["zone"].get("status") not in ("active", ""):
            entry["detail"] = f"Zone 状态是 {entry['zone'].get('status')}：还没激活，小黄云暂时不生效"
        elif not usable:
            entry["detail"] = "还没有解开这个子域名的记录"
        else:
            rec = usable[0]
            entry["ok"] = True
            entry["proxied"] = bool(rec["proxied"])
            entry["record"] = {
                "type": rec["type"],
                "content": rec["content"],
                "ttl": rec.get("ttl"),
                "proxied": bool(rec["proxied"]),
            }
            entry["detail"] = (
                f"{rec['type']} → {rec['content']}，小黄云{'已开' if rec['proxied'] else '没开'}"
            )
            if not rec["proxied"]:
                entry["detail"] += "（灰云：Cloudflare 只做 DNS，不走 CDN）"
        out["hosts"].append(entry)
    return out
