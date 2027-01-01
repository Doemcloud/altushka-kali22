"""Мини-тест «рабочий день»: настоящие команда altushka, gocryptfs, zsh и script, без подмен."""
import os
import shutil
import subprocess
import sys

import pytest

from conftest import CHROOT

ZDOTDIR = "/usr/share/altushka-kali/zdotdir"
PASSWORD = "s3cret-pw"

pytestmark = pytest.mark.skipif(
    any(shutil.which(name) is None for name in ("gocryptfs", "zsh", "script")) or not os.access("/dev/fuse", os.R_OK | os.W_OK),
    reason="нужны gocryptfs, zsh, script и доступ к /dev/fuse")


@pytest.fixture
def altushka(tmp_path):
    """Запускает altushka в отдельном домашнем каталоге; возвращает (код, вывод)."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "altushka").write_text(f'#!/bin/sh\nexec "{sys.executable}" "{CHROOT}/usr/bin/altushka" "$@"\n')
    # В образе настройки zsh лежат в ZDOTDIR; здесь script получает их из репозитория.
    (bindir / "script").write_text(f'#!/bin/sh\nZDOTDIR="{CHROOT}{ZDOTDIR}" exec {shutil.which("script")} "$@"\n')
    for file in bindir.iterdir():
        file.chmod(0o755)
    (tmp_path / "run").mkdir()
    env = {"HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(tmp_path / "run"), "TERM": "dumb", "LANG": "C.UTF-8",
           "PATH": f"{bindir}:{os.environ['PATH']}", "PYTHONPATH": str(CHROOT / "usr/lib/altushka-kali")}

    def call(*args, stdin=""):
        result = subprocess.run(["altushka", *args], input=stdin, env=env, capture_output=True, text=True, timeout=60)
        return result.returncode, result.stdout + result.stderr

    yield call
    subprocess.run(["fusermount", "-u", str(tmp_path / "engagements/acme")], capture_output=True)


def test_working_day(altushka, tmp_path):
    work = tmp_path / "engagements/acme"
    altushka("engage", "new", "acme", stdin=f"{PASSWORD}\n{PASSWORD}\n")
    if not os.path.ismount(work):
        assert altushka("engage", "open", "acme", stdin=f"{PASSWORD}\n")[0] == 0

    code, _ = altushka("engage", "shell", "acme", stdin=(
        "altushka scope add 10.10.20.0/24\naltushka scope window 22:00-06:00 пн-пт\n"
        "altushka trace add file 10.10.20.15 /tmp/agent.sh\nfalse\naltushka engage close acme\nexit\n"))
    assert code == 0 and os.path.ismount(work)

    shown = altushka("journal", "-e", "acme", "show")[1]
    assert "[1] false" in shown and "[1] altushka engage close acme" in shown and "session-end" in shown
    assert altushka("scope", "-e", "acme", "check", "10.10.21.15")[0] == 1

    code, text = altushka("engage", "close", "acme", "--final")
    assert code == 1 and "остались следы" in text and os.path.ismount(work)
    number = next(line.split()[0] for line in text.splitlines() if "/tmp/agent.sh" in line)
    assert altushka("trace", "-e", "acme", "clean", number, "удалён")[0] == 0

    assert altushka("report", "-e", "acme")[0] == 0
    (draft,) = (work / "reports").glob("*.md")
    text = draft.read_text()
    assert "Окно работ: 22:00-06:00" in text and "убрано: удалён" in text and "| совпадает |" in text
    assert altushka("journal", "-e", "acme", "verify")[0] == 0
    assert altushka("engage", "close", "acme", "--final")[0] == 0 and not os.path.ismount(work)
