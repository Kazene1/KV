"""Hugo（Chirpy）站点生成与构建。

职责边界：
* 后台只存结构化数据（文章/页面/设置），这里把它们翻译成 Hugo 工程：
  ``site/hugo.yaml``、``site/content/posts/*.md``、``site/content/pages/*.md``；
* 然后调用 hugo 二进制输出 ``site/public``，由 Caddy 作为静态站直接托管。

生成的文件每次构建整目录重写，不要手工改 ``site/content`` 下的内容。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from itertools import chain
from pathlib import Path
from typing import Any, Dict, Optional

from .. import clock, db, settings
from . import site_settings

SITE_DIR = settings.SITE_DIR
CONTENT_DIR = SITE_DIR / "content"
POSTS_DIR = CONTENT_DIR / "posts"
PAGES_DIR = CONTENT_DIR / "pages"
CONFIG_FILE = SITE_DIR / "hugo.yaml"
FRIENDS_FILE = CONTENT_DIR / "kv-friend-links.md"
FRIENDS_URL = "/community/links/"
FRIENDS_TITLES = {"zh-CN": "友链", "zh-TW": "友站連結", "en": "Blogroll", "ja": "リンク集"}
BUILD_TIMEOUT = 180

LABELS = {
    "zh-CN": {
        "posts": "文章",
        "archives": "归档",
        "categories": "分类",
        "tags": "标签",
        "about": "关于",
        "comments": "评论",
        "archive_title": "归档",
    },
    "zh-TW": {
        "posts": "文章",
        "archives": "封存",
        "categories": "分類",
        "tags": "標籤",
        "about": "關於",
        "comments": "留言",
        "archive_title": "封存",
    },
    "en": {
        "posts": "Posts",
        "archives": "Archives",
        "categories": "Categories",
        "tags": "Tags",
        "about": "About",
        "comments": "Comments",
        "archive_title": "Archives",
    },
    "ja": {
        "posts": "記事",
        "archives": "アーカイブ",
        "categories": "カテゴリ",
        "tags": "タグ",
        "about": "概要",
        "comments": "コメント",
        "archive_title": "アーカイブ",
    },
}

_state_lock = threading.Lock()
_build_lock = threading.Lock()
_runtime: Dict[str, Any] = {"running": False, "started_at": 0.0, "trigger": ""}
#: 构建请求合并：一次构建进行中收到的新请求只记一个标记，结束后再跑一轮。
_pending = threading.Event()


# ------------------------------------------------------------------ helpers
def _language_name(lang: str) -> str:
    return {"zh-CN": "简体中文", "zh-TW": "繁體中文", "en": "English", "ja": "日本語"}.get(lang, lang)


def _labels() -> Dict[str, str]:
    lang = str(site_settings.get("lang") or "zh-CN")
    return LABELS.get(lang, LABELS["en"])


def _iso_utc(value: Optional[str]) -> str:
    """数据库时间（无时区）→ Hugo 认识的 RFC3339 UTC。"""
    text = (value or "").strip()
    if not text:
        return clock.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    if text.endswith("Z") or "+" in text[10:]:
        return text
    return text.replace(" ", "T") + "Z"


def _yaml_str(value: str) -> str:
    """JSON 字符串就是合法的 YAML 双引号标量，中文无需转义。"""
    return json.dumps(str(value), ensure_ascii=False)


def _front_matter(fields: Dict[str, Any]) -> str:
    lines = ["---"]
    for key, value in fields.items():
        if value is None or value == "" or value == [] or value is False:
            continue
        if isinstance(value, bool):
            lines.append(f"{key}: {'true' if value else 'false'}")
        elif isinstance(value, int):
            lines.append(f"{key}: {value}")
        elif isinstance(value, list):
            rendered = ", ".join(_yaml_str(item) for item in value)
            lines.append(f"{key}: [{rendered}]")
        elif isinstance(value, dict):
            # JSON 是合法的 YAML 1.2 流式映射，省得再写一个序列化器。
            lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
        else:
            lines.append(f"{key}: {_yaml_str(value)}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def _base_url() -> str:
    cfg = settings.config()
    url = cfg.blog_url
    if not url:
        url = f"{'https' if cfg.https else 'http'}://127.0.0.1:{cfg.app_port}"
    return url.rstrip("/") + "/"


def _avatar_url() -> str:
    media_id = int(site_settings.get("avatar_media_id") or 0)
    return f"/media/{media_id}" if media_id else "/assets/img/favicons/web-app-manifest-192x192.png"


def _menus(labels: Dict[str, str], pages: list[dict], friends_title: str) -> list[dict]:
    items = [
        {
            "name": labels["categories"],
            "pageRef": "/categories/",
            "weight": 1,
            "params": {"icon": "fas fa-stream"},
        },
        {"name": labels["tags"], "pageRef": "/tags/", "weight": 2, "params": {"icon": "fas fa-tags"}},
        {
            "name": labels["archives"],
            "pageRef": "/archives/",
            "weight": 3,
            "params": {"icon": "fas fa-archive"},
        },
    ]
    for index, page in enumerate(pages, start=4):
        items.append(
            {
                "name": page["title"],
                "pageRef": f"/{page['slug']}/",
                "weight": index,
                "params": {"icon": "fas fa-info-circle" if page["slug"] == "about" else "fas fa-file-lines"},
            }
        )
    if friends_title:
        items.append(
            {
                "name": friends_title,
                "pageRef": "/kv-friend-links",
                "weight": len(items) + 1,
                "params": {"icon": "fas fa-link"},
            }
        )
    return items


def _render_config(settings_map: Dict[str, Any], pages: list[dict], friends_title: str = "") -> str:
    labels = _labels()
    # 没配域名（本地开发）时用相对链接，预览换个端口也能点通。
    relative = not settings.config().blog_host
    lang = str(settings_map.get("lang") or "zh-CN")
    timezone = str(settings_map.get("timezone") or "Asia/Shanghai")
    hugo_lang = "ja-JP" if lang == "ja" else lang
    date_locale = f"/assets/kv/dayjs/{lang.lower()}.js" if lang != "en" else ""
    social_links = [item["url"] for item in settings_map.get("social_links") or [] if item.get("url")]
    comments_on = bool(settings_map.get("comments_enabled"))
    footer = str(settings_map.get("footer_text") or "")
    icp = str(settings_map.get("icp") or "")
    friend_links = [item for item in settings_map.get("friend_links", []) if item["enabled"]]

    lines: list[str] = [
        "# 本文件由 KV 后台生成（设置 → 保存并重新构建），请勿手工编辑。",
        f"baseURL: {_yaml_str(_base_url())}",
        f"title: {_yaml_str(settings_map.get('title') or '我的博客')}",
        f"defaultContentLanguage: {_yaml_str(hugo_lang.lower())}",
        f"locale: {_yaml_str(lang)}",
        f"timeZone: {_yaml_str(timezone)}",
        "enableRobotsTXT: true",
        "enableEmoji: true",
        "hasCJKLanguage: true",
        'theme: "chirpy-hugo"',
        *(["relativeURLs: true"] if relative else []),
        "pagination:",
        "  disableAliases: true",
        f"  pagerSize: {int(settings_map.get('page_size') or 10)}",
        "permalinks:",
        '  posts: "/posts/:contentbasename/"',
        "taxonomies:",
        '  category: "categories"',
        '  tag: "tags"',
        "markup:",
        "  highlight:",
        "    noClasses: false",
        "    lineNos: false",
        "  tableOfContents:",
        "    startLevel: 2",
        "    endLevel: 3",
        "  goldmark:",
        "    renderer:",
        "      unsafe: true",
        "    parser:",
        "      attribute:",
        "        block: true",
        "    extensions:",
        "      passthrough:",
        "        enable: true",
        "        delimiters:",
        '          block: [["$$", "$$"]]',
        '          inline: [["$", "$"]]',
        "mediaTypes:",
        "  application/atom+xml:",
        '    suffixes: ["xml"]',
        "  application/manifest+json:",
        '    suffixes: ["webmanifest"]',
        "outputFormats:",
        "  search:",
        '    mediaType: "application/json"',
        '    baseName: "search"',
        '    path: "assets/js/data"',
        "    isPlainText: true",
        "    notAlternative: true",
        "  feed:",
        '    mediaType: "application/atom+xml"',
        '    baseName: "feed"',
        "    isPlainText: true",
        "    notAlternative: true",
        "  swconf:",
        '    mediaType: "text/javascript"',
        '    baseName: "swconf"',
        '    path: "assets/js/data"',
        "    isPlainText: true",
        "    notAlternative: true",
        "  manifest:",
        '    mediaType: "application/manifest+json"',
        '    baseName: "site"',
        '    path: "assets/img/favicons"',
        "    isPlainText: true",
        "    notAlternative: true",
        "outputs:",
        '  home: ["HTML", "feed", "search", "swconf", "manifest"]',
        '  section: ["HTML"]',
        '  taxonomy: ["HTML"]',
        '  term: ["HTML"]',
        '  page: ["HTML"]',
        "params:",
        f"  description: {_yaml_str(settings_map.get('description') or '')}",
        f"  tagline: {_yaml_str(settings_map.get('subtitle') or '')}",
        '  theme_mode: ""',
        "  toc: true",
        "  assets:",
        f"    dayjs_locale: {_yaml_str(date_locale)}",
    ]
    lines.append(f"  avatar: {_yaml_str(_avatar_url())}")
    lines.append("  footer:")
    lines.append(f"    copyright: {_yaml_str(footer or ':year')}")
    lines.append(f"    icp: {_yaml_str(icp)}")
    lines.append(f"    timezone: {_yaml_str(timezone)}")
    lines.extend(
        [
            "  social:",
            f"    name: {_yaml_str(settings_map.get('author') or '')}",
            f"    email: {_yaml_str(settings_map.get('email') or '')}",
            "    links:",
        ]
    )
    if social_links:
        for link in social_links:
            lines.append(f"      - {_yaml_str(link)}")
    else:
        lines[-1] = "    links: []"
    lines.extend(
        [
            "  comments:",
            f"    provider: {_yaml_str('kv' if comments_on else '')}",
            "  kv:",
            f"    api_base: {_yaml_str('')}",
            f"    announcement: {_yaml_str(settings_map.get('announcement') or '')}",
            f"    friend_links: {json.dumps(friend_links, ensure_ascii=False)}",
            f"    visits_enabled: {'true' if settings_map.get('visits_enabled') else 'false'}",
        ]
    )
    lines.append("menus:")
    lines.append("  main:")
    for item in _menus(labels, pages, friends_title):
        lines.append(f"    - name: {_yaml_str(item['name'])}")
        lines.append(f"      pageRef: {_yaml_str(item['pageRef'])}")
        lines.append(f"      weight: {item['weight']}")
        lines.append("      params:")
        lines.append(f"        icon: {_yaml_str(item['params']['icon'])}")
    return "\n".join(lines) + "\n"


def _post_file(post: Dict[str, Any], comments_on: bool) -> str:
    meta: Dict[str, Any] = {
        "title": post["title"],
        "date": _iso_utc(post["published_at"] or post["created_at"]),
        "lastmod": _iso_utc(post["updated_at"]),
        "slug": post["slug"],
        "description": post["summary"],
        "categories": [post["category"]] if post["category"] else [],
        "tags": post["tags"],
        "pin": bool(post["pinned"]),
        "comments": comments_on,
    }
    if post["cover_media_id"]:
        meta["image"] = f"/media/{post['cover_media_id']}"
    return _front_matter(meta) + "\n" + post["content"].rstrip() + "\n"


def _page_file(page: Dict[str, Any]) -> str:
    meta = {
        "title": page["title"],
        "date": _iso_utc(page["published_at"] or page["created_at"]),
        "lastmod": _iso_utc(page["updated_at"]),
        "slug": page["slug"],
        "url": f"/{page['slug']}/",
        "description": page["summary"],
        "layout": "page",
        "comments": False,
    }
    return _front_matter(meta) + "\n" + page["content"].rstrip() + "\n"


# ------------------------------------------------------------------ generate
def generate() -> Dict[str, Any]:
    """把数据库内容写成 Hugo 工程文件（不含构建）。"""
    from . import posts

    site_settings_map = site_settings.load()
    labels = _labels()
    comments_on = bool(site_settings_map.get("comments_enabled"))
    published = posts.published()
    post_items = [item for item in published if item["kind"] == "post"]
    page_items = [item for item in published if item["kind"] == "page"]

    CONTENT_DIR.mkdir(parents=True, exist_ok=True)
    for directory in (POSTS_DIR, PAGES_DIR):
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True, exist_ok=True)

    for post in post_items:
        (POSTS_DIR / f"{post['slug']}.md").write_text(_post_file(post, comments_on), encoding="utf-8")
    for page in page_items:
        (PAGES_DIR / f"{page['slug']}.md").write_text(_page_file(page), encoding="utf-8")

    (POSTS_DIR / "_index.md").write_text(
        _front_matter(
            {
                "title": labels["posts"],
                "cascade": {"comments": comments_on, "toc": True},
                "outputs": ["HTML"],
            }
        ),
        encoding="utf-8",
    )
    (CONTENT_DIR / "archives.md").write_text(
        _front_matter(
            {
                "title": labels["archive_title"],
                "layout": "archives",
                "icon": "fas fa-archive",
                "order": 3,
                "sitemap": True,
            }
        ),
        encoding="utf-8",
    )
    friends_title = ""
    if any(item["enabled"] for item in site_settings_map["friend_links"]):
        friends_title = FRIENDS_TITLES[site_settings_map["lang"]]
        FRIENDS_FILE.write_text(
            _front_matter(
                {"title": friends_title, "url": FRIENDS_URL, "layout": "kv-friends", "sitemap": True}
            ),
            encoding="utf-8",
        )
    else:
        FRIENDS_FILE.unlink(missing_ok=True)
    CONFIG_FILE.write_text(_render_config(site_settings_map, page_items, friends_title), encoding="utf-8")
    return {
        "posts": len(post_items),
        "pages": len(page_items),
        "config": str(CONFIG_FILE),
    }


def find_hugo() -> Optional[str]:
    candidates = [os.environ.get("KV_HUGO", "")]
    candidates.append(shutil.which("hugo") or "")
    candidates.append(str(Path(sys.executable).with_name("hugo")))
    for candidate in candidates:
        if candidate and Path(candidate).exists() and os.access(candidate, os.X_OK):
            return candidate
    return None


def _save_state(state: Dict[str, Any]) -> None:
    now = clock.iso_now()
    db.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES ('hugo_state', ?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (json.dumps(state, ensure_ascii=False), now),
    )


def stored_state() -> Dict[str, Any]:
    row = db.query_one("SELECT value FROM settings WHERE key = 'hugo_state'")
    if row is None:
        return {}
    try:
        return json.loads(row["value"])
    except ValueError:
        return {}


def build(trigger: str = "manual", wait: bool = False) -> Dict[str, Any]:
    """同步构建：生成内容 → 运行 hugo → 记录状态。

    ``wait=True``（后台手动触发）会排队等前一次构建完成，避免点了没反应。
    """
    if _build_lock.acquire(blocking=wait, timeout=BUILD_TIMEOUT if wait else -1):
        pass
    else:
        return {"ok": False, "message": "已有构建在进行中，请稍后再试", "running": True}
    started = time.monotonic()
    with _state_lock:
        _runtime.update({"running": True, "started_at": started, "trigger": trigger})
    try:
        with _state_lock:
            _runtime["trigger"] = trigger
        stats = generate()
        hugo = find_hugo()
        if hugo is None:
            result = {
                "ok": False,
                "message": "找不到 hugo 命令：请先安装 Hugo extended，或在后台设置 KV_HUGO 路径",
                "at": clock.iso_now(),
                "duration_ms": int((time.monotonic() - started) * 1000),
                "trigger": trigger,
            }
            _save_state(result)
            return result

        env = os.environ.copy()
        env["HUGO_CACHEDIR"] = str(settings.DATA_DIR / ".hugo-cache")
        env.setdefault("TZ", str(site_settings.get("timezone") or "UTC"))
        command = [hugo, "--minify", "--gc", "--cleanDestinationDir"]
        try:
            proc = subprocess.run(
                command,
                cwd=str(SITE_DIR),
                capture_output=True,
                text=True,
                timeout=BUILD_TIMEOUT,
                env=env,
                check=False,
                umask=0o022,
            )
            ok = proc.returncode == 0
            output = (proc.stdout or "") + (proc.stderr or "")
            if ok:
                # 修复旧构建遗留的 0750/0640；Caddy 不属于 kv 组。
                public = SITE_DIR / "public"
                for path in chain((public,), public.rglob("*")):
                    if not path.is_symlink():
                        path.chmod(0o755 if path.is_dir() else 0o644)
        except subprocess.TimeoutExpired:
            ok, output = False, f"构建超时（>{BUILD_TIMEOUT}s）"
        except OSError as exc:
            ok, output = False, str(exc)
        result = {
            "ok": ok,
            "message": "构建成功" if ok else "构建失败",
            "at": clock.iso_now(),
            "duration_ms": int((time.monotonic() - started) * 1000),
            "trigger": trigger,
            "posts": stats["posts"],
            "pages": stats["pages"],
            "output": output.strip()[-4000:],
        }
        _save_state(result)
        return result
    finally:
        with _state_lock:
            _runtime.update({"running": False, "started_at": 0.0})
        _build_lock.release()


def build_async(trigger: str = "publish") -> None:
    """后台构建；构建期间的新请求合并成一次补跑。"""
    _pending.set()
    if _runtime.get("running"):
        return

    def worker() -> None:
        while _pending.is_set():
            _pending.clear()
            try:
                if not _runtime.get("running"):
                    build(trigger)
            except Exception as exc:  # pragma: no cover - 兜底，避免线程静默退出
                _save_state(
                    {
                        "ok": False,
                        "message": f"构建异常：{exc}",
                        "at": clock.iso_now(),
                        "trigger": trigger,
                    }
                )

    threading.Thread(target=worker, name="hugo-build", daemon=True).start()


def status() -> Dict[str, Any]:
    state = stored_state()
    with _state_lock:
        running = bool(_runtime["running"])
        started = float(_runtime["started_at"] or 0)
    state.update(
        {
            "running": running,
            "hugo": find_hugo() or "",
            "site_dir": str(SITE_DIR),
            "public_dir": str(settings.SITE_PUBLIC_DIR),
            "seconds": int(time.monotonic() - started) if running and started else 0,
        }
    )
    return state
