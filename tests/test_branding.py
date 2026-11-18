import pytest

from conftest import CHROOT, run_bash

BRANDING = CHROOT / "usr/lib/altushka-kali/branding.sh"
OS_RELEASE = 'PRETTY_NAME="Kali GNU/Linux Rolling"\nNAME="Kali GNU/Linux"\nID=kali\nLOGO=kali-menu\n'


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "root"
    (r / "usr/lib").mkdir(parents=True)
    (r / "etc").mkdir()
    (r / "usr/lib/os-release").write_text(OS_RELEASE)
    return r


def test_os_release_path_prefers_usr_lib(root):
    r = run_bash(BRANDING, "os_release_path", {"ROOT": str(root)})
    assert r.stdout.strip() == f"{root}/usr/lib/os-release"
    (root / "usr/lib/os-release").unlink()
    r = run_bash(BRANDING, "os_release_path", {"ROOT": str(root)})
    assert r.stdout.strip() == f"{root}/etc/os-release"


def test_brand_os_release_rewrites_name_and_logo_idempotently(root):
    for _ in range(2):
        assert run_bash(BRANDING, "brand_os_release", {"ROOT": str(root)}).returncode == 0
    text = (root / "usr/lib/os-release").read_text()
    assert text.count("PRETTY_NAME=") == 1
    assert 'PRETTY_NAME="Altushka-kali (Kali GNU/Linux Rolling)"' in text
    assert "LOGO=altushka-kali" in text and "kali-menu" not in text
    assert "ID=kali" in text  # совместимость с Kali сохраняется


def test_sddm_current_theme_default_and_precedence(root):
    run = lambda: run_bash(BRANDING, "sddm_current_theme", {"ROOT": str(root)}).stdout.strip()
    assert run() == "breeze"
    (root / "usr/lib/sddm/sddm.conf.d").mkdir(parents=True)
    (root / "usr/lib/sddm/sddm.conf.d/default.conf").write_text("[Theme]\nCurrent=debian-theme\n")
    assert run() == "debian-theme"
    (root / "etc/sddm.conf.d").mkdir()
    (root / "etc/sddm.conf.d/kali.conf").write_text("[Theme]\n  Current = kali\n")
    assert run() == "kali"
    (root / "etc/sddm.conf").write_text("[Theme]\nCurrent=custom\n")
    assert run() == "custom"


def test_brand_sddm_writes_user_conf(root):
    theme = root / "usr/share/sddm/themes/breeze"
    theme.mkdir(parents=True)
    assert run_bash(BRANDING, "brand_sddm", {"ROOT": str(root)}).returncode == 0
    conf = (theme / "theme.conf.user").read_text()
    assert "background=/usr/share/wallpapers/Altushka/contents/images/1920x1080.png" in conf


def test_brand_sddm_warns_when_theme_missing(root):
    r = run_bash(BRANDING, "brand_sddm", {"ROOT": str(root)})
    assert r.returncode == 0
    assert "тема SDDM не найдена" in r.stderr


def test_set_plymouth_theme_calls_tool(stubs):
    stubs("plymouth-set-default-theme")
    r = run_bash(BRANDING, "set_plymouth_theme", {"PATH": stubs.path})
    assert r.returncode == 0
    assert stubs.calls() == ["plymouth-set-default-theme altushka"]


def test_set_plymouth_theme_without_plymouth_warns():
    r = run_bash(BRANDING, "set_plymouth_theme")
    assert r.returncode == 0
    assert "plymouth не установлен" in r.stderr


def test_main_applies_everything(root, stubs):
    stubs("plymouth-set-default-theme")
    stubs("gtk-update-icon-cache")
    (root / "usr/share/icons/hicolor").mkdir(parents=True)
    (root / "usr/share/icons/hicolor/index.theme").write_text("[Icon Theme]\n")
    (root / "usr/share/sddm/themes/breeze").mkdir(parents=True)
    r = run_bash(BRANDING, "main", {"ROOT": str(root), "PATH": stubs.path})
    assert r.returncode == 0, r.stderr
    assert "Altushka-kali" in (root / "usr/lib/os-release").read_text()
    assert (root / "usr/share/sddm/themes/breeze/theme.conf.user").is_file()
    assert stubs.calls()[0].startswith("gtk-update-icon-cache")
    assert "plymouth-set-default-theme altushka" in stubs.calls()


def test_disable_kde_welcome_diverts_kded_module(root, stubs):
    module = root / "usr/lib/x86_64-linux-gnu/qt6/plugins/kf6/kded/kded_plasma-welcome.so"
    module.parent.mkdir(parents=True)
    module.write_text("")
    stubs("dpkg-divert")
    r = run_bash(BRANDING, "disable_kde_welcome", {"ROOT": str(root), "PATH": stubs.path})
    assert r.returncode == 0, r.stderr
    path = "/usr/lib/x86_64-linux-gnu/qt6/plugins/kf6/kded/kded_plasma-welcome.so"
    assert stubs.calls() == [f"dpkg-divert --local --rename --divert {path}.disabled --add {path}"]


def test_disable_kde_welcome_warns_when_absent(root, stubs):
    stubs("dpkg-divert")
    r = run_bash(BRANDING, "disable_kde_welcome", {"ROOT": str(root), "PATH": stubs.path})
    assert r.returncode == 0
    assert "не найден" in r.stderr
    assert stubs.calls() == []


@pytest.mark.parametrize("name", ["kded_plasma-welcome.so", "kded_plasma_welcome.so"])
def test_disable_kde_welcome_matches_both_module_names(root, stubs, name):
    module = root / "usr/lib/x86_64-linux-gnu/qt6/plugins/kf6/kded" / name
    module.parent.mkdir(parents=True)
    module.write_text("")
    stubs("dpkg-divert")
    assert run_bash(BRANDING, "disable_kde_welcome", {"ROOT": str(root), "PATH": stubs.path}).returncode == 0
    assert len(stubs.calls()) == 1 and name in stubs.calls()[0]


def test_update_icon_cache_every_theme(root, stubs):
    for theme in ("hicolor", "Flat-Remix-Blue-Dark"):
        (root / "usr/share/icons" / theme).mkdir(parents=True)
        (root / "usr/share/icons" / theme / "index.theme").write_text("[Icon Theme]\n")
    (root / "usr/share/icons/default").mkdir()  # без index.theme — не тема значков
    stubs("gtk-update-icon-cache")
    assert run_bash(BRANDING, "update_icon_cache", {"ROOT": str(root), "PATH": stubs.path}).returncode == 0
    assert stubs.calls() == [f"gtk-update-icon-cache -f -q {root}/usr/share/icons/Flat-Remix-Blue-Dark",
                             f"gtk-update-icon-cache -f -q {root}/usr/share/icons/hicolor"]


def test_update_icon_cache_without_tool_warns(root, stubs):
    import os
    import shutil
    os.symlink(shutil.which("bash"), stubs.bindir / "bash")  # в PATH только bash, без gtk-update-icon-cache
    r = run_bash(BRANDING, "update_icon_cache", {"ROOT": str(root), "PATH": str(stubs.bindir)})
    assert r.returncode == 0 and "кеш значков не обновлён" in r.stderr


def test_update_icon_cache_failure_does_not_stop_build(root, stubs):
    (root / "usr/share/icons/hicolor").mkdir(parents=True)
    (root / "usr/share/icons/hicolor/index.theme").write_text("[Icon Theme]\n")
    stubs("gtk-update-icon-cache", exit_code=1)
    r = run_bash(BRANDING, "set -e; update_icon_cache; echo дальше", {"ROOT": str(root), "PATH": stubs.path})
    assert r.returncode == 0 and "дальше" in r.stdout and "кеш значков hicolor не обновлён" in r.stderr
