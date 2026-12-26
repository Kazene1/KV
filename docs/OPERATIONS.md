# 运维手册

## 安装

```bash
sudo bash install.sh
```

变量（都可作为环境变量传入）：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `BLOG_DOMAIN` / `ADMIN_DOMAIN` | 空 | 新装时留空，各自生成 `blog-<随机串>-<公网IPv4>.nip.io` / `admin-<随机串>-<公网IPv4>.nip.io`（IP 中的点用连字符表示）；升级默认沿用已配置的域名 |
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

## 升级前保留数据

KV 不提供后台备份或恢复入口。需要额外保护数据时，请在升级前使用 VPS 提供商的磁盘快照，或在停掉 KV 服务后将安装目录的 `data/` 和 `config.json` 复制到仅管理员可读的位置。已有快照文件不会被升级删除。

## 忘记后台密码

```bash
sudo kv reset-password --username admin
```

脚本交互式读取新密码（不走 shell 历史），并注销该账号的所有会话。

## 域名 / HTTPS 变更

后台「域名与访问」保存后会：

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
`--forwarded-allow-ips`，否则登录审计会记录反代地址。

## 资源与限额

| 项目 | 值 | 位置 |
| --- | --- | --- |
| 请求体上限 | 20 MB | `middleware/limits.py` |
| 单张图片 | 15 MB | `core/images.py` |
| 登录限流 | 8 次 / 5 分钟 | `services/auth.py` |
| 构建超时 | 180 秒 | `services/hugo.py` |

## Cloudflare 双域名独立回源

后台「域名与访问」分为博客和后台两组。分别填写域名、公开访问协议、回源 TLS 和回源端口；`0` 使用 HTTP 80 或 HTTPS 443，具体取决于回源协议。后台域名留空时使用博客域名下的 `/admin/`，共用博客配置。旧配置未指定独立协议时沿用全局设置。

| Cloudflare SSL/TLS 模式 | KV 公开访问协议 | KV 回源 TLS |
| --- | --- | --- |
| Off（不加密） | HTTP | HTTP 回源 |
| Flexible | HTTPS | HTTP 回源 |
| Full | HTTPS | HTTPS；可使用 Caddy 内部证书或其他源站证书 |
| Full (strict) | HTTPS | 自动公共证书，或自备 Cloudflare Origin CA / Cloudflare 信任的公共证书 |

KV 不会修改 Cloudflare 的远程模式。第三方 CDN 同样按其要求选择 HTTP 或 HTTPS 回源，并在 CDN 控制台指定端口；如果开启严格校验，源站证书必须被该 CDN 信任。**不要把登录后台放在明文回源链路上，推荐 Full (strict) 或第三方等效模式。**

推荐两个域名都在 Cloudflare 使用 **Full (strict)**。每个域名的 Caddy 证书可以不同：例如博客使用自动公共证书，后台使用 Cloudflare Origin CA。Origin CA 只供 Cloudflare 回源验证，浏览器直连不会信任它。在 Cloudflare 生成包含对应域名的证书后，在 VPS 上安装 PEM 证书和私钥（以下以后台为例）：

```bash
sudo install -d -m 0750 -o root -g caddy /etc/caddy/origin
sudo install -m 0640 -o root -g caddy ./admin.pem /etc/caddy/origin/admin.crt
sudo install -m 0640 -o root -g caddy ./admin-key.pem /etc/caddy/origin/admin.key
```

博客使用 `blog.crt` 和 `blog.key`，权限相同。不要把私钥放进仓库或交给后台。证书部署完成后再在 KV 后台选择对应域名的「自备源站证书」并保存应用；更新证书后可点「仅重新应用 Caddy 配置」。

「域名与访问」仅修改本机；DNS、代理与 Zone 级选项请在 Cloudflare 控制台管理。同一 Cloudflare Zone 的两个主机名默认共享 Zone 的 SSL/TLS 模式；如果确实要混用不同边缘模式，需确认 Cloudflare 支持相应的按主机名规则，或分属不同 Zone。不要为了一个 HTTP 回源域名把整个 Zone 降为 Flexible，也不要让 Flexible 回源访问强制跳转 HTTPS 的源站，否则可能发生重定向循环。


非默认回源端口先在「域名与访问」配置 Caddy，再到 Cloudflare 编辑对应的 Origin Rule，并放行该端口。不要给后台域名配置 Cloudflare Cache Everything。如果此前给 KV 配置过 Cloudflare API Token，可在 Cloudflare 控制台撤销旧 Token；升级不会自动修改远程配置。

若后台显示无权应用 Caddy（例如 systemd 禁止提权），不要关闭服务沙箱。在 VPS 上备份并编辑 `/opt/kv/config.json`，分别设置 `blog_public_scheme` / `admin_public_scheme`、`blog_origin_tls` / `admin_origin_tls` 和 `blog_origin_port` / `admin_origin_port`，再执行 `sudo kv-site-apply && sudo kv build`。域名对应的键为 `blog_host` 和 `admin_host`。回源模式支持 `inherit`、`auto`、`origin`、`internal`、`off`。确认 CDN 的回源 Host/SNI 对应 KV 域名，端口已放行；自定义回源端口不会自动变成公开 URL 的端口。

### 安装加速

远程安装会在安装系统依赖的同时预取源码；本机已有源码则不下载，预取失败会在正式需要源码时重试。Debian/Ubuntu 只安装缺少的软件包，同一次安装复用 APT 索引，新增 Caddy 仓库后才重新刷新。Python 依赖与缺少的 Hugo 合并为一次 pip 安装，不额外下载或升级 pip。首次部署仍需下载缺少的软件、运行首次 Hugo 构建和完成证书签发；总耗时取决于 VPS 到各软件源的网络和站点内容量。

### 部署结束自检

安装器分别检查博客首页、后台入口，每个入口各做两次 HTTPS 请求：直连本机 Caddy（保留域名 SNI）和按域名正常解析访问。请求必须通过证书校验并返回 HTTP 200；不跟随跳转。若公开入口检查失败，安装器会显示哪个入口失败、打印最近的探测错误，并将 Caddy/KV 服务日志追加到本次的私有安装日志。检查由 VPS 发起，不等于其他网络或地区已可访问；签发刚开始或 DNS 尚在传播时可稍后复查。使用 `KV_SKIP_CADDY=1` 时跳过 HTTPS 探测，后端健康检查仍执行。
