"""主机隔离、请求体上限、路径穿越。"""

from __future__ import annotations

from conftest import ADMIN_HOST, BLOG_HOST


def test_admin_api_hidden_on_blog_host(admin_client):
    response = admin_client.get("/api/admin/me", headers={"Host": BLOG_HOST})
    assert response.status_code == 404


def test_public_api_available_on_blog_host(admin_client):
    response = admin_client.get("/api/health", headers={"Host": BLOG_HOST})
    assert response.status_code == 200


def test_body_limit(admin_client):
    response = admin_client.post(
        "/api/admin/posts",
        content=b"{}",
        headers={"Content-Length": str(64 * 1024 * 1024), "Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_unknown_route_404(admin_client):
    assert admin_client.get("/api/nope").status_code == 404


def test_admin_host_mismatch_on_public_path_is_fine(admin_client):
    # 后台域名下访问公开接口是允许的（评论组件、打点都在同域）。
    assert admin_client.get("/api/health", headers={"Host": ADMIN_HOST}).status_code == 200


def test_admin_redirect_keeps_public_scheme_and_shell_is_not_cacheable(admin_client):
    response = admin_client.get("http://admin.example.com/admin", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/admin/"
    for path in ("/", "/admin/", "/assets/react/admin.js"):
        response = admin_client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
    assert admin_client.get("/admin", headers={"Host": BLOG_HOST}).status_code == 404


def test_shared_domain_serves_admin_and_admin_api(admin_client):
    from app import settings
    from app.deploy import caddy

    settings.save_config(admin_host="")
    assert admin_client.get("/admin/", headers={"Host": BLOG_HOST}).status_code == 200
    assert admin_client.get("/api/admin/me", headers={"Host": BLOG_HOST}).status_code == 200
    assert admin_client.get("/api/admin/site").json()["admin_url"] == f"https://{BLOG_HOST}/admin/"
    assert "@admin path /admin /admin/* /api/* /media/*" in caddy.render()


def test_comment_routes_are_removed(admin_client):
    for path in ("/api/comments", "/api/admin/comments"):
        assert admin_client.get(path).status_code == 404
        assert admin_client.post(path, json={}).status_code in (404, 405)
    assert "comments" not in admin_client.get("/api/admin/dashboard").json()


def test_backup_routes_are_removed(admin_client):
    for endpoint in ("export", "database", "before-replace"):
        assert admin_client.get(f"/api/admin/backup/{endpoint}").status_code == 404
    assert admin_client.post("/api/admin/backup/import", json={}).status_code in (404, 405)


def test_retired_site_and_tracking_endpoints_are_not_available(admin_client):
    for path in (
        "/api/admin/settings",
        "/api/admin/site/build/status",
        "/api/admin/cf/status",
        "/api/admin/visits",
        "/api/admin/bans",
    ):
        assert admin_client.get(path).status_code == 404
    for path in ("/api/visit", "/api/admin/bans", "/api/admin/site/build"):
        assert admin_client.post(path, json={}).status_code in (404, 405)
    assert "visits" not in admin_client.get("/api/admin/dashboard").json()
