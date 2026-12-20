#!/usr/bin/env python3
"""准备一个可以直接玩的本地实例（演示数据 / CI 用）。

做的事：

1. 在 ``--home``（默认 ``./.devhome``）写好 config.json 与数据目录
2. 建库、创建管理员（默认 demo / demo-password-123）
3. 写入几篇示例文章与一个独立页面（已存在同名 slug 会跳过）
4. 可选：立刻构建一次站点

因为要先确定目录，所以环境变量在 import 应用模块之前设置。

    .venv/bin/python scripts/dev-seed.py --home /tmp/kv-demo --build
    # 然后
    cd backend && KV_HOME=/tmp/kv-demo KV_SITE_DIR=../site ../.venv/bin/uvicorn app.main:app --port 8080
    KV_SITE_DIR=./site .venv/bin/python scripts/dev-preview.py --port 3000
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

POSTS = [
    {
        "title": "从 blog-l-ui 到 KV：为什么重写",
        "kind": "post",
        "status": "published",
        "category": "随笔",
        "tags": ["架构", "重构"],
        "summary": "4 万行单文件后台拆成 5 层，前台换成 Hugo 的 Chirpy 主题。",
        "content": """## 起因

旧站把路由、中间件、模板、业务逻辑全塞在一个文件里，改一个接口要读 1500 行。

新结构按依赖方向分层：`api → services → core → db`，每一层只认识下一层。

## 结果

| 项目 | 旧站 | 新站 |
| --- | --- | --- |
| 后端入口 | 1515 行 | 101 行 |
| 后台脚本 | 7339 行单文件 | 13 个 ES 模块 |
| 前台 | 手写 HTML/CSS/JS | Hugo + Chirpy 主题 |

> 可维护性不是「代码短」，而是「改一处不用推理整个系统」。

```python
def create_app() -> FastAPI:
    app = FastAPI()
    app.include_router(public.router)
    app.include_router(admin.router, prefix="/api/admin")
    return app
```
""",
    },
    {
        "title": "发布流程：一次保存，一次构建",
        "kind": "post",
        "status": "published",
        "category": "使用",
        "tags": ["Hugo", "发布"],
        "summary": "后台保存文章后，服务端把数据库内容翻译成 Markdown，再调用 hugo 生成静态站。",
        "content": """## 数据在哪

文章、标签、评论都在 SQLite；Hugo 只是渲染器，不持有内容。

## 发布时发生什么

1. `services/hugo.py` 把文章写成 `site/content/posts/<slug>.md`
2. 运行 `hugo --minify --gc`
3. Caddy 直接托管 `site/public`

失败也没关系：构建状态和日志会显示在后台首页。
""",
    },
    {
        "title": "关于本站",
        "kind": "page",
        "status": "published",
        "summary": "站点说明",
        "content": "这是一个 KV 演示站点：写作在后台，前台是 Chirpy 主题的静态页。\n\n评论与访客统计仍然走后端接口。\n",
    },
]

SETTINGS = {
    "title": "KV 演示站点",
    "subtitle": "FastAPI 写作后台 + Chirpy 静态站点",
    "description": "用 KV 管理文章，发布时自动构建成 Hugo（Chirpy）静态站。",
    "author": "KV",
    "email": "hi@example.com",
    "lang": "zh-CN",
    "timezone": "Asia/Shanghai",
    "footer_text": "© :year :author",
    "comments_enabled": True,
    "comments_review": False,
    "social_links": [{"name": "GitHub", "url": "https://github.com/Kazene1/KV"}],
}


def main() -> int:
    parser = argparse.ArgumentParser(description="生成一个带演示数据的 KV 实例")
    parser.add_argument("--home", default=str(REPO_ROOT / ".devhome"))
    parser.add_argument("--user", default="demo")
    parser.add_argument("--password", default="demo-password-123")
    parser.add_argument("--token", default="00000000", help="初始化授权码（演示用固定值）")
    parser.add_argument("--build", action="store_true", help="写完数据后立刻构建一次站点")
    args = parser.parse_args()

    home = Path(args.home).expanduser().resolve()
    for sub in ("data", "site"):
        (home / sub).mkdir(parents=True, exist_ok=True)

    config = home / "config.json"
    if not config.exists():
        config.write_text(
            json.dumps(
                {
                    "blog_host": "",
                    "admin_host": "",
                    "app_port": 8080,
                    "https": False,
                    "tls_mode": "off",
                    "email": "",
                    "setup_token": args.token,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
        config.chmod(0o600)

    os.environ["KV_HOME"] = str(home)
    os.environ.setdefault("KV_DATA_DIR", str(home / "data"))
    os.environ.setdefault("KV_SITE_DIR", str(REPO_ROOT / "site"))

    sys.path.insert(0, str(REPO_ROOT / "backend"))

    from app import db
    from app.services import auth, hugo, posts, site_settings

    db.init_db()
    if auth.setup_required():
        auth.setup(args.token, args.user, args.password)
        print(f"管理员已创建：{args.user} / {args.password}")
    else:
        print("管理员已存在，跳过创建")

    site_settings.save(SETTINGS)

    created = 0
    for payload in POSTS:
        try:
            posts.create(payload)
            created += 1
        except ValueError as exc:  # 同 slug 已存在
            print(f"跳过「{payload['title']}」：{exc}")
    print(f"写入文章 {created} 篇")

    if args.build:
        result = hugo.build("seed", wait=True)
        print("站点构建：" + ("成功" if result.get("ok") else f"失败（{result.get('message')}）"))
    print(f"完成。KV_HOME={home}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
