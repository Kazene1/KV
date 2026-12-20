# 运维手册

## 安装

```bash
sudo bash install.sh
```

变量（都可作为环境变量传入）：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `BLOG_DOMAIN` / `ADMIN_DOMAIN` | 空 | 留空自动用 `<公网IP>.nip.io` / `admin.<博客域名>` |
| `LE_EMAIL` | 空 | Let's Encrypt 通知邮箱 |
| `KV_HOME` | `/opt/kv` | 安装目录（程序、站点、数据都在这里） |
| `KV_PORT` | `8080` | 后端端口，只监听 127.0.0.1 |
| `KV_HUGO_VERSION` | `0.172.1` | 系统没有 Hugo 时从 PyPI 安装的版本 |
| `KV_SKIP_CADDY` | `0` | 设为 1 时不安装/不配置 Caddy（自己用 Nginx） |
| `KV_ASSUME_YES` | `0` | 跳过确认 |
| `KV_ALLOW_REINSTALL` | `0` | 已安装时允许重跑（保留 `data/`） |

安装完成后：

```text
/opt/kv/
  backend/       程序
  site/          Hugo 工程（themes/ layouts/ static/ 是源码，content/ public/ 是生成物）
  data/          kv.db、media/、thumbs/、secret_key
  config.json    域名与初始化授权码（0600）
  .venv/         Python 环境（含 hugo 二进制时也在这里）
```

## 升级

```bash
cd KV && git pull
sudo KV_ALLOW_REINSTALL=1 bash install.sh
```

`rsync` 会更新程序文件但保留 `data/`、`config.json`；随后自动重建站点。
数据库结构变更全部是追加式的（`CREATE TABLE/INDEX IF NOT EXISTS`），不需要手工迁移。

## 备份

```bash
kv backup                    # → /root/kv-backup-YYYYmmdd-HHMMSS.db
```

后台「备份 → 下载 JSON 备份」导出内容（设置、文章、标签、评论），适合搬家；
「下载数据库快照」是完整 SQLite（含账号哈希），适合整机恢复。

恢复：

1. 停服务：`systemctl stop kv`
2. 覆盖 `/opt/kv/data/kv.db`（连同删除 `kv.db-wal`、`kv.db-shm`）
3. 启服务：`systemctl start kv`，再 `kv build`

媒体文件在 `/opt/kv/data/media/`，用 `rsync` 单独同步即可。

## 忘记后台密码

```bash
sudo kv reset-password --username admin
```

脚本交互式读取新密码（不走 shell 历史），并注销该账号的所有会话。

## 域名 / HTTPS 变更

后台「站点设置 → 域名与访问」保存后会：

1. 写入 `/opt/kv/config.json`
2. 通过 `sudo /usr/local/bin/kv-site-apply` 重新生成 `/etc/caddy/Caddyfile` 并 `reload`
3. 触发一次站点重建（`baseURL` 变了）

生效顺序是 `reload` →（失败则）`restart` →（仍失败则）回滚到上一份并把 caddy
的 journal 附在错误信息里。所以「reload 失败」不等于新配置有错：首装、升级、
或 Caddy 当时没在运行时，重启一次就好了；真正起不来才会回滚，且不会把线上打挂。

手动执行：`kv site apply`（等价于 `sudo kv-site-apply`）。

TLS 三种模式：

| 模式 | 场景 |
| --- | --- |
| `auto` | 域名直接解析到本机，Caddy 自动申请 Let's Encrypt（推荐） |
| `internal` | Cloudflare 橙云 + SSL=Full，源站用自签证书 |
| `off` | Cloudflare Flexible / 纯 HTTP（不推荐） |

## 排查

```bash
kv status                    # 服务、Caddy、域名、最近构建结果
kv logs 200                  # 后端日志
journalctl -u caddy -n 100   # Caddy 日志
/opt/kv/site/public/         # 静态产物；缺 index.html 说明构建失败
kv build                     # 前台跑一次构建，直接打印 hugo 输出
```

常见问题：

| 现象 | 处理 |
| --- | --- |
| 后台显示「构建失败」 | 看仪表盘里的日志；通常是 Hugo 缺失（`kv build` 会提示）或磁盘满 |
| 前台 404 / 旧内容 | 构建没跑或没生效：`kv build`，再看 `site/public` |
| 后台打不开但博客正常 | `http://127.0.0.1:8080/admin/` 应急入口（SSH 隧道），检查 admin 域名解析与证书 |
| 图片 404 | 媒体文件被删或权限异常：`ls -l /opt/kv/data/media/`，属主应为 `kv:kv` |
| 登录一直 429 | 登录限流 8 次/5 分钟（IP+用户名）；等窗口过去或重启服务 |
| 安装时「Caddy 配置应用失败 / reload 失败」 | 先看 `journalctl -u caddy -n 50`：常见是 80/443 被别的程序占用、`/var/log/caddy` 不可写、或机器根本不是 systemd（容器）。修好后 `sudo kv-site-apply` 重试，不必重跑安装；安装脚本会在结尾给出本次日志路径 |
| 访客统计不增长 |  前台脚本被广告插件拦截（广告插件）、或 `localStorage.kv-no-track=1` |

## 安装日志与 Caddy 故障

安装默认只在终端显示交互提示、五个阶段和结尾摘要。交互式终端会用单行进度条显示
已走完的阶段，并每秒更新当前阶段的耗时；进度条不估算下载速度或剩余时间。
重定向输出或开启详细模式时只打印阶段标题，不反复刷新。依赖安装、构建、服务与
Caddy 应用的详细输出记录在摘要指向的 `/var/log/kv-install.*.log`（仅 root 可读）。
需要实时展开时，用 `sudo KV_VERBOSE=1 bash install.sh`；升级仍需加 `KV_ALLOW_REINSTALL=1`。
授权码只在终端摘要里显示，不写入安装日志，请勿分享。

Caddy **配置应用**失败会保留前端配置回滚日志，并在结尾说明后端已就绪、域名还未切换。
包安装或服务无法启动等致命错误会停止安装并显示日志尾部。

恢复步骤：

```bash
journalctl -u caddy -n 50 --no-pager     # 真正的原因通常在这一行
ss -tlnp | grep -E ':(80|443)\b'         # 端口被谁占了
sudo kv-site-apply                        # 修好后重试，无需重跑安装
```

如果是容器/没有 systemd 的机器，请改在有 systemd 的 VPS 上装，或 `KV_SKIP_CADDY=1`
自行反代（配置片段见下一节）。

在修复发布前已经装上、但卡在 Caddy 那一步的机器，重跑一次即可续装（保留数据）：

```bash
sudo KV_ALLOW_REINSTALL=1 bash install.sh
```

## 换用 Nginx（不用 Caddy）

`KV_SKIP_CADDY=1` 安装，然后：

```nginx
server {
    listen 443 ssl http2;
    server_name blog.example.com;
    root /opt/kv/site/public;
    location /api/   { proxy_pass http://127.0.0.1:8080; proxy_set_header X-Forwarded-For $remote_addr; }
    location /media/ { proxy_pass http://127.0.0.1:8080; expires 365d; }
    location /       { try_files $uri $uri/ /404.html; }
}

server {
    listen 443 ssl http2;
    server_name admin.example.com;
    location / {
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

注意：应用只信任来自 `127.0.0.1` 的 `X-Forwarded-For`；反代不在本机时要给 uvicorn 加
`--forwarded-allow-ips`，否则访客 IP 会变成反代地址。

## 资源与限额

| 项目 | 值 | 位置 |
| --- | --- | --- |
| 请求体上限 | 20 MB | `middleware/limits.py` |
| 单张图片 | 15 MB | `core/images.py` |
| 登录限流 | 8 次 / 5 分钟 | `services/auth.py` |
| 评论限流 | 5 条 / 10 分钟 / IP | `services/comments.py` |
| 打点限流 | 30 次 / 分钟 / IP，同页 30 秒去重 | `api/public/stats.py` |
| 访客记录保留 | 90 天（可在设置里 7–730 调整） | `services/stats.py` |
| 构建超时 | 180 秒 | `services/hugo.py` |
