"""生成并应用 Caddyfile。

分工：
* 应用进程只写 ``config.json``（域名 / TLS 模式）；
* root 助手 ``kv-site-apply`` 执行 ``python -m app.deploy.caddy``：读配置 →
  渲染 Caddyfile → ``caddy validate`` → 备份旧文件 → 原子替换 →
  reload（失败自动改用 restart）→ 仍失败则回滚并带上 journal 原因。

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


def _site_address(host: str, https: bool, port: int = 0) -> str:
    if not host:
        return ":8080"
    if port:
        return f"{'https' if https else 'http'}://{host}:{port}"
    return host if https else f"http://{host}"


def origin_config(cfg: settings.InstallConfig, role: str) -> tuple[bool, str]:
    mode = cfg.blog_origin_tls if role == "blog" else cfg.admin_origin_tls
    if mode == "inherit":
        return (cfg.https and cfg.tls_mode != "off", cfg.tls_mode)
    return (mode != "off", mode)


def _tls_line(cfg: settings.InstallConfig, role: str) -> str:
    https, mode = origin_config(cfg, role)
    if not https or mode == "off":
        return ""
    if mode == "internal":
        return "\ttls internal\n"
    if mode == "origin":
        # Paths are fixed, root-provisioned, and outside the application tree.
        return f"\ttls /etc/caddy/origin/{role}.crt /etc/caddy/origin/{role}.key\n"
    return f"\ttls {cfg.email}\n" if cfg.email else ""


def _blog_block(cfg: settings.InstallConfig, public_dir: Path, separate_admin: bool) -> str:
    upstream = f"127.0.0.1:{cfg.app_port}"
    lines: List[str] = [
        f"{_site_address(cfg.blog_host, origin_config(cfg, 'blog')[0], cfg.blog_origin_port)} {{"
    ]
    tls = _tls_line(cfg, "blog")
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
    lines.append("\thandle {\n\t\tfile_server\n\t}")
    lines.append("\thandle_errors 404 {\n\t\trewrite * /404.html\n\t\tfile_server\n\t}")
    lines.append(SECURITY_HEADERS)
    lines.append("\t@staticAssets {\n\t\tpath /assets/*\n\t\tnot path /assets/js/data/*\n\t}")
    lines.append('\theader @staticAssets Cache-Control "public, max-age=604800"')
    lines.append("\t@mutableAssets path /assets/js/data/* /sw.min.js /app.min.js")
    lines.append('\theader @mutableAssets Cache-Control "no-cache"')
    lines.append('\theader /js/dist/* Cache-Control "public, max-age=604800, immutable"')
    if cfg.public_scheme("blog") == "https":
        lines.append('\theader Strict-Transport-Security "max-age=31536000"')
    lines.append("\tlog {\n\t\toutput stderr\n\t\tformat console\n\t}")
    lines.append("}")
    return "\n".join(lines)


def _admin_block(cfg: settings.InstallConfig) -> str:
    upstream = f"127.0.0.1:{cfg.app_port}"
    lines = [f"{_site_address(cfg.admin_host, origin_config(cfg, 'admin')[0], cfg.admin_origin_port)} {{"]
    tls = _tls_line(cfg, "admin")
    if tls:
        lines.append(tls.rstrip("\n"))
    lines.append(f"\treverse_proxy {upstream}")
    lines.append(SECURITY_HEADERS)
    lines.append(f'\theader Content-Security-Policy "{ADMIN_CSP}"')
    if cfg.public_scheme("admin") == "https":
        lines.append('\theader Strict-Transport-Security "max-age=31536000"')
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


def _run(args: List[str], timeout: int = 60) -> tuple[int, str]:
    """执行外部命令，永远不抛异常：返回 ``(退出码, 输出)``。"""
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def _active() -> bool:
    """Caddy 服务是否在运行（reload 只能对运行中的实例生效）。"""
    code, _ = _run(["systemctl", "is-active", "--quiet", SERVICE], timeout=15)
    return code == 0


def _journal_tail(lines: int = 20) -> str:
    """取 caddy 回滚前日志，用于把失败原因直接摆到安装/后台界面上。"""
    code, output = _run(
        ["journalctl", "-u", SERVICE, "-n", str(lines), "--no-pager", "-o", "cat"],
        timeout=20,
    )
    return output if code == 0 else ""


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def status() -> dict:
    """给 ``kv status`` 用的一句话状态。"""
    if not shutil.which(CADDY_BIN):
        return {"ok": False, "message": "Caddy 未安装"}
    if _active():
        return {"ok": True, "message": "Caddy：运行中"}
    return {"ok": False, "message": "Caddy：未运行（journalctl -u caddy -n 50 看原因）"}


def apply(text: str | None = None) -> dict:
    """写入 Caddyfile 并生效；失败回滚到旧文件，并把原因带回来。

    生效策略（reload 只对运行中的实例有效，且 ``caddy validate`` 只能查语法，
    查不出端口占用、日志目录权限这类运行期问题）：

    1. 校验 → 备份 → 原子替换；
    2. 服务在跑就 ``reload``，reload 失败再 ``restart``；服务没跑就直接 ``restart``；
    3. 仍然失败 → 恢复旧文件、尽量把服务恢复到旧配置，并附上 journal 里真正的原因。
    """
    text = text or render()
    ok, message = validate(text)
    if not ok:
        return {"ok": False, "message": f"Caddyfile 校验失败：{message}"}

    CADDYFILE.parent.mkdir(parents=True, exist_ok=True)
    backup = CADDYFILE.with_suffix(".bak")
    previous = CADDYFILE.read_bytes() if CADDYFILE.exists() else None
    if previous is not None:
        backup.write_bytes(previous)
    temp_path = CADDYFILE.with_suffix(".tmp")
    temp_path.write_text(text, encoding="utf-8")
    os.replace(temp_path, CADDYFILE)

    notes: List[str] = []
    if _active():
        code, output = _run(["systemctl", "reload", SERVICE])
        if code != 0:
            notes.append(f"reload 失败（{_first_line(output) or '无输出'}），改用重启")
            code, output = _run(["systemctl", "restart", SERVICE])
    else:
        notes.append("Caddy 未在运行，直接启动")
        code, output = _run(["systemctl", "restart", SERVICE])

    if code == 0 and _active():
        suffix = f"（{'；'.join(notes)}）" if notes else ""
        return {"ok": True, "message": f"Caddy 配置已应用{suffix}"}

    # 走到这里说明新配置真的起不来：回滚，并尽量让服务回到旧配置继续服务。
    reason = _first_line(output) or "未知错误"
    tail = _journal_tail(lines=60)
    if previous is not None:
        CADDYFILE.write_bytes(previous)
    else:
        CADDYFILE.unlink(missing_ok=True)
    if not _active():
        _run(["systemctl", "restart", SERVICE])

    message = f"Caddy 配置未能生效，已回滚到上一份配置：{reason}"
    if notes:
        message += f"（{'；'.join(notes)}）"
    if tail:
        message += f"\n\ncaddy 回滚前日志：\n{tail}"
    return {"ok": False, "message": message}


def main() -> int:
    result = apply()
    print(result["message"])
    return 0 if result["ok"] else 1


if __name__ == "__main__":  # pragma: no cover - 由 root 助手调用
    raise SystemExit(main())
