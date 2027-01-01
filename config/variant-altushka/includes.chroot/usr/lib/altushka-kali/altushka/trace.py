"""Следы у заказчика: что оставлено на его системах и что из этого уже убрано. Хранится в журнале проекта."""
from dataclasses import dataclass
from pathlib import Path

from . import journal, system

KINDS = {"file": "файл", "account": "учётная запись", "config": "настройка", "process": "процесс", "other": "другое"}
STATES = {"trace-clean": "убрано", "trace-keep": "оставлено"}
PENDING = "не убрано"


@dataclass(frozen=True)
class Trace:
    """number — номер записи журнала, в которой след отмечен."""
    number: int
    time: str
    kind: str
    host: str
    what: str
    state: str = PENDING
    note: str = ""


def collect(entries: list[dict]) -> list[Trace]:
    """Следы с последним состоянием, по порядку появления."""
    found = {}
    for entry in entries:
        data = entry["data"]
        if entry["type"] == "trace-add":
            found[entry["n"]] = Trace(entry["n"], entry["time"], data["kind"], data["host"], data["what"])
        elif entry["type"] in STATES:
            old = found[data["trace"]]
            found[old.number] = Trace(old.number, old.time, old.kind, old.host, old.what,
                                      STATES[entry["type"]], data["note"])
    return list(found.values())


def pending(work: Path) -> list[Trace]:
    return [trace for trace in collect(journal.read(work)) if trace.state == PENDING]


def add(work: Path, kind: str, host: str, what: str) -> int:
    """Отмечает след; возвращает его номер."""
    if not host.strip() or not what.strip():
        raise system.AltushkaError("укажите, где оставлен след и что это")
    return journal.append(work, "trace-add", {"kind": kind, "host": host, "what": what})["n"]


def settle(work: Path, number: int, entry_type: str, note: str) -> None:
    """Меняет состояние следа: trace-clean — убран, trace-keep — оставлен по договорённости."""
    if number not in {trace.number for trace in pending(work)}:
        raise system.AltushkaError(f"нет неубранного следа с номером {number}: altushka trace list")
    if entry_type == "trace-keep" and not note.strip():
        raise system.AltushkaError("укажите, почему след остаётся у заказчика")
    journal.append(work, entry_type, {"trace": number, "note": note})


def print_list(work: Path) -> int:
    """Печатает следы; код 0 — всё убрано или согласовано, 1 — есть неубранные."""
    traces = collect(journal.read(work))
    for trace in traces:
        note = f" ({trace.note})" if trace.note else ""
        print(f"{trace.number:>4}  {trace.state:<10} {KINDS[trace.kind]:<15} {trace.host}  {trace.what}{note}")
    left = sum(trace.state == PENDING for trace in traces)
    print(f"Следов: {len(traces)}, не убрано: {left}")
    return 1 if left else 0
