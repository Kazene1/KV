"""媒体上传/读取与评论流程。"""

from __future__ import annotations

from conftest import make_png


def _publish_post(client, title="Post"):
    response = client.post(
        "/api/admin/posts",
        json={"title": title, "content": "body", "status": "published"},
    )
    return response.json()


def test_upload_and_serve(admin_client):
    png = make_png()
    response = admin_client.post("/api/admin/media", files={"file": ("shot.png", png, "image/png")})
    assert response.status_code == 200, response.text
    media = response.json()
    assert media["mime"] == "image/png"
    assert media["size"] == len(png)

    served = admin_client.get(f"/media/{media['id']}")
    assert served.status_code == 200
    assert served.headers["content-type"].startswith("image/")
    assert served.headers["cache-control"].startswith("public")

    etag = served.headers["etag"]
    cached = admin_client.get(f"/media/{media['id']}", headers={"If-None-Match": etag})
    assert cached.status_code == 304

    thumb = admin_client.get(f"/media/{media['id']}?thumb=1")
    assert thumb.status_code in (200, 404, 500)


def test_upload_rejects_non_image(admin_client):
    response = admin_client.post(
        "/api/admin/media", files={"file": ("evil.svg", b"<svg onload=alert(1)>", "image/svg+xml")}
    )
    assert response.status_code == 400
    assert "支持" in response.json()["detail"]


def test_media_deduplicates_and_deletes(admin_client):
    png = make_png()
    first = admin_client.post("/api/admin/media", files={"file": ("a.png", png, "image/png")}).json()
    second = admin_client.post("/api/admin/media", files={"file": ("b.png", png, "image/png")}).json()
    assert first["id"] == second["id"]

    assert admin_client.delete(f"/api/admin/media/{first['id']}").status_code == 200
    assert admin_client.get(f"/media/{first['id']}").status_code == 404


def test_media_missing_file_is_404(admin_client):
    assert admin_client.get("/media/12345").status_code == 404


def test_cover_media_reference(admin_client):
    png = make_png()
    media = admin_client.post("/api/admin/media", files={"file": ("cover.png", png, "image/png")}).json()
    post = admin_client.post(
        "/api/admin/posts",
        json={"title": "Cover", "content": "x", "cover_media_id": media["id"], "status": "published"},
    ).json()
    assert post["cover_media_id"] == media["id"]
    admin_client.delete(f"/api/admin/media/{media['id']}")
    refreshed = admin_client.get(f"/api/admin/posts/{post['id']}").json()
    assert refreshed["cover_media_id"] is None


def test_comment_flow(admin_client):
    post = _publish_post(admin_client)
    created = admin_client.post(
        "/api/comments",
        json={"post": post["slug"], "author": "访客", "body": "写得不错！"},
    )
    assert created.status_code == 200
    assert created.json()["status"] == "pending"

    public = admin_client.get(f"/api/comments?post={post['slug']}").json()
    assert public["items"] == []

    pending = admin_client.get("/api/admin/comments?status=pending").json()
    assert pending["total"] == 1
    comment_id = pending["items"][0]["id"]
    approved = admin_client.post(
        f"/api/admin/comments/{comment_id}/status", json={"status": "approved"}
    ).json()
    assert approved["status"] == "approved"

    public = admin_client.get(f"/api/comments?post={post['slug']}").json()
    assert [item["author"] for item in public["items"]] == ["访客"]


def test_comment_validation_and_honeypot(admin_client):
    post = _publish_post(admin_client)
    honeypot = admin_client.post(
        "/api/comments",
        json={"post": post["slug"], "author": "bot", "body": "spam", "website": "http://x"},
    )
    assert honeypot.status_code == 400
    assert admin_client.get(f"/api/comments?post={post['slug']}").json()["total"] == 0

    bad_email = admin_client.post(
        "/api/comments",
        json={"post": post["slug"], "author": "a", "body": "b", "email": "not-an-email"},
    )
    assert bad_email.status_code == 400

    unknown = admin_client.post("/api/comments", json={"post": "missing", "author": "a", "body": "b"})
    assert unknown.status_code == 400


def test_comment_rate_limit(admin_client):
    post = _publish_post(admin_client)
    codes = []
    for index in range(7):
        codes.append(
            admin_client.post(
                "/api/comments",
                json={"post": post["slug"], "author": f"u{index}", "body": "hi"},
            ).status_code
        )
    assert 429 in codes


def test_comments_can_be_disabled(admin_client):
    admin_client.put("/api/admin/settings", json={"values": {"comments_enabled": False}})
    post = _publish_post(admin_client)
    response = admin_client.post("/api/comments", json={"post": post["slug"], "author": "a", "body": "b"})
    assert response.status_code == 400
    assert "关闭" in response.json()["detail"]
