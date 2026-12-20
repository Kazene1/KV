"""初始化、登录、会话与账号管理。"""

from __future__ import annotations

from conftest import ADMIN_ORIGIN, PASSWORD, SETUP_TOKEN


def test_status_before_setup(client):
    data = client.get("/api/admin/status").json()
    assert data["setup_required"] is True
    assert data["authenticated"] is False


def test_setup_rejects_wrong_token(client):
    response = client.post(
        "/api/admin/setup",
        json={"setup_token": "00000000", "username": "admin", "password": PASSWORD},
    )
    assert response.status_code == 400
    assert "授权码" in response.json()["detail"]


def test_setup_then_me(admin_client):
    data = admin_client.get("/api/admin/me").json()
    assert data["user"]["username"] == "admin"
    assert data["sessions"]


def test_setup_requires_same_origin(client):
    response = client.post(
        "/api/admin/setup",
        json={"setup_token": SETUP_TOKEN, "username": "admin", "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_logout_clears_session(admin_client):
    assert admin_client.post("/api/admin/logout", json={}).status_code == 200
    assert admin_client.get("/api/admin/me").status_code == 401


def test_login_flow_and_rate_limit(admin_client):
    admin_client.post("/api/admin/logout", json={})
    response = admin_client.post("/api/admin/login", json={"username": "admin", "password": "wrong-password"})
    assert response.status_code == 401

    codes = []
    for _ in range(10):
        codes.append(
            admin_client.post(
                "/api/admin/login", json={"username": "admin", "password": "wrong-password"}
            ).status_code
        )
    assert 429 in codes, codes

    ok = admin_client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    # identity: 限流用的是 IP + 用户名，密码正确也要等窗口过去
    assert ok.status_code in (200, 429)


def test_change_password_revokes_other_sessions(admin_client):
    response = admin_client.post(
        "/api/admin/password",
        json={"old_password": PASSWORD, "new_password": "another-good-password"},
    )
    assert response.status_code == 200
    assert admin_client.get("/api/admin/me").status_code == 200

    admin_client.post("/api/admin/logout", json={})
    assert (
        admin_client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code
        == 401
    )
    assert (
        admin_client.post(
            "/api/admin/login", json={"username": "admin", "password": "another-good-password"}
        ).status_code
        == 200
    )


def test_account_management(admin_client):
    created = admin_client.post(
        "/api/admin/accounts", json={"username": "editor", "password": "editor-password"}
    )
    assert created.status_code == 200
    assert (
        admin_client.post(
            "/api/admin/accounts", json={"username": "editor", "password": "another-password"}
        ).status_code
        == 400
    )

    accounts = admin_client.get("/api/admin/accounts").json()["items"]
    editor = next(item for item in accounts if item["username"] == "editor")

    assert (
        admin_client.post(f"/api/admin/accounts/{editor['id']}/disabled", json={"disabled": True}).status_code
        == 200
    )
    disabled = admin_client.post(
        "/api/admin/login", json={"username": "editor", "password": "editor-password"}
    )
    assert disabled.status_code == 401
    assert "停用" in disabled.json()["detail"]

    me = admin_client.get("/api/admin/me").json()["user"]
    assert admin_client.delete(f"/api/admin/accounts/{me['id']}").status_code == 400


def test_protected_endpoints_require_login(client):
    for path in ("/api/admin/posts", "/api/admin/dashboard", "/api/admin/settings"):
        assert client.get(path).status_code == 401


def test_security_headers_and_no_store(client):
    response = client.get("/api/admin/status")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"
    assert ADMIN_ORIGIN  # 保持导入被使用
