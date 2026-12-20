"""Validation and publication rules for blog presentation settings."""

from __future__ import annotations

from urllib.parse import urlsplit

MAX_FRIEND_LINKS = 50


def validate_friend_links(items: list) -> list[dict]:
    """Accept ordered plain-text link records; never fetch third-party URLs."""
    if len(items) > MAX_FRIEND_LINKS:
        raise ValueError(f"最多允许 {MAX_FRIEND_LINKS} 条友链")
    result = []
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"第 {index} 条友链格式不正确")
        name = str(item.get("name") or "").strip()
        url = str(item.get("url") or "").strip()
        description = str(item.get("description") or "").strip()
        enabled = item.get("enabled", True)
        if not name or len(name) > 80 or len(description) > 200 or not isinstance(enabled, bool):
            raise ValueError(f"第 {index} 条友链的名称、说明或启用状态不正确")
        if not _valid_web_url(url):
            raise ValueError(f"第 {index} 条友链需要有效的 HTTP 或 HTTPS 链接")
        result.append(dict(name=name, url=url, description=description, enabled=enabled))
    return result


def _valid_web_url(url: str) -> bool:
    if len(url) > 500 or any(char.isspace() or ord(char) < 32 or char == "\\" for char in url):
        return False
    try:
        target = urlsplit(url)
        return target.scheme in ("http", "https") and bool(target.hostname) and target.username is None
    except ValueError:
        return False
