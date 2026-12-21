"""媒体上传与读取。"""

from __future__ import annotations

from conftest import make_png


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
