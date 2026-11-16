"""Запуск установщика Calamares из live-сессии."""
import shutil

from . import system

XHOST_ROOT = "si:localuser:root"


def launch() -> int:
    if not system.is_live():
        raise system.AltushkaError("установщик запускается только из live-режима")
    # Под X11 root должен получить доступ к дисплею пользователя.
    has_xhost = shutil.which("xhost") is not None
    if has_xhost:
        system.capture(["xhost", "+" + XHOST_ROOT])
    try:
        return system.run(["pkexec", "calamares"])
    finally:
        if has_xhost:
            system.capture(["xhost", "-" + XHOST_ROOT])
