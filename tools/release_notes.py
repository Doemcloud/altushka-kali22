#!/usr/bin/env python3
"""Текст релиза с образом: как скачать части, собрать ISO, проверить и установить.

Запуск:  python3 tools/release_notes.py КАТАЛОГ_РЕЛИЗА ВЕРСИЯ НАБОР КОММИТ
В каталоге должны лежать части образа (*.iso.partNN) и SHA256SUMS.
"""
import sys
from pathlib import Path

TOOLSETS = {
    "test": "проверочный: система, оформление, установщик и утилиты altushka без `kali-linux-default`; "
            "инструменты ставятся после установки (`altushka profile install`)",
    "full": "полный: со стандартным набором инструментов Kali (`kali-linux-default`)",
}


def read_sums(folder: Path) -> dict[str, str]:
    """Имя файла → SHA-256 из SHA256SUMS."""
    sums = {}
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            sums[name.lstrip("*")] = digest
    return sums


def notes(folder: Path, version: str, toolset: str, commit: str) -> str:
    if toolset not in TOOLSETS:
        raise ValueError(f"неизвестный набор: {toolset}")
    sums = read_sums(folder)
    parts = sorted(name for name in sums if ".iso.part" in name)
    if not parts:
        raise ValueError("в SHA256SUMS нет частей образа")
    iso = parts[0].split(".part")[0]
    if iso not in sums:
        raise ValueError(f"в SHA256SUMS нет суммы целого образа {iso}")
    first, last = parts[0].rsplit(".part", 1)[1], parts[-1].rsplit(".part", 1)[1]
    windows = "+".join(parts)
    return f"""# Altushka-kali {version} — образ для установки

Сборка из коммита `{commit[:7]}`. Набор: {TOOLSETS[toolset]}.

> Предварительная сборка для проверки установки на диск. Проверяйте в виртуальной машине или на
> компьютере без важных данных: установщик размечает диск целиком.

## 1. Скачать и собрать образ

GitHub принимает файлы меньше 2 ГиБ, поэтому образ разбит на {len(parts)} части (`part{first}`…`part{last}`).
Скачайте все части и `SHA256SUMS` в одну папку.

Linux и macOS:

```sh
cat {iso}.part* > {iso}
sha256sum -c SHA256SUMS --ignore-missing      # macOS: shasum -a 256 -c SHA256SUMS
```

Windows (cmd):

```bat
copy /b {windows} {iso}
certutil -hashfile {iso} SHA256
```

SHA-256 целого образа: `{sums[iso]}`

## 2. Запустить

* **Виртуальная машина** (VirtualBox, VMware, QEMU): от 4 ГБ ОЗУ и 2 ядер, диск от 60 ГБ, загрузка с ISO.
  Для проверки UEFI включите EFI в настройках машины.
* **Флешка**: от 8 ГБ. Запись — `sudo dd if={iso} of=/dev/sdX bs=4M status=progress conv=fsync`,
  Ventoy, или Rufus в режиме DD. Secure Boot выключите.

## 3. Установить

На рабочем столе live-системы — «Установить Altushka-kali», или окно приветствия, или `altushka install`.
Шифрование диска отмечено по умолчанию.

Что проверить после установки — [docs/TESTING.md](../../blob/{commit}/docs/TESTING.md),
подробно об установке — [docs/INSTALL.md](../../blob/{commit}/docs/INSTALL.md).
Что не сработало — в issue с выводом `altushka version`.
"""


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        print(notes(Path(argv[1]), argv[2], argv[3], argv[4]), end="")
    except (ValueError, OSError) as error:
        print(f"ошибка: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
