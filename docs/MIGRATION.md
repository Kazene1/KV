# 从 blog-l-ui 迁移到 KV

这次不是「复制一份再删几行」，而是按新的分层重写后端、重写后台前端、换掉博客前台。
下面列清楚：哪些能力保留、哪些被移除、内容怎么搬、为什么这么选。

## 1. 规模变化

| 项目 | blog-l-ui | KV |
| --- | --- | --- |
| 后端 | 38 个模块，`main.py` 1515 行、`admin_core.py` 2090 行 | 5 层，`main.py` 101 行，最大模块 510 行（`services/hugo.py`） |
| 后台前端 | `admin.js` 7339 行 + `admin.css` 2934 行 + `index.html` 1985 行 | 13 个 ES 模块 + 3 个 CSS 文件（共 1080 行） |
| 博客前台 | 手写 `blog.js` 2384 行 + `blog.css` 2321 行 | Hugo + Chirpy 主题（vendor） |
| 数据库 | 30+ 张表（含存储迁移、地理、Passkey、代理等） | 10 张表 |
| 测试 | 6 个文件、覆盖部分接口 | 43 个用例，含真实 Hugo 构建与 Caddyfile 生成 |

## 2. 保留的能力

| 能力 | 说明 |
| --- | --- |
| 文章 / 页面 CRUD | Markdown、slug、分类、标签、摘要、封面、置顶、草稿/发布 |
| 媒体库 | 上传校验（魔数白名单）、缩略图、去重、删除清理引用 |
| 账号与登录 | 初始化授权码、多管理员、改密、会话管理、登录审计 |
| 安全基础 | 会话 Cookie、同源校验、安全头、CSP、请求体上限、IP/CIDR 封禁 |
| 站点设置 | 标题/作者/语言/时区/页脚/备案号/社交链接 |
| 域名与 TLS | 博客和后台独立回源 TLS/端口、生成 Caddyfile、自动 apply + reload |
| Cloudflare CDN / DNS | Token 校验、按域名检测和绑定 A/AAAA/CNAME、小黄云、Zone SSL/TLS 与始终 HTTPS、只读回源规则诊断 |
| 访客统计 | 后台「访问统计与 IP」可选择启用本站统计（默认关闭）、调整保留天数、查看趋势和热门页面、筛选脱敏记录及管理 IP/CIDR 封禁 |
| 公告与友链 | 后台可编辑纯文本首页公告、为友链排序并逐条切换公开状态；保存后由服务端重建 Chirpy，只有存在公开友链时才生成 `/community/links/` 及导航入口 |
| 备份 | 内容 JSON 导出/导入、SQLite 快照；替换导入自动保留最近一份导入前快照，可在后台下载 |
| 一键安装 | `install.sh` + systemd + Caddy，保留原有运维习惯 |

## 3. 被移除的能力与替代方案

| 旧功能 | 为什么去掉 | 现在怎么办 |
| --- | --- | --- |
| Telegram 媒体存储、存储迁移 | 一半的复杂度来自两套存储与迁移进度机；个人站本地磁盘足够 | 媒体存 `data/media/`，用 `rsync`/快照备份；需要对象存储时改 `services/media.py` 四个函数 |
| Xray / SOCKS 代理 | 与博客无关的运维面，维护成本高、风险大 | 单独用官方脚本或容器部署 |
| Turnstile 人机校验 | 第三方依赖 + 一整套 Cookie 签名逻辑 | 评论和留言已停用，不需要评论人机校验 |
| Passkey / WebAuthn | `webauthn` 依赖 + 挑战表 + 降级流程 | 强密码 + 登录限流 + 会话管理；密码管理器生成随机密码即可 |
| 相册 / 广告位 | 属于旧前台的展示模块，Chirpy 没有对应版式 | 用「页面」（`kind=page`）或直接放 Markdown；相册可以放媒体库 + 图片页 |
| 访客地理 / ASN / 风险评分 | 依赖外部 Geo API、每日任务、评分规则表 | 保留精确的浏览统计与封禁；需要地理数据时看 Caddy 日志 |
| Wayback 归档同步 | 定时任务 + 外部服务，价值有限 | 需要时用 `curl` 调 Save Page Now |
| 站内搜索（SQLite FTS） | 静态站自带客户端搜索索引 | Chirpy 内置搜索（`/assets/js/data/search.json`） |
| 文章自定义 CSS/JS | 静态站无法按文章注入（可做但会破坏缓存与 CSP） | 在 `site/assets/` 加全局样式；单篇需要特殊排版时用 Markdown/短代码 |
| 文章浏览数 | 静态页无法在服务端累加 | 仪表盘有页面级浏览统计（来自打点），不显示在文章页 |

### 后台功能迁回进度

上述公告、友链和访客管理已接通后台接口；公告和友链经 Hugo 发布，不载入旧版博客脚本。升级后如需继续采集新的访问记录，请在后台手动开启；关闭采集不会清空旧记录。打点不发送 Cookie、查询参数或片段，并尊重 DNT 和 GPC。IP 封禁作用于应用请求，不代表 Caddy 会阻止读取静态页面。

这不是旧版全量迁回。角色分权、AI 草稿与视频链接工具、分组相册、Passkey、Turnstile、运行诊断、静态导出和更完整的备份流程仍需逐项核对并补齐。博客和后台可独立配置 Cloudflare 回源，见[运维指南](OPERATIONS.md#cloudflare-双域名独立回源)。不迁回 Xray、跨存储迁移任务、Wayback 定时推送及旧式广告/自定义脚本注入。这些功能要么属于独立运维，要么在静态博客中增加外部依赖或破坏内容安全边界。媒体本地备份与导出仍有价值，与跨存储搬迁分开处理。

## 4. 内容迁移

旧库路径通常是 `/opt/myblog/data/blog.db`。

```bash
sudo -u kv env KV_HOME=/opt/kv /opt/kv/.venv/bin/python \
  /opt/kv/scripts/import-blog-l-ui.py --db /opt/myblog/data/blog.db --dry-run   # 先看统计
sudo -u kv env KV_HOME=/opt/kv /opt/kv/.venv/bin/python \
  /opt/kv/scripts/import-blog-l-ui.py --db /opt/myblog/data/blog.db             # 真导入
```

脚本行为：

- 旧库以**只读**方式打开，不改动旧站
- 文章按 slug 导入；同名 slug 会跳过并在结尾汇总
- 标签、置顶、发布状态、创建/发布时间一并保留
- 历史评论不导入；旧站数据库不要删除，可作为归档
- 媒体**不迁移**：旧站图片地址是 `/media/<旧编号>`，新库编号不同，需要重新上传后替换

导入完成后到后台「设置 → 保存并重新构建」，前台才会出现内容。

## 5. 数据模型对照

| blog-l-ui | KV | 说明 |
| --- | --- | --- |
| `posts.content_md` | `posts.content` | 字段改名，语义不变 |
| `posts.excerpt` | `posts.summary` | 同上 |
| `posts.pinned_at` | `posts.pinned` | 从时间戳简化为布尔 |
| `posts.status` | `posts.status` | 仍是 `draft` / `published` |
| （无） | `posts.kind` | 新增：`post` / `page` |
| （无） | `posts.category` | 新增：Chirpy 有分类导航 |
| `post_tags` | `post_tags` | 结构不变 |
| `media.storage/tg_*` | （无） | 只保留本地存储字段 |
| `comments.visitor_ip` 等 | `comments.ip_hash` | 不再存明文 IP |
| `visit_log` + `visit_activity` + `visit_geo` + `geo_daily` | `visits` | 合并为一张表 |
| `ip_blocks` | `bans` | 简化：cidr + 原因 + 可选过期 |
| `settings` / `admin_users` / `sessions` / `admin_login_log` | 同名职责 | 字段精简 |

## 6. 迁移后的检查清单

1. 前台首页、文章页、分类、标签、归档、搜索都能打开
2. 文章里的图片地址已替换为新的 `/media/<编号>`
3. 后台「站点设置」里标题、作者、页脚、备案号、社交链接已填
4. 确认升级重建后的前台不再加载评论组件
5. 做一次 JSON 备份 + 数据库快照，保存到本机之外
6. 用手机打开一次：深浅色切换、目录、代码块横向滚动是否正常

评论、留言和后台审核已移除。升级不会删除已有评论记录，完整 SQLite 快照仍可用于归档；内容 JSON 不再导出或导入评论。
