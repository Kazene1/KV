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

Caddyfile 生成失败会自动回滚到上一份，错误信息会显示在后台。
手动执行：`kv site apply`。

TLS 三种模式：

| 模式 | 场景 |
| --- | --- |
| `auto` | 域名直接解析到本机，Caddy 自动申请 Let's Encrypt（推荐） |
| `internal` | Cloudflare 橙云 + SSL=Full，源站用自签证书 |
| `off` | Cloudflare Flexible / 纯 HTTP（不推荐） |

## 排查

```bash
kv status                    # 服务、域名、最近构建结果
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
| 访客统计不增长 |  前台脚本被广告插件拦截（广告插件）、或 `localStorage.kv-no-track=1` |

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
