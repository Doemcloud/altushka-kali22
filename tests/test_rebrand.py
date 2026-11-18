"""Замена логотипов Kali на маскота при сборке."""
import base64
import re
import struct
import sys
import zlib

import pytest

from conftest import CHROOT

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
import rebrand  # noqa: E402

REBRAND = CHROOT / "usr/lib/altushka-kali/rebrand.py"


def png(width: int, height: int, tag: bytes = b"") -> bytes:
    """Настоящий минимальный PNG нужного размера (tag — метка в отдельном чанке, чтобы различать файлы)."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\0" + b"\0" * width * 3 for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"tEXt", b"tag\0" + tag) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def put(root, rel, data):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture
def root(tmp_path, stubs, monkeypatch):
    """Система с нашими картинками и логотипами Kali; dpkg-divert — заглушка, которая переносит файл."""
    for size in rebrand.ICON_SIZES:
        put(tmp_path, rebrand.ICONS.format(size=size), png(size, size, b"ours-%d" % size))
    for w, h in rebrand.WALLPAPER_SIZES:
        put(tmp_path, rebrand.WALLPAPERS.format(size=f"{w}x{h}"), png(w // 40, h // 40, b"wall-%d" % w))
    divert = stubs.bindir / "dpkg-divert"
    divert.write_text('#!/bin/sh\necho "dpkg-divert $*" >> "' + str(stubs.bindir) + '/divert.log"\n'
                      'root=$2; to=$6; from=$8; mv "$root$from" "$root$to"\n')
    divert.chmod(0o755)
    monkeypatch.setenv("PATH", stubs.path)
    return tmp_path


def test_png_size():
    assert rebrand.png_size(png(48, 32)) == (48, 32)
    assert rebrand.png_size(b"<svg/>") is None and rebrand.png_size(b"\x89PNG\r\n\x1a\n") is None


@pytest.mark.parametrize("name,expected", [
    ("kali-menu", True), ("kali-logo", True), ("kali-logo-16x9", True), ("kali-small-logo", True),
    ("kali-dragon", True), ("kali-panel-menu", True), ("kali-linux", True), ("kali", True),
    ("distributor-logo", True), ("distributor-logo-kali", True), ("start-here", True), ("start-here-kali", True),
    ("kali-info-gathering", False), ("kali-web-application", False), ("kali-menu-extra-x", True),
    ("firefox-esr", False), ("org.kde.konsole", False), ("kali-undercover", False),
])
def test_icon_name_pattern(name, expected):
    assert bool(rebrand.ICON_NAME.fullmatch(name)) is expected


def test_candidates(root):
    expected = [
        put(root, "usr/share/backgrounds/kali/kali-logo-16x9.png", png(160, 90)),
        put(root, "usr/share/backgrounds/kali/kali-small-logo.png", png(64, 64)),
        put(root, "usr/share/icons/Flat-Remix-Blue-Dark/apps/scalable/kali-menu.svg", b"<svg>dragon</svg>"),
        put(root, "usr/share/icons/hicolor/48x48/apps/kali-menu.png", png(48, 48)),
        put(root, "usr/share/pixmaps/kali-logo.png", png(128, 128)),
    ]
    put(root, "usr/share/backgrounds/kali/kali-aqua-16x9.png", png(16, 9))       # обычные обои без логотипа
    put(root, "usr/share/icons/hicolor/48x48/apps/kali-info-gathering.png", png(48, 48))
    put(root, "usr/share/icons/hicolor/48x48/apps/kali-menu.xpm", b"xpm")
    assert rebrand.candidates(root) == sorted(expected)


def test_pick(root):
    icon = lambda s: root / rebrand.ICONS.format(size=s)
    wall = lambda w, h: root / rebrand.WALLPAPERS.format(size=f"{w}x{h}")
    assert rebrand.pick(root, False, 20) == icon(22)
    assert rebrand.pick(root, False, 48) == icon(48)
    assert rebrand.pick(root, False, 4096) == icon(512)
    assert rebrand.pick(root, True, 1600) == wall(1920, 1080)
    assert rebrand.pick(root, True, 3000) == wall(3840, 2160)
    assert rebrand.pick(root, True, 9000) == wall(3840, 2160)


def test_as_svg_embeds_png_without_external_links():
    data = png(32, 32, b"x")
    svg = rebrand.as_svg(data).decode()
    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"') and 'viewBox="0 0 32 32"' in svg
    encoded = re.search(r'data:image/png;base64,([A-Za-z0-9+/=]+)"', svg).group(1)
    assert base64.b64decode(encoded) == data


def test_replacement_matches_kind_and_size(root):
    icon = put(root, "usr/share/icons/hicolor/48x48/apps/kali-menu.png", png(48, 48))
    assert rebrand.replacement(root, icon) == (root / rebrand.ICONS.format(size=48)).read_bytes()
    bg = put(root, "usr/share/backgrounds/kali/kali-logo-16x9.png", png(2560, 1440))
    assert rebrand.replacement(root, bg) == (root / rebrand.WALLPAPERS.format(size="2560x1440")).read_bytes()
    svg = put(root, "usr/share/icons/Flat/apps/scalable/kali-menu.svg", b"<svg/>")
    assert b"ours-256" in base64.b64decode(re.search(rb"base64,([^\"]+)", rebrand.replacement(root, svg)).group(1))


def test_rebrand_replaces_diverts_and_is_idempotent(root, stubs):
    icon = put(root, "usr/share/icons/hicolor/48x48/apps/kali-menu.png", png(48, 48, b"dragon"))
    svg = put(root, "usr/share/icons/Flat/apps/scalable/kali-menu.svg", b"<svg>dragon</svg>")
    link = root / "usr/share/icons/Flat/apps/scalable/start-here.svg"
    link.symlink_to("kali-menu.svg")
    replaced = rebrand.rebrand(root)
    assert sorted(replaced) == sorted([icon, svg, link])
    assert icon.read_bytes() == (root / rebrand.ICONS.format(size=48)).read_bytes()
    assert b"dragon" in (root / "usr/share/icons/hicolor/48x48/apps/kali-menu.png.kali").read_bytes()
    assert not link.is_symlink() and link.read_bytes().startswith(b"<svg")
    log = (stubs.bindir / "divert.log").read_text().splitlines()
    assert f"dpkg-divert --root {root} --local --rename --divert /usr/share/icons/hicolor/48x48/apps/kali-menu.png.kali --add /usr/share/icons/hicolor/48x48/apps/kali-menu.png" in log
    assert rebrand.rebrand(root) == []  # второй запуск ничего не трогает
    assert len((stubs.bindir / "divert.log").read_text().splitlines()) == 3


def test_main(root, capsys):
    assert rebrand.main(["rebrand.py", str(root)]) == 0
    assert "файлов с логотипом Kali не найдено" in capsys.readouterr().err
    put(root, "usr/share/pixmaps/kali-logo.png", png(64, 64))
    assert rebrand.main(["rebrand.py", str(root)]) == 0
    assert "I: маскот вместо usr/share/pixmaps/kali-logo.png" in capsys.readouterr().out


def test_real_dpkg_divert_if_available(tmp_path):
    """С настоящим dpkg-divert во временной системе (если он есть): оригинал отводится и регистрируется."""
    import shutil
    import subprocess
    if shutil.which("dpkg-divert") is None:
        pytest.skip("нет dpkg-divert")
    (tmp_path / "var/lib/dpkg/info").mkdir(parents=True)
    for name in ("status", "diversions"):
        (tmp_path / "var/lib/dpkg" / name).write_text("")
    for size in rebrand.ICON_SIZES:
        put(tmp_path, rebrand.ICONS.format(size=size), png(size, size, b"ours"))
    for w, h in rebrand.WALLPAPER_SIZES:
        put(tmp_path, rebrand.WALLPAPERS.format(size=f"{w}x{h}"), png(8, 8, b"wall"))
    icon = put(tmp_path, "usr/share/pixmaps/kali-logo.png", png(64, 64, b"dragon"))
    try:
        rebrand.rebrand(tmp_path)
    except subprocess.CalledProcessError as error:
        pytest.skip(f"dpkg-divert не работает в этой среде: {error}")
    assert b"ours" in icon.read_bytes()
    assert b"dragon" in (tmp_path / "usr/share/pixmaps/kali-logo.png.kali").read_bytes()
    assert "/usr/share/pixmaps/kali-logo.png" in (tmp_path / "var/lib/dpkg/diversions").read_text()


def test_script_runs_standalone_with_stdlib_only(root):
    import subprocess
    result = subprocess.run([sys.executable, "-I", "-S", str(REBRAND), str(root)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
