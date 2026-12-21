"""Exercise the installer's logging without touching packages or systemd."""

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _run(log_path, commands, *, stdin=None):
    return subprocess.run(
        ["bash", "-c", 'source ./install.sh; INSTALL_LOG="$1"; ' + commands, "test", str(log_path)],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("verbose", [0, 1])
def test_log_captures_output_and_keeps_exit_status(tmp_path, verbose):
    log_path = tmp_path / "install.log"
    result = _run(
        log_path,
        f"KV_VERBOSE={verbose}; "
        "if run_logged bash -c 'echo normal-output; echo error-output >&2; exit 7'; "
        'then exit 99; else exit "$?"; fi',
    )
    assert result.returncode == 7
    assert "normal-output" in log_path.read_text()
    assert "error-output" in log_path.read_text()
    assert ("normal-output" in result.stdout) == bool(verbose)
    assert ("error-output" in result.stdout) == bool(verbose)


def test_fatal_step_prints_diagnostic_tail_and_path(tmp_path):
    log_path = tmp_path / "install.log"
    result = _run(log_path, "KV_VERBOSE=0; run_logged bash -c 'echo failure-detail >&2; exit 2'")
    assert result.returncode != 0
    assert "failure-detail" in result.stderr
    assert str(log_path) in result.stderr


def test_summary_neither_claims_success_nor_logs_setup_code(tmp_path):
    log_path = tmp_path / "install.log"
    log_path.touch()
    result = _run(log_path, "KV_SKIP_CADDY=0 CADDY_OK=0 BUILD_OK=0 SETUP_TOKEN=12345678; summary")
    assert result.returncode == 0
    assert "Caddy 配置未生效" in result.stdout
    assert "Hugo 构建失败" in result.stdout
    assert "安装完成" not in result.stdout
    assert "12345678" in result.stdout
    assert "12345678" not in log_path.read_text()


def test_progress_without_tty_keeps_single_plain_stage_line(tmp_path):
    result = _run(tmp_path / "install.log", 'KV_VERBOSE=0; stage_begin 2 "构建站点"; stage_end')
    assert result.returncode == 0
    assert "[2/5] 构建站点" in result.stdout
    assert len(result.stdout.splitlines()) == 1
    assert "\r" not in result.stdout + result.stderr


def _run_in_pty(commands):
    script = shutil.which("script")
    if not script:
        pytest.skip("缺少 util-linux script，无法启动测试终端")
    command = shlex.join(["bash", "-c", "source ./install.sh; " + commands])
    return subprocess.run(
        [script, "-qec", command, "/dev/null"],
        cwd=ROOT,
        env={**os.environ, "TERM": "xterm"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=10,
        check=False,
    )


def test_terminal_progress_updates_elapsed_and_finishes():
    result = _run_in_pty('KV_VERBOSE=0; stage_begin 5 "配置 Caddy"; sleep 2; stage_end')
    assert result.returncode == 0
    elapsed = re.findall(r"已用 (\d+):(\d+)", result.stdout.decode())
    assert len(elapsed) >= 2
    assert any(int(minutes) * 60 + int(seconds) > 0 for minutes, seconds in elapsed)
    assert b"\r\x1b[2K" in result.stdout
    assert b"[###############] [5/5]" in result.stdout
    assert "完成".encode() in result.stdout


def test_terminal_progress_stops_on_error(tmp_path):
    log_path = shlex.quote(str(tmp_path / "install.log"))
    result = _run_in_pty(
        f'KV_VERBOSE=0; INSTALL_LOG={log_path}; stage_begin 3 "准备 Hugo"; run_logged false; stage_end'
    )
    assert result.returncode == 1
    assert "安装中断".encode() in result.stdout
    assert "更多日志".encode() in result.stdout
    assert "完成".encode() not in result.stdout
    assert b"[3/5]" not in result.stdout.split("安装中断".encode(), 1)[1]


def test_verbose_mode_does_not_redraw_terminal():
    result = _run_in_pty('KV_VERBOSE=1; stage_begin 4 "生成站点"; stage_end')
    assert result.returncode == 0
    assert "[4/5] 生成站点".encode() in result.stdout
    assert b"\x1b[2K" not in result.stdout


@pytest.mark.parametrize("answer", ["", "y", "Y", "YeS", "  y  ", "Y\r"])
def test_install_confirmation_defaults_yes(tmp_path, answer):
    result = _confirm_install(tmp_path, answer + "\n")
    assert result.returncode == 0, result.stderr
    assert "confirmed" in result.stdout


@pytest.mark.parametrize(
    ("stdin", "message"),
    [("n\n", "已取消"), ("nO\n", "已取消"), ("maybe\n", "无法识别"), ("", "未收到安装确认")],
)
def test_install_confirmation_rejects_no_invalid_and_eof(tmp_path, stdin, message):
    result = _confirm_install(tmp_path, stdin)
    assert result.returncode != 0
    assert message in result.stderr
    assert "confirmed" not in result.stdout


def _confirm_install(tmp_path, stdin):
    return _run(
        tmp_path / "install.log",
        'KV_ASSUME_YES=0 BLOG_DOMAIN=blog.example.com ADMIN_DOMAIN=admin.example.com LE_EMAIL=ops@example.com; ask_domains; echo confirmed',
        stdin=stdin,
    )


def test_apt_only_installs_missing_packages_and_reuses_index(tmp_path):
    result = _run(
        tmp_path / "install.log",
        '''PKG=apt
        dpkg-query() { if [[ ${@: -1} == present ]]; then printf 'install ok installed'; else return 1; fi; }
        run_logged() { echo "$*"; }
        pkg_install present
        pkg_install present missing1
        pkg_install missing2
        APT_INDEX_READY=0
        pkg_install caddy''',
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "apt-get update -qq",
        "apt-get install -y -qq missing1",
        "apt-get install -y -qq missing2",
        "apt-get update -qq",
        "apt-get install -y -qq caddy",
    ]


@pytest.mark.parametrize("prefetch_ok", [True, False])
def test_prefetch_reuses_download_or_falls_back(tmp_path, prefetch_ok):
    archive = tmp_path / "source.tar.gz"
    root = tmp_path / "repo" / "backend"
    root.mkdir(parents=True)
    (root / "main.py").write_text("# test fixture\n")
    subprocess.run(["tar", "-czf", str(archive), "-C", str(tmp_path), "repo"], check=True)
    result = _run(
        tmp_path / "install.log",
        f'''KV_SRC=/nonexistent
        SOURCE_TMP=$(mktemp -d)
        trap cleanup_install EXIT
        ( {'cp ' + shlex.quote(str(archive)) + ' "$SOURCE_TMP/kv.tar.gz"' if prefetch_ok else 'exit 1'} ) &
        SOURCE_PID=$!
        http_download() {{ echo fallback; cp {shlex.quote(str(archive))} "$2"; }}
        fetch_source
        test -f "$SRC_DIR/backend/main.py"
        test -z "$SOURCE_PID"''',
    )
    assert result.returncode == 0, result.stderr
    assert ("fallback" in result.stdout) is not prefetch_ok
