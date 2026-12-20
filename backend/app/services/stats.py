"""访客统计与 IP 封禁。

前台是静态站点，页面浏览由 ``/assets/kv/beacon.js`` 打点上报，
``POST /api/visit`` 落到 ``visits`` 表（IP 同时存明文与脱敏两份，方便随时隐藏）。
"""

from __future__ import annotations

import threading
import time
from datetime import timedelta
from typing import Any, Dict, Optional

from .. import clock, db
from ..core import ips, limits
from . import site_settings

BAN_CACHE_SECONDS = 30
_ban_lock = threading.Lock()
_ban_cache: Dict[str, Any] = {"at": 0.0, "networks": []}


# ---------------------------------------------------------------- visits
def record_visit(path: str, ip: str, ua: str) -> bool:
    """记录一次页面浏览；同一 IP + 路径 30 秒内只记一次。"""
    if not path or ips.is_private(ip):
        return False
    allowed, _ = limits.window.hit(f"visit:{ip}:{path}", limit=1, window_seconds=30)
    if not allowed:
        return False
    db.execute(
        "INSERT INTO visits (ts, day, ip, ip_mask, path, status, ua) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (clock.iso_now(), clock.today(), ip[:64], ips.mask_ip(ip), path[:300], 200, ua[:200]),
    )
    return True


def prune_visits() -> int:
    keep = int(site_settings.get("visits_retention_days") or 90)
    cutoff = clock.iso_in(days=-keep)
    cur = db.connect().execute("DELETE FROM visits WHERE ts < ?", (cutoff,))
    db.connect().commit()
    return cur.rowcount


def visit_days(days: int = 14) -> list[dict]:
    start = clock.iso_in(days=-(days - 1))[:10]
    rows = db.query(
        "SELECT day, COUNT(*) AS views, COUNT(DISTINCT ip) AS visitors FROM visits"
        " WHERE day >= ? GROUP BY day ORDER BY day",
        (start,),
    )
    by_day = {row["day"]: row for row in rows}
    series = []
    for offset in range(days - 1, -1, -1):
        day = (clock.utcnow() - timedelta(days=offset)).strftime("%Y-%m-%d")
        row = by_day.get(day)
        series.append(
            {
                "day": day,
                "views": int(row["views"]) if row else 0,
                "visitors": int(row["visitors"]) if row else 0,
            }
        )
    return series


def top_paths(days: int = 14, limit: int = 8) -> list[dict]:
    start = clock.iso_in(days=-days)
    return [
        {"path": row["path"], "views": int(row["views"])}
        for row in db.query(
            "SELECT path, COUNT(*) AS views FROM visits WHERE ts >= ?"
            " GROUP BY path ORDER BY views DESC LIMIT ?",
            (start, limit),
        )
    ]


def list_visits(*, day: str = "", query: str = "", page: int = 1, page_size: int = 30) -> dict:
    where, params = [], []
    if day:
        where.append("day = ?")
        params.append(day[:10])
    if query.strip():
        needle = f"%{query.strip()[:80]}%"
        where.append("(ip LIKE ? OR path LIKE ? OR ua LIKE ?)")
        params.extend([needle, needle, needle])
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    total = int(db.query_one(f"SELECT COUNT(*) AS n FROM visits {clause}", params)["n"])
    page_size = max(1, min(100, page_size))
    pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, pages))
    rows = db.query(
        f"SELECT * FROM visits {clause} ORDER BY id DESC LIMIT ? OFFSET ?",
        [*params, page_size, (page - 1) * page_size],
    )
    return {
        "items": [
            {
                "id": row["id"],
                "ts": row["ts"],
                "ip_mask": row["ip_mask"],
                "path": row["path"],
                "ua": row["ua"],
            }
            for row in rows
        ],
        "total": total,
        "page": page,
        "pages": pages,
        "page_size": page_size,
    }


# ---------------------------------------------------------------- bans
def _refresh_bans() -> list:
    rows = db.query("SELECT cidr, expires_at FROM bans")
    networks = ips.compile_networks(((row["cidr"], row["expires_at"]) for row in rows), clock.iso_now())
    with _ban_lock:
        _ban_cache["at"] = time.monotonic()
        _ban_cache["networks"] = networks
    return networks


def ban_networks() -> list:
    with _ban_lock:
        fresh = time.monotonic() - float(_ban_cache["at"]) < BAN_CACHE_SECONDS
        networks = _ban_cache["networks"]
    return networks if fresh else _refresh_bans()


def is_banned(ip: str) -> bool:
    return ips.within(ban_networks(), ip)


def invalidate_bans() -> None:
    with _ban_lock:
        _ban_cache["at"] = 0.0


def list_bans() -> list[dict]:
    return [dict(row) for row in db.query("SELECT * FROM bans ORDER BY id DESC")]


def add_ban(raw: str, reason: str = "", expires_at: Optional[str] = None) -> dict:
    cidr = ips.parse_cidr(raw)
    if cidr is None:
        raise ValueError("请输入合法的 IP 或 CIDR")
    db.execute(
        "INSERT INTO bans (cidr, reason, created_at, expires_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT(cidr) DO UPDATE SET reason = excluded.reason, expires_at = excluded.expires_at",
        (cidr, reason.strip()[:120], clock.iso_now(), expires_at or None),
    )
    invalidate_bans()
    return {"cidr": cidr, "reason": reason, "expires_at": expires_at}


def delete_ban(ban_id: int) -> None:
    db.execute("DELETE FROM bans WHERE id = ?", (ban_id,))
    invalidate_bans()


# ---------------------------------------------------------------- dashboard
def dashboard() -> Dict[str, Any]:
    from . import comments, media, posts

    today = clock.today()
    today_row = db.query_one(
        "SELECT COUNT(*) AS views, COUNT(DISTINCT ip) AS visitors FROM visits WHERE day = ?", (today,)
    )
    week_row = db.query_one(
        "SELECT COUNT(*) AS views, COUNT(DISTINCT ip) AS visitors FROM visits WHERE ts >= ?",
        (clock.iso_in(days=-7),),
    )
    authed_rows = db.query("SELECT COUNT(*) AS n FROM sessions WHERE expires_at > ?", (clock.iso_now(),))
    return {
        "posts": posts.counts(),
        "comments": comments.counts(),
        "media": media.usage(),
        "visits": {
            "today": int(today_row["views"] or 0),
            "today_visitors": int(today_row["visitors"] or 0),
            "week": int(week_row["views"] or 0),
            "week_visitors": int(week_row["visitors"] or 0),
            "series": visit_days(14),
            "top_paths": top_paths(14, 6),
        },
        "sessions": int(authed_rows[0]["n"]),
        "recent_comments": comments.recent(5),
        "recent_logins": [
            dict(row)
            for row in db.query("SELECT ts, username, ip, ok FROM login_log ORDER BY id DESC LIMIT 5")
        ],
    }
