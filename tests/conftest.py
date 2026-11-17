import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
OVERLAY = REPO / "config/variant-altushka"
CHROOT = OVERLAY / "includes.chroot"
SYSTEM_PATH = "/usr/local/bin:/usr/bin:/bin"


def run_bash(script: Path, code: str, env: dict | None = None, cwd: Path | None = None):
    """Подключает bash-скрипт через source и выполняет в нём code."""
    full_env = {"PATH": SYSTEM_PATH, "HOME": os.environ.get("HOME", "/tmp")}
    full_env.update(env or {})
    return subprocess.run(
        ["bash", "-c", f"source {shlex.quote(str(script))}\n{code}"],
        capture_output=True, text=True, env=full_env, cwd=cwd,
    )


@pytest.fixture
def stubs(tmp_path):
    """Каталог с поддельными командами; каждая пишет свой вызов в calls.log."""
    bindir = tmp_path / "stubbin"
    bindir.mkdir()
    log = tmp_path / "calls.log"

    def make(name: str, exit_code: int = 0):
        path = bindir / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit {exit_code}\n')
        path.chmod(0o755)

    def calls() -> list[str]:
        return log.read_text().splitlines() if log.exists() else []

    make.bindir = bindir
    make.calls = calls
    make.path = f"{bindir}:{SYSTEM_PATH}"
    return make


def in_netns(script: str, stdin_text: str):
    """Выполняет sh-скрипт в отдельном сетевом пространстве имён; None, если на это нет прав."""
    if shutil.which("nft") is None or shutil.which("unshare") is None:
        return None
    prefix = [] if os.geteuid() == 0 else ["sudo", "-n"]
    probe = subprocess.run([*prefix, "unshare", "-n", "true"], capture_output=True)
    if probe.returncode != 0:
        return None
    return subprocess.run([*prefix, "unshare", "-n", "sh", "-ec", script], input=stdin_text,
                          capture_output=True, text=True)
