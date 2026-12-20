"""Exercise the installer's logging without touching packages or systemd."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _run(log_path, commands):
    return subprocess.run(
        ["bash", "-c", 'source ./install.sh; INSTALL_LOG="$1"; ' + commands, "test", str(log_path)],
        cwd=ROOT,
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
