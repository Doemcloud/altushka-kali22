import sys

import pytest

from conftest import CHROOT, REPO

sys.path.insert(0, str(REPO / "tools"))
import check_image  # noqa: E402

SEQUENCE_MODULES = ["welcome", "locale", "keyboard", "partition", "users", "summary", "mount", "unpackfs",
                    "machineid", "fstab", "localecfg", "displaymanager", "networkcfg", "hwclock",
                    "luksbootkeyfile", "packages", "initramfscfg", "initramfs", "grubcfg", "bootloader",
                    "umount", "finished"]


def put(root, path, text=""):
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


@pytest.fixture
def image(tmp_path):
    """Корень «правильной» системы."""
    status = "".join(f"Package: {p}\nStatus: install ok installed\n\n" for p in check_image.REQUIRED_PACKAGES)
    put(tmp_path, "var/lib/dpkg/status", status + "Package: gone\nStatus: deinstall ok config-files\n\n")
    put(tmp_path, "etc/altushka-release", "0.1\n")
    put(tmp_path, "usr/lib/os-release", 'PRETTY_NAME="Altushka-kali (Kali GNU/Linux Rolling)"\n')
    put(tmp_path, check_image.WALLPAPER.lstrip("/"))
    put(tmp_path, "etc/plymouth/plymouthd.conf", "[Daemon]\nTheme=altushka\n")
    put(tmp_path, "usr/share/sddm/themes/breeze/theme.conf.user", f"background={check_image.WALLPAPER}\n")
    put(tmp_path, "etc/ufw/ufw.conf", "ENABLED=yes\n")
    put(tmp_path, "etc/systemd/system/multi-user.target.wants/ufw.service")
    put(tmp_path, "etc/calamares/settings.conf", (CHROOT / "etc/calamares/settings.conf").read_text())
    for module in SEQUENCE_MODULES:
        (tmp_path / "usr/lib/x86_64-linux-gnu/calamares/modules" / module).mkdir(parents=True)
    return tmp_path


def test_good_image_has_no_problems(image, capsys):
    assert check_image.main(["check_image.py", str(image)]) == 0
    assert "Проблем не найдено" in capsys.readouterr().out


def test_installed_packages_ignores_removed(image):
    names = check_image.installed_packages(image)
    assert "calamares" in names and "gone" not in names


def test_check_packages_reports_missing(image):
    put(image, "var/lib/dpkg/status", "Package: ufw\nStatus: install ok installed\n")
    problems = check_image.check_packages(image)
    assert "не установлен пакет calamares" in problems and not any("ufw" in p for p in problems)


def test_check_branding_reports_each_gap(image):
    (image / "etc/altushka-release").unlink()
    put(image, "usr/lib/os-release", 'PRETTY_NAME="Kali"\n')
    (image / check_image.WALLPAPER.lstrip("/")).unlink()
    put(image, "etc/plymouth/plymouthd.conf", "Theme=kali\n")
    put(image, "usr/share/sddm/themes/breeze/theme.conf.user", "background=/x.png\n")
    assert len(check_image.check_branding(image)) == 5


def test_check_firewall(image):
    put(image, "etc/ufw/ufw.conf", "ENABLED=no\n")
    (image / "etc/systemd/system/multi-user.target.wants/ufw.service").unlink()
    assert len(check_image.check_firewall(image)) == 2


def test_check_installer_modules(image):
    (image / "usr/lib/x86_64-linux-gnu/calamares/modules/luksbootkeyfile").rmdir()
    assert check_image.check_installer_modules(image) == ["в Calamares нет модуля luksbootkeyfile"]
    (image / "etc/calamares/settings.conf").unlink()
    assert check_image.check_installer_modules(image) == ["нет /etc/calamares/settings.conf"]


def test_main_exit_codes(image, capsys):
    put(image, "etc/ufw/ufw.conf", "ENABLED=no\n")
    assert check_image.main(["check_image.py", str(image)]) == 1
    assert "!! ufw не включён" in capsys.readouterr().out
    assert check_image.main(["check_image.py"]) == 2


def test_check_kde_welcome(image):
    kded = image / "usr/lib/x86_64-linux-gnu/qt6/plugins/kf6/kded"
    kded.mkdir(parents=True)
    (kded / "kded_plasma-welcome.so.disabled").write_text("")
    assert check_image.check_kde_welcome(image) == []
    (kded / "kded_plasma-welcome.so").write_text("")
    assert check_image.check_kde_welcome(image) == ["KDE Welcome Center не отключён: kded_plasma-welcome.so"]


def test_check_kde_welcome_new_module_name(image):
    kded = image / "usr/lib/x86_64-linux-gnu/qt6/plugins/kf6/kded"
    kded.mkdir(parents=True)
    (kded / "kded_plasma_welcome.so").write_text("")
    (kded / "kded_other.so").write_text("")
    assert check_image.check_kde_welcome(image) == ["KDE Welcome Center не отключён: kded_plasma_welcome.so"]


def test_check_kali_logos(image):
    logo = image / "usr/share/pixmaps/kali-logo.png"
    logo.parent.mkdir(parents=True)
    logo.write_bytes(b"dragon")
    assert check_image.check_kali_logos(image) == ["остался логотип Kali: /usr/share/pixmaps/kali-logo.png"]
    (image / "usr/share/pixmaps/kali-logo.png.kali").write_bytes(b"dragon")
    assert check_image.check_kali_logos(image) == []
