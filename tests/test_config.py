"""Статические проверки оверлея: всё, на что ссылаются конфиги, действительно лежит в образе."""
import configparser
import json
import re
import subprocess
import sys

import pytest
from PIL import Image

from conftest import CHROOT, OVERLAY, REPO

sys.path.insert(0, str(REPO / "tools"))

COLOR_GROUPS = ["Button", "Complementary", "Header", "Selection", "Tooltip", "View", "Window"]
COLOR_KEYS = [
    "BackgroundAlternate", "BackgroundNormal", "DecorationFocus", "DecorationHover",
    "ForegroundActive", "ForegroundInactive", "ForegroundLink", "ForegroundNegative",
    "ForegroundNeutral", "ForegroundNormal", "ForegroundPositive", "ForegroundVisited",
]


def ini(path):
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read(path, encoding="utf-8")
    return cp


def is_rgb(value):
    parts = value.split(",")
    return len(parts) == 3 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts)


def in_image(path: str):
    return CHROOT / path.lstrip("/")


def test_kde_color_scheme_complete():
    cp = ini(CHROOT / "usr/share/color-schemes/Altushka.colors")
    for group in COLOR_GROUPS:
        section = cp[f"Colors:{group}"]
        for key in COLOR_KEYS:
            assert is_rgb(section[key]), (group, key)
    assert cp["General"]["ColorScheme"] == "Altushka"


def test_konsole_profile_points_to_existing_scheme():
    profile = ini(CHROOT / "usr/share/konsole/Altushka.profile")
    scheme = profile["Appearance"]["ColorScheme"]
    colors = ini(CHROOT / f"usr/share/konsole/{scheme}.colorscheme")
    for name in ["Background", "Foreground"] + [f"Color{i}" for i in range(8)]:
        assert is_rgb(colors[name]["Color"])
        assert is_rgb(colors[name + "Intense"]["Color"])


def test_wallpaper_package():
    base = CHROOT / "usr/share/wallpapers/Altushka"
    meta = json.loads((base / "metadata.json").read_text())
    assert meta["KPlugin"]["Id"] == base.name
    for size in ["1920x1080", "2560x1440", "3840x2160"]:
        with Image.open(base / f"contents/images/{size}.png") as img:
            assert "x".join(map(str, img.size)) == size


def test_plymouth_theme_files_exist():
    theme = ini(CHROOT / "usr/share/plymouth/themes/altushka/altushka.plymouth")
    assert theme["Plymouth Theme"]["ModuleName"] == "script"
    image_dir = in_image(theme["script"]["ImageDir"])
    script = in_image(theme["script"]["ScriptFile"])
    for name in re.findall(r'Image\("([^"]+)"\)', script.read_text()):
        assert (image_dir / name).is_file(), name
    assert "SetDisplayPasswordFunction" in script.read_text()


def test_referenced_paths_exist_in_image():
    branding = (CHROOT / "usr/lib/altushka-kali/branding.sh").read_text()
    firstrun = (CHROOT / "usr/bin/altushka-firstrun").read_text()
    grub = (CHROOT / "etc/default/grub.d/zz-altushka.cfg").read_text()
    paths = [
        re.search(r"SDDM_BACKGROUND=(\S+)", branding).group(1),
        re.search(r"ALTUSHKA_WALLPAPER:-([^}]+)", firstrun).group(1),
        re.search(r'GRUB_BACKGROUND="([^"]+)"', grub).group(1),
        json.loads((CHROOT / "etc/xdg/fastfetch/config.jsonc").read_text())["logo"]["source"],
        ini(CHROOT / "etc/xdg/autostart/altushka-firstrun.desktop")["Desktop Entry"]["Exec"],
        "/usr/share/icons/hicolor/256x256/apps/altushka-kali.png",  # LOGO= в os-release
    ]
    for p in paths:
        assert in_image(p).is_file(), p


def test_package_list_has_kde_and_full_toolset():
    pkgs = {
        line.strip() for line in (OVERLAY / "package-lists/kali.list.chroot").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    }
    assert {"kali-linux-core", "kali-desktop-kde", "kali-linux-default", "plymouth", "fastfetch"} <= pkgs


EXECUTABLES = [
    REPO / "build.sh",
    OVERLAY / "hooks/live/0900-altushka-branding.hook.chroot",
    CHROOT / "usr/bin/altushka-firstrun",
    CHROOT / "usr/lib/altushka-kali/branding.sh",
    CHROOT / "usr/lib/altushka-kali/hardening.sh",
]


@pytest.mark.parametrize("path", EXECUTABLES, ids=lambda p: p.name)
def test_scripts_executable_and_parse(path):
    assert path.stat().st_mode & 0o111
    shell = "sh" if path.read_text().startswith("#!/bin/sh") else "bash"
    assert subprocess.run([shell, "-n", str(path)]).returncode == 0


def test_bootloader_splash_size():
    with Image.open(REPO / "assets/build/splash.png") as img:
        assert img.size == (640, 480)


def test_svg_linked_images_exist():
    src = REPO / "assets/src"
    for svg in src.glob("*.svg"):
        for href in re.findall(r'xlink:href="([^"]+)"', svg.read_text()):
            assert (src / href).is_file(), (svg.name, href)
    with Image.open(src / "mascot.png") as img:
        assert img.width == img.height  # портрет под круглую рамку


def test_icon_in_every_size():
    import render_assets
    for size in render_assets.ICON_SIZES:
        with Image.open(CHROOT / f"usr/share/icons/hicolor/{size}x{size}/apps/altushka-kali.png") as img:
            assert img.size == (size, size)
