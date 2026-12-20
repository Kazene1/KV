#!/usr/bin/env bash
# KV 一键安装：FastAPI 后台 + Hugo（Chirpy）静态站点 + Caddy + systemd。
#
# 用法（在服务器上以 root 执行，两种都可以）：
#   git clone https://github.com/Kazene1/KV.git && cd KV && sudo bash install.sh
#   curl -fsSL https://raw.githubusercontent.com/Kazene1/KV/main/install.sh -o kv-install.sh
#   sudo bash kv-install.sh        # 没有 git 也行：脚本会自己下载源码包
#
# 无交互：
#   sudo BLOG_DOMAIN=blog.example.com ADMIN_DOMAIN=admin.example.com \
#        LE_EMAIL=me@example.com KV_ASSUME_YES=1 bash install.sh
#
# 常用变量：
#   BLOG_DOMAIN / ADMIN_DOMAIN   博客与后台域名（留空则用 <IP>.nip.io）
#   LE_EMAIL                     Let's Encrypt 通知邮箱，可留空
#   KV_HOME                      安装目录，默认 /opt/kv
#   KV_PORT                      后端监听端口，默认 8080（只监听 127.0.0.1）
#   KV_HUGO_VERSION              PyPI 上的 hugo 版本，默认 0.172.1
#   KV_ASSUME_YES=1              跳过确认
#   KV_ALLOW_REINSTALL=1         允许在已有安装上重跑（保留 data/）
#   KV_SKIP_CADDY=1              不安装/不配置 Caddy（已有反代时使用）
#   KV_SRC                       源码目录，默认脚本所在目录（没有源码时自动下载）
#   KV_REPO_BRANCH               下载哪个分支，默认 main
#   KV_REPO_TARBALL              覆盖源码包地址（tar.gz）
set -Eeuo pipefail

KV_HOME="${KV_HOME:-/opt/kv}"
KV_PORT="${KV_PORT:-8080}"
KV_HUGO_VERSION="${KV_HUGO_VERSION:-0.172.1}"
KV_USER="kv"
KV_GROUP="kv"
SERVICE="kv.service"
BLOG_DOMAIN="${BLOG_DOMAIN:-}"
ADMIN_DOMAIN="${ADMIN_DOMAIN:-}"
LE_EMAIL="${LE_EMAIL:-}"
KV_ASSUME_YES="${KV_ASSUME_YES:-0}"
KV_ALLOW_REINSTALL="${KV_ALLOW_REINSTALL:-0}"
KV_SKIP_CADDY="${KV_SKIP_CADDY:-0}"
KV_SRC="${KV_SRC:-$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || pwd)}"
KV_REPO_BRANCH="${KV_REPO_BRANCH:-main}"
KV_REPO_TARBALL="${KV_REPO_TARBALL:-https://codeload.github.com/Kazene1/KV/tar.gz/refs/heads/${KV_REPO_BRANCH}}"
SOURCE_TMP=""
CADDY_OK=1

C_RESET=$'\033[0m'; C_BOLD=$'\033[1m'; C_GREEN=$'\033[32m'; C_YELLOW=$'\033[33m'; C_RED=$'\033[31m'
log()  { printf '%s==>%s %s\n' "$C_BOLD" "$C_RESET" "$*"; }
ok()   { printf '%s  ✓%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf '%s  !%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; }
die()  { printf '%s  ✗ %s%s\n' "$C_RED" "$*" "$C_RESET" >&2; exit 1; }
trap 'die "第 $LINENO 行执行失败，安装中断"' ERR

#: 用 curl 或 wget 取 URL 到 stdout；两者都没有时返回 1（由调用方决定怎么报错）
http_get() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --max-time "${2:-20}" "$1"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO- --timeout="${2:-20}" "$1"
  else
    return 1
  fi
}

#: 下载到文件
http_download() {
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$1" -o "$2"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$2" "$1"
  else
    return 1
  fi
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  awk 'NR > 1 && /^set -/ { exit } NR > 1 && /^#/ { sub(/^# ?/, ""); print }' "${BASH_SOURCE[0]}"
  exit 0
fi

[ "$(id -u)" -eq 0 ] || die "请用 root 运行：sudo bash install.sh"
if [ ! -d /run/systemd/system ]; then
  die "这台机器没有在运行 systemd（多半是容器）；KV 依赖 systemd 管理服务。请在普通 VPS/云主机上安装，或用 KV_SKIP_CADDY=1 自行管理进程"
fi

# ---------------------------------------------------------------- 系统检测
detect_os() {
  if [ -r /etc/os-release ]; then
    . /etc/os-release
    OS_ID="${ID:-}"; OS_LIKE="${ID_LIKE:-}"
  else
    die "无法识别系统：缺少 /etc/os-release"
  fi
  case "$OS_ID $OS_LIKE" in
    *debian*|*ubuntu*) PKG=apt ;;
    *rhel*|*fedora*|*centos*|*rocky*|*almalinux*) PKG=dnf ;;
    *) die "仅支持 Debian/Ubuntu 与 RHEL 系发行版（当前：$OS_ID）" ;;
  esac
}

pkg_install() {
  if [ "$PKG" = apt ]; then
    DEBIAN_FRONTEND=noninteractive apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$@"
  else
    dnf install -y -q "$@"
  fi
}

# ---------------------------------------------------------------- 交互
ask_domains() {
  if [ "$KV_ASSUME_YES" = "1" ]; then
    return
  fi
  if [ -z "$BLOG_DOMAIN" ]; then
    read -r -p "博客域名（留空自动用 <公网IP>.nip.io）： " BLOG_DOMAIN || true
  fi
  if [ -z "$ADMIN_DOMAIN" ] && [ -n "$BLOG_DOMAIN" ]; then
    local suggestion="admin.${BLOG_DOMAIN}"
    read -r -p "后台域名（默认 ${suggestion}）： " ADMIN_DOMAIN || true
    ADMIN_DOMAIN="${ADMIN_DOMAIN:-$suggestion}"
  fi
  if [ -z "$LE_EMAIL" ]; then
    read -r -p "证书通知邮箱（可留空）： " LE_EMAIL || true
  fi
  echo
  echo "  安装目录：${KV_HOME}"
  echo "  博客域名：${BLOG_DOMAIN:-（自动探测）}"
  echo "  后台域名：${ADMIN_DOMAIN:-（与博客同域 /admin/）}"
  read -r -p "确认开始安装？[y/N] " reply
  case "$reply" in y|Y|yes|YES) ;; *) die "已取消" ;; esac
}

public_ipv4() {
  for url in "https://api.ipify.org" "https://ifconfig.me/ip" "https://ipv4.icanhazip.com"; do
    ip="$(http_get "$url" 5 2>/dev/null | tr -d '[:space:]' || true)"
    if [ -n "$ip" ]; then printf '%s' "$ip"; return 0; fi
  done
  return 1
}

resolve_domains() {
  if [ -z "$BLOG_DOMAIN" ]; then
    local ip
    ip="$(public_ipv4 || true)"
    if [ -z "$ip" ]; then
      die "探测不到公网 IP，请手动指定 BLOG_DOMAIN"
    fi
    BLOG_DOMAIN="$(printf '%s' "$ip" | tr '.' '-').nip.io"
    warn "未提供域名，使用 ${BLOG_DOMAIN}（nip.io 需要能解析到本机）"
  fi
  if [ -z "$ADMIN_DOMAIN" ]; then
    ADMIN_DOMAIN="admin.${BLOG_DOMAIN}"
    warn "未提供后台域名，使用 ${ADMIN_DOMAIN}"
  fi
  [ "$BLOG_DOMAIN" != "$ADMIN_DOMAIN" ] || die "博客域名与后台域名不能相同"
}

# ---------------------------------------------------------------- 依赖
install_deps() {
  log "安装系统依赖"
  if [ "$PKG" = apt ]; then
    pkg_install python3 python3-venv python3-pip curl ca-certificates rsync git tar
  else
    pkg_install python3 python3-pip curl ca-certificates rsync git tar
  fi
  python3 -c 'import venv, sqlite3' 2>/dev/null || die "python3 缺少 venv/sqlite3 模块"
  ok "Python $(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:2])))')"
}

install_caddy() {
  if [ "$KV_SKIP_CADDY" = "1" ]; then
    warn "已跳过 Caddy 安装（KV_SKIP_CADDY=1）"
    return
  fi
  if command -v caddy >/dev/null 2>&1; then
    ok "Caddy 已安装：$(caddy version | head -1)"
  else
    log "安装 Caddy"
    if [ "$PKG" = apt ]; then
      pkg_install debian-keyring debian-archive-keyring apt-transport-https gpg
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
        | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
        > /etc/apt/sources.list.d/caddy-stable.list
      DEBIAN_FRONTEND=noninteractive apt-get update -qq
      DEBIAN_FRONTEND=noninteractive apt-get install -y -qq caddy
    else
      dnf install -y -q 'dnf-command(copr)'
      dnf copr enable -y -q @caddy/caddy
      dnf install -y -q caddy
    fi
    ok "Caddy 安装完成"
  fi
  mkdir -p /var/log/caddy
  chown caddy:caddy /var/log/caddy 2>/dev/null || true
  if ! systemctl enable --now caddy >/dev/null 2>&1; then
    warn "Caddy 启动/自启失败，最近日志："
    journalctl -u caddy -n 30 --no-pager 2>/dev/null || true
    die "Caddy 没能启动（常见原因：80/443 已被其他程序占用）。修好后重跑本脚本，或用 KV_SKIP_CADDY=1 自己反代"
  fi
  if ! systemctl is-active --quiet caddy; then
    warn "Caddy 没有保持运行，最近日志："
    journalctl -u caddy -n 30 --no-pager 2>/dev/null || true
    die "Caddy 启动后又退出（看上面的日志）；修好后重跑本脚本，或用 KV_SKIP_CADDY=1 自己反代"
  fi
  ok "Caddy 已运行"
}

# ---------------------------------------------------------------- 应用文件
fetch_source() {
  if [ -f "${KV_SRC}/backend/app/main.py" ]; then
    SRC_DIR="$KV_SRC"
    ok "使用本地源码：${SRC_DIR}"
    return
  fi
  log "下载源码包（分支 ${KV_REPO_BRANCH}）"
  SOURCE_TMP="$(mktemp -d)"
  http_download "$KV_REPO_TARBALL" "${SOURCE_TMP}/kv.tar.gz" \
    || die "源码下载失败：${KV_REPO_TARBALL}（检查网络，或用 KV_SRC 指定本地源码目录）"
  tar -xzf "${SOURCE_TMP}/kv.tar.gz" -C "$SOURCE_TMP"
  SRC_DIR="$(find "$SOURCE_TMP" -maxdepth 2 -name backend -type d -printf '%h\n' | head -1)"
  [ -n "$SRC_DIR" ] || die "源码包结构异常"
}

sync_files() {
  log "同步程序文件到 ${KV_HOME}"
  if [ -d "$KV_HOME" ] && [ "$KV_ALLOW_REINSTALL" != "1" ] && [ -f "${KV_HOME}/config.json" ]; then
    die "检测到已有安装在 ${KV_HOME}；如需升级请加 KV_ALLOW_REINSTALL=1"
  fi
  install -d -o "$KV_USER" -g "$KV_GROUP" -m 0750 "$KV_HOME"
  rsync -a --delete \
    --exclude '.git' --exclude '.venv' --exclude 'data' --exclude 'config.json' \
    --exclude 'site/public' --exclude 'site/content' --exclude 'site/resources' \
    --exclude '__pycache__' --exclude '.pytest_cache' --exclude '.ruff_cache' \
    --exclude 'node_modules' --exclude '.devhome' --exclude '.github' \
    "${SRC_DIR}/" "${KV_HOME}/"
  chown -R "$KV_USER:$KV_GROUP" "$KV_HOME"
  ok "文件已就位"
}

create_user() {
  if id "$KV_USER" >/dev/null 2>&1; then
    ok "系统用户 $KV_USER 已存在"
  else
    useradd --system --home-dir "$KV_HOME" --shell /usr/sbin/nologin "$KV_USER" 2>/dev/null \
      || useradd --system --home-dir "$KV_HOME" --shell /sbin/nologin "$KV_USER"
    ok "创建系统用户 $KV_USER"
  fi
}

setup_python_env() {
  log "创建 Python 虚拟环境"
  [ -x "${KV_HOME}/.venv/bin/python" ] || python3 -m venv "${KV_HOME}/.venv"
  "${KV_HOME}/.venv/bin/pip" install -q --upgrade pip
  "${KV_HOME}/.venv/bin/pip" install -q -r "${KV_HOME}/backend/requirements.txt"
  ok "依赖安装完成"
  chown -R "$KV_USER:$KV_GROUP" "${KV_HOME}/.venv"
}

setup_hugo() {
  log "准备 Hugo"
  if command -v hugo >/dev/null 2>&1; then
    ok "使用系统 Hugo：$(hugo version | head -1)"
    return
  fi
  if "${KV_HOME}/.venv/bin/pip" install -q "hugo==${KV_HUGO_VERSION}"; then
    ok "已通过 PyPI 安装 Hugo ${KV_HUGO_VERSION}"
  else
    die "Hugo 安装失败：请手动安装 Hugo extended >= 0.150 后重跑（或设置 KV_HUGO_VERSION）"
  fi
  "${KV_HOME}/.venv/bin/hugo" version >/dev/null || die "Hugo 无法执行"
  chown -R "$KV_USER:$KV_GROUP" "${KV_HOME}/.venv"
}

write_config() {
  log "写入安装配置"
  local token tls https_value=1
  token="$(python3 -c 'import secrets; print(secrets.randbelow(9_000_0000) + 1_000_0000)')"
  tls="auto"
  [ "$KV_SKIP_CADDY" = "1" ] && https_value=0
  python3 - "$KV_HOME/config.json" "$BLOG_DOMAIN" "$ADMIN_DOMAIN" "$KV_PORT" "$LE_EMAIL" "$token" "$tls" "$https_value" <<'PY'
import json, sys
path, blog, admin, port, email, token, tls, https = sys.argv[1:]
data = {
    "blog_host": blog,
    "admin_host": admin,
    "app_port": int(port),
    "https": https == "1",
    "tls_mode": tls,
    "email": email,
    "setup_token": token,
}
with open(path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
PY
  chown "$KV_USER:$KV_GROUP" "${KV_HOME}/config.json"
  chmod 0600 "${KV_HOME}/config.json"
  SETUP_TOKEN="$token"
  ok "配置已写入（首次初始化授权码：${SETUP_TOKEN}）"
}

install_service() {
  log "安装 systemd 服务"
  sed -e "s|@KV_HOME@|${KV_HOME}|g" -e "s|@KV_PORT@|${KV_PORT}|g" \
    "${KV_HOME}/deploy/systemd/kv.service" > "/etc/systemd/system/${SERVICE}"
  systemctl daemon-reload
  systemctl enable "$SERVICE" >/dev/null
  ok "服务已注册：${SERVICE}"
}

install_sudo_rule() {
  log "配置 Caddy 应用助手"
  install -m 0755 "${KV_HOME}/scripts/kv-site-apply" /usr/local/bin/kv-site-apply
  install -m 0755 "${KV_HOME}/scripts/kv" /usr/local/bin/kv
  echo "${KV_USER} ALL=(root) NOPASSWD: /usr/local/bin/kv-site-apply" > /etc/sudoers.d/kv-site
  chmod 0440 /etc/sudoers.d/kv-site
  visudo -cf /etc/sudoers.d/kv-site >/dev/null || die "sudoers 校验失败"
  ok "已允许后台调用 kv-site-apply"
}

apply_caddy() {
  if [ "$KV_SKIP_CADDY" = "1" ]; then
    warn "跳过 Caddy 配置；请自行把 ${KV_HOME}/site/public 反代到 127.0.0.1:${KV_PORT}"
    return
  fi
  log "生成 Caddy 配置"
  install -d -o "$KV_USER" -g "$KV_GROUP" -m 0755 "${KV_HOME}/site/public"
  if KV_HOME="$KV_HOME" /usr/local/bin/kv-site-apply; then
    ok "Caddy 已加载新配置"
    return
  fi
  CADDY_OK=0
  warn "Caddy 配置没有生效，下面是现场信息（安装会继续，最后再提醒你处理）："
  systemctl status caddy --no-pager -l 2>/dev/null | head -20 || true
  journalctl -u caddy -n 40 --no-pager 2>/dev/null || true
  warn "常见原因：80/443 被占用、/etc/caddy/Caddyfile 里写了本机不存在的域名、或 /var/log/caddy 不可写"
  warn "修好之后执行：sudo kv-site-apply（不用重跑整个安装脚本）"
}

start_service() {
  log "启动 KV 后端"
  systemctl restart "$SERVICE"
  local waited=0
  until curl -fsS "http://127.0.0.1:${KV_PORT}/api/health" >/dev/null 2>&1; do
    sleep 1
    waited=$((waited + 1))
    if [ "$waited" -ge 30 ]; then
      journalctl -u "$SERVICE" -n 40 --no-pager || true
      die "后端 30 秒内没有就绪"
    fi
  done
  ok "后端已就绪"
}

initial_build() {
  log "构建 Hugo 站点（首次需要下载/编译主题资源）"
  if ( cd "${KV_HOME}/backend" && KV_HOME="$KV_HOME" sudo -u "$KV_USER" "${KV_HOME}/.venv/bin/python" -c '
from app.services import hugo
result = hugo.build("install", wait=True)
print((result.get("output") or "").strip()[:2000])
raise SystemExit(0 if result.get("ok") else 1)
' ); then
    ok "站点构建完成：${KV_HOME}/site/public"
  else
    warn "首次构建失败，可在后台「站点构建」里重试，或用 kv build 查看日志"
  fi
}

summary() {
  cat <<EOF

${C_BOLD}安装完成${C_RESET}

  博客地址：https://${BLOG_DOMAIN}
  后台地址：https://${ADMIN_DOMAIN}${KV_SKIP_CADDY:+
  （未配置 Caddy，请自行反代）}

  首次打开后台需要的授权码：

      ${C_BOLD}${SETUP_TOKEN}${C_RESET}

  请立刻创建管理员账号，并把这个授权码保存到密码管理器；它只在这里显示一次，
  也可在服务器的 ${KV_HOME}/config.json 里查看。
EOF
  if [ "$CADDY_OK" != "1" ]; then
    cat <<EOF

${C_RED}${C_BOLD}需要处理：Caddy 配置没有生效，域名目前打不开。${C_RESET}

  后台服务已经装好并在运行（127.0.0.1:${KV_PORT}），可以先用 SSH 隧道进后台确认：
      ssh -L 8080:127.0.0.1:${KV_PORT} root@<本机>
      浏览器打开 http://127.0.0.1:8080/admin/

  定位与修复：
      systemctl status caddy --no-pager
      journalctl -u caddy -n 50 --no-pager
      sudo kv-site-apply        # 改好原因后重试，无需重跑安装脚本
EOF
  fi
  cat <<EOF

源码位置：${KV_HOME}（从 ${KV_REPO_BRANCH} 分支的最新代码安装；升级可重跑本脚本）

常用命令：
  kv status        查看服务与站点状态
  kv logs          查看最近日志
  kv build         重建站点
  kv backup        导出数据库快照
  kv reset-password 重置管理员密码

后续请确认：
  1. 域名解析已指向本机，80/443 入站放行；
  2. 后台「站点设置」里填好标题、作者、社交链接；
  3. 后台「备份」里立刻做一次备份。
EOF
}

main() {
  detect_os
  install_deps
  ask_domains
  resolve_domains
  create_user
  fetch_source
  sync_files
  setup_python_env
  setup_hugo
  write_config
  install_service
  install_sudo_rule
  install_caddy
  apply_caddy
  start_service
  initial_build
  summary
}

main "$@"
