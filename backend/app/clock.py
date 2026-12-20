"""UTC 时间助手：数据库里统一存 ``YYYY-MM-DDTHH:MM:SS``（不带时区）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utcnow().strftime("%Y-%m-%dT%H:%M:%S")


def iso_in(*, days: int = 0, hours: int = 0, minutes: int = 0) -> str:
    delta = timedelta(days=days, hours=hours, minutes=minutes)
    return (utcnow() + delta).strftime("%Y-%m-%dT%H:%M:%S")


def today() -> str:
    return utcnow().strftime("%Y-%m-%d")


def parse_iso(value: str) -> datetime:
    """解析数据库里的时间串；坏值回退到「现在」。"""
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return utcnow()
