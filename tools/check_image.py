#!/usr/bin/env python3
"""Проверяет собранную систему Altushka-kali по её корневому каталогу.

Запуск:  python3 tools/check_image.py /путь/к/смонтированному/filesystem.squashfs
Печатает найденные проблемы; код выхода 1, если они есть.
"""
import re
import sys
from pathlib import Path

import yaml

REQUIRED_PACKAGES = (
    "kali-desktop-kde", "calamares", "cryptsetup-initramfs", "grub-pc-bin", "grub-efi-amd64-bin",
    "efibootmgr", "ufw", "apparmor", "plymouth", "fastfetch", "kdialog",
    "gocryptfs", "nftables", "zsh", "wireguard-tools", "openssl", "ca-certificates",
)
REBRAND = Path("config/variant-altushka/includes.chroot/usr/lib/altushka-kali/rebrand.py")
WALLPAPER = "/usr/share/wallpapers/Altushka/contents/images/1920x1080.png"


def installed_packages(root: Path) -> set[str]:
    status = (root / "var/lib/dpkg/status").read_text(encoding="utf-8", errors="replace")
    names = set()
    for block in status.split("\n\n"):
        name = re.search(r"^Package: (\S+)", block, re.M)
        if name and re.search(r"^Status: install ok installed", block, re.M):
            names.add(name.group(1))
    return names


def check_packages(root: Path) -> list[str]:
    missing = sorted(set(REQUIRED_PACKAGES) - installed_packages(root))
    return [f"не установлен пакет {name}" for name in missing]


def check_branding(root: Path) -> list[str]:
    problems = []
    if not (root / "etc/altushka-release").is_file():
        problems.append("нет /etc/altushka-release")
    os_release = root / "usr/lib/os-release"
    if not os_release.is_file() or "Altushka-kali" not in os_release.read_text():
        problems.append("os-release без имени Altushka-kali")
    if not (root / WALLPAPER.lstrip("/")).is_file():
        problems.append(f"нет обоев {WALLPAPER}")
    plymouth = root / "etc/plymouth/plymouthd.conf"
    if not plymouth.is_file() or not re.search(r"^Theme=altushka$", plymouth.read_text(), re.M):
        problems.append("тема Plymouth не altushka")
    sddm = [f for f in root.glob("usr/share/sddm/themes/*/theme.conf.user") if WALLPAPER in f.read_text()]
    if not sddm:
        problems.append("фон экрана входа SDDM не настроен")
    return problems


def check_firewall(root: Path) -> list[str]:
    problems = []
    conf = root / "etc/ufw/ufw.conf"
    if not conf.is_file() or "ENABLED=yes" not in conf.read_text().split():
        problems.append("ufw не включён в ufw.conf")
    if not list(root.glob("etc/systemd/system/*.wants/ufw.service")):
        problems.append("служба ufw не включена в systemd")
    return problems


def check_installer_modules(root: Path) -> list[str]:
    """Каждый модуль из sequence должен существовать в установленном Calamares."""
    settings = root / "etc/calamares/settings.conf"
    if not settings.is_file():
        return ["нет /etc/calamares/settings.conf"]
    available = {d.name for d in root.glob("usr/lib/*/calamares/modules/*") if d.is_dir()}
    wanted = [m for step in yaml.safe_load(settings.read_text())["sequence"] for mods in step.values() for m in mods]
    return [f"в Calamares нет модуля {name}" for name in dict.fromkeys(wanted) if name not in available]


def check_kde_welcome(root: Path) -> list[str]:
    """Модуль KDED, запускающий KDE Welcome Center, должен быть отведён (dpkg-divert)."""
    active = [path for path in root.glob("usr/lib/*/qt6/plugins/kf6/kded/*.so")
              if "plasma-welcome" in path.name or "plasma_welcome" in path.name]
    return [f"KDE Welcome Center не отключён: {path.name}" for path in active]


def check_kali_logos(root: Path) -> list[str]:
    """Каждый найденный логотип Kali должен быть заменён маскотом (оригинал отведён в ИМЯ.kali)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / REBRAND.parent))
    import rebrand
    return [f"остался логотип Kali: /{path.relative_to(root)}" for path in rebrand.candidates(root)
            if not Path(str(path) + rebrand.DIVERTED).exists()]


CHECKS = (check_packages, check_branding, check_firewall, check_installer_modules, check_kde_welcome,
          check_kali_logos)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    problems = [p for check in CHECKS for p in check(Path(argv[1]))]
    for problem in problems:
        print(f"!! {problem}")
    print("Проблем не найдено" if not problems else f"Проблем: {len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
