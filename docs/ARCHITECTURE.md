# 架构说明

## 1. 分层规则

依赖只能向下，不能回指：

```text
api/       ──▶ services/ ──▶ core/ ──▶ (settings, db)
middleware/ ──▶ services/（只读少量状态）
main.py    ── 组装以上所有
```

| 层 | 允许做的事 | 不允许做的事 |
| --- | --- | --- |
| `api/` | 解析参数、校验登录、调用 service、映射错误码 | 写 SQL、碰文件系统、直接 import 另一侧的 api |
| `services/` | 业务规则、事务、调用 core 工具 | 依赖 FastAPI/Starlette/Pydantic，或 import api |
| `core/` | 密码、会话、IP、限流、图片嗅探、同源判断（可用 `db`、`settings`） | 依赖业务层（services/api） |
| `settings.py` | 目录布局、`config.json` 读取与热加载 | 业务逻辑 |

这些边界不是口头约定：`tests/test_architecture.py` 用 AST 检查 import 图、`assert`、
`print`、路由依赖、前端内联样式，越界直接测试失败。改架构时先改那个测试文件，
再改代码——顺序反过来就会「悄悄」绕开约束。

`api/admin` 与 `api/public` 互不引用：后台接口要求登录，公开接口（评论、打点、媒体）
不要求，混在一起最容易漏鉴权。

## 2. 请求路径

```text
浏览器
  │
  ├─ blog.example.com/            → Caddy file_server → site/public（不经过 Python）
  ├─ blog.example.com/api/*       → Caddy reverse_proxy → FastAPI
  └─ admin.example.com/           → Caddy reverse_proxy → FastAPI
                                         │
                    ┌────────────────────┴────────────────────┐
                    │ SecurityHeaders → BodyLimit → BanGuard  │
                    │ → HostGuard → 路由                      │
                    └─────────────────────────────────────────┘
```

中间件顺序（从外到内）：

1. `SecurityHeadersMiddleware` — 所有响应补安全头；后台响应加 CSP 与 `no-store`
2. `BodyLimitMiddleware` — Content-Length 或流式字节计数超过 20 MB → 413
3. `BanGuardMiddleware` — 命中封禁网段直接 403（连静态文件也不给）
4. `HostGuardMiddleware` — 配置了独立后台域名时，博客域名下的 `/admin`、`/api/admin` 一律 404；
   `127.0.0.1` 保留应急入口

后台路由统一挂两个依赖：`require_admin`（会话）与 `same_origin`（写方法必须来自本站）。

## 3. 数据模型

| 表 | 说明 |
| --- | --- |
| `users` / `sessions` / `login_log` | 管理员、会话（只存令牌哈希）、登录审计 |
| `posts` | `kind` 区分文章与独立页面；`status` 草稿/发布；`pinned`、`cover_media_id` |
| `post_tags` | 标签（大小写不敏感去重） |
| `media` | 媒体元数据；文件名为内容哈希，文件在 `data/media/` |
| `comments` | 评论，`status` 待审/通过/垃圾；只存 IP 的 HMAC 指纹 |
| `visits` | 页面浏览（有 `ip` 与 `ip_mask` 两列，展示默认脱敏） |
| `bans` | IP/CIDR 封禁，可带过期时间 |
| `settings` | 站点设置、Hugo 构建状态 |

所有时间为 UTC 字符串 `YYYY-MM-DDTHH:MM:SS`；SQLite 开启 WAL、外键、busy_timeout，
每个线程复用一条连接。

## 4. 站点构建管线

`services/hugo.py` 是唯一把数据库翻译成 Hugo 工程的地方：

1. 读取 `settings.py` 的安装配置 → `baseURL`、域名
2. 读取 `site_settings` → `site/hugo.yaml`（语言、分页、输出格式、菜单、评论 provider）
3. 清空并重写 `site/content/posts/*.md`、`site/content/pages/*.md`、`archives.md`
4. 运行 `hugo --minify --gc --cleanDestinationDir`（超时 180 秒）
5. 结果（成功/失败、耗时、日志尾部）写入 `settings.hugo_state`，后台仪表盘可见

触发点：发布/下架/删除文章、保存设置、修改域名、手动点击构建、服务启动时产物缺失。
构建请求会合并：一次构建进行中收到的新请求只记一个标记，结束后补跑一次。

页面 URL：

- 文章 → `/posts/<slug>/`（`permalinks`）
- 页面 → `/<slug>/`（front matter 里写死 `url`）
- 归档 → `/archives/`（自动生成）

## 5. 前端结构

后台是 React 单页应用。公开博客不使用这套前端。

| 文件 | 职责 |
| --- | --- |
| `frontend/admin/main.jsx`、`App.jsx` | React 挂载、主题、登录态、hash 路由 |
| `frontend/admin/*.jsx` | 页面组件、通用表单、通知和弹窗 |
| `backend/app/static/admin/assets/js/api.js` | fetch 封装：JSON、错误消息、401 回调 |
| `backend/app/static/admin/assets/react/admin.js` | 预构建生产包；与源码一同提交 |

开发机运行 `npm ci` 和 `npm run ui:build`；CI 用 `npm run ui:check` 校验产物。生产环境无需 Node.js。

样式分成 `tokens → base → components → layout → views` 五层，详见 [DESIGN.md](DESIGN.md)。

验证方式有三道：`pytest`（后端）、`ruff`（Python 风格）、`npm run ui:smoke`（jsdom 渲染
每个视图并打真实接口）。jsdom 不画像素，但能挡住白屏、未捕获异常、接口字段改名
这类问题；视觉细节仍需人来点一遍。

## 6. 与主题的边界

- `site/themes/chirpy-hugo/` 是上游副本，不改文件（`VENDOR.md` 记录来源与两处必要差异：
  删除 `module.toml` 避免 Hugo Modules 依赖 Go；删除 `languages.toml` 因为站点自己声明语言）
- 站点级覆盖放在 `site/layouts/`、`site/assets/`、`site/static/`
- 评论组件通过 theme 的 `comments/<provider>.html` 约定接入，不 fork 主题
- 字体与阅读排版是站点级的 `site/static/assets/kv/typography.css` + 自托管字体，
  在主题样式之后加载，只覆盖字体相关规则（详见 [DESIGN.md](DESIGN.md)）
- 站点的 `params` 深合并主题默认值；但 `markup`、`languages`、`outputs` 等分类是**整体替换**，
  所以生成的 `hugo.yaml` 里把这些分类写全（这也是主题 `docs/CONFIG.md` 的契约）

## 7. 关键取舍

| 决定 | 原因 |
| --- | --- |
| 静态站 + 少量动态接口 | 博客 99% 的请求是读，交给 Caddy 最省资源；评论/统计才回源 |
| 数据库是唯一真相，Hugo 只渲染 | 备份、迁移、后台搜索都只需要一个数据源 |
| 单进程、内存限流 | systemd 起 1 个 worker，限流天然全局；需要多 worker 时替换 `core/limits.py` 即可 |
| 不引入前端构建链 | 后台 SPA 用原生 ES 模块，直接由 FastAPI 托管，省掉 npm 与产物同步问题 |
| 媒体走 `/media/<id>` 而非复制进静态目录 | 上传即生效，不必每次构建复制图片；带 ETag 与一年缓存 |
| 内容生成物全部可删除重建 | `site/content`、`site/hugo.yaml`、`site/public` 都不进版本库 |

## 8. 扩展点

- **换主题**：把新主题放进 `site/themes/`，改 `services/hugo.py` 里 `theme:` 与菜单/参数映射
- **换评论系统**：`site_settings.comments_enabled` 决定 `comments.provider`；也可以直接改成
  `giscus`，把 `site/layouts/_partials/comments/kv.html` 删除即可
- **对象存储**：`services/media.py` 只有 `save_upload/path_of/delete/thumbnail` 四个出口，
  换成 S3 只需实现这四个函数
- **多语言**：`site_settings.lang` 支持 zh-CN/zh-TW/en/ja；要真正多语言站点，把生成的
  `languages` 块扩成多语言并给文章加 `lang` 字段
