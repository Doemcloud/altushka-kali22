"""Журнал действий проекта: записи связаны цепочкой хешей, правка задним числом заметна."""
import fcntl
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from . import system

FILE = "journal.jsonl"
GENESIS = "0" * 64
SUMMARY_WIDTH = 72  # служебные записи в `journal show` обрезаются; целиком они лежат в файле


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(entry: dict) -> str:
    """Хеш записи без поля hash; в него входит хеш предыдущей записи (prev)."""
    body = {key: value for key, value in entry.items() if key != "hash"}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse(line: str) -> dict:
    try:
        return json.loads(line)
    except ValueError:
        raise system.AltushkaError("журнал повреждён, есть нечитаемая запись: altushka journal verify") from None


def read(work: Path) -> list[dict]:
    file = work / FILE
    if not file.is_file():
        return []
    return [parse(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]


def append(work: Path, kind: str, data: dict) -> dict:
    """Дописывает запись; блокировка файла не даёт двум оболочкам порвать цепочку."""
    with open(work / FILE, "a+", encoding="utf-8") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        file.seek(0)
        lines = [line for line in file.read().splitlines() if line.strip()]
        last = parse(lines[-1]) if lines else {"n": 0, "hash": GENESIS}
        entry = {"n": last["n"] + 1, "time": now(), "type": kind, "data": data, "prev": last["hash"]}
        entry["hash"] = digest(entry)
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def try_append(work: Path, kind: str, data: dict) -> None:
    """Запись о служебном событии: повреждённый журнал не должен мешать закрыть проект или снять правила."""
    try:
        append(work, kind, data)
    except system.AltushkaError as error:
        print(f"Внимание: событие «{kind}» не записано — {error}")


def add_command(work: Path, command: str, exit_code: int, started: int | None) -> dict:
    """Запись о выполненной команде; started — время запуска в секундах эпохи."""
    data = {"command": command, "exit": exit_code}
    if started is not None:
        data["started"] = datetime.fromtimestamp(started, timezone.utc).isoformat(timespec="seconds")
    return append(work, "command", data)


def verify(work: Path) -> tuple[bool, str]:
    """Проверяет цепочку; возвращает (цела ли, пояснение)."""
    file = work / FILE
    lines = file.read_text(encoding="utf-8").splitlines() if file.is_file() else []
    prev = GENESIS
    for number, line in enumerate((line for line in lines if line.strip()), start=1):
        try:
            entry = json.loads(line)
            stored = (entry["n"], entry["prev"], entry["hash"])
        except (ValueError, KeyError, TypeError):
            return False, f"запись {number}: повреждена, не читается"
        if stored != (number, prev, digest(entry)):
            return False, f"запись {number}: изменена, удалена или переставлена"
        prev = entry["hash"]
    count = len([line for line in lines if line.strip()])
    return True, f"записей: {count}, цепочка цела, последний хеш {prev}"


def summary(entry: dict) -> str:
    """Содержимое записи одной строкой: переводы строк показываются как «⏎»."""
    data = entry["data"]
    if entry["type"] == "command":
        return f"[{data['exit']}] {'⏎'.join(data['command'].splitlines())}"
    if entry["type"] == "note":
        return "⏎".join(data["text"].splitlines())
    text = json.dumps(data, ensure_ascii=False) if data else ""
    return text if len(text) <= SUMMARY_WIDTH else text[:SUMMARY_WIDTH - 1] + "…"


def print_entries(work: Path, last: int) -> None:
    """Печатает журнал; last > 0 — только последние записи."""
    entries = read(work)
    for entry in entries[-last:] if last > 0 else entries:
        print(f"{entry['n']:>4}  {entry['time']}  {entry['type']:<14} {summary(entry)}".rstrip())
