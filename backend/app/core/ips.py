"""客户端 IP 处理：可信代理、脱敏、CIDR 解析与匹配。"""

from __future__ import annotations

import ipaddress
from typing import Iterable, Optional

from fastapi import Request

#: 允许把 X-Forwarded-For 当作真实来源的直连对端（本机 Caddy）。
TRUSTED_PEERS = {"127.0.0.1", "::1"}


def peer_ip(request: Request) -> str:
    return (request.client.host if request.client else "") or ""


def client_ip(request: Request) -> str:
    """还原访客 IP。

    只有直连对端是本机反代（Caddy）时才采信 ``X-Forwarded-For`` 的最后一跳；
    直接暴露在公网时一律使用 socket 对端地址，避免伪造头部绕过封禁。
    """
    peer = peer_ip(request)
    forwarded = request.headers.get("x-forwarded-for", "")
    if peer in TRUSTED_PEERS and forwarded:
        candidate = forwarded.split(",")[-1].strip()
        if candidate:
            return candidate
    real = request.headers.get("x-real-ip", "").strip()
    if peer in TRUSTED_PEERS and real:
        return real
    return peer


def parse_ip(text: str) -> Optional[ipaddress._BaseAddress]:
    try:
        return ipaddress.ip_address((text or "").strip())
    except ValueError:
        return None


def mask_ip(ip: str) -> str:
    """展示用脱敏：IPv4 只留前两段，IPv6 只留前两个 hextet。"""
    addr = parse_ip(ip)
    if addr is None:
        return "未知地址"
    if addr.version == 4:
        parts = str(addr).split(".")
        return f"{parts[0]}.{parts[1]}.*.*"
    parts = addr.exploded.split(":")
    return f"{parts[0]}:{parts[1]}:*:*:*:*:*:*"


def parse_cidr(text: str) -> Optional[str]:
    """把 ``1.2.3.4`` / ``1.2.3.0/24`` 规范化为 CIDR 字符串。"""
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        if "/" in raw:
            return str(ipaddress.ip_network(raw, strict=False))
        return str(
            ipaddress.ip_network(
                f"{ipaddress.ip_address(raw)}/32" if "." in raw else f"{ipaddress.ip_address(raw)}/128",
                strict=False,
            )
        )
    except ValueError:
        return None


def within(networks: Iterable[ipaddress._BaseNetwork], ip: str) -> bool:
    addr = parse_ip(ip)
    if addr is None:
        return False
    return any(addr in network for network in networks)


def compile_networks(rows: Iterable[tuple[str, Optional[str]]], now_iso: str) -> list:
    """把 bans 表（cidr, expires_at）编译成网络对象，跳过已过期行。"""
    networks = []
    for cidr, expires_at in rows:
        if expires_at and expires_at <= now_iso:
            continue
        try:
            networks.append(ipaddress.ip_network(cidr, strict=False))
        except ValueError:
            continue
    return networks


def is_private(ip: str) -> bool:
    addr = parse_ip(ip)
    return bool(addr and (addr.is_private or addr.is_loopback or addr.is_link_local))
