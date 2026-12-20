# 安全模型

个人博客的威胁模型很具体：**自动化扫描 + 撞库 + 评论/上传滥用 + CSRF**。
不假设对方能拿到服务器 shell；假设他只能发 HTTP 请求。

## 1. 边界

```text
互联网 ──▶ Caddy（TLS、静态文件、反向代理）
                 │  /api/*、/media/*、admin 域名 → 127.0.0.1:8080
                 ▼
          FastAPI（uvicorn，单 worker，只监听回环）
                 │
                 ├─ SQLite（data/kv.db，0600，属主 kv）
                 └─ data/media/（上传文件）
```

- uvicorn 只绑 `127.0.0.1`；对外只有 Caddy
- 应用只信任来自 `127.0.0.1` 的 `X-Forwarded-For`（`--forwarded-allow-ips=127.0.0.1`）
- 后台域名可与博客域名分离：Caddy 分站点，应用层 `HostGuard` 再拦一次

## 2. 认证与会话

| 项 | 做法 | 位置 |
| --- | --- | --- |
| 密码存储 | PBKDF2-HMAC-SHA256，26 万轮，每用户独立盐 | `core/passwords.py` |
| 初始化 | 安装时生成 8 位一次性授权码（`config.json` 0600），用后即失效 | `services/auth.py` |
| 会话令牌 | `secrets.token_urlsafe(40)`，Cookie 存原文，库里只存 SHA-256 | `core/sessions.py` |
| Cookie | `HttpOnly`、`SameSite=Strict`、HTTPS 时加 `Secure`、`Path=/` | `core/sessions.py` |
| 过期 | 默认 7 天，登录时刷新；改密/重置后注销全部会话 | `services/auth.py` |
| 登录限流 | 8 次 / 5 分钟（IP + 用户名），失败记录进 `login_log` | `services/auth.py` |
| 审计 | 成功/失败/停用都记一条（IP、UA、时间） | `login_log` 表 |

## 3. 请求侧防线

| 攻击 | 防线 | 位置 |
| --- | --- | --- |
| CSRF | 所有写接口校验 Origin/Referer 与 Host 一致；缺失时退回 `Sec-Fetch-Site` | `core/http.py` |
| 后台暴露 | 独立后台域名时，博客域名下 `/admin`、`/api/admin` 一律 404 | `middleware/guard.py` |
| 暴力破解 | 登录限流 + 会话固定（登录必换新令牌） | `services/auth.py` |
| 刷评论 | 5 条 / 10 分钟 / IP；蜜罐字段；可选审核 | `api/public/comments.py` |
| 刷打点 | 30 次 / 分钟 / IP，同页面 30 秒去重 | `api/public/stats.py` |
| 大包攻击 | 全局 20 MB 请求体上限（含流式计数） | `middleware/limits.py` |
| 恶意文件 | 上传按魔数白名单判类型，文件名服务端生成；图片重编码 | `core/images.py`、`services/media.py` |
| 目录穿越 | 媒体只按数字 id 查库再取固定路径；`..` 无法进入路径 | `api/public/media.py` |
| XSS | 后台 SPA 全部 `esc()` 输出；API 只返回 JSON | `ui.js`、`views/*` |
| 点击劫持 | `X-Frame-Options: SAMEORIGIN`；后台 CSP `frame-ancestors 'none'` | `middleware/security.py` |
| 内容嗅探 | `X-Content-Type-Options: nosniff` | 同上 |

## 4. 输出与响应头

```text
X-Content-Type-Options: nosniff
Referrer-Policy: strict-origin-when-cross-origin
X-Frame-Options: SAMEORIGIN
Content-Security-Policy（仅后台）:
  default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline';
  script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'
```

后台页面是纯静态 + 同源接口，所以 CSP 不需要 `unsafe-eval`；
`style-src 'unsafe-inline'` 只是为了允许主题切换时写 `documentElement.dataset.theme`。

## 5. 数据与备份

- `data/kv.db`、`data/media/` 属主 `kv`，目录 `0700`，systemd 用 `UMask=0027`
- 评论只存 IP 的 HMAC 指纹（`comments.ip_hash`），访客表存 IP 与脱敏 IP 两列，后台默认显示脱敏
- JSON 备份不含密码哈希；SQLite 快照**含**哈希，按机密文件保管（导出后 `chmod 600`）
- systemd 加固：`ProtectSystem=strict`、`PrivateTmp`、`NoNewPrivileges`、
  `ReadWritePaths=/opt/kv/data /opt/kv/site`（见 `deploy/systemd/kv.service`）

## 6. 上线检查表

- [ ] `config.json` 权限 0600，`setup_token` 在创建管理员后已失效
- [ ] 后台域名与博客域名分开，且 DNS 都指向本机（或 Cloudflare 代理）
- [ ] `https = true`；Caddy 证书申请成功（`journalctl -u caddy` 无报错）
- [ ] 管理员密码 ≥ 16 位随机（密码管理器生成）
- [ ] 评论是否需要审核已确认（`comments_review`）
- [ ] `kv backup` 能导出，且备份文件不在 Web 目录内
- [ ] `.env`/`config.json`/`data/` 没有被 git 跟踪（`git status` 干净）

## 7. 已知取舍

| 取舍 | 说明 |
| --- | --- |
| 单进程内存限流 | 简单、够用；要水平扩展需把 `core/limits.py` 换成 Redis |
| 不做 2FA / Passkey | 旧站有，维护成本高；改用强密码 + 限流 + 会话管理 |
| 评论不接人机校验 | 蜜罐 + 频率限制 + 审核；被刷就临时关评论（后台一键） |
| 上传不做病毒扫描 | 只允许图片且重新编码；不提供匿名上传 |
| 后台 CSP 允许内联样式 | 主题切换与少量动态样式需要；脚本仍只允许 `'self'` |
