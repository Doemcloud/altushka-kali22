from pathlib import Path

import pytest

from conftest import CHROOT, run_bash

FIRSTRUN = CHROOT / "usr/bin/altushka-firstrun"


@pytest.fixture
def env(tmp_path, stubs):
    return {
        "PATH": stubs.path,
        "HOME": str(tmp_path / "home"),
        "ALTUSHKA_WALLPAPER": "/wp.png",
        "ALTUSHKA_RETRIES": "3",
        "ALTUSHKA_DELAY": "0",
    }


def marker(env):
    return Path(env["HOME"]) / ".config/altushka-kali/applied"


def test_kwrite_prefers_kwriteconfig6(stubs, env):
    stubs("kwriteconfig5")
    stubs("kwriteconfig6")
    assert run_bash(FIRSTRUN, "kwrite --file x", env).returncode == 0
    assert stubs.calls() == ["kwriteconfig6 --file x"]


def test_kwrite_falls_back_to_5_and_fails_without_any(stubs, env):
    assert run_bash(FIRSTRUN, "kwrite --file x", env).returncode == 1
    stubs("kwriteconfig5")
    assert run_bash(FIRSTRUN, "kwrite --file x", env).returncode == 0
    assert stubs.calls() == ["kwriteconfig5 --file x"]


def test_apply_theme_sets_wallpaper_colors_konsole(stubs, env):
    for name in ("plasma-apply-wallpaperimage", "plasma-apply-colorscheme", "kwriteconfig6", "dbus-send"):
        stubs(name)
    assert run_bash(FIRSTRUN, "apply_theme", env).returncode == 0
    calls = stubs.calls()
    assert calls[:3] == [
        "plasma-apply-wallpaperimage /wp.png",
        "plasma-apply-colorscheme Altushka",
        "kwriteconfig6 --file konsolerc --group Desktop Entry --key DefaultProfile Altushka.profile",
    ]
    assert calls[3].startswith("dbus-send --session --print-reply --dest=org.kde.plasmashell /PlasmaShell "
                               "org.kde.PlasmaShell.evaluateScript string:var types")


def test_apply_theme_fails_while_plasmashell_not_ready(stubs, env):
    stubs("plasma-apply-wallpaperimage", exit_code=1)
    stubs("plasma-apply-colorscheme")
    assert run_bash(FIRSTRUN, "apply_theme", env).returncode == 1
    assert stubs.calls() == ["plasma-apply-wallpaperimage /wp.png"]


def test_apply_theme_tolerates_colorscheme_and_konsole_errors(stubs, env):
    stubs("plasma-apply-wallpaperimage")
    stubs("plasma-apply-colorscheme", exit_code=1)
    r = run_bash(FIRSTRUN, "apply_theme", env)
    assert r.returncode == 0
    assert "цветовая схема не применена" in r.stderr
    assert "профиль Konsole не назначен" in r.stderr


def test_main_success_sets_marker_and_skips_next_time(stubs, env):
    stubs("plasma-apply-wallpaperimage")
    stubs("plasma-apply-colorscheme")
    stubs("kwriteconfig6")
    stubs("dbus-send")
    assert run_bash(FIRSTRUN, "main", env).returncode == 0
    assert marker(env).exists()
    assert run_bash(FIRSTRUN, "main", env).returncode == 0
    commands = [c for c in stubs.calls() if c.startswith(("plasma-apply", "kwriteconfig", "dbus-send"))]
    assert len(commands) == 4  # второй запуск ничего не делал


def test_main_gives_up_after_retries(stubs, env):
    stubs("plasma-apply-wallpaperimage", exit_code=1)
    r = run_bash(FIRSTRUN, "main", env)
    assert r.returncode == 1
    assert "за 3 попыток" in r.stderr
    assert len(stubs.calls()) == 3
    assert not marker(env).exists()


def test_set_launcher_icon_script(stubs, env, tmp_path):
    """В plasmashell уходит скрипт, который меняет значок у всех видов меню приложений."""
    script = stubs.bindir / "dbus-send"
    script.write_text(f'#!/bin/sh\nfor a in "$@"; do printf "%s\\n---\\n" "$a"; done > {tmp_path}/args\n')
    script.chmod(0o755)
    assert run_bash(FIRSTRUN, "set_launcher_icon", env).returncode == 0
    args = (tmp_path / "args").read_text().split("\n---\n")
    assert args[:5] == ["--session", "--print-reply", "--dest=org.kde.plasmashell", "/PlasmaShell",
                        "org.kde.PlasmaShell.evaluateScript"]
    js = args[5]
    assert js.startswith("string:var types")
    for widget in ("org.kde.plasma.kickoff", "org.kde.plasma.kicker", "org.kde.plasma.kickerdash"):
        assert f"'{widget}'" in js
    assert "writeConfig('icon', 'altushka-kali')" in js and "reloadConfig()" in js


def test_launcher_script_is_valid_javascript(env):
    """Синтаксис скрипта Plasma проверяется настоящим движком JavaScript, если он есть."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if node is None:
        pytest.skip("нет node")
    js = run_bash(FIRSTRUN, 'printf "%s" "$LAUNCHER_SCRIPT"', env).stdout
    harness = ("var written = []; function panels() { return [{widgets: function () { return ["
               "{type: 'org.kde.plasma.kickoff', writeConfig: function (k, v) { written.push(k + '=' + v); },"
               " reloadConfig: function () { written.push('reload'); }},"
               "{type: 'org.kde.plasma.digitalclock', writeConfig: function () { written.push('clock'); }}]; }}]; }\n"
               + js + "\nconsole.log(written.join(','));")
    result = subprocess.run([node, "-e", harness], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "icon=altushka-kali,reload"


def test_apply_theme_tolerates_launcher_icon_failure(stubs, env):
    for name in ("plasma-apply-wallpaperimage", "plasma-apply-colorscheme", "kwriteconfig6"):
        stubs(name)
    stubs("dbus-send", exit_code=1)
    r = run_bash(FIRSTRUN, "apply_theme", env)
    assert r.returncode == 0
    assert "значок меню приложений не заменён" in r.stderr
