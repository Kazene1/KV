"""文章 / 页面 CRUD、标签、slug 与状态。"""

from __future__ import annotations


def _create(client, **overrides):
    payload = {
        "title": "Hello World",
        "content": "# 标题\n\n正文",
        "status": "draft",
        "tags": ["Python", "hugo"],
        "category": "随笔",
    }
    payload.update(overrides)
    return client.post("/api/admin/posts", json=payload)


def test_create_and_get(admin_client):
    response = _create(admin_client)
    assert response.status_code == 200, response.text
    post = response.json()
    assert post["slug"] == "hello-world"
    assert sorted(post["tags"]) == ["Python", "hugo"]
    assert post["status"] == "draft"

    fetched = admin_client.get(f"/api/admin/posts/{post['id']}").json()
    assert fetched["content"] == "# 标题\n\n正文"


def test_slug_conflicts_and_custom_slug(admin_client):
    assert _create(admin_client).json()["slug"] == "hello-world"
    assert _create(admin_client).json()["slug"] == "hello-world-2"
    custom = _create(admin_client, title="别的", slug="custom-slug")
    assert custom.json()["slug"] == "custom-slug"
    bad = _create(admin_client, title="坏 slug", slug="Bad Slug!")
    assert bad.status_code == 400


def test_validation(admin_client):
    assert _create(admin_client, title="   ").status_code == 400
    assert _create(admin_client, title="ok", kind="weird").status_code == 400
    assert _create(admin_client, title="ok", tags="not-a-list").status_code == 422
    assert _create(admin_client, title="ok", cover_media_id=999).status_code == 400


def test_update_publish_and_pin(admin_client):
    post = _create(admin_client).json()
    updated = admin_client.put(
        f"/api/admin/posts/{post['id']}",
        json={"title": "New Title", "tags": ["only"], "pinned": True},
    ).json()
    assert updated["title"] == "New Title"
    assert updated["tags"] == ["only"]
    assert updated["pinned"] is True

    published = admin_client.post(
        f"/api/admin/posts/{post['id']}/status", json={"status": "published"}
    ).json()
    assert published["status"] == "published"
    assert published["published_at"]

    draft = admin_client.post(f"/api/admin/posts/{post['id']}/status", json={"status": "draft"}).json()
    assert draft["status"] == "draft"
    assert draft["published_at"] is None


def test_list_filters_and_tags(admin_client):
    _create(admin_client, title="One", tags=["a"])
    _create(admin_client, title="Two", tags=["b"], status="published")
    _create(admin_client, title="Page", kind="page", status="published", tags=[])

    assert admin_client.get("/api/admin/posts").json()["total"] == 3
    assert admin_client.get("/api/admin/posts?kind=page").json()["total"] == 1
    assert admin_client.get("/api/admin/posts?status=published").json()["total"] == 2
    assert admin_client.get("/api/admin/posts?q=Two").json()["total"] == 1
    assert admin_client.get("/api/admin/posts?tag=a").json()["total"] == 1

    tags = {item["name"]: item["count"] for item in admin_client.get("/api/admin/tags").json()["items"]}
    assert tags == {"a": 1, "b": 1}


def test_delete(admin_client):
    post = _create(admin_client).json()
    assert admin_client.delete(f"/api/admin/posts/{post['id']}").status_code == 200
    assert admin_client.get(f"/api/admin/posts/{post['id']}").status_code == 404


def test_mutations_require_same_origin(admin_client):
    response = admin_client.post(
        "/api/admin/posts",
        json={"title": "CSRF"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
