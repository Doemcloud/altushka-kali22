"""Приветствие первого входа: установка на диск (live) или выбор профилей."""
import shutil
from pathlib import Path

from . import installer, profiles, system

TITLE = "Altushka-kali"


def marker() -> Path:
    return Path.home() / ".config/altushka-kali/welcome-done"


def _kdialog(*args: str) -> tuple[int, str]:
    return system.capture(["kdialog", "--title", TITLE, *args])


def choose_profiles() -> list[str]:
    """Показывает список профилей; возвращает выбранные имена."""
    items = []
    for profile in profiles.load_all().values():
        if not profiles.is_installed(profile):
            items += [profile.name, f"{profile.title} — {profile.description}", "off"]
    if not items:
        _kdialog("--msgbox", "Все профили инструментов уже установлены.")
        return []
    code, out = _kdialog("--separate-output", "--checklist", "Какие наборы инструментов доустановить?", *items)
    return out.split() if code == 0 else []


def run(once: bool) -> int:
    if once and marker().exists():
        return 0
    if shutil.which("kdialog") is None:
        print("Добро пожаловать в Altushka-kali! Наборы инструментов: altushka profile list")
        return 0
    if system.is_live():
        code, _ = _kdialog("--yesno", "Система запущена в live-режиме.\nУстановить Altushka-kali на диск?")
        return installer.launch() if code == 0 else 0
    selected = choose_profiles()
    marker().parent.mkdir(parents=True, exist_ok=True)
    marker().touch()
    if selected:
        return system.run(["konsole", "-e", "sudo", "altushka", "profile", "install", *selected])
    return 0
