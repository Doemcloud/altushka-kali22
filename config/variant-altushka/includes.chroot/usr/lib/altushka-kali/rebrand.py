#!/usr/bin/python3
"""Заменяет дракона Kali на маскота Altushka-kali. Вызывается chroot-хуком live-build.

Имена файлов с логотипом в пакетах Kali меняются от версии к версии, поэтому они не перечислены
списком, а ищутся по шаблонам. Оригинал отводится через dpkg-divert, и обновление пакета его не вернёт.
Только стандартная библиотека: в chroot нет Pillow.

Запуск:  rebrand.py [КОРЕНЬ]   (по умолчанию «/»)
"""
import base64
import re
import struct
import subprocess
import sys
from pathlib import Path

ICON_DIRS = ("usr/share/icons", "usr/share/pixmaps")
BACKGROUND_DIRS = ("usr/share/backgrounds/kali",)
# Значки с драконом. Категории меню (kali-info-gathering и т. п.) сюда не попадают: шаблон привязан к имени целиком.
ICON_NAME = re.compile(r"(kali-(menu|logo|dragon|small-logo|panel-menu|linux)(-[a-z0-9]+)*|kali"
                       r"|distributor-logo(-kali[a-z0-9-]*)?|start-here(-kali[a-z0-9-]*)?)")
BACKGROUND_NAME = re.compile(r".*(logo|dragon).*")
SUFFIXES = (".png", ".svg")
DIVERTED = ".kali"

ICONS = "usr/share/icons/hicolor/{size}x{size}/apps/altushka-kali.png"
ICON_SIZES = (16, 22, 24, 32, 48, 64, 128, 256, 512)
WALLPAPERS = "usr/share/wallpapers/Altushka/contents/images/{size}.png"
WALLPAPER_SIZES = ((1920, 1080), (2560, 1440), (3840, 2160))


def png_size(data: bytes) -> tuple[int, int] | None:
    """Ширина и высота PNG из заголовка; None, если это не PNG."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 24:
        return None
    return struct.unpack(">II", data[16:24])


def candidates(root: Path) -> list[Path]:
    """Файлы с драконом: значки по имени, картинки фона с logo или dragon в имени."""
    found = []
    for base, pattern in [(d, ICON_NAME) for d in ICON_DIRS] + [(d, BACKGROUND_NAME) for d in BACKGROUND_DIRS]:
        folder = root / base
        if not folder.is_dir():
            continue
        for path in folder.rglob("*"):
            if path.suffix in SUFFIXES and pattern.fullmatch(path.stem) and (path.is_file() or path.is_symlink()):
                found.append(path)
    return sorted(found)


def is_background(root: Path, path: Path) -> bool:
    return any(path.is_relative_to(root / base) for base in BACKGROUND_DIRS)


def pick(root: Path, background: bool, wanted: int) -> Path:
    """Своя картинка не меньше нужного размера (или самая крупная)."""
    if background:
        options = [(w, root / WALLPAPERS.format(size=f"{w}x{h}")) for w, h in WALLPAPER_SIZES]
    else:
        options = [(s, root / ICONS.format(size=s)) for s in ICON_SIZES]
    for size, path in options:
        if size >= wanted:
            return path
    return options[-1][1]


def as_svg(png: bytes) -> bytes:
    """SVG с вложенной PNG: подходит на место svg-файла без внешних ссылок."""
    width, height = png_size(png)
    encoded = base64.b64encode(png).decode()
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<image width="{width}" height="{height}" xlink:href="data:image/png;base64,{encoded}"/></svg>\n').encode()


def replacement(root: Path, path: Path) -> bytes:
    """Содержимое на место файла path: та же разновидность (значок или фон) и подходящий размер."""
    background = is_background(root, path)
    original = path.read_bytes() if path.is_file() else b""
    size = png_size(original)
    if size:
        wanted = size[0] if background else max(size)
    else:
        wanted = 1920 if background else 256
    ours = pick(root, background, wanted).read_bytes()
    return as_svg(ours) if path.suffix == ".svg" else ours


def divert(root: Path, path: Path) -> None:
    """Отводит оригинал в ИМЯ.kali, чтобы обновление пакета Kali не вернуло дракона."""
    inside = "/" + str(path.relative_to(root))
    subprocess.run(["dpkg-divert", "--root", str(root), "--local", "--rename", "--divert", inside + DIVERTED,
                    "--add", inside], check=True, stdout=subprocess.DEVNULL)


def rebrand(root: Path) -> list[Path]:
    """Заменяет все найденные логотипы; возвращает список замен."""
    replaced = []
    for path in candidates(root):
        if Path(str(path) + DIVERTED).exists():
            continue  # уже заменён
        content = replacement(root, path)
        divert(root, path)
        if path.is_symlink() or path.exists():
            path.unlink()
        path.write_bytes(content)
        replaced.append(path)
    return replaced


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path("/")
    replaced = rebrand(root)
    for path in replaced:
        print(f"I: маскот вместо {path.relative_to(root)}")
    if not replaced:
        print("W: файлов с логотипом Kali не найдено", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
