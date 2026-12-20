# KV

**一个安静的自托管中文博客：FastAPI 写作后台 + Hugo（Chirpy 主题）静态站点。**

KV 是 [blog-l-ui](https://github.com/Kazene1/blog-l-ui) 的重写：后台保留，前端换成
[cpalau/chirpy-hugo](https://github.com/cpalau/chirpy-hugo) 主题；4 万行「哪里都能改、
哪里都不敢改」的代码拆成可分层阅读的模块。

- 写作在后台（登录、Markdown、媒体库、评论审核、访客统计、备份）
- 阅读在前台（Hugo 生成的纯静态站点，主题是 Chirpy：深浅色、目录、搜索、PWA）
- 发布 = 保存 → 服务端生成 Markdown → 调用 `hugo` → Caddy 直接托管静态产物
- 一台 1 核 1G 的 VPS 就能跑：SQLite + 一个 Python 进程，没有 Node 构建链、没有 Redis

---

## 架构

```text
                      ┌──────────────────────── 访客 ────────────────────────┐
                      │                                                       │
              https://blog.example.com                              https://admin.example.com
                      │                                                       │
                 ┌────▼───────────────────────────────────────────────────────▼────┐
                 │                            Caddy                                │
                 │  /            → site/public（Hugo 产物，静态文件）                  │
                 │  /api/*       → 127.0.0.1:8080（评论、打点）                        │
                 │  /media/*     → 127.0.0.1:8080（图片，带 ETag 长缓存）              │
                 │  admin 域名   → 127.0.0.1:8080（后台 SPA + /api/admin/*）          │
                 └────┬───────────────────────────────────────────────────────┬────┘
                      │                                                       │
                 ┌────▼─────────────── FastAPI（单进程） ───────────────────────▼────┐
                 │ api/        路由与参数校验（admin / public，两层不互相引用）        │
                 │ services/   业务逻辑：文章、媒体、评论、设置、统计、备份、Hugo 构建  │
                 │ core/       无业务依赖：密码、会话、IP、限流、同源校验、图片嗅探     │
                 │ db.py       SQLite（WAL），全部参数化查询                          │
                 └────┬─────────────────────────────────────────────────────────────┘
                      │ hugo --minify --gc
                 ┌────▼────────────────┐        ┌──────────────────────────────┐
                 │ site/content/*.md    │───────▶│ site/public/（静态站点）      │
                 │ site/hugo.yaml       │        └──────────────────────────────┘
                 └─────────────────────┘
```

发布流程只有一条路径：**数据库是唯一真相**，Hugo 只是渲染器。后台每次保存设置或发布
文章都会重建站点；构建状态与日志在仪表盘上直接可见。

## 目录结构

```text
backend/
  app/
    main.py            # create_app()：挂中间件、挂路由、托管后台 SPA
    settings.py        # 目录布局与 config.json（域名、TLS、初始化授权码）
    db.py  schema.sql  # SQLite 连接池与表结构
    core/              # 无业务依赖的工具（密码、会话、IP、限流、CSRF、图片）
    services/          # 业务逻辑（文章、媒体、评论、设置、统计、备份、hugo）
    api/admin/         # 后台接口（auth、posts、media、comments、visitors…）
    api/public/        # 公开接口（评论、媒体、打点、健康检查）
    middleware/        # 安全头、主机守卫、封禁、请求体上限
    static/admin/      # 后台 SPA：index.html + css/ + 11 个 ES 模块
  requirements.txt
site/                  # Hugo 工程（内容由后台生成）
  themes/chirpy-hugo/  # 主题：vendor 自 cpalau/chirpy-hugo，原样保留
  layouts/_partials/comments/kv.html   # 评论组件（接后台 API）
  static/assets/kv/    # 评论样式/脚本 + 浏览打点脚本
deploy/systemd/        # kv.service
scripts/               # kv（运维命令）、kv-site-apply、重置密码、旧站迁移、演示数据、本地预览
tests/                 # pytest：55 个用例，含架构约束与真实 Hugo 构建
```

## 快速开始（VPS）

要求：Debian/Ubuntu 或 Rocky/Fedora，root 权限，80/443 可用。

```bash
git clone https://github.com/Kazene1/KV.git && cd KV
sudo bash install.sh
```

服务器上没有 git 也可以（脚本会自己下载源码包）：

```bash
curl -fsSL https://raw.githubusercontent.com/Kazene1/KV/main/install.sh -o kv-install.sh
sudo bash kv-install.sh
```

安装脚本会：装依赖 → 建 `kv` 用户 → 建 venv → 装 Hugo → 写 `config.json` →
注册 systemd → 配 sudo 规则 → 生成 Caddyfile → 启动服务 → 首次构建站点，最后打印
**初始化授权码**（8 位数字，只显示一次）。

无交互安装：

```bash
sudo BLOG_DOMAIN=blog.example.com ADMIN_DOMAIN=admin.example.com \
     LE_EMAIL=me@example.com KV_ASSUME_YES=1 bash install.sh
```

打开后台 → 输入授权码 → 创建管理员 → 写第一篇文章。

常用命令：

```bash
kv status          # 服务与站点状态
kv logs            # 最近日志
kv build           # 手动重建站点
kv backup          # 导出数据库快照
kv reset-password  # 忘记密码时的应急入口
kv site apply      # 改完域名后重新生成 Caddyfile
```

## 本地开发

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pip install "hugo==0.172.1"     # PyPI 提供 Hugo 二进制

# 1. 造一个带演示数据的实例（管理员 demo / demo-password-123，数据在 .devhome/）
.venv/bin/python scripts/dev-seed.py --build

# 2. 后端
cd backend && KV_HOME=../.devhome ../.venv/bin/uvicorn app.main:app --port 8080

# 3. 前台预览：把 site/public 与 /api/* 放在同一个源上，等价于线上 Caddy
KV_SITE_DIR=../site ../.venv/bin/python scripts/dev-preview.py --port 3000
```

打开 <http://127.0.0.1:3000/> 看前台，<http://127.0.0.1:8080/admin/> 进后台
（`make venv dev` 之后也可以直接用 `make seed` / `make preview`）。

测试与检查：

```bash
.venv/bin/ruff check backend tests        # 静态检查
.venv/bin/python -m pytest                # 后端 + 架构约束（55 个用例）
npm install && npm run ui:smoke           # 后台界面冒烟（jsdom，无浏览器）
```

## 后台能做什么

| 模块 | 能力 |
| --- | --- |
| 仪表盘 | 发布量、今日/7 天浏览、待审评论、媒体占用、站点构建状态与日志 |
| 文章与页面 | Markdown 编辑器、slug、分类、标签、摘要、封面、置顶、草稿/发布 |
| 媒体库 | 拖拽上传（魔数校验）、自动缩略图、复制 Markdown、删除即清理封面引用 |
| 评论 | 待审/通过/垃圾、批量操作；前台是 Chirpy 文章页里的原生评论区 |
| 访客与封禁 | 30 天浏览趋势、热门页面、访客明细（IP 脱敏）、IP/CIDR 封禁 |
| 站点设置 | 标题、副标题、作者、语言、时区、每页数量、页脚、备案号、社交链接、评论开关 |
| 域名与构建 | 修改博客/后台域名与 TLS 模式，预览生成的 Caddyfile，手动重建 |
| 备份 | 内容 JSON 导出/导入、完整 SQLite 快照下载 |
| 账号 | 改密、会话列表与注销、多管理员、登录记录 |

## 字体

三套字体全部自托管（不请求 Google Fonts / jsDelivr，国内可用），许可都是 SIL OFL 1.1：

| 用途 | 字体 | 说明 |
| --- | --- | --- |
| 博客全文（正文 + 标题 + 导航） | [霞鹜文楷](https://github.com/lxgw/LxgwWenKai) | 中英文同一字形家族，带真实 400/700 两档字重（标题不是合成粗体）；按 unicode-range 切成 97×2 片，单页只下用到的字 |
| 代码 | [JetBrains Mono](https://www.jetbrains.com/lp/mono/) | `0/O`、`1/l/I` 区分明显 |
| 后台界面 | [Inter](https://rsms.me/inter/) | 后台是高频操作的工具栏，用清晰的无衬线更省眼；想换文楷改一个变量即可 |

排版规则在 `site/static/assets/kv/typography.css`（博客）与后台 `assets/css/tokens.css`；
字体文件与版权声明在 `assets/fonts/`。换字体只改 CSS 变量，不需要动模板。

## 主题与自定义

- 主题文件在 `site/themes/chirpy-hugo/`，是上游的 **只读副本**（含 LICENSE/NOTICE）。
- 想改样式：在 `site/assets/` 加 SCSS；想改模板：在 `site/layouts/` 里放同名覆盖文件。
- 评论组件就是覆盖出来的：`site/layouts/_partials/comments/kv.html`，由后台在生成
  `hugo.yaml` 时把 `params.comments.provider` 设为 `kv` 触发。
- `site/hugo.yaml`、`site/content/**`、`site/public/**` 都是生成物，不要手改。

## 安全设计

- 后台域名与博客域名可用 Caddy 分离；应用层再校验一次主机名，博客域名访问 `/admin` 直接 404
- 会话：随机令牌 + 只存 SHA-256，Cookie `HttpOnly; SameSite=Strict; Secure`（HTTPS 时）
- 密码：PBKDF2-SHA256（26 万轮），登录失败按 IP+用户名限流，并记录登录审计
- 写操作强制同源校验（Origin/Referer），不存在 CSRF token 遗漏点
- 上传按文件魔数判类型，文件名由服务端生成；媒体读取经过目录逃逸校验
- 响应头：`nosniff`、`Referrer-Policy`、`X-Frame-Options`、后台 CSP `frame-ancestors 'none'`
- 请求体上限 20 MB，评论有频率限制与蜜罐字段，IP 封禁在路由前拦截
- 备份文件不含密码哈希；数据库快照含哈希，按机密文件保管

## 从 blog-l-ui 迁移

旧站内容可直接搬到新库：

```bash
sudo -u kv env KV_HOME=/opt/kv /opt/kv/.venv/bin/python \
  /opt/kv/scripts/import-blog-l-ui.py --db /opt/myblog/data/blog.db
```

功能对照与「哪些功能被砍掉了、用什么替代」见 [docs/MIGRATION.md](docs/MIGRATION.md)。

## 文档

- [AGENTS.md](AGENTS.md) — 目录地图、硬性约束、改功能前必读（人/AI 同一份）
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — 分层、数据模型、构建管线、设计取舍
- [docs/DESIGN.md](docs/DESIGN.md) — 设计令牌、组件清单、页面骨架、可访问性
- [docs/EXTENDING.md](docs/EXTENDING.md) — 加接口/设置/表/页面/公开接口的具体步骤
- [docs/SECURITY.md](docs/SECURITY.md) — 威胁模型、防线清单、上线检查表
- [docs/OPERATIONS.md](docs/OPERATIONS.md) — 安装、升级、备份、排查、换用 Nginx
- [docs/MIGRATION.md](docs/MIGRATION.md) — 与 blog-l-ui 的差异与迁移清单

## 许可

代码 MIT。主题来自 [cpalau/chirpy-hugo](https://github.com/cpalau/chirpy-hugo)，
它是 [cotes2020/jekyll-theme-chirpy](https://github.com/cotes2020/jekyll-theme-chirpy)
的 Hugo 移植，MIT 许可与版权声明见 `site/themes/chirpy-hugo/LICENSE` 与 `NOTICE.md`。
