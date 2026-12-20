# AGENTS.md — 给改代码的人（和 AI）的说明书

> 读这一页就能安全地改这个仓库。它描述**事实和约束**，不是风格建议。
> 改完代码请顺手更新这一页；这一页过时比代码过时更危险。

## 1. 这是什么

KV = 自托管中文博客：**FastAPI 写作后台 + Hugo（Chirpy 主题）静态站**。

- 数据库（SQLite）是唯一真相；`site/` 下的 Markdown、`hugo.yaml`、`public/` 全是生成物
- 后台保存/发布 → 生成 Markdown → 跑 `hugo` → Caddy 托管静态产物
- 只有评论、打点、媒体、后台接口会回到 Python（`/api/*`、`/media/*`、`/admin*`）

## 2. 目录地图（只列需要知道的）

```text
backend/app/
  main.py              create_app()：中间件顺序、路由挂载、后台 SPA 托管
  settings.py          KV_HOME 布局 + config.json（域名/TLS/授权码），进程内缓存
  clock.py  db.py  schema.sql
  core/                工具：密码、会话、IP、限流、同源、图片、HTTP
  services/            业务：auth posts media comments settings stats backup hugo
  api/deps.py          路由共用依赖：require_admin / same_origin / current_user
  api/admin/*          后台接口（除 auth 外全部挂登录依赖，见 api/admin/__init__.py）
  api/public/*         公开接口：comments media stats
  middleware/          安全头、请求体上限、封禁、主机守卫
  deploy/caddy.py      渲染并应用 Caddyfile（root 助手脚本调用）
  static/admin/        后台 SPA（原生 ES 模块 + 4 个 CSS 层，无构建步骤）
site/
  themes/chirpy-hugo/  上游主题副本，只读（见 VENDOR.md）
  layouts/  assets/  static/   站点级覆盖（评论组件、字体、排版、打点）
  content/  public/  hugo.yaml 生成物，已 gitignore
scripts/               kv、kv-site-apply、导入旧站、重置密码、dev-preview、ui-smoke
tests/                 pytest（含架构约束测试）+ 前端 jsdom 冒烟
docs/                  ARCHITECTURE / OPERATIONS / MIGRATION / DESIGN / EXTENDING / SECURITY
```

## 3. 硬性约束（`tests/test_architecture.py` 会检查）

| 规则 | 原因 |
| --- | --- |
| `services/` 不得 import fastapi/starlette/pydantic，也不得 import `api` | 业务逻辑要能脱离 HTTP 测试与复用 |
| `core/` 不得 import `services`/`api`（可以用 `db`、`settings`） | 依赖只能向下 |
| `api/admin` 与 `api/public` 互不引用 | 防止匿名接口顺手用上后台逻辑 |
| `api/` 不得 import `sqlite3`、`app.db` | 数据访问只经 services |
| 生产代码禁止 `assert` 做校验 | `python -O` 会删掉断言 |
| 生产代码禁止 `print`（`deploy/caddy.py` 例外，它是 CLI） | 用日志 |
| 不留待办标记（TODO / FIXME） | 写成 issue |
| 每个 `.py` 模块必须有 docstring | 说明「这个文件负责什么」 |
| 后台路由必须挂 `require_admin`（`auth` 白名单除外） | 新的后台模块忘了鉴权会直接测试失败 |
| 公开写接口必须挂 `require_same_origin` | CSRF 防线 |
| 视图 JS 不写内联 `style="..."` | 深浅色/主题统一由 CSS 管理 |
| 字体只改 `assets/fonts/` 与两个 CSS 变量 | 站点是文楷单一家族，别再引入第四种字体 |
| 每个 `views/*.js` 必须在 `app.js` 的 ROUTES 注册 | 防止留下死视图 |

## 4. 常用命令

```bash
# 后端
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt "hugo==0.172.1"
.venv/bin/python -m pytest             # 全部测试（含架构约束）
.venv/bin/ruff check backend tests && .venv/bin/ruff format --check backend tests

# 本地跑起来
cd backend && KV_HOME=.. ../.venv/bin/uvicorn app.main:app --port 8080
.venv/bin/python scripts/dev-preview.py --port 3000     # 前台（等价于线上 Caddy）

# 前端冒烟（需要 node + jsdom）
npm install && KV_USER=admin KV_PASSWORD=… npm run ui:smoke

# 站点构建
cd backend && KV_HOME=.. ../.venv/bin/python -c "from app.services import hugo; print(hugo.build('manual', wait=True)['message'])"
```

数据目录由 `KV_HOME` 决定（默认 `/opt/kv`）；测试用临时目录，不会碰生产数据。

## 5. 改功能时的固定动作

| 我要做的事 | 需要改哪里 | 别忘 |
| --- | --- | --- |
| 加一个后台接口 | `api/admin/<域>.py` + `services/<域>.py` | 新模块要加进 `api/admin/__init__.py` 的 `protected` 列表 |
| 加一张表 / 一列 | `backend/app/schema.sql`（只追加） | 老库迁移写在文件末尾注释里，并跑一次备份 |
| 加一个设置项 | `services/settings.py` 的白名单 + 默认值、`api/admin/settings.py` 校验、前端 `views/settings.js` | 设置项会进 `hugo.yaml` 时要同步 `services/hugo.py` |
| 加一个后台页面 | `static/admin/assets/js/views/<name>.js` + `app.js` 的 ROUTES + 侧栏 `index.html` | 类名先查 `docs/DESIGN.md` 的组件表，不要新造 |
| 改博客样式 | `site/static/assets/kv/typography.css`（排版）或 `site/assets/`（SCSS） | 不要改 `site/themes/chirpy-hugo/` |
| 改前台模板 | `site/layouts/` 放同名覆盖文件 | 主题升级时这些文件要重新核对 |
| 改发布流程 | `services/hugo.py` + `tests/test_backup_and_site.py` | 测试会真跑一次 hugo |

## 6. 安全红线

- 后台域名隔离：`middleware/guard.py`；改路由前缀时确认 `/admin`、`/api/admin` 仍被覆盖
- 会话：Cookie 只存随机令牌，数据库存 SHA-256；不要往 Cookie 里塞用户信息
- 所有写操作都过 `same_origin`；新增公开写接口必须显式挂这个依赖
- 上传：`core/images.py` 用魔数判类型，文件名由服务端生成
- 输出：前端一律 `esc()`；后端返回 JSON，不拼 HTML
- 限流：登录、评论、打点各有窗口，位置见 `docs/OPERATIONS.md` 的限额表

## 7. 提交前自检

```bash
.venv/bin/ruff check backend tests
.venv/bin/python -m pytest
KV_USER=… KV_PASSWORD=… npm run ui:smoke     # 动了前端就跑
```

三条都绿，再提交。改了行为就顺手改对应的测试与文档；**这个仓库不接受「只改代码」的 PR**。
