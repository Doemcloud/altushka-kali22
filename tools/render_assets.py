#!/usr/bin/env python3
"""Рендерит исходный арт (assets/src/*.svg) в PNG по местам внутри оверлея.

Запуск:  python3 tools/render_assets.py [корень_репозитория]
Нужны: rsvg-convert (пакет librsvg2-bin) и Pillow.
"""
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

CHROOT = Path("config/variant-altushka/includes.chroot")
WALLPAPER_DIR = CHROOT / "usr/share/wallpapers/Altushka/contents"
PLYMOUTH_DIR = CHROOT / "usr/share/plymouth/themes/altushka"
INSTALLER_DIR = CHROOT / "etc/calamares/branding/altushka"

# Значок системы и кнопки меню приложений: панель KDE берёт мелкие размеры, «О системе» — крупные.
ICON_SIZES = (16, 22, 24, 32, 48, 64, 128, 256, 512)

# (исходник, назначение, ширина, высота)
SVG_TARGETS = [
    ("wallpaper.svg", WALLPAPER_DIR / "images/1920x1080.png", 1920, 1080),
    ("wallpaper.svg", WALLPAPER_DIR / "images/2560x1440.png", 2560, 1440),
    ("wallpaper.svg", WALLPAPER_DIR / "images/3840x2160.png", 3840, 2160),
    ("wallpaper.svg", WALLPAPER_DIR / "screenshot.png", 400, 225),
    ("logo.svg", PLYMOUTH_DIR / "logo.png", 256, 256),
    *[("logo.svg", CHROOT / f"usr/share/icons/hicolor/{size}x{size}/apps/altushka-kali.png", size, size)
      for size in ICON_SIZES],
    ("splash.svg", Path("assets/build/splash.png"), 640, 480),
    ("logo.svg", CHROOT / "usr/share/plasma/look-and-feel/org.altushka.splash/contents/splash/images/logo.png", 440, 440),
    ("logo.svg", INSTALLER_DIR / "logo.png", 256, 256),
    ("wallpaper.svg", INSTALLER_DIR / "welcome.png", 960, 540),
]
GRUB_BACKGROUND = CHROOT / "usr/share/images/altushka/grub.png"
PROGRESS_BAR = PLYMOUTH_DIR / "bar.png"


def render_svg(src: Path, dst: Path, width: int, height: int) -> None:
    """Растеризует SVG в PNG заданного размера."""
    if shutil.which("rsvg-convert") is None:
        raise RuntimeError("не найден rsvg-convert (apt install librsvg2-bin)")
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["rsvg-convert", "-w", str(width), "-h", str(height), "-o", str(dst), str(src)],
        check=True,
    )


def darken(src: Path, dst: Path, factor: float) -> None:
    """Сохраняет затемнённую копию картинки (factor < 1 — темнее)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        ImageEnhance.Brightness(img.convert("RGB")).enhance(factor).save(dst)


def make_progress_bar(dst: Path, width: int, height: int) -> None:
    """Рисует полосу загрузки Plymouth: горизонтальный градиент розовый -> фиолетовый."""
    start, end = (0xFF, 0x4F, 0xA3), (0xA2, 0x59, 0xFF)
    img = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(img)
    for x in range(width):
        t = x / max(width - 1, 1)
        color = tuple(round(a + (b - a) * t) for a, b in zip(start, end)) + (255,)
        draw.line([(x, 0), (x, height - 1)], fill=color)
    dst.parent.mkdir(parents=True, exist_ok=True)
    img.save(dst)


def build_all(root: Path) -> list[Path]:
    """Генерирует все PNG проекта; возвращает список созданных файлов."""
    src_dir = root / "assets/src"
    created = []
    for name, rel, w, h in SVG_TARGETS:
        render_svg(src_dir / name, root / rel, w, h)
        created.append(root / rel)
    darken(root / SVG_TARGETS[0][1], root / GRUB_BACKGROUND, 0.55)
    make_progress_bar(root / PROGRESS_BAR, 320, 8)
    return created + [root / GRUB_BACKGROUND, root / PROGRESS_BAR]


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    for path in build_all(root):
        print(path.relative_to(root))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
