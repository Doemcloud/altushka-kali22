import subprocess

import pytest

from conftest import REPO, SYSTEM_PATH, run_bash

BUILD = REPO / "build.sh"


def git(*args, cwd=None):
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=cwd, check=True, capture_output=True,
    )


AUTO_CONFIG = """#!/bin/sh
lb config noauto \\
    --debian-installer live \\
    --debian-installer-gui true \\
    --debian-installer-distribution kali-rolling \\
    "${@}"
"""


@pytest.fixture
def upstream_repo(tmp_path):
    """Поддельный live-build-config: build.sh записывает свои аргументы."""
    repo = tmp_path / "upstream"
    (repo / "kali-config/common/bootloaders/isolinux").mkdir(parents=True)
    (repo / "kali-config/common/bootloaders/isolinux/splash.png").write_bytes(b"old")
    (repo / "kali-config/common/includes.binary/isolinux").mkdir(parents=True)
    (repo / "kali-config/common/includes.binary/isolinux/splash.png").write_bytes(b"old")
    (repo / "auto").mkdir()
    (repo / "auto/config").write_text(AUTO_CONFIG)
    script = repo / "build.sh"
    script.write_text('#!/bin/sh\necho "$@" > args.txt\n')
    script.chmod(0o755)
    git("init", "-q", "-b", "main", cwd=repo)
    git("add", "-A", cwd=repo)
    git("commit", "-qm", "init", cwd=repo)
    return repo


def test_log_and_die():
    r = run_bash(BUILD, 'log "привет"; die "плохо"; echo unreachable')
    assert r.stdout == "[altushka] привет\n"
    assert "ошибка: плохо" in r.stderr
    assert r.returncode == 1


def test_usage_mentions_workdir():
    r = run_bash(BUILD, "usage")
    assert "--workdir" in r.stdout


def test_require_cmds_ok_and_missing():
    assert run_bash(BUILD, "require_cmds bash git").returncode == 0
    r = run_bash(BUILD, "require_cmds bash nope-a nope-b")
    assert r.returncode == 1
    assert "nope-a nope-b" in r.stderr


def test_fetch_upstream_clones_then_pulls(tmp_path, upstream_repo):
    dest = tmp_path / "clone"
    r = run_bash(BUILD, f'fetch_upstream "{dest}" "{upstream_repo}"')
    assert r.returncode == 0, r.stderr
    assert (dest / "build.sh").is_file()

    (upstream_repo / "NEW").write_text("x")
    git("add", "-A", cwd=upstream_repo)
    git("commit", "-qm", "more", cwd=upstream_repo)
    r = run_bash(BUILD, f'fetch_upstream "{dest}" "{upstream_repo}"')
    assert r.returncode == 0, r.stderr
    assert "обновляю" in r.stdout
    assert (dest / "NEW").is_file()


def test_install_variant_replaces_old_copy(tmp_path):
    upstream = tmp_path / "up"
    stale = upstream / "kali-config/variant-altushka/stale.txt"
    stale.parent.mkdir(parents=True)
    stale.write_text("old")
    r = run_bash(BUILD, f'install_variant "{REPO}" "{upstream}"')
    assert r.returncode == 0, r.stderr
    target = upstream / "kali-config/variant-altushka"
    assert not stale.exists()
    assert (target / "package-lists/kali.list.chroot").is_file()
    hook = target / "hooks/live/0900-altushka-branding.hook.chroot"
    assert hook.stat().st_mode & 0o111


def test_install_splash_replaces_all(tmp_path, upstream_repo):
    png = tmp_path / "s.png"
    png.write_bytes(b"new")
    r = run_bash(BUILD, f'install_splash "{png}" "{upstream_repo}"')
    assert r.returncode == 0
    assert "2 файл" in r.stdout
    for f in (upstream_repo / "kali-config").rglob("splash.png"):
        assert f.read_bytes() == b"new"


def test_install_splash_warns_when_none(tmp_path):
    (tmp_path / "up/kali-config").mkdir(parents=True)
    r = run_bash(BUILD, f'install_splash /dev/null "{tmp_path / "up"}"')
    assert r.returncode == 0
    assert "предупреждение" in r.stderr


def test_main_runs_upstream_build_with_variant(tmp_path, upstream_repo, stubs):
    stubs("lb")
    workdir = tmp_path / "work"
    r = subprocess.run(
        [str(BUILD), "--workdir", str(workdir), "--arch", "amd64"],
        capture_output=True, text=True,
        env={"PATH": stubs.path, "HOME": str(tmp_path), "UPSTREAM_URL": str(upstream_repo)},
    )
    assert r.returncode == 0, r.stderr
    assert (workdir / "args.txt").read_text().split() == ["--variant", "altushka", "--arch", "amd64"]
    assert (workdir / "kali-config/variant-altushka").is_dir()
    assert "--debian-installer none" in (workdir / "auto/config").read_text()
    splash = workdir / "kali-config/common/bootloaders/isolinux/splash.png"
    assert splash.read_bytes() == (REPO / "assets/build/splash.png").read_bytes()


def test_main_help_and_bad_workdir():
    r = subprocess.run([str(BUILD), "--help"], capture_output=True, text=True, env={"PATH": SYSTEM_PATH})
    assert r.returncode == 0 and "Использование" in r.stdout
    r = subprocess.run([str(BUILD), "--workdir"], capture_output=True, text=True, env={"PATH": SYSTEM_PATH})
    assert r.returncode == 1 and "--workdir требует путь" in r.stderr


def test_main_stops_without_live_build(tmp_path):
    r = subprocess.run([str(BUILD), "--workdir", str(tmp_path / "w")], capture_output=True, text=True,
                       env={"PATH": SYSTEM_PATH})
    assert r.returncode == 1
    assert "lb" in r.stderr


def test_disable_debian_installer_rewrites_only_the_mode(tmp_path):
    (tmp_path / "auto").mkdir()
    config = tmp_path / "auto/config"
    config.write_text(AUTO_CONFIG.replace("--debian-installer live", '--debian-installer "live"'))
    r = run_bash(BUILD, f'disable_debian_installer "{tmp_path}"')
    assert r.returncode == 0, r.stderr
    assert "штатный установщик Kali отключён" in r.stdout
    text = config.read_text()
    assert "--debian-installer none \\" in text
    assert "--debian-installer-gui true" in text and "--debian-installer-distribution kali-rolling" in text


@pytest.mark.parametrize("content,message", [(None, "нет "), ("lb config noauto\n", "нет --debian-installer")])
def test_disable_debian_installer_warns(tmp_path, content, message):
    if content is not None:
        (tmp_path / "auto").mkdir()
        (tmp_path / "auto/config").write_text(content)
    r = run_bash(BUILD, f'disable_debian_installer "{tmp_path}"')
    assert r.returncode == 0
    assert message in r.stderr


def test_fetch_upstream_discards_own_edits_before_pull(tmp_path, upstream_repo):
    dest = tmp_path / "clone"
    assert run_bash(BUILD, f'fetch_upstream "{dest}" "{upstream_repo}"').returncode == 0
    (dest / "auto/config").write_text("наша правка")
    (upstream_repo / "NEW").write_text("x")
    git("add", "-A", cwd=upstream_repo)
    git("commit", "-qm", "more", cwd=upstream_repo)
    r = run_bash(BUILD, f'fetch_upstream "{dest}" "{upstream_repo}"')
    assert r.returncode == 0, r.stderr
    assert (dest / "NEW").is_file() and (dest / "auto/config").read_text() == AUTO_CONFIG


def test_rename_boot_menu(tmp_path):
    menus = tmp_path / "kali-config/common/bootloaders"
    (menus / "grub-pc").mkdir(parents=True)
    (menus / "isolinux").mkdir(parents=True)
    (menus / "grub-pc/config.cfg").write_text('set title="Kali Linux live menu (UEFI mode)"\n')
    (menus / "isolinux/menu.cfg").write_text("MENU TITLE Kali Linux live menu (BIOS mode)\nLABEL Kali Linux live\n")
    (menus / "isolinux/splash.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00 Kali Linux live")  # картинки не трогаются
    r = run_bash(BUILD, f'rename_boot_menu "{tmp_path}"')
    assert r.returncode == 0, r.stderr
    assert "2 файл" in r.stdout
    assert (menus / "isolinux/menu.cfg").read_text() == ("MENU TITLE Altushka-kali live menu (BIOS mode)\n"
                                                         "LABEL Altushka-kali live\n")
    assert "Altushka-kali live menu (UEFI mode)" in (menus / "grub-pc/config.cfg").read_text()
    assert (menus / "isolinux/splash.png").read_bytes() == b"\x89PNG\r\n\x1a\n\x00 Kali Linux live"


def test_rename_boot_menu_warns_when_nothing_found(tmp_path):
    (tmp_path / "kali-config/common").mkdir(parents=True)
    r = run_bash(BUILD, f'rename_boot_menu "{tmp_path}"')
    assert r.returncode == 0 and "заголовок не изменён" in r.stderr
