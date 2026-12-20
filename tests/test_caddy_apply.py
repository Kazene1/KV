"""``app.deploy.caddy.apply()`` 的生效/回滚逻辑。

真实场景里 ``systemctl reload caddy`` 会失败（服务没运行、配置在运行期加载失败、
admin API 不可达……），这套测试把每种分支钉死，防止有人把它缩回「reload 失败就
直接报错」的老实现。
"""

from __future__ import annotations

import pytest

from app.deploy import caddy

NEW = 'blog.example.com {\n\trespond "ok"\n}\n'
OLD = 'blog.example.com {\n\trespond "old"\n}\n'
JOURNAL = (
    "caddy: loading initial config: loading new config: http app module: start: "
    "listening on :443: bind: address already in use"
)


class FakeRun:
    """假的 ``_run``：按 systemctl 子命令返回结果，并记录调用顺序。"""

    def __init__(self, *, active: bool = True, reload_ok: bool = True, restart_ok: bool = True) -> None:
        self.active = active
        self.reload_ok = reload_ok
        self.restart_ok = restart_ok
        self.calls: list[list[str]] = []

    def __call__(self, args, timeout=60):
        self.calls.append(list(args))
        if args[0] == "systemctl" and args[1] == "is-active":
            return (0 if self.active else 3), ""
        if args[0] == "systemctl" and args[1] == "reload":
            return (0, "") if self.reload_ok else (1, "Job for caddy.service failed.")
        if args[0] == "systemctl" and args[1] == "restart":
            if self.restart_ok:
                self.active = True
                return 0, ""
            self.active = False
            return 1, "Job for caddy.service failed."
        if args[0] == "journalctl":
            return 0, JOURNAL
        return 0, ""

    def verbs(self) -> list[str]:
        return [f"{call[0]} {call[1]}" for call in self.calls if len(call) > 1]

    def count(self, verb: str) -> int:
        return self.verbs().count(verb)


@pytest.fixture
def caddyfile(tmp_path, monkeypatch):
    """把 Caddyfile 指到临时目录，并让语法校验恒过（校验逻辑另有测试）。"""
    path = tmp_path / "Caddyfile"
    monkeypatch.setattr(caddy, "CADDYFILE", path)
    monkeypatch.setattr(caddy, "validate", lambda text: (True, ""))
    return path


@pytest.fixture
def fake_system(caddyfile, monkeypatch):
    """装一个假的 ``_run``，按需配置 systemctl 的行为。"""

    def _install(**kwargs):
        fake = FakeRun(**kwargs)
        monkeypatch.setattr(caddy, "_run", fake)
        return fake

    return _install


def test_reload_success_keeps_new_config(caddyfile, fake_system):
    caddyfile.write_text(OLD)
    fake = fake_system()

    result = caddy.apply(NEW)

    assert result["ok"] is True
    assert caddyfile.read_text() == NEW
    assert fake.count("systemctl reload") == 1
    assert fake.count("systemctl restart") == 0
    assert (caddyfile.parent / "Caddyfile.bak").read_text() == OLD


def test_reload_failure_falls_back_to_restart(caddyfile, fake_system):
    """reload 失败不代表新配置有问题：重启一次往往就好（首装时 Caddy 刚换过 Caddyfile）。"""
    caddyfile.write_text(OLD)
    fake = fake_system(reload_ok=False, restart_ok=True)

    result = caddy.apply(NEW)

    assert result["ok"] is True
    assert "重启" in result["message"]
    assert caddyfile.read_text() == NEW
    assert fake.count("systemctl reload") == 1
    assert fake.count("systemctl restart") == 1


def test_inactive_service_is_started_not_reloaded(caddyfile, fake_system):
    caddyfile.write_text(OLD)
    fake = fake_system(active=False)

    result = caddy.apply(NEW)

    assert result["ok"] is True
    assert fake.count("systemctl reload") == 0
    assert fake.count("systemctl restart") == 1
    assert "未在运行" in result["message"]


def test_broken_config_rolls_back_with_journal(caddyfile, fake_system):
    caddyfile.write_text(OLD)
    fake = fake_system(reload_ok=False, restart_ok=False)

    result = caddy.apply(NEW)

    assert result["ok"] is False
    assert caddyfile.read_text() == OLD  # 旧配置被恢复，服务不会因为新文件而永久起不来
    assert "回滚" in result["message"]
    assert "address already in use" in result["message"]  # journal 里的真实原因要能看见
    assert fake.count("systemctl restart") >= 2  # 应用失败一次 + 回滚后再拉一次
    verbs = fake.verbs()
    first_restart = verbs.index("systemctl restart")
    rollback_restart = verbs.index("systemctl restart", first_restart + 1)
    assert first_restart < verbs.index("journalctl -u") < rollback_restart


def test_validation_failure_touches_nothing(caddyfile, monkeypatch, fake_system):
    caddyfile.write_text(OLD)
    monkeypatch.setattr(caddy, "validate", lambda text: (False, "syntax error"))
    fake = fake_system()

    result = caddy.apply(NEW)

    assert result["ok"] is False
    assert "校验失败" in result["message"]
    assert caddyfile.read_text() == OLD
    assert fake.calls == []


def test_failure_without_previous_file_removes_it(caddyfile, fake_system):
    fake_system(reload_ok=False, restart_ok=False)

    result = caddy.apply(NEW)

    assert result["ok"] is False
    assert not caddyfile.exists()


def test_status_reports_missing_binary(monkeypatch):
    monkeypatch.setattr(caddy.shutil, "which", lambda name: None)
    result = caddy.status()
    assert result["ok"] is False
    assert "未安装" in result["message"]


def test_status_reports_running_service(monkeypatch, fake_system):
    monkeypatch.setattr(caddy.shutil, "which", lambda name: "/usr/bin/caddy")
    fake_system(active=True)
    assert caddy.status() == {"ok": True, "message": "Caddy：运行中"}


def test_static_routes_defer_index_and_not_found_to_file_server():
    rendered = caddy.render()
    assert "try_files" not in rendered
    assert "handle {\n\t\tfile_server\n\t}" in rendered
    assert "handle_errors 404 {\n\t\trewrite * /404.html\n\t\tfile_server" in rendered


def test_chirpy_cache_config_and_search_index_are_revalidated():
    rendered = caddy.render()
    assert "not path /assets/js/data/*" in rendered
    assert "@mutableAssets path /assets/js/data/* /sw.min.js /app.min.js" in rendered
    assert 'header @mutableAssets Cache-Control "no-cache"' in rendered
