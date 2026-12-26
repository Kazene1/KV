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
#   BLOG_DOMAIN / ADMIN_DOMAIN   博客与后台域名（留空各生成 <随机前缀>-<公网IPv4>.nip.io）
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
#   KV_VERBOSE=1                 在终端同时显示完整安装日志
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
SOURCE_PID=""
APT_INDEX_READY=0
INSTALL_LOG=""
KV_VERBOSE="${KV_VERBOSE:-0}"
CADDY_OK=1
BLOG_HTTPS="未检查"
ADMIN_HTTPS="未检查"
BLOG_PUBLIC="未检查"
ADMIN_PUBLIC="未检查"
SELF_CHECK_OK=0
BUILD_OK=1
INSTALL_STAGES=5
PROGRESS_PID=""

C_RESET=$'\033[0m'; C_BOLD=$'\033[1m'; C_GREEN=$'\033[32m'; C_YELLOW=$'\033[33m'; C_RED=$'\033[31m'
log()  { printf '%s==>%s %s\n' "$C_BOLD" "$C_RESET" "$*"; }
ok()   { printf '%s  ✓%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf '%s  !%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; }
# The bar tracks completed stages, not package download percentages.
progress_draw() {
  local completed="$1" state="$2" elapsed filled
  local bar='###############' empty='---------------'
  elapsed=$((SECONDS - STAGE_STARTED))
  filled=$((completed * ${#bar} / INSTALL_STAGES))
  printf '\r\033[2K[%s%s] [%d/%d] %s · %s %02d:%02d' \
    "${bar:0:filled}" "${empty:filled}" "$STAGE_NUMBER" "$INSTALL_STAGES" \
    "$STAGE_LABEL" "$state" "$((elapsed / 60))" "$((elapsed % 60))" >&2
}

progress_stop() {
  if [ -n "$PROGRESS_PID" ]; then
    kill "$PROGRESS_PID" 2>/dev/null || true
    wait "$PROGRESS_PID" 2>/dev/null || true
    PROGRESS_PID=""
    printf '\r\033[2K' >&2
  fi
}

stage_begin() {
  STAGE_NUMBER="$1"
  STAGE_LABEL="$2"
  STAGE_STARTED=$SECONDS
  if [[ -t 1 && -t 2 && "${TERM:-dumb}" != dumb && "$KV_VERBOSE" != 1 ]]; then
    progress_draw "$((STAGE_NUMBER - 1))" "已用"
    (
      while sleep 1; do
        progress_draw "$((STAGE_NUMBER - 1))" "已用"
      done
    ) &
    PROGRESS_PID=$!
  else
    log "[${STAGE_NUMBER}/${INSTALL_STAGES}] ${STAGE_LABEL}"
  fi
}

stage_end() {
  if [ -n "$PROGRESS_PID" ]; then
    progress_stop
    progress_draw "$STAGE_NUMBER" "${1:-完成}"
    printf '\n' >&2
  fi
}

die() {
  progress_stop
  printf '%s  ✗ %s%s\n' "$C_RED" "$*" "$C_RESET" >&2
  if [ -n "$INSTALL_LOG" ]; then
    if [ "$KV_VERBOSE" != "1" ]; then tail -n 16 "$INSTALL_LOG" >&2 || true; fi
    printf '更多日志：sudo tail -n 80 %s\n' "$INSTALL_LOG" >&2
  fi
  exit 1
}

# 仅捕获非交互命令。授权码、提示、确认和最终摘要不进入日志。
run_logged() {
  printf '\n[%s] %s\n' "$(date '+%F %T')" "$1" >> "$INSTALL_LOG"
  if [ "$KV_VERBOSE" = "1" ]; then
    "$@" 2>&1 | tee -a "$INSTALL_LOG"
  else
    "$@" >> "$INSTALL_LOG" 2>&1
  fi
}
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

check_host() {
  [ "$(id -u)" -eq 0 ] || die "请用 root 运行：sudo bash install.sh"
  [ -d /run/systemd/system ] || die "未检测到运行中的 systemd；请在使用 systemd 的 VPS 上安装"
}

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

refresh_apt_index() {
  if [ "$APT_INDEX_READY" = 0 ]; then
    DEBIAN_FRONTEND=noninteractive run_logged apt-get update -qq
    APT_INDEX_READY=1
  fi
}

pkg_install() {
  if [ "$PKG" = apt ]; then
    local pkg
    local -a missing=()
    for pkg in "$@"; do
      if [ "$(dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null || true)" != "install ok installed" ]; then
        missing+=("$pkg")
      fi
    done
    if [ "${#missing[@]}" = 0 ]; then return 0; fi
    refresh_apt_index
    DEBIAN_FRONTEND=noninteractive run_logged apt-get install -y -qq "${missing[@]}"
  else
    run_logged dnf install -y -q "$@"
  fi
}

# ---------------------------------------------------------------- 交互
valid_domain() {
  local host="$1" label='[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?' LC_ALL=C
  [[ ${#host} -le 253 && "$host" =~ ^($label\.)+[a-z]{2,63}$ ]]
}

check_domain_inputs() {
  BLOG_DOMAIN="${BLOG_DOMAIN%.}"
  ADMIN_DOMAIN="${ADMIN_DOMAIN%.}"
  BLOG_DOMAIN="${BLOG_DOMAIN,,}"
  ADMIN_DOMAIN="${ADMIN_DOMAIN,,}"
  if [ -n "$BLOG_DOMAIN" ] && ! valid_domain "$BLOG_DOMAIN"; then
    die "BLOG_DOMAIN 不是合法域名，请只填主机名，例如 blog.example.com，或留空自动生成"
  fi
  if [ -n "$ADMIN_DOMAIN" ] && ! valid_domain "$ADMIN_DOMAIN"; then
    die "ADMIN_DOMAIN 不是合法域名，请只填主机名，例如 admin.example.com，或留空自动生成"
  fi
  if [ -n "$BLOG_DOMAIN" ] && [ "$BLOG_DOMAIN" = "$ADMIN_DOMAIN" ]; then
    die "博客域名与后台域名不能相同"
  fi
}

read_domain() {
  local variable="$1" prompt="$2" host
  while true; do
    IFS=$' \t\r' read -r -p "$prompt" host || die "未收到域名输入"
    host="${host%.}"
    host="${host,,}"
    if [ -z "$host" ] || valid_domain "$host"; then
      printf -v "$variable" '%s' "$host"
      return 0
    fi
    warn "域名格式不正确，请只输入主机名，或直接回车自动生成。" >&2
  done
}

ask_domains() {
  check_domain_inputs
  if [ "$KV_ASSUME_YES" = "1" ]; then
    return
  fi
  if [ -z "$BLOG_DOMAIN" ]; then
    read_domain BLOG_DOMAIN "博客域名（留空自动生成随机 nip.io 域名）： "
  fi
  if [ -z "$ADMIN_DOMAIN" ]; then
    read_domain ADMIN_DOMAIN "后台域名（留空自动生成另一个随机 nip.io 域名）： "
  fi
  check_domain_inputs
  if [ -z "$LE_EMAIL" ]; then
    read -r -p "证书通知邮箱（可留空）： " LE_EMAIL || true
  fi
  echo
  echo "  安装目录：${KV_HOME}"
  echo "  博客域名：${BLOG_DOMAIN:-（自动生成 nip.io 域名）}"
  echo "  后台域名：${ADMIN_DOMAIN:-（自动生成独立 nip.io 域名）}"
  local reply
  # Keep EOF distinct from an intentional blank answer (Enter).
  IFS=$' \t\r' read -r -p "确认开始安装？[Y/n] " reply || die "未收到安装确认（可使用 KV_ASSUME_YES=1 跳过）"
  case "${reply,,}" in
    ""|y|yes) return 0 ;;
    n|no) die "已取消" ;;
    *) die "无法识别确认输入，请输入 y 或 n（回车默认 y）" ;;
  esac
}

public_ipv4() {
  for url in "https://api.ipify.org" "https://ifconfig.me/ip" "https://ipv4.icanhazip.com"; do
    ip="$(http_get "$url" 5 2>/dev/null | tr -d '[:space:]' || true)"
    if [ -n "$ip" ]; then printf '%s' "$ip"; return 0; fi
  done
  return 1
}

saved_domain() {
  python3 - "${KV_HOME}/config.json" "$1" <<'PYCONFIG'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8") as handle:
        host = json.load(handle).get(sys.argv[2])
except (OSError, ValueError, AttributeError):
    host = None
if isinstance(host, str):
    print(host.strip().removesuffix(".").lower())
PYCONFIG
}

resolve_domains() {
  local ip slug
  # Preserve existing addresses on upgrade unless explicitly replaced.
  if [ "$KV_ALLOW_REINSTALL" = "1" ] && [ -f "${KV_HOME}/config.json" ]; then
    if [ -z "$BLOG_DOMAIN" ]; then BLOG_DOMAIN="$(saved_domain blog_host)"; fi
    if [ -z "$ADMIN_DOMAIN" ]; then ADMIN_DOMAIN="$(saved_domain admin_host)"; fi
  fi
  # Bad values from a previous installer must not be sent back to Caddy.
  if [ -n "$BLOG_DOMAIN" ] && ! valid_domain "$BLOG_DOMAIN"; then
    warn "旧博客域名无效，将重新生成"
    BLOG_DOMAIN=""
  fi
  if [ -n "$ADMIN_DOMAIN" ] && ! valid_domain "$ADMIN_DOMAIN"; then
    warn "旧后台域名无效，将重新生成"
    ADMIN_DOMAIN=""
  fi
  if [ -z "$BLOG_DOMAIN" ] || [ -z "$ADMIN_DOMAIN" ]; then
    ip="$(public_ipv4 || true)"
    if ! slug="$(python3 -c 'from ipaddress import IPv4Address; import sys; print(str(IPv4Address(sys.argv[1])).replace(".", "-"))' "$ip" 2>/dev/null)"; then
      die "探测不到有效的公网 IPv4，请手动指定 BLOG_DOMAIN 和 ADMIN_DOMAIN"
    fi
    if [ -z "$BLOG_DOMAIN" ]; then
      BLOG_DOMAIN="blog-$(python3 -c 'import secrets; print(secrets.token_hex(4))')-${slug}.nip.io"
      warn "未提供博客域名，使用 ${BLOG_DOMAIN}"
    fi
    if [ -z "$ADMIN_DOMAIN" ]; then
      ADMIN_DOMAIN="admin-$(python3 -c 'import secrets; print(secrets.token_hex(4))')-${slug}.nip.io"
      warn "未提供后台域名，使用 ${ADMIN_DOMAIN}"
    fi
  fi
  [ "${BLOG_DOMAIN,,}" != "${ADMIN_DOMAIN,,}" ] || die "博客域名与后台域名不能相同"
}

# ---------------------------------------------------------------- 依赖
install_deps() {
  if [ "$PKG" = apt ]; then
    pkg_install python3 python3-venv python3-pip curl ca-certificates rsync sudo tar
  else
    pkg_install python3 python3-pip curl ca-certificates rsync sudo tar
  fi
  python3 -c 'import venv, sqlite3' 2>/dev/null || die "python3 缺少 venv/sqlite3 模块"
}

install_caddy() {
  if [ "$KV_SKIP_CADDY" = "1" ]; then
    return
  fi
  if ! command -v caddy >/dev/null 2>&1; then
    if [ "$PKG" = apt ]; then
      pkg_install debian-keyring debian-archive-keyring apt-transport-https gpg
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
        | run_logged gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
        > /etc/apt/sources.list.d/caddy-stable.list
      APT_INDEX_READY=0  # The official Caddy repository was just added.
      pkg_install caddy
    else
      run_logged dnf install -y -q 'dnf-command(copr)'
      run_logged dnf copr enable -y -q @caddy/caddy
      run_logged dnf install -y -q caddy
    fi
  fi
  if ! run_logged systemctl enable --now caddy; then
    run_logged journalctl -u caddy -n 30 --no-pager || true
    die "Caddy 没能启动（常见原因：80/443 已被其他程序占用）。修好后重跑本脚本，或用 KV_SKIP_CADDY=1 自己反代"
  fi
  if ! systemctl is-active --quiet caddy; then
    run_logged journalctl -u caddy -n 30 --no-pager || true
    die "Caddy 启动后又退出（看上面的日志）；修好后重跑本脚本，或用 KV_SKIP_CADDY=1 自己反代"
  fi
}

# ---------------------------------------------------------------- 应用文件
prefetch_source() {
  if [ -f "${KV_SRC}/backend/app/main.py" ]; then return 0; fi
  if ! command -v curl >/dev/null 2>&1 && ! command -v wget >/dev/null 2>&1; then return 0; fi
  SOURCE_TMP="$(mktemp -d)"
  (
    if command -v curl >/dev/null 2>&1; then
      exec curl -fsSL --connect-timeout 10 --max-time 120 "$KV_REPO_TARBALL" -o "${SOURCE_TMP}/kv.tar.gz"
    else
      exec wget -q --timeout=20 --tries=2 -O "${SOURCE_TMP}/kv.tar.gz" "$KV_REPO_TARBALL"
    fi
  ) >> "$INSTALL_LOG" 2>&1 &
  SOURCE_PID=$!
}

cleanup_install() {
  progress_stop
  if [ -n "$SOURCE_PID" ]; then
    kill "$SOURCE_PID" 2>/dev/null || true
    wait "$SOURCE_PID" 2>/dev/null || true
  fi
  if [ -n "$SOURCE_TMP" ]; then rm -rf -- "$SOURCE_TMP"; fi
}

fetch_source() {
  if [ -f "${KV_SRC}/backend/app/main.py" ]; then
    SRC_DIR="$KV_SRC"
    return
  fi
  local ready=0
  if [ -n "$SOURCE_PID" ]; then
    if wait "$SOURCE_PID"; then ready=1; fi
    SOURCE_PID=""
  fi
  if [ "$ready" = 0 ]; then
    if [ -z "$SOURCE_TMP" ]; then SOURCE_TMP="$(mktemp -d)"; fi
    http_download "$KV_REPO_TARBALL" "${SOURCE_TMP}/kv.tar.gz" \
      || die "源码下载失败：${KV_REPO_TARBALL}（检查网络，或用 KV_SRC 指定本地源码目录）"
  fi
  tar -xzf "${SOURCE_TMP}/kv.tar.gz" -C "$SOURCE_TMP"
  SRC_DIR="$(find "$SOURCE_TMP" -maxdepth 2 -name backend -type d -printf '%h\n' | head -1)"
  [ -n "$SRC_DIR" ] || die "源码包结构异常"
}

sync_files() {
  if [ -d "$KV_HOME" ] && [ "$KV_ALLOW_REINSTALL" != "1" ] && [ -f "${KV_HOME}/config.json" ]; then
    die "检测到已有安装在 ${KV_HOME}；如需升级请加 KV_ALLOW_REINSTALL=1"
  fi
  install -d -o "$KV_USER" -g "$KV_GROUP" -m 0750 "$KV_HOME"
  run_logged rsync -a --delete \
    --exclude '.git' --exclude '.venv' --exclude '/data/' --exclude 'config.json' \
    --exclude 'site/public' --exclude 'site/content' --exclude 'site/resources' \
    --exclude '__pycache__' --exclude '.pytest_cache' --exclude '.ruff_cache' \
    --exclude 'node_modules' --exclude '.devhome' --exclude '.github' \
    "${SRC_DIR}/" "${KV_HOME}/"
  chown -R "$KV_USER:$KV_GROUP" "$KV_HOME"
  # Caddy 需要穿过安装目录，但不能读取配置或私有数据。
  chmod 0751 "$KV_HOME" "${KV_HOME}/site"
  # 在 root 的 Caddy 助手导入 settings 之前准备 KV 可写目录。
  install -d -o "$KV_USER" -g "$KV_GROUP" -m 0750 \
    "${KV_HOME}/data" "${KV_HOME}/data/media" "${KV_HOME}/data/thumbs"
  install -d -o "$KV_USER" -g "$KV_GROUP" -m 0755 "${KV_HOME}/site/public"
}

create_user() {
  if ! id "$KV_USER" >/dev/null 2>&1; then
    useradd --system --home-dir "$KV_HOME" --shell /usr/sbin/nologin "$KV_USER" 2>/dev/null \
      || useradd --system --home-dir "$KV_HOME" --shell /sbin/nologin "$KV_USER"
  fi
}

setup_python_env() {
  local -a requirements=(-r "${KV_HOME}/backend/requirements.txt")
  if ! command -v hugo >/dev/null 2>&1; then
    requirements+=("hugo==${KV_HUGO_VERSION}")
  fi
  [ -x "${KV_HOME}/.venv/bin/python" ] || python3 -m venv "${KV_HOME}/.venv"
  run_logged "${KV_HOME}/.venv/bin/python" -m pip --disable-pip-version-check install -q "${requirements[@]}"
  if ! command -v hugo >/dev/null 2>&1; then
    "${KV_HOME}/.venv/bin/hugo" version >/dev/null || die "Hugo 无法执行"
  fi
  chown -R "$KV_USER:$KV_GROUP" "${KV_HOME}/.venv"
}

write_config() {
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
# Keep independent origin settings on reinstall when their host is unchanged.
try:
    with open(path, encoding="utf-8") as fh:
        previous = json.load(fh)
except (OSError, ValueError):
    previous = {}
if isinstance(previous, dict) and https == "1":
    for role in ("blog", "admin"):
        host_key, tls_key = f"{role}_host", f"{role}_origin_tls"
        if data[host_key] and data[host_key] == previous.get(host_key):
            scheme_key = f"{role}_public_scheme"
            if previous.get(scheme_key) in ("inherit", "http", "https"):
                data[scheme_key] = previous[scheme_key]
            mode = previous.get(tls_key)
            if mode in ("inherit", "auto", "internal", "origin", "off"):
                data[tls_key] = mode
            port_key = f"{role}_origin_port"
            origin_port = previous.get(port_key)
            if type(origin_port) is int and 0 <= origin_port <= 65535:
                data[port_key] = origin_port
with open(path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
PY
  chown "$KV_USER:$KV_GROUP" "${KV_HOME}/config.json"
  chmod 0600 "${KV_HOME}/config.json"
  SETUP_TOKEN="$token"

}

install_service() {
  sed -e "s|@KV_HOME@|${KV_HOME}|g" -e "s|@KV_PORT@|${KV_PORT}|g" \
    "${KV_HOME}/deploy/systemd/kv.service" > "/etc/systemd/system/${SERVICE}"
  systemctl daemon-reload
  run_logged systemctl enable "$SERVICE"
}

install_sudo_rule() {
  install -m 0755 "${KV_HOME}/scripts/kv-site-apply" /usr/local/bin/kv-site-apply
  install -m 0755 "${KV_HOME}/scripts/kv" /usr/local/bin/kv
  echo "${KV_USER} ALL=(root) NOPASSWD: /usr/local/bin/kv-site-apply" > /etc/sudoers.d/kv-site
  chmod 0440 /etc/sudoers.d/kv-site
  visudo -cf /etc/sudoers.d/kv-site >/dev/null || die "sudoers 校验失败"
}

apply_caddy() {
  if [ "$KV_SKIP_CADDY" = "1" ]; then
    return
  fi
  if KV_HOME="$KV_HOME" run_logged /usr/local/bin/kv-site-apply; then
    return
  fi
  CADDY_OK=0

}

check_https_entry() {
  local host="$1" path="$2" scope="$3" code rc
  local -a options=(--silent --show-error --noproxy '*' --connect-timeout 2 --max-time 4)
  if [ "$scope" = 本机 ]; then options+=(--resolve "$host:443:127.0.0.1"); fi
  printf '\n[HTTPS 自检 · %s] https://%s%s\n' "$scope" "$host" "$path" >> "$INSTALL_LOG"
  # Do not follow redirects, bypass trust checks or write response bodies to logs.
  if code="$(curl "${options[@]}" --output /dev/null --write-out '%{http_code}' \
    "https://${host}${path}" 2>> "$INSTALL_LOG")"; then
    printf 'HTTP %s\n' "$code" >> "$INSTALL_LOG"
    if [ "$code" = 200 ]; then printf '%s HTTPS 已验证' "$scope"; return; fi
    printf '%s返回 HTTP %s' "$scope" "$code"
  else
    rc=$?
    printf 'curl exit=%s\n' "$rc" >> "$INSTALL_LOG"
    printf '%s HTTPS 尚未验证（curl 退出码 %s）' "$scope" "$rc"
  fi
}

check_https_entries() {
  if [ "$KV_SKIP_CADDY" = 1 ] || [ "$CADDY_OK" != 1 ]; then return 0; fi
  local admin_host="${ADMIN_DOMAIN:-$BLOG_DOMAIN}" admin_path=/
  if [ -z "$ADMIN_DOMAIN" ]; then admin_path=/admin/; fi
  BLOG_HTTPS="$(check_https_entry "$BLOG_DOMAIN" / 本机)"
  ADMIN_HTTPS="$(check_https_entry "$admin_host" "$admin_path" 本机)"
  BLOG_PUBLIC="$(check_https_entry "$BLOG_DOMAIN" / 域名访问)"
  ADMIN_PUBLIC="$(check_https_entry "$admin_host" "$admin_path" 域名访问)"
  if [ "$BLOG_PUBLIC" = "域名访问 HTTPS 已验证" ] && [ "$ADMIN_PUBLIC" = "域名访问 HTTPS 已验证" ]; then
    SELF_CHECK_OK=1
  fi
}

report_install_diagnostics() {
  if [ "$CADDY_OK" = 1 ] && [ "$BUILD_OK" = 1 ] &&
    { [ "$KV_SKIP_CADDY" = 1 ] || [ "$SELF_CHECK_OK" = 1 ]; }; then
    return 0
  fi
  printf '\n--- 部署诊断：最近的安装与探测日志 ---\n' >&2
  tail -n 20 "$INSTALL_LOG" >&2 || true
  # Journal output may include existing traffic; save it only to the private installer log.
  if [ "$KV_SKIP_CADDY" != 1 ]; then
    journalctl -u caddy -n 40 --no-pager -o short-iso >> "$INSTALL_LOG" 2>&1 || true
  fi
  journalctl -u "$SERVICE" -n 25 --no-pager -o short-iso >> "$INSTALL_LOG" 2>&1 || true
  printf '服务日志已追加到：%s\n' "$INSTALL_LOG" >&2
}

start_service() {
  run_logged systemctl restart "$SERVICE"
  local waited=0
  until curl -fsS "http://127.0.0.1:${KV_PORT}/api/health" >/dev/null 2>&1; do
    sleep 1
    waited=$((waited + 1))
    if [ "$waited" -ge 30 ]; then
      run_logged journalctl -u "$SERVICE" -n 40 --no-pager || true
      die "后端 30 秒内没有就绪"
    fi
  done
}

initial_build() {
  if ! ( cd "${KV_HOME}/backend" && KV_HOME="$KV_HOME" run_logged sudo -u "$KV_USER" "${KV_HOME}/.venv/bin/python" -c '
from app.services import hugo
result = hugo.build("install", wait=True)
print((result.get("output") or "").strip())
raise SystemExit(0 if result.get("ok") else 1)
' ); then
    BUILD_OK=0
  fi
}

summary() {
  if [ "$CADDY_OK" != "1" ] || [ "$BUILD_OK" != "1" ] ||
    { [ "$KV_SKIP_CADDY" != 1 ] && [ "$SELF_CHECK_OK" != 1 ]; }; then
    warn "后端已就绪，但以下步骤需要处理："
  else
    ok "安装步骤完成"
  fi
  if [ "$KV_SKIP_CADDY" = "1" ]; then
    printf '  已跳过 Caddy；本地后台：http://127.0.0.1:%s/admin/\n' "$KV_PORT"
  elif [ "$CADDY_OK" != "1" ]; then
    printf '  Caddy 配置未生效：查看日志，修好后执行 sudo kv-site-apply。\n'
  else
    printf '  博客：https://%s\n' "$BLOG_DOMAIN"
    if [ -n "$ADMIN_DOMAIN" ]; then
      printf '  后台：https://%s/\n' "$ADMIN_DOMAIN"
    else
      printf '  后台：https://%s/admin/\n' "$BLOG_DOMAIN"
    fi
    printf '  博客检查：%s；%s\n  后台检查：%s；%s\n' "$BLOG_HTTPS" "$BLOG_PUBLIC" "$ADMIN_HTTPS" "$ADMIN_PUBLIC"
    printf '  域名访问结果来自 VPS 本身，不代表其他地区已生效。\n'
  fi
  if [ "$BUILD_OK" != "1" ]; then
    printf '  Hugo 构建失败：查看日志，修好后执行 sudo kv build。\n'
  fi
  printf '  首次初始化授权码：%s（勿分享；已有管理员可忽略）\n' "$SETUP_TOKEN"
  printf '  状态：sudo kv status    日志：sudo tail -n 80 %s\n' "$INSTALL_LOG"
}

main() {
  check_host
  detect_os
  ask_domains
  INSTALL_LOG="$(mktemp /var/log/kv-install.XXXXXX.log)"
  stage_begin 1 "安装系统依赖并预取源码"
  prefetch_source
  install_deps
  stage_end
  resolve_domains
  stage_begin 2 "部署 KV、Python 依赖与 Hugo"
  create_user
  fetch_source
  sync_files
  setup_python_env
  stage_end
  stage_begin 3 "配置系统服务"
  write_config
  install_service
  install_sudo_rule
  stage_end
  stage_begin 4 "启动后端并生成站点"
  start_service
  initial_build
  if [ "$BUILD_OK" = 1 ]; then stage_end; else stage_end "需处理"; fi
  stage_begin 5 "配置 Caddy"
  install_caddy
  apply_caddy
  check_https_entries
  if [ "$KV_SKIP_CADDY" = 1 ]; then
    stage_end "已跳过"
  elif [ "$CADDY_OK" = 1 ] && [ "$SELF_CHECK_OK" = 1 ]; then
    stage_end
  else
    stage_end "需处理"
  fi
  summary
  report_install_diagnostics
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  trap cleanup_install EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  main "$@"
fi
