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
    for name in ("plasma-apply-wallpaperimage", "plasma-apply-colorscheme", "kwriteconfig6"):
        stubs(name)
    assert run_bash(FIRSTRUN, "apply_theme", env).returncode == 0
    assert stubs.calls() == [
        "plasma-apply-wallpaperimage /wp.png",
        "plasma-apply-colorscheme Altushka",
        "kwriteconfig6 --file konsolerc --group Desktop Entry --key DefaultProfile Altushka.profile",
    ]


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
    assert run_bash(FIRSTRUN, "main", env).returncode == 0
    assert marker(env).exists()
    assert run_bash(FIRSTRUN, "main", env).returncode == 0
    assert len(stubs.calls()) == 3  # второй запуск ничего не делал


def test_main_gives_up_after_retries(stubs, env):
    stubs("plasma-apply-wallpaperimage", exit_code=1)
    r = run_bash(FIRSTRUN, "main", env)
    assert r.returncode == 1
    assert "за 3 попыток" in r.stderr
    assert len(stubs.calls()) == 3
    assert not marker(env).exists()
