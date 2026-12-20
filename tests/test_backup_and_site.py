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
    assert "comments: true" in text

    page_file = hugo.PAGES_DIR / "about.md"
    assert page_file.exists()
    assert 'url: "/about/"' in page_file.read_text(encoding="utf-8")

    config = hugo.CONFIG_FILE.read_text(encoding="utf-8")
    assert 'baseURL: "https://blog.example.com/"' in config
    assert 'provider: "kv"' in config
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
    assert "404</h1>" in (public / "404.html").read_text(encoding="utf-8")
    icon = public / "assets/lib/fontawesome-free/webfonts/fa-solid-900.woff2"
    assert icon.stat().st_mode & 0o777 == 0o644
    assert icon.parent.stat().st_mode & 0o777 == 0o755
    post_page = (public / "posts" / "build-me" / "index.html").read_text(encoding="utf-8")
    assert "Hello" in post_page
    assert "kv-comments" in post_page
    assert "beacon.js" not in post_page
    assert (public / "assets" / "kv" / "comments.js").exists()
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
    assert 'href="https://beian.miit.gov.cn/"' in page
    assert "测试备案" in page
