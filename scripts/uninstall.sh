#!/usr/bin/env bash
# 卸载 KV：停止服务、移除 systemd / sudoers / Caddy 站点配置。
# 默认保留 $KV_HOME/data（数据库与媒体），加 --purge 才会删除。
set -Eeuo pipefail

KV_HOME="${KV_HOME:-/opt/kv}"
PURGE=0
for arg in "$@"; do
  case "$arg" in
    --purge) PURGE=1 ;;
    -h|--help)
      echo "用法：sudo bash scripts/uninstall.sh [--purge]"
      exit 0
      ;;
    *) echo "未知参数：$arg" >&2; exit 2 ;;
  esac
done

[ "$(id -u)" -eq 0 ] || { echo "请用 root 运行" >&2; exit 1; }

systemctl disable --now kv.service 2>/dev/null || true
rm -f /etc/systemd/system/kv.service
systemctl daemon-reload

rm -f /usr/local/bin/kv-site-apply /usr/local/bin/kv /etc/sudoers.d/kv-site
command -v userdel >/dev/null && id kv >/dev/null 2>&1 && userdel kv 2>/dev/null || true

if [ -f /etc/caddy/Caddyfile ] && grep -q "kv-site-apply" /etc/caddy/Caddyfile 2>/dev/null; then
  : > /etc/caddy/Caddyfile
  systemctl reload caddy 2>/dev/null || true
fi

if [ "$PURGE" -eq 1 ]; then
  rm -rf "$KV_HOME"
  echo "已删除 $KV_HOME（包含数据库与媒体）"
else
  find "$KV_HOME" -mindepth 1 -maxdepth 1 ! -name data -exec rm -rf {} + 2>/dev/null || true
  echo "服务已卸载，数据保留在 $KV_HOME/data"
fi

echo "提示：Caddy 与系统依赖未被动过，如不需要可自行 apt/dnf remove caddy。"
