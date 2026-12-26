"""站点设置与 Hugo 生成/构建。"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from app.services import hugo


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
def test_build_ignores_retired_display_settings(admin_client, tmp_path):
    from app import db

    for key, value in {
        "lang": "ja",
        "timezone": "UTC",
        "page_size": "37",
        "avatar_media_id": "9876",
        "footer_text": "retired footer :year :author",
        "icp": "retired icp",
    }.items():
        db.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, '')", (key, value))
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
    assert "retired footer" not in page
    assert "retired icp" not in page
    assert "beian.miit.gov.cn" not in page
    assert "/media/9876" not in page
    assert "web-app-manifest-192x192.png" in page
    assert "还没有已发布的文章。" in page
    assert '<html lang="zh-cn">' in page
    assert "pagerSize: 10" in hugo.CONFIG_FILE.read_text()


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


@pytest.mark.skipif(hugo.find_hugo() is None, reason="未安装 hugo")
def test_old_social_links_and_beacons_do_not_return_after_upgrade(admin_client):
    from app import db

    for key, value in {
        "social_links": '[{"name":"Old profile","url":"https://old-profile.example.com/"}]',
        "email": "legacy@example.com",
        "visits_enabled": "1",
    }.items():
        db.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, '')", (key, value))
    assert hugo.build("test-retired-social", wait=True)["ok"]
    public = hugo.SITE_DIR / "public"
    index = (public / "index.html").read_text()
    assert "old-profile.example.com" not in index
    assert "legacy@example.com" not in index
    assert "beacon.js" not in index
    assert not (public / "assets/kv/beacon.js").exists()


@pytest.mark.parametrize(
    ("public_scheme", "origin_mode", "address", "tls_line"),
    [
        ("http", "off", "http://blog.example.com:8081", ""),
        ("https", "off", "http://blog.example.com:8081", ""),
        ("https", "internal", "https://blog.example.com:8081", "tls internal"),
        ("https", "origin", "https://blog.example.com:8081", "tls /etc/caddy/origin/blog.crt"),
    ],
)
def test_cdn_modes_keep_admin_independent(
    admin_client, monkeypatch, public_scheme, origin_mode, address, tls_line
):
    from app.api.admin import site
    from app.deploy import caddy

    monkeypatch.setattr(site, "_apply", lambda: {"ok": True})
    result = admin_client.put(
        "/api/admin/site",
        json={
            "blog_public_scheme": public_scheme,
            "blog_origin_tls": origin_mode,
            "blog_origin_port": 8081,
            "admin_public_scheme": "https",
            "admin_origin_tls": "auto",
            "admin_origin_port": 8443,
        },
    )
    assert result.status_code == 200, result.text
    config = result.json()["config"]
    assert config["blog_url"] == f"{public_scheme}://blog.example.com"
    assert config["admin_url"] == "https://admin.example.com"
    blog, admin = caddy.render().split("\nhttps://admin.example.com:8443 {", 1)
    assert f"\n{address} {{" in blog
    if tls_line:
        assert tls_line in blog
    else:
        assert "\ttls " not in blog
    assert ("Strict-Transport-Security" in blog) == (public_scheme == "https")
    assert "Strict-Transport-Security" in admin
    assert "includeSubDomains" not in blog + admin
