#!/usr/bin/env python3
"""Меняет версию дистрибутива во всех местах, где она записана.

Запуск:  python3 tools/set_version.py 0.2 [корень_репозитория]
"""
import re
import sys
from pathlib import Path

CHROOT = Path("config/variant-altushka/includes.chroot")
RELEASE_FILE = CHROOT / "etc/altushka-release"
BRANDING_FILE = CHROOT / "etc/calamares/branding/altushka/branding.desc"
VERSION_KEYS = ("version", "shortVersion", "versionedName", "shortVersionedName")


def set_version(root: Path, new: str) -> str:
    """Записывает новую версию; возвращает прежнюю."""
    if not re.fullmatch(r"\d+(\.\d+)+", new):
        raise ValueError(f"версия должна выглядеть как 0.2 или 2026.1, а не «{new}»")
    release = root / RELEASE_FILE
    old = release.read_text().strip()
    release.write_text(new + "\n")

    branding = root / BRANDING_FILE
    keys = "|".join(VERSION_KEYS)
    pattern = re.compile(rf"^(\s*(?:{keys}):.*?){re.escape(old)}(\"?\s*)$", re.M)
    text, count = pattern.subn(rf"\g<1>{new}\g<2>", branding.read_text(encoding="utf-8"))
    if count != len(VERSION_KEYS):
        raise RuntimeError(f"в {BRANDING_FILE} версия {old} найдена {count} раз вместо {len(VERSION_KEYS)}")
    branding.write_text(text, encoding="utf-8")
    return old


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    root = Path(argv[2]) if len(argv) > 2 else Path(__file__).resolve().parent.parent
    try:
        old = set_version(root, argv[1])
    except (ValueError, RuntimeError) as error:
        print(f"ошибка: {error}", file=sys.stderr)
        return 1
    print(f"{old} -> {argv[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
