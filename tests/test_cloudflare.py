"""Cloudflare writes are checked locally and mocked in CI."""

from app import settings
from app.services import cloudflare

TOKEN = "test-only-token-00000000000000"


def _setup(admin_client, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    settings.save_config(
        blog_host="blog.example.com", admin_host="admin.example.com", https=True, tls_mode="auto"
    )

    async def verify(value):
        assert value == TOKEN
        return {"status": "active"}

    monkeypatch.setattr(cloudflare, "verify_token", verify)
    response = admin_client.put("/api/admin/cf/token", json={"token": TOKEN})
    assert response.status_code == 200
    assert TOKEN not in response.text
    path = tmp_path / "cloudflare-token"
    assert path.read_text() == TOKEN
    assert path.stat().st_mode & 0o777 == 0o600


def test_token_not_in_site_settings_and_can_be_removed(admin_client, monkeypatch, tmp_path):
    _setup(admin_client, monkeypatch, tmp_path)
    assert TOKEN not in admin_client.get("/api/admin/settings").text
    assert admin_client.delete("/api/admin/cf/token").json() == {"token_set": False, "token_masked": ""}
    assert not (tmp_path / "cloudflare-token").exists()


def test_same_zone_conflict_is_rejected_before_dns_writes(admin_client, monkeypatch, tmp_path):
    _setup(admin_client, monkeypatch, tmp_path)

    async def zones(_token):
        return [{"name": "example.com", "id": "zone"}]

    async def forbidden(*args):
        raise AssertionError("unexpected write")

    monkeypatch.setattr(cloudflare, "list_zones", zones)
    monkeypatch.setattr(cloudflare, "upsert_record", forbidden)
    response = admin_client.post(
        "/api/admin/cf/bind",
        json={
            "confirm_zone_settings": True,
            "hosts": [
                {"role": "blog", "target": "192.0.2.42", "ssl_mode": "full"},
                {"role": "admin", "target": "192.0.2.43", "ssl_mode": "strict"},
            ],
        },
    )
    assert response.status_code == 409


def test_dual_dns_targets_and_proxy_independent(admin_client, monkeypatch, tmp_path):
    _setup(admin_client, monkeypatch, tmp_path)
    writes = []

    async def request(method, path, token, *, params=None, json_body=None):
        assert token == TOKEN
        if method == "GET":
            if path == "/zones":
                return [{"id": "zone", "name": "example.com"}]
            return []
        writes.append((method, path, json_body))
        return json_body

    monkeypatch.setattr(cloudflare, "_request", request)
    response = admin_client.post(
        "/api/admin/cf/bind",
        json={
            "confirm_zone_settings": True,
            "hosts": [
                {"role": "blog", "target": "192.0.2.42", "ssl_mode": "strict"},
                {"role": "admin", "target": "2001:db8::43", "proxied": False, "ssl_mode": "off"},
            ],
        },
    )
    assert response.json()["ok"] is True
    assert [(method, data.get("type"), data.get("proxied")) for method, _, data in writes] == [
        ("POST", "A", True),
        ("POST", "AAAA", False),
        ("PATCH", None, None),
    ]
    assert writes[-1][2] == {"value": "strict"}
