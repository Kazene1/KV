"""备份导入导出、站点设置与 Hugo 生成/构建。"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from app.services import hugo


def _seed(admin_client):
    admin_client.post(
        "/api/admin/posts",
        json={"title": "Alpha", "content": "alpha body", "status": "published", "tags": ["x"]},
    )
    admin_client.post(
        "/api/admin/posts",
        json={"title": "Beta", "content": "beta body", "status": "draft"},
    )


def test_export_import_roundtrip(admin_client):
    _seed(admin_client)
    exported = admin_client.get("/api/admin/backup/export").json()
    assert exported["format"] == "kv-backup"
    assert len(exported["posts"]) == 2

    imported = admin_client.post(
        "/api/admin/backup/import?mode=replace",
        files={"file": ("backup.json", json.dumps(exported), "application/json")},
    )
    assert imported.status_code == 200, imported.text
    assert imported.json()["posts"] == 2
    posts = admin_client.get("/api/admin/posts").json()
    assert posts["total"] == 2


def test_import_rejects_bad_payload(admin_client):
    response = admin_client.post(
        "/api/admin/backup/import",
        files={"file": ("bad.json", b'{"format":"other"}', "application/json")},
    )
    assert response.status_code == 400

    response = admin_client.post(
        "/api/admin/backup/import",
        files={"file": ("bad.json", b"not json", "application/json")},
    )
    assert response.status_code == 400


def test_database_snapshot_download(admin_client):
    response = admin_client.get("/api/admin/backup/database")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert len(response.content) > 1000


def test_settings_update_and_validation(admin_client):
    response = admin_client.put(
        "/api/admin/settings",
        json={
            "values": {
                "title": "新标题",
                "lang": "en",
                "page_size": 99,
                "social_links": [
                    {"name": "GitHub", "url": "https://github.com/x"},
                    {"name": "bad", "url": "javascript:alert(1)"},
                ],
            }
        },
    )
    assert response.status_code == 200
    values = response.json()["values"]
    assert values["page_size"] == 50
    assert values["social_links"] == [{"name": "GitHub", "url": "https://github.com/x"}]

    assert admin_client.put("/api/admin/settings", json={"values": {"unknown_key": 1}}).status_code == 400


def test_site_config_validation(admin_client):
    assert admin_client.put("/api/admin/site", json={"blog_host": "bad host"}).status_code == 400
    assert (
        admin_client.put(
            "/api/admin/site", json={"blog_host": "blog.example.com", "admin_host": "blog.example.com"}
        ).status_code
        == 400
    )


def test_caddyfile_contains_static_and_api(admin_client):
    text = admin_client.get("/api/admin/site/caddyfile").json()["text"]
    assert "blog.example.com" in text
    assert "admin.example.com" in text
    assert "reverse_proxy 127.0.0.1:8080" in text
    assert "file_server" in text
    assert "Content-Security-Policy" in text


def test_generate_writes_expected_files(admin_client):
    admin_client.post(
        "/api/admin/posts",
        json={
            "title": "中文标题",
            "content": "正文",
            "status": "published",
            "category": "随笔",
            "tags": ["标签"],
        },
    )
    admin_client.post(
        "/api/admin/posts",
        json={"title": "About", "kind": "page", "content": "关于我", "status": "published"},
    )
    stats = hugo.generate()
    assert stats == {"posts": 1, "pages": 1, "config": str(hugo.CONFIG_FILE)}

    post_file = hugo.POSTS_DIR / "中文标题.md"
    assert post_file.exists()
    text = post_file.read_text(encoding="utf-8")
    assert 'title: "中文标题"' in text
    assert 'categories: ["随笔"]' in text
    assert "comments:" not in text

    page_file = hugo.PAGES_DIR / "about.md"
    assert page_file.exists()
    assert 'url: "/about/"' in page_file.read_text(encoding="utf-8")

    config = hugo.CONFIG_FILE.read_text(encoding="utf-8")
    assert 'baseURL: "https://blog.example.com/"' in config
    assert 'provider: "kv"' not in config
    assert 'pageRef: "/about/"' in config
    assert 'icon: "fas fa-info-circle"' in config
    assert "noClasses: false" in config


@pytest.mark.skipif(hugo.find_hugo() is None, reason="未安装 hugo")
def test_full_build_renders_post(admin_client):
    admin_client.post(
        "/api/admin/posts",
        json={"title": "Build Me", "content": "# Hello\n\n**world**", "status": "published"},
    )
    public = Path(hugo.SITE_DIR) / "public"
    public.chmod(0o750)  # simulate an older build under kv.service's restrictive umask
    result = hugo.build("test", wait=True)
    assert result["ok"] is True, result.get("output")

    assert public.stat().st_mode & 0o777 == 0o755
    index = (public / "index.html").read_text(encoding="utf-8")
    assert "Build Me" in index
    footer = re.search(r"<footer\b.*?</footer>", index, re.DOTALL)
    assert footer is not None
    assert "data-kv-copyright-year=Asia/Shanghai" in footer[0]
    assert "Chirpy Hugo" not in footer[0]
    assert "gohugo.io" not in footer[0]
    assert re.sub(r"<[^>]+>", "", footer[0]).strip().isdigit()
    assert "assets/kv/footer-year.js" in index
    assert "id=avatar" in index or 'id="avatar"' in index
    assert "fontawesome-free/css/all.min.css" in index
    assert "web-app-manifest-192x192.png" in index
    assert "404 · 页面未找到</h1>" in (public / "404.html").read_text(encoding="utf-8")
    for section, label, bundle in (("categories", "分类", "categories"), ("tags", "标签", "commons")):
        page = (public / section / "index.html").read_text(encoding="utf-8")
        assert f"<h1 class=dynamic-title>{label}</h1>" in page
        assert re.search(rf"id=breadcrumb[^>]*>.*?<span>{label}</span>", page, re.DOTALL)
        assert "切换配色：浅色、深色或跟随系统" in page
        for key in ("theme", bundle):
            asset = re.search(rf"/js/dist/{key}\.min\.[a-f0-9]{{64}}\.js", page)
            assert asset is not None
            assert (public / asset[0].lstrip("/")).is_file()
    assert "/assets/kv/dayjs/zh-cn.js" in index
    assert "/assets/kv/dayjs/zh-alias.js" in index
    icon = public / "assets/lib/fontawesome-free/webfonts/fa-solid-900.woff2"
    assert icon.stat().st_mode & 0o777 == 0o644
    assert icon.parent.stat().st_mode & 0o777 == 0o755
    post_page = (public / "posts" / "build-me" / "index.html").read_text(encoding="utf-8")
    assert "Hello" in post_page
    assert "kv-comments" not in post_page
    assert "beacon.js" not in post_page
    assert not (public / "assets" / "kv" / "comments.js").exists()
    assert (public / "assets/js/data/search.json").exists()
    assert (public / "assets/js/data/mathjax.js").exists()


def test_build_without_hugo_reports_error(admin_client, monkeypatch):
    monkeypatch.setattr(hugo, "find_hugo", lambda: None)
    result = hugo.build("test", wait=True)
    assert result["ok"] is False
    assert "hugo" in result["message"].lower()


@pytest.mark.skipif(hugo.find_hugo() is None, reason="未安装 hugo")
def test_footer_build_fallback_uses_site_year_and_preserves_custom_text(admin_client, tmp_path):
    response = admin_client.put(
        "/api/admin/settings",
        json={
            "values": {
                "footer_text": "© :year :author · 手工写的 2020",
                "icp": "测试备案",
                "timezone": "Asia/Shanghai",
            }
        },
    )
    assert response.status_code == 200
    hugo.generate()
    proc = subprocess.run(
        [hugo.find_hugo(), "--clock", "2026-12-31T16:00:00Z", "--destination", str(tmp_path)],
        cwd=hugo.SITE_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert '<time datetime="2027" data-kv-copyright-year="Asia/Shanghai">2027</time>' in page
    assert "手工写的 2020" in page
    assert "还没有已发布的文章。" in page
    assert 'href="https://beian.miit.gov.cn/"' in page
    assert "测试备案" in page


@pytest.mark.skipif(hugo.find_hugo() is None, reason="未安装 hugo")
@pytest.mark.parametrize(
    ("lang", "html_lang", "categories", "mode_hint"),
    [
        ("zh-TW", "zh-tw", "分類", "切換配色"),
        ("ja", "ja-jp", "カテゴリー", "配色を切り替える"),
        ("en", "en", "Categories", "Appearance:"),
    ],
)
def test_taxonomy_title_and_mode_label_use_configured_language(
    admin_client, lang, html_lang, categories, mode_hint
):
    response = admin_client.put("/api/admin/settings", json={"values": {"lang": lang}})
    assert response.status_code == 200
    result = hugo.build("locale-test", wait=True)
    assert result["ok"], result.get("output")
    page = (hugo.SITE_DIR / "public/categories/index.html").read_text(encoding="utf-8")
    assert f"<html lang={html_lang}>" in page
    assert f"<h1 class=dynamic-title>{categories}</h1>" in page
    assert mode_hint in page


def test_replace_saves_previous_database(admin_client, tmp_path, monkeypatch):
    import sqlite3

    from app import settings

    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    url = "/api/admin/backup/before-replace"
    assert admin_client.get(url).status_code == 404
    _seed(admin_client)
    payload = {"format": "kv-backup", "version": 1, "posts": []}
    response = admin_client.post(
        "/api/admin/backup/import?mode=replace",
        files={"file": ("backup.json", json.dumps(payload), "application/json")},
    )
    assert response.status_code == 200, response.text
    assert admin_client.get("/api/admin/posts").json()["total"] == 0
    snapshot = admin_client.get(url)
    assert snapshot.status_code == 200
    path = tmp_path / "before-replace.db"
    assert snapshot.content == path.read_bytes()
    assert path.stat().st_mode & 0o777 == 0o600
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT title FROM posts ORDER BY title").fetchall() == [("Alpha",), ("Beta",)]


def test_replace_is_aborted_if_snapshot_fails(admin_client, monkeypatch):
    from app.services import backup

    def fail():
        raise backup.BackupError("无法保存替换前快照，已中止导入")

    _seed(admin_client)
    monkeypatch.setattr(backup, "save_pre_import_snapshot", fail)
    payload = {"format": "kv-backup", "version": 1, "posts": []}
    response = admin_client.post(
        "/api/admin/backup/import?mode=replace",
        files={"file": ("backup.json", json.dumps(payload), "application/json")},
    )
    assert response.status_code == 400
    assert admin_client.get("/api/admin/posts").json()["total"] == 2


def test_independent_cloudflare_origins(admin_client, monkeypatch):
    from app.api.admin import site
    from app.deploy import caddy

    monkeypatch.setattr(site, "_apply", lambda: {"ok": True})
    response = admin_client.put(
        "/api/admin/site",
        json={
            "blog_host": "blog.example.com",
            "admin_host": "admin.example.com",
            "https": True,
            "blog_origin_tls": "off",
            "admin_origin_tls": "origin",
            "blog_origin_port": 8081,
            "admin_origin_port": 8443,
        },
    )
    assert response.status_code == 200, response.text
    cfg = response.json()["config"]
    assert cfg["blog_url"] == "https://blog.example.com"
    assert cfg["admin_url"] == "https://admin.example.com"
    text = caddy.render()
    blog, admin = text.split("\nhttps://admin.example.com:8443 {", 1)
    assert "http://blog.example.com:8081 {" in blog
    assert "\ttls " not in blog
    assert "tls /etc/caddy/origin/admin.crt /etc/caddy/origin/admin.key" in admin
    assert admin_client.put("/api/admin/site", json={"blog_origin_tls": "bad"}).status_code == 400
    assert (
        admin_client.put("/api/admin/site", json={"admin_host": "", "admin_origin_tls": "origin"}).status_code
        == 400
    )


def test_failed_caddy_apply_keeps_admin_on_previous_domain(admin_client, monkeypatch):
    from conftest import ADMIN_HOST

    from app.api.admin import site

    monkeypatch.setattr(site, "_apply", lambda: {"ok": False, "message": "Caddy rejected configuration"})
    monkeypatch.setattr(hugo, "build_async", lambda _: pytest.fail("must not publish failed configuration"))
    response = admin_client.put("/api/admin/site", json={"admin_host": "new.example.net"})
    assert response.status_code == 200
    assert not response.json()["apply"]["ok"]
    assert response.json()["config"]["admin_host"] == ADMIN_HOST
    assert admin_client.get("/api/admin/me").status_code == 200
