"""运行时目录与安装配置（config.json）。

安装脚本把仓库放到 ``KV_HOME``（默认 ``/opt/kv``），并写入 ``config.json``：
博客域名、后台域名、监听端口、HTTPS、TLS 模式与证书邮箱。应用只读这份文件；
后台保存站点设置后由 root 助手 ``kv-site-apply`` 重新生成 Caddyfile 并 reload。
"""

from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

ENV_HOME = "KV_HOME"

#: 仓库根目录（backend/app/settings.py -> 仓库根）。
REPO_ROOT = Path(__file__).resolve().parents[2]


def _resolve_home() -> Path:
    raw = os.environ.get(ENV_HOME)
    return Path(raw).resolve() if raw else REPO_ROOT


HOME = _resolve_home()
DATA_DIR = Path(os.environ.get("KV_DATA_DIR") or HOME / "data").resolve()
MEDIA_DIR = DATA_DIR / "media"
THUMBS_DIR = DATA_DIR / "thumbs"
SITE_DIR = Path(os.environ.get("KV_SITE_DIR") or HOME / "site").resolve()
SITE_PUBLIC_DIR = SITE_DIR / "public"
CONFIG_FILE = HOME / "config.json"
SECRET_FILE = DATA_DIR / "secret_key"
DB_PATH = DATA_DIR / "kv.db"

for _directory in (DATA_DIR, MEDIA_DIR, THUMBS_DIR, SITE_PUBLIC_DIR):
    _directory.mkdir(parents=True, exist_ok=True)


PUBLIC_SCHEMES = ("inherit", "http", "https")
ORIGIN_TLS_MODES = ("inherit", "auto", "internal", "origin", "off")


@dataclass(frozen=True)
class InstallConfig:
    """config.json 的类型化视图。"""

    blog_host: str = ""
    admin_host: str = ""
    app_port: int = 8080
    https: bool = True
    tls_mode: str = "auto"  # auto | internal | off
    blog_public_scheme: str = "inherit"
    admin_public_scheme: str = "inherit"
    blog_origin_tls: str = "inherit"
    admin_origin_tls: str = "inherit"
    blog_origin_port: int = 0
    admin_origin_port: int = 0
    email: str = ""
    setup_token: str = ""

    def public_scheme(self, role: str) -> str:
        scheme = self.admin_public_scheme if role == "admin" and self.admin_host else self.blog_public_scheme
        return ("https" if self.https else "http") if scheme == "inherit" else scheme

    @property
    def blog_url(self) -> str:
        return f"{self.public_scheme('blog')}://{self.blog_host}" if self.blog_host else ""

    @property
    def admin_url(self) -> str:
        if self.admin_host:
            return f"{self.public_scheme('admin')}://{self.admin_host}"
        return f"{self.blog_url}/admin/" if self.blog_url else ""

    def as_dict(self) -> dict:
        return {
            "blog_host": self.blog_host,
            "admin_host": self.admin_host,
            "app_port": self.app_port,
            "https": self.https,
            "tls_mode": self.tls_mode,
            "blog_public_scheme": self.blog_public_scheme,
            "admin_public_scheme": self.admin_public_scheme,
            "blog_origin_tls": self.blog_origin_tls,
            "admin_origin_tls": self.admin_origin_tls,
            "blog_origin_port": self.blog_origin_port,
            "admin_origin_port": self.admin_origin_port,
            "email": self.email,
            "setup_token": self.setup_token,
        }


_DEFAULTS = InstallConfig()
_lock = threading.Lock()
_state: dict[str, object] = {"config": _DEFAULTS, "mtime": -1.0}


def _coerce(raw: dict) -> InstallConfig:
    def text(key: str, default: str = "") -> str:
        value = raw.get(key, default)
        return value.strip() if isinstance(value, str) else default

    try:
        port = int(raw.get("app_port") or 8080)
    except (TypeError, ValueError):
        port = 8080
    tls = text("tls_mode", "auto").lower()

    def choice(key: str, options: tuple[str, ...]) -> str:
        value = text(key).lower()
        return value if value in options else "inherit"

    def origin_port(key: str) -> int:
        value = raw.get(key, 0)
        return value if type(value) is int and 0 <= value <= 65535 else 0

    return InstallConfig(
        blog_host=text("blog_host"),
        admin_host=text("admin_host"),
        app_port=port if 1 <= port <= 65535 else 8080,
        https=bool(raw.get("https", True)),
        tls_mode=tls if tls in ("auto", "internal", "off") else "auto",
        blog_public_scheme=choice("blog_public_scheme", PUBLIC_SCHEMES),
        admin_public_scheme=choice("admin_public_scheme", PUBLIC_SCHEMES),
        blog_origin_tls=choice("blog_origin_tls", ORIGIN_TLS_MODES),
        admin_origin_tls=choice("admin_origin_tls", ORIGIN_TLS_MODES),
        blog_origin_port=origin_port("blog_origin_port"),
        admin_origin_port=origin_port("admin_origin_port"),
        email=text("email"),
        setup_token=text("setup_token"),
    )


def load_config() -> InstallConfig:
    cfg = _DEFAULTS
    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return cfg
    return _coerce(raw) if isinstance(raw, dict) else cfg


def config() -> InstallConfig:
    """返回当前配置；config.json 变更（mtime）后自动热加载。"""
    try:
        mtime = CONFIG_FILE.stat().st_mtime
    except OSError:
        mtime = -1.0
    with _lock:
        if mtime != _state["mtime"]:
            _state["config"] = load_config()
            _state["mtime"] = mtime
        return _state["config"]  # type: ignore[return-value]


def save_config(**changes) -> InstallConfig:
    """写回 config.json（原子替换，0600）。只允许已知字段。"""
    current = config().as_dict()
    for key, value in changes.items():
        if key in current:
            current[key] = value
    payload = json.dumps(current, ensure_ascii=False, indent=2) + "\n"
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".config.", dir=str(CONFIG_FILE.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_name, CONFIG_FILE)
    finally:
        Path(tmp_name).unlink(missing_ok=True)
    with _lock:
        _state["mtime"] = -1.0
    return config()


@lru_cache(maxsize=1)
def secret_key() -> str:
    """实例密钥：评论 IP 等 HMAC 用。首次调用生成 0600 文件，之后进程内缓存。"""
    with _lock:
        try:
            current = SECRET_FILE.read_text(encoding="utf-8").strip()
        except OSError:
            current = ""
        if len(current) < 24:
            current = secrets.token_urlsafe(48)
            fd, tmp_name = tempfile.mkstemp(prefix=".secret.", dir=str(DATA_DIR))
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(current + "\n")
                os.replace(tmp_name, SECRET_FILE)
            finally:
                Path(tmp_name).unlink(missing_ok=True)
        return current


def media_path(stored_name: str) -> Optional[Path]:
    """把数据库里的 ``stored_name`` 解析成媒体目录内的真实文件。

    数据库可能被导入过备份，绝不能拿字段直接 open：解析后必须仍在
    ``MEDIA_DIR`` 内且是普通文件，否则返回 None，由调用方按「文件缺失」处理。
    """
    try:
        root = MEDIA_DIR.resolve()
        path = (root / str(stored_name or "")).resolve()
    except (OSError, ValueError):
        return None
    if path == root or root not in path.parents or not path.is_file():
        return None
    return path
