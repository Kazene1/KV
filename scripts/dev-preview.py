#!/usr/bin/env python3
"""本地预览：把构建好的静态站点和 API 放在同一个源上（等价于线上 Caddy）。

生产环境由 Caddy 托管 ``site/public`` 并把 ``/api/*``、``/media/*`` 反代给
FastAPI；本地没有 Caddy 时用这个脚本得到同样的同源环境：

    # 终端 1：后端（KV_HOME 指向仓库根，数据落在 ./data）
    cd backend && KV_HOME=.. ../.venv/bin/uvicorn app.main:app --port 8080

    # 终端 2：前台
    .venv/bin/python scripts/dev-preview.py --port 3000

然后打开 http://127.0.0.1:3000/ 。改完文章后在后台「站点构建」里重建即可。
"""

from __future__ import annotations

import argparse
import contextlib
import http.client
import mimetypes
import os
import posixpath
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PROXY_PREFIXES = ("/api/", "/media/", "/admin")


def build_handler(site_dir: Path, app_host: str, app_port: int):
    class Handler(BaseHTTPRequestHandler):
        server_version = "KVDevPreview"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args) -> None:  # 安静一点
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        # -- 静态文件 ----------------------------------------------------
        def _resolve(self, raw_path: str) -> Path | None:
            path = urllib.parse.urlsplit(raw_path).path
            path = posixpath.normpath(urllib.parse.unquote(path))
            if path.endswith("/"):
                path += "index.html"
            candidate = (site_dir / path.lstrip("/")).resolve()
            if site_dir not in candidate.parents and candidate != site_dir:
                return None
            if candidate.is_dir():
                candidate = candidate / "index.html"
            return candidate

        def do_GET(self) -> None:
            if self.path.startswith(PROXY_PREFIXES):
                self._proxy("GET")
                return
            target = self._resolve(self.path)
            if target is None or not target.is_file():
                not_found = site_dir / "404.html"
                body = not_found.read_bytes() if not_found.is_file() else b"404 Not Found"
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            body = target.read_bytes()
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if target.suffix in {".html", ".xml", ".json", ".js", ".css"}:
                ctype += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            if "/assets/" in self.path:
                self.send_header("Cache-Control", "public, max-age=60")
            self.end_headers()
            self.wfile.write(body)

        def do_HEAD(self) -> None:
            self.do_GET()

        # -- 反代 --------------------------------------------------------
        def _proxy(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            payload = self.rfile.read(length) if length else None
            headers = {
                key: value
                for key, value in self.headers.items()
                if key.lower() not in {"host", "connection", "content-length"}
            }
            headers["Host"] = f"{app_host}:{app_port}"
            headers["X-Forwarded-For"] = self.client_address[0]
            headers["X-Forwarded-Host"] = self.headers.get("Host", "")
            headers["X-Forwarded-Proto"] = "http"
            if payload is not None:
                headers["Content-Length"] = str(len(payload))
            connection = http.client.HTTPConnection(app_host, app_port, timeout=30)
            try:
                connection.request(method, self.path, body=payload, headers=headers)
                response = connection.getresponse()
                body = response.read()
                self.send_response(response.status)
                for key, value in response.getheaders():
                    if key.lower() in {"transfer-encoding", "connection", "content-length"}:
                        continue
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(body)
            except OSError as exc:
                message = f"后端未运行？{exc}".encode()
                self.send_response(502)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(message)))
                self.end_headers()
                self.wfile.write(message)
            finally:
                connection.close()

        def do_POST(self) -> None:
            self._proxy("POST")

        def do_PUT(self) -> None:
            self._proxy("PUT")

        def do_DELETE(self) -> None:
            self._proxy("DELETE")

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="本地同源预览静态站点 + API")
    parser.add_argument("--site", default=os.environ.get("KV_SITE_DIR") or str(REPO_ROOT / "site"))
    parser.add_argument("--app", default="127.0.0.1:8080", help="后端地址，默认 127.0.0.1:8080")
    parser.add_argument("--port", type=int, default=3000)
    args = parser.parse_args()

    site_dir = Path(args.site).resolve() / "public"
    if not (site_dir / "index.html").is_file():
        print(f"找不到 {site_dir}/index.html：先在后台构建一次站点（kv build）", file=sys.stderr)
        return 1
    app_host, _, app_port = args.app.partition(":")
    handler = build_handler(site_dir, app_host, int(app_port or 8080))
    server = ThreadingHTTPServer(("0.0.0.0", args.port), handler)
    print(f"预览：http://127.0.0.1:{args.port}/  （静态目录 {site_dir}，API → {args.app}）")
    with contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
