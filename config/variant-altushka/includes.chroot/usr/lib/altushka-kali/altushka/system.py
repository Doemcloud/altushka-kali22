"""Общие помощники: пути, запуск команд, сведения о системе."""
import os
import subprocess
from pathlib import Path

# Корень файловой системы; в тестах подменяется на временный каталог.
ROOT = Path("/")


class AltushkaError(Exception):
    """Ошибка, которую нужно показать пользователю без трассировки."""


def path(absolute: str) -> Path:
    """Путь внутри ROOT для абсолютного пути системы."""
    return ROOT / absolute.lstrip("/")


def run(cmd: list[str], stdin_text: str | None = None, env: dict | None = None, cwd: Path | None = None) -> int:
    """Запускает команду с выводом в терминал; возвращает код выхода.

    stdin_text подаётся команде на вход; env и cwd заменяют окружение и рабочий каталог.
    """
    try:
        return subprocess.run(cmd, input=stdin_text, text=True, env=env, cwd=cwd).returncode
    except FileNotFoundError:
        raise AltushkaError(f"не найдена программа: {cmd[0]}") from None


def privileged(cmd: list[str]) -> list[str]:
    """Команда, которой нужен root: как есть под root, иначе через sudo."""
    return cmd if os.geteuid() == 0 else ["sudo", *cmd]


def capture(cmd: list[str]) -> tuple[int, str]:
    """Запускает команду молча; возвращает (код, stdout). Нет программы — код 127."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        return 127, ""
    return result.returncode, result.stdout


def require_root() -> None:
    if os.geteuid() != 0:
        raise AltushkaError("нужны права root: запустите через sudo")


def is_live() -> bool:
    """True, если система загружена с live-носителя (live-boot)."""
    return path("/run/live/medium").is_dir()


def version() -> str:
    release = path("/etc/altushka-release")
    return release.read_text().strip() if release.is_file() else "unknown"
