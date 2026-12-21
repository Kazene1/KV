"""Old announcement and blogroll settings must not leak into new builds."""

import json

import pytest

from app import db
from app.services import hugo


def _store(key, value):
    db.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, '')", (key, json.dumps(value)))


def test_presentation_settings_are_no_longer_editable(admin_client):
    _store("announcement", "legacy announcement")
    _store("friend_links", [{"name": "old link"}])
    values = admin_client.get("/api/admin/settings").json()["values"]
    assert not {"announcement", "friend_links"} & values.keys()
    for key, value in {"announcement": "new", "friend_links": []}.items():
        response = admin_client.put("/api/admin/settings", json={"values": {key: value}})
        assert response.status_code == 400
    assert (
        "legacy announcement"
        in db.query_one("SELECT value FROM settings WHERE key = 'announcement'")["value"]
    )


@pytest.mark.skipif(hugo.find_hugo() is None, reason="未安装 Hugo")
def test_build_removes_legacy_blogroll_and_announcement(admin_client):
    _store("announcement", "legacy announcement")
    _store("friend_links", [{"name": "old link", "url": "https://old.example.com/", "enabled": True}])
    legacy_source = hugo.CONTENT_DIR / "kv-friend-links.md"
    legacy_source.write_text("---\ntitle: Old links\nurl: /community/links/\n---\nold link\n")
    public = hugo.SITE_DIR / "public"
    legacy_output = public / "community/links/index.html"
    legacy_output.parent.mkdir(parents=True, exist_ok=True)
    legacy_output.write_text("old link")

    assert hugo.build("test-retired-blogroll", wait=True)["ok"]
    assert not legacy_source.exists()
    assert not legacy_output.exists()
    index = (public / "index.html").read_text()
    assert "legacy announcement" not in index
    assert "/community/links/" not in index
