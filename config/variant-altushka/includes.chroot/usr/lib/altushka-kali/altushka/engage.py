"""Проекты: отдельное зашифрованное хранилище (gocryptfs) на каждого заказчика."""
import hashlib
import os
import re
from datetime import datetime
from pathlib import Path

from . import journal, scope, system

ENV_NAME = "ALTUSHKA_ENGAGEMENT"
ENV_WORK = "ALTUSHKA_WORKSPACE"
ZDOTDIR = "/usr/share/altushka-kali/zdotdir"
NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
NOTES = "# Заметки по проекту\n"


def vault(name: str) -> Path:
    """Каталог с зашифрованными данными проекта."""
    return Path.home() / ".local/share/altushka-kali/engagements" / name


def mountpoint(name: str) -> Path:
    """Рабочий каталог: расшифрованный вид хранилища, пока проект открыт."""
    return Path.home() / "engagements" / name


def validate(name: str) -> None:
    if not NAME_RE.fullmatch(name):
        raise system.AltushkaError("имя проекта: латинские строчные буквы, цифры, «-» и «_», до 32 символов")


def names() -> list[str]:
    base = vault("")
    return sorted(item.name for item in base.iterdir() if item.is_dir()) if base.is_dir() else []


def is_open(name: str) -> bool:
    return os.path.ismount(mountpoint(name))


def require(name: str) -> None:
    validate(name)
    if not vault(name).is_dir():
        raise system.AltushkaError(f"нет проекта «{name}»; создать: altushka engage new {name}")


def current(explicit: str | None) -> Path:
    """Рабочий каталог проекта из -e ИМЯ или из оболочки проекта; проект должен быть открыт."""
    name = explicit or os.environ.get(ENV_NAME)
    if not name:
        raise system.AltushkaError("проект не выбран: войдите в него (altushka engage shell ИМЯ) или укажите -e ИМЯ")
    require(name)
    if not is_open(name):
        raise system.AltushkaError(f"проект «{name}» закрыт; открыть: altushka engage open {name}")
    return mountpoint(name)


def prepare(work: Path) -> None:
    """Создаёт в открытом проекте недостающие каталоги и файлы; существующие не трогает."""
    (work / "loot").mkdir(exist_ok=True)
    (work / "sessions").mkdir(exist_ok=True)
    for name, text in (("notes.md", NOTES), (scope.FILE, scope.HEADER)):
        if not (work / name).exists():
            (work / name).write_text(text, encoding="utf-8")


def open_(name: str) -> int:
    """Открывает хранилище; пароль спрашивает сам gocryptfs."""
    require(name)
    if is_open(name):
        print(f"Проект «{name}» уже открыт: {mountpoint(name)}")
        return 0
    mountpoint(name).mkdir(parents=True, exist_ok=True)
    code = system.run(["gocryptfs", "-q", str(vault(name)), str(mountpoint(name))])
    if code == 0:
        prepare(mountpoint(name))
        journal.append(mountpoint(name), "open", {})
        print(f"Проект «{name}» открыт: {mountpoint(name)}")
    return code


def create(name: str) -> int:
    validate(name)
    if vault(name).exists():
        raise system.AltushkaError(f"проект «{name}» уже существует")
    vault(name).mkdir(parents=True)
    # Без -q: gocryptfs должен показать мастер-ключ — единственный способ восстановить доступ без пароля.
    code = system.run(["gocryptfs", "-init", str(vault(name))])
    if code != 0:
        vault(name).rmdir()
        return code
    code = open_(name)
    if code == 0:
        print(f"Дальше: altushka engage shell {name}")
    return code


def close(name: str) -> int:
    """Закрывает проект; если для него включён контроль границ, сначала снимает его."""
    require(name)
    if not is_open(name):
        raise system.AltushkaError(f"проект «{name}» не открыт")
    work = mountpoint(name)
    if scope.enforced() == work:
        code = scope.release()
        if code != 0:
            return code
    journal.append(work, "close", {})
    code = system.run(["fusermount", "-u", str(work)])
    if code == 0:
        print(f"Проект «{name}» закрыт, данные зашифрованы")
    return code


def sha256(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def shell(name: str) -> int:
    """Оболочка проекта: команды идут в журнал, весь вывод терминала — в запись сеанса."""
    require(name)
    if not is_open(name):
        code = open_(name)
        if code != 0:
            return code
    work = mountpoint(name)
    recording = work / "sessions" / (datetime.now().strftime("%Y%m%d-%H%M%S") + ".log")
    env = {**os.environ, ENV_NAME: name, ENV_WORK: str(work), "ZDOTDIR": ZDOTDIR}
    journal.append(work, "session-start", {"recording": recording.name})
    code = system.run(["script", "-q", "-f", str(recording), "-c", "zsh"], env=env, cwd=work)
    end = {"recording": recording.name, "exit": code}
    if recording.is_file():
        end["sha256"] = sha256(recording)
    journal.append(work, "session-end", end)
    return code


def print_list() -> None:
    found = names()
    for name in found:
        print(f"[{'открыт' if is_open(name) else 'закрыт'}] {name}")
    if not found:
        print("Проектов нет. Создать: altushka engage new ИМЯ")
