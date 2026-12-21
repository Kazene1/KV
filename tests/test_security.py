"""主机隔离、封禁、请求体上限、路径穿越。"""

from __future__ import annotations

from conftest import ADMIN_HOST, BLOG_HOST


def test_admin_api_hidden_on_blog_host(admin_client):
    response = admin_client.get("/api/admin/me", headers={"Host": BLOG_HOST})
    assert response.status_code == 404


def test_public_api_available_on_blog_host(admin_client):
    response = admin_client.get("/api/health", headers={"Host": BLOG_HOST})
    assert response.status_code == 200


def test_banned_ip_is_blocked(admin_client):
    admin_client.post("/api/admin/bans", json={"cidr": "203.0.113.0/24", "reason": "test"})
    response = admin_client.get("/api/health", headers={"X-Forwarded-For": "203.0.113.9"})
    assert response.status_code == 403
    assert "封禁" in response.text

    bans = admin_client.get("/api/admin/bans").json()["items"]
    admin_client.delete(f"/api/admin/bans/{bans[0]['id']}")
    assert admin_client.get("/api/health", headers={"X-Forwarded-For": "203.0.113.9"}).status_code == 200


def test_invalid_ban_is_rejected(admin_client):
    assert admin_client.post("/api/admin/bans", json={"cidr": "not-an-ip"}).status_code == 400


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


def test_visit_beacon_and_dashboard(admin_client):
    post = admin_client.post(
        "/api/admin/posts", json={"title": "Visited", "content": "x", "status": "published"}
    ).json()
    path = f"/posts/{post['slug']}/"
    assert admin_client.post("/api/visit", json={"path": path}).status_code == 204
    assert admin_client.get("/api/admin/visits").json()["total"] == 0
    assert (
        admin_client.put("/api/admin/settings", json={"values": {"visits_enabled": True}}).status_code == 200
    )

    for headers in ({"Sec-GPC": "1"}, {"DNT": "1"}):
        assert admin_client.post("/api/visit", json={"path": path}, headers=headers).status_code == 204
    for ignored in ("/admin/", "/api/health", "//example.com/", "https://example.com/"):
        assert admin_client.post("/api/visit", json={"path": ignored}).status_code == 204
    assert admin_client.get("/api/admin/visits").json()["total"] == 0

    response = admin_client.post("/api/visit", json={"path": f"{path}?secret=never-store#hash"})
    assert response.status_code == 204
    assert admin_client.post("/api/visit", json={"path": path}).status_code == 204

    dashboard = admin_client.get("/api/admin/dashboard").json()
    assert dashboard["visits"]["today"] >= 1
    assert any(path["path"].startswith("/posts/") for path in dashboard["visits"]["top_paths"])

    visits = admin_client.get("/api/admin/visits").json()
    assert visits["total"] == 1
    assert visits["items"][0]["path"] == path
    assert visits["items"][0]["ip_mask"].count("*") == 2


def test_admin_redirect_keeps_public_scheme_and_shell_is_not_cacheable(admin_client):
    response = admin_client.get("http://admin.example.com/admin", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/admin/"
    for path in ("/", "/admin/", "/assets/js/app.js"):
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
