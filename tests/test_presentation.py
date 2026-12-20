"""Back-office publication must update output, not just save settings."""

import pytest

from app.services import hugo


@pytest.mark.skipif(hugo.find_hugo() is None, reason="未安装 Hugo")
def test_announcement_and_ordered_friends_go_live_and_can_be_removed(admin_client, monkeypatch):
    requested = []
    monkeypatch.setattr(hugo, "build_async", requested.append)
    values = {
        "announcement": "第一行\n<b>只显示为文字</b>",
        "visits_enabled": True,
        "friend_links": [
            {
                "name": "Second",
                "url": "https://second.example/",
                "description": "这里是简介",
                "enabled": True,
            },
            {"name": "Hidden", "url": "https://hidden.example/", "enabled": False},
            {"name": "First", "url": "https://first.example/", "enabled": True},
        ],
    }
    response = admin_client.put("/api/admin/settings", json={"values": values})
    assert response.status_code == 200, response.text
    assert requested == ["settings"]
    assert hugo.build("integration-test", wait=True)["ok"]
    public = hugo.SITE_DIR / "public"
    index = (public / "index.html").read_text()
    assert "第一行" in index
    assert "&lt;b>只显示为文字&lt;/b>" in index
    assert "assets/kv/beacon.js" in index
    assert "/community/links/" in index
    friends_path = public / "community/links/index.html"
    friends = friends_path.read_text()
    assert "Hidden" not in friends
    assert friends.index("Second") < friends.index("First")
    assert "这里是简介" in friends
    assert "https://second.example/" in friends

    assert (
        admin_client.put(
            "/api/admin/settings",
            json={"values": {"announcement": "", "friend_links": [], "visits_enabled": False}},
        ).status_code
        == 200
    )
    assert hugo.build("integration-test", wait=True)["ok"]
    index = (public / "index.html").read_text()
    assert "第一行" not in index
    assert "assets/kv/beacon.js" not in index
    assert "/community/links/" not in index
    assert not friends_path.exists()


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://", "https://name:secret@example.com/"])
def test_unsafe_friend_links_do_not_replace_saved_settings(admin_client, url):
    response = admin_client.put(
        "/api/admin/settings", json={"values": {"friend_links": [{"name": "invalid", "url": url}]}}
    )
    assert response.status_code == 400
    assert admin_client.get("/api/admin/settings").json()["values"]["friend_links"] == []
