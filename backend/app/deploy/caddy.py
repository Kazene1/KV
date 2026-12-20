"""生成并应用 Caddyfile。

分工：
* 应用进程只写 ``config.json``（域名 / TLS 模式）；
* root 助手 ``kv-site-apply`` 执行 ``python -m app.deploy.caddy``：读配置 →
  渲染 Caddyfile → ``caddy validate`` → 备份旧文件 → 原子替换 → reload。

博客域名由 Caddy 直接托管 Hugo 产物（``site/public``），只有 ``/api/*``、
``/media/*``（以及未单独配置后台域名时的 ``/admin*``）会回源到 FastAPI。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import List

from .. import settings

CADDYFILE = Path(os.environ.get("KV_CADDYFILE", "/etc/caddy/Caddyfile"))
CADDY_BIN = os.environ.get("KV_CADDY_BIN", "caddy")
SERVICE = os.environ.get("KV_CADDY_SERVICE", "caddy")

SECURITY_HEADERS = """\
\theader {
\t\tX-Content-Type-Options "nosniff"
\t\tReferrer-Policy "strict-origin-when-cross-origin"
\t\tX-Frame-Options "SAMEORIGIN"
\t\t-Server
\t}"""

ADMIN_CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'"
)


def _site_address(host: str, https: bool) -> str:
    if not host:
        return ":8080"
    return host if https else f"http://{host}"


def _tls_line(cfg: settings.InstallConfig) -> str:
    if not cfg.https:
        return ""
    if cfg.tls_mode == "internal":
        return "\ttls internal\n"
    if cfg.tls_mode == "off":
        return ""
    email = f" {cfg.email}" if cfg.email else ""
    return f"\ttls{email}\n" if email else ""


def _blog_block(cfg: settings.InstallConfig, public_dir: Path, separate_admin: bool) -> str:
    upstream = f"127.0.0.1:{cfg.app_port}"
    lines: List[str] = [f"{_site_address(cfg.blog_host, cfg.https)} {{"]
    tls = _tls_line(cfg)
    if tls:
        lines.append(tls.rstrip("\n"))
    lines.append(f"\troot * {public_dir}")
    lines.append("\tencode zstd gzip")
    lines.append("\t@api path /api/* /media/*")
    if separate_admin:
        lines.append(f"\thandle @api {{\n\t\treverse_proxy {upstream}\n\t}}")
    else:
        lines.append("\t@admin path /admin /admin/* /api/* /media/*")
        lines.append(f"\thandle @admin {{\n\t\treverse_proxy {upstream}\n\t}}")
    lines.append("\thandle {\n\t\ttry_files {path} {path}/ /404.html\n\t\tfile_server\n\t}")
    lines.append(SECURITY_HEADERS)
    lines.append('\theader /assets/* Cache-Control "public, max-age=604800"')
    if cfg.https and cfg.tls_mode != "off":
        lines.append('\theader Strict-Transport-Security "max-age=31536000; includeSubDomains"')
    lines.append("\tlog {\n\t\toutput file /var/log/caddy/kv-blog.log\n\t\tformat console\n\t}")
    lines.append("}")
    return "\n".join(lines)


def _admin_block(cfg: settings.InstallConfig) -> str:
    upstream = f"127.0.0.1:{cfg.app_port}"
    lines = [f"{_site_address(cfg.admin_host, cfg.https)} {{"]
    tls = _tls_line(cfg)
    if tls:
        lines.append(tls.rstrip("\n"))
    lines.append(f"\treverse_proxy {upstream}")
    lines.append(SECURITY_HEADERS)
    lines.append(f'\theader Content-Security-Policy "{ADMIN_CSP}"')
    if cfg.https and cfg.tls_mode != "off":
        lines.append('\theader Strict-Transport-Security "max-age=31536000; includeSubDomains"')
    lines.append("}")
    return "\n".join(lines)


def render(cfg: settings.InstallConfig | None = None, public_dir: Path | None = None) -> str:
    """按当前配置生成完整 Caddyfile 文本。"""
    cfg = cfg or settings.config()
    public_dir = public_dir or settings.SITE_PUBLIC_DIR
    blocks: List[str] = [
        "# 由 kv-site-apply 根据 config.json 生成，请勿手工编辑。",
        "# 修改域名请到后台「站点与域名」，或编辑 config.json 后执行 kv-site-apply。",
        "",
    ]
    separate_admin = bool(cfg.admin_host) and cfg.admin_host != cfg.blog_host
    blocks.append(_blog_block(cfg, public_dir, separate_admin))
    if separate_admin:
        blocks.append("")
        blocks.append(_admin_block(cfg))
    return "\n".join(blocks) + "\n"


def validate(text: str) -> tuple[bool, str]:
    binary = shutil.which(CADDY_BIN)
    if binary is None:
        return False, "找不到 caddy 命令"
    with tempfile.NamedTemporaryFile("w", suffix=".caddy", delete=False, encoding="utf-8") as handle:
        handle.write(text)
        temp_path = Path(handle.name)
    try:
        proc = subprocess.run(
            [binary, "validate", "--config", str(temp_path), "--adapter", "caddyfile"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return proc.returncode == 0, (proc.stdout + proc.stderr).strip()
    finally:
        temp_path.unlink(missing_ok=True)


def apply(text: str | None = None) -> dict:
    """写入 Caddyfile 并 reload；任何一步失败都回滚到旧文件。"""
    text = text or render()
    ok, message = validate(text)
    if not ok:
        return {"ok": False, "message": f"Caddyfile 校验失败：{message}"}

    backup = CADDYFILE.with_suffix(".bak")
    previous = CADDYFILE.read_bytes() if CADDYFILE.exists() else None
    if previous is not None:
        backup.write_bytes(previous)
    temp_path = CADDYFILE.with_suffix(".tmp")
    temp_path.write_text(text, encoding="utf-8")
    os.replace(temp_path, CADDYFILE)

    proc = subprocess.run(
        ["systemctl", "reload", SERVICE],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0 and previous is not None:
        CADDYFILE.write_bytes(previous)
        subprocess.run(
            ["systemctl", "reload", SERVICE],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return {"ok": False, "message": f"reload 失败，已回滚：{(proc.stderr or proc.stdout).strip()}"}
    return {"ok": True, "message": "Caddy 配置已应用"}


def main() -> int:
    result = apply()
    print(result["message"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":  # pragma: no cover - 由 root 助手调用
    raise SystemExit(main())
