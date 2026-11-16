import shutil
import sys

import pytest
from PIL import Image

from conftest import REPO

sys.path.insert(0, str(REPO / "tools"))
import render_assets  # noqa: E402


def test_render_svg_makes_png_of_requested_size(tmp_path):
    dst = tmp_path / "out/logo.png"
    render_assets.render_svg(REPO / "assets/src/logo.svg", dst, 64, 48)
    with Image.open(dst) as img:
        assert img.size == (64, 48)


def test_render_svg_without_rsvg_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(render_assets.shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError, match="rsvg-convert"):
        render_assets.render_svg(REPO / "assets/src/logo.svg", tmp_path / "x.png", 8, 8)


def test_darken_reduces_brightness(tmp_path):
    src = tmp_path / "src.png"
    Image.new("RGB", (4, 4), (200, 100, 50)).save(src)
    dst = tmp_path / "sub/dark.png"
    render_assets.darken(src, dst, 0.5)
    with Image.open(dst) as img:
        assert img.getpixel((0, 0)) == (100, 50, 25)


def test_make_progress_bar_gradient_ends(tmp_path):
    dst = tmp_path / "bar.png"
    render_assets.make_progress_bar(dst, 10, 3)
    with Image.open(dst) as img:
        assert img.size == (10, 3)
        assert img.getpixel((0, 1)) == (0xFF, 0x4F, 0xA3, 255)
        assert img.getpixel((9, 1)) == (0xA2, 0x59, 0xFF, 255)


@pytest.fixture
def fake_root(tmp_path):
    shutil.copytree(REPO / "assets/src", tmp_path / "assets/src")
    return tmp_path


def test_build_all_creates_every_target_with_right_size(fake_root):
    created = render_assets.build_all(fake_root)
    assert len(created) == len(render_assets.SVG_TARGETS) + 2
    for _, rel, w, h in render_assets.SVG_TARGETS:
        with Image.open(fake_root / rel) as img:
            assert img.size == (w, h)
    with Image.open(fake_root / render_assets.GRUB_BACKGROUND) as img:
        assert img.size == (1920, 1080)
    assert (fake_root / render_assets.PROGRESS_BAR).is_file()


def test_main_prints_relative_paths(fake_root, capsys):
    assert render_assets.main(["render_assets.py", str(fake_root)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert "assets/build/splash.png" in out
    assert all(not line.startswith("/") for line in out)
