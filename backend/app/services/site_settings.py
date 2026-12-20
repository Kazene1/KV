"""站点设置：带类型和默认值的键值表，Hugo 配置与后台表单都从这里取值。"""

from __future__ import annotations

import json
import re
from typing import Any, Dict

from .. import clock, db
from .presentation import validate_friend_links

#: key -> (类型, 默认值)。类型决定后台保存时的校验方式。
FIELDS: Dict[str, tuple[type, Any]] = {
    "title": (str, "我的博客"),
    "subtitle": (str, ""),
    "description": (str, ""),
    "announcement": (str, ""),
    "friend_links": (list, []),
    "author": (str, "站长"),
    "email": (str, ""),
    "avatar_media_id": (int, 0),
    "lang": (str, "zh-CN"),
    "timezone": (str, "Asia/Shanghai"),
    "page_size": (int, 10),
    "footer_text": (str, ""),
    "icp": (str, ""),
    "social_links": (list, []),
    "comments_enabled": (bool, True),
    "comments_review": (bool, True),
    "comments_page_size": (int, 20),
    "visits_enabled": (bool, False),
    "visits_retention_days": (int, 90),
}

LANGUAGES = ("zh-CN", "zh-TW", "en", "ja")
_TIMEZONE_RE = re.compile(r"^[A-Za-z0-9_+\-/]{1,64}$")


def _coerce(key: str, value: Any) -> Any:
    kind, default = FIELDS[key]
    if kind is bool:
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "on"}
    if kind is int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
    if kind is list:
        if isinstance(value, list):
            return value
        try:
            parsed = json.loads(value or "[]")
            return parsed if isinstance(parsed, list) else default
        except ValueError:
            return default
    return str(value if value is not None else default)


def _validate(key: str, value: Any) -> Any:
    value = _coerce(key, value)
    if key in ("title", "author"):
        value = value.strip()[:80] or FIELDS[key][1]
    elif key == "subtitle":
        value = value.strip()[:120]
    elif key == "description":
        value = value.strip()[:300]
    elif key == "announcement":
        value = value.strip()[:500]
    elif key == "friend_links":
        value = validate_friend_links(value)
    elif key == "email":
        value = value.strip()[:120]
        if value and "@" not in value:
            raise ValueError("邮箱格式不正确")
    elif key == "lang":
        if value not in LANGUAGES:
            value = FIELDS[key][1]
    elif key == "timezone":
        if not _TIMEZONE_RE.match(value):
            value = FIELDS[key][1]
    elif key == "page_size":
        value = max(1, min(50, value))
    elif key == "comments_page_size":
        value = max(5, min(50, value))
    elif key == "visits_retention_days":
        value = max(7, min(730, value))
    elif key == "avatar_media_id":
        value = max(0, value)
    elif key == "footer_text":
        value = value.strip()[:200]
    elif key == "icp":
        value = value.strip()[:60]
    elif key == "social_links":
        cleaned = []
        for item in value[:8]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()[:30]
            url = str(item.get("url", "")).strip()[:200]
            if name and url.startswith(("https://", "http://")):
                cleaned.append({"name": name, "url": url})
        value = cleaned
    return value


def load() -> Dict[str, Any]:
    stored = {row["key"]: row["value"] for row in db.query("SELECT key, value FROM settings")}
    result: Dict[str, Any] = {}
    for key, (kind, default) in FIELDS.items():
        if key not in stored:
            result[key] = default
            continue
        raw = stored[key]
        if kind is list:
            try:
                result[key] = json.loads(raw)
            except ValueError:
                result[key] = default
        else:
            result[key] = _coerce(key, raw)
    return result


def save(values: Dict[str, Any]) -> Dict[str, Any]:
    """校验并保存；未知键忽略，返回保存后的完整设置。"""
    updates = {key: _validate(key, value) for key, value in values.items() if key in FIELDS}
    if updates:
        now = clock.iso_now()
        with db.transaction() as conn:
            for key, value in updates.items():
                stored = (
                    json.dumps(value, ensure_ascii=False)
                    if isinstance(value, list)
                    else ("1" if value is True else "0" if value is False else str(value))
                )
                conn.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    (key, stored, now),
                )
    return load()


def get(key: str) -> Any:
    return load().get(key, FIELDS.get(key, (str, ""))[1])
