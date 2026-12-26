"""测试环境：把 KV_HOME / 数据库 / 站点目录都指向临时目录。

这些环境变量必须在导入 ``app`` 之前设置，所以放在 conftest 顶层。
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_HOME = Path(tempfile.mkdtemp(prefix="kv-test-"))
TEST_SITE = TEST_HOME / "site"

# 站点工程用仓库里的真实主题，只跳过产物与生成内容。
shutil.copytree(
    REPO_ROOT / "site",
    TEST_SITE,
    ignore=shutil.ignore_patterns("public", "resources", "content", "hugo.yaml"),
)
(TEST_SITE / "content").mkdir()

os.environ["KV_HOME"] = str(TEST_HOME)
os.environ["KV_DATA_DIR"] = str(TEST_HOME / "data")
os.environ["KV_SITE_DIR"] = str(TEST_SITE)
os.environ["KV_SKIP_AUTOBUILD"] = "1"

SETUP_TOKEN = "12345678"
ADMIN_HOST = "admin.example.com"
BLOG_HOST = "blog.example.com"
(TEST_HOME / "config.json").write_text(
    json.dumps(
        {
            "blog_host": BLOG_HOST,
            "admin_host": ADMIN_HOST,
            "app_port": 8080,
            "https": True,
            "tls_mode": "auto",
            "email": "ops@example.com",
            "setup_token": SETUP_TOKEN,
        }
    ),
    encoding="utf-8",
)

ADMIN_ORIGIN = {"Origin": f"https://{ADMIN_HOST}"}
#: 测试里当作访客公网 IP（Python 的 ipaddress 会把 198.51.100.0/24
#: 等文档网段判为 private，所以用一个真实的公网地址）。
CLIENT_IP = "114.114.114.114"
PASSWORD = "correct-horse-battery"


@pytest.fixture()
def app_module():
    from app import main

    return main


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from app import db, settings
    from app.core import limits, sessions
    from app.main import create_app
    from app.services import hugo

    # Tests that inspect static output build synchronously; no worker may rewrite it concurrently.
    monkeypatch.setattr(hugo, "build_async", lambda _trigger: None)

    # 每个测试都从干净的数据库与文件开始。
    db.init_db()
    for table in (
        "sessions",
        "login_log",
        "post_tags",
        "posts",
        "comments",
        "visits",
        "bans",
        "media",
        "users",
        "settings",
    ):
        db.execute(f"DELETE FROM {table}")
    limits.window._events.clear()
    sessions.prune()
    media_dir = settings.MEDIA_DIR
    shutil.rmtree(media_dir, ignore_errors=True)
    media_dir.mkdir(parents=True)
    shutil.rmtree(settings.THUMBS_DIR, ignore_errors=True)
    settings.save_config(
        setup_token=SETUP_TOKEN,
        blog_host=BLOG_HOST,
        admin_host=ADMIN_HOST,
        https=True,
        tls_mode="auto",
        blog_public_scheme="inherit",
        admin_public_scheme="inherit",
        blog_origin_tls="inherit",
        admin_origin_tls="inherit",
        blog_origin_port=0,
        admin_origin_port=0,
    )

    test_app = create_app()
    with TestClient(test_app, base_url=f"https://{ADMIN_HOST}", client=("127.0.0.1", 50000)) as test_client:
        # 模拟 Caddy 反代：对端是本机，真实访客 IP 走 X-Forwarded-For。
        test_client.headers.update({**ADMIN_ORIGIN, "X-Forwarded-For": CLIENT_IP})
        yield test_client


@pytest.fixture()
def admin_client(client):
    response = client.post(
        "/api/admin/setup",
        json={"setup_token": SETUP_TOKEN, "username": "admin", "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return client


def make_png(width: int = 4, height: int = 4) -> bytes:
    """生成一张真实的 PNG（用标准库 zlib，避免依赖 Pillow）。"""
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"\x7f\x9f\xdf\xff" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
