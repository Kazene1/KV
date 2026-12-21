"""Keep existing site identity in builds without exposing an editor."""

from .. import clock, db

_DEFAULTS = {"title": "我的博客", "subtitle": "", "description": "", "author": "站长"}
_LIMITS = {"title": 80, "subtitle": 120, "description": 300, "author": 80}


def load() -> dict[str, str]:
    stored = {row["key"]: row["value"] for row in db.query("SELECT key, value FROM settings")}
    return {key: stored.get(key, default) for key, default in _DEFAULTS.items()}


def save(values: dict[str, str]) -> None:
    """Set site identity for the local demo seed script."""
    with db.transaction() as conn:
        for key in _DEFAULTS.keys() & values.keys():
            text = values[key].strip()[: _LIMITS[key]] or _DEFAULTS[key]
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (key, text, clock.iso_now()),
            )
