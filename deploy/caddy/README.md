# Caddy 配置

这个目录只放示例与说明，**没有需要手工维护的 Caddyfile**。

线上文件 `/etc/caddy/Caddyfile` 由 `backend/app/deploy/caddy.py` 根据
`/opt/kv/config.json` 渲染：

```text
后台改域名 → 写 config.json → sudo kv-site-apply → 渲染 → caddy validate
           → 备份旧文件 → 原子替换 → reload（失败改 restart）
           → 仍失败则回滚 + 带出 caddy journal
```

校验不过直接退出、不覆盖旧配置；运行期起不来（端口占用、日志目录权限等）会
自动回滚并把真正的原因（journal）显示在后台和终端里。

- 示例：[Caddyfile.example](Caddyfile.example)
- 手动执行：`kv site apply`
- 用 Nginx 代替 Caddy：安装时 `KV_SKIP_CADDY=1`，配置片段见
  [docs/OPERATIONS.md](../../docs/OPERATIONS.md)
