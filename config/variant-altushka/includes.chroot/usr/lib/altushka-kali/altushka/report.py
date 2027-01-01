"""Черновик отчёта по проекту: собирается из журнала, границ работ, записей сеансов и находок."""
import hashlib
from datetime import datetime, timezone
from pathlib import Path

from . import journal, scope, seal, system, trace, window

FOLDER = "reports"
LOOT = "loot"
SESSIONS = "sessions"


def when(stamp: str) -> str:
    """ISO-время журнала в виде «2026-11-17 04:01 UTC»."""
    return datetime.fromisoformat(stamp).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def code(text: str) -> str:
    """Текст как код внутри ячейки таблицы Markdown: переживает обратные кавычки и «|»."""
    text = " ".join(text.splitlines())
    longest = run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}".replace("|", "\\|")


def cell(text: str) -> str:
    """Обычный текст в ячейке таблицы: одна строка, «|» экранирован."""
    return " ".join(str(text).splitlines()).replace("|", "\\|")


def size(count: int) -> str:
    for unit in ("Б", "КБ", "МБ"):
        if count < 1024 or unit == "МБ":
            return f"{count} {unit}" if unit == "Б" else f"{count:.1f} {unit}"
        count /= 1024
    return f"{count:.1f} ГБ"


def sha256(file: Path) -> str:
    digest = hashlib.sha256()
    with open(file, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def section_scope(work: Path, entries: list[dict]) -> list[str]:
    lines = ["## Границы работ", ""]
    targets = scope.load(work)
    hours = window.load(work)
    lines += [f"- {code(target)}" for target in targets] or ["Цели не заданы."]
    if hours:
        lines += ["", f"Окно работ: {hours} (время компьютера инженера)."]
    events = [e for e in entries if e["type"] in ("scope-enforce", "scope-release")]
    if events:
        lines += ["", "Контроль границ:", "", "| Время | Событие | Разрешённые адреса |", "|---|---|---|"]
        for event in events:
            if event["type"] == "scope-release":
                lines.append(f"| {when(event['time'])} | снят | — |")
                continue
            data = event["data"]
            addresses = [t for t in data["targets"] if scope.network(t) is not None]
            for domain, found in data.get("resolved", {}).items():
                addresses.append(f"{domain} → {', '.join(found) if found else 'не разрешился'}")
            lines.append(f"| {when(event['time'])} | включён | {cell('; '.join(addresses))} |")
    else:
        lines += ["", "Контроль границ в этом проекте не включался."]
    return lines + [""]


def section_notes(entries: list[dict]) -> list[str]:
    notes = [e for e in entries if e["type"] == "note"]
    lines = ["## Заметки", ""]
    lines += [f"- **{when(e['time'])}** — {' '.join(e['data']['text'].splitlines())}" for e in notes] or ["Заметок нет."]
    return lines + [""]


def section_commands(entries: list[dict]) -> list[str]:
    commands = [e for e in entries if e["type"] == "command"]
    failed = sum(1 for e in commands if e["data"]["exit"] != 0)
    lines = ["## Хронология команд", ""]
    if not commands:
        return lines + ["Команд в журнале нет.", ""]
    lines += [f"Команд: {len(commands)}, из них завершились с ошибкой: {failed}.", "",
              "| № | Время запуска | Код | Команда |", "|---|---|---|---|"]
    for e in commands:
        data = e["data"]
        lines.append(f"| {e['n']} | {when(data.get('started', e['time']))} | {data['exit']} | {code(data['command'])} |")
    return lines + [""]


def section_sessions(work: Path, entries: list[dict]) -> list[str]:
    sessions: dict[str, dict] = {}
    for e in entries:
        if e["type"] in ("session-start", "session-end"):
            sessions.setdefault(e["data"]["recording"], {})[e["type"]] = e
    lines = ["## Записи сеансов", ""]
    if not sessions:
        return lines + ["Сеансов оболочки проекта не было.", ""]
    lines += ["| Файл | Начало | Конец | Проверка SHA-256 |", "|---|---|---|---|"]
    for name, pair in sessions.items():
        start, end = pair.get("session-start"), pair.get("session-end")
        file = work / SESSIONS / name
        expected = end["data"].get("sha256") if end else None
        if not file.is_file():
            status = "файла нет"
        elif end is None:
            status = "сеанс не завершён"
        elif expected is None:
            status = "сумма не записана"
        else:
            status = "совпадает" if sha256(file) == expected else "**файл изменён после сеанса**"
        lines.append(f"| {code(name)} | {when(start['time']) if start else '—'} | "
                     f"{when(end['time']) if end else '—'} | {status} |")
    return lines + [""]


def section_loot(work: Path) -> list[str]:
    folder = work / LOOT
    files = sorted(f for f in folder.rglob("*") if f.is_file()) if folder.is_dir() else []
    lines = ["## Находки (loot/)", ""]
    if not files:
        return lines + ["Каталог пуст.", ""]
    lines += ["| Файл | Размер | SHA-256 |", "|---|---|---|"]
    for file in files:
        lines.append(f"| {code(str(file.relative_to(folder)))} | {size(file.stat().st_size)} | {code(sha256(file))} |")
    return lines + [""]


def section_traces(entries: list[dict]) -> list[str]:
    traces = trace.collect(entries)
    lines = ["## Следы у заказчика", ""]
    if not traces:
        return lines + ["Не отмечались.", ""]
    left = sum(item.state == trace.PENDING for item in traces)
    lines += [f"Следов: {len(traces)}, не убрано: {left}.", "", "| № | Когда | Узел | Вид | Что | Состояние |",
              "|---|---|---|---|---|---|"]
    for item in traces:
        state = f"**{item.state}**" if item.state == trace.PENDING else item.state
        state += f": {cell(item.note)}" if item.note else ""
        lines.append(f"| {item.number} | {when(item.time)} | {code(item.host)} | {trace.KINDS[item.kind]} | "
                     f"{code(item.what)} | {state} |")
    return lines + [""]


def build(work: Path, generated: str) -> str:
    """Текст черновика в Markdown. Нарушенный журнал — повод разбираться, а не строить по нему отчёт."""
    intact, message = journal.verify(work)
    if not intact:
        raise system.AltushkaError(f"журнал нарушен ({message}); отчёт не составлен")
    seals = seal.check(work)
    broken = [text for ok, text in seals if not ok]
    if broken:
        raise system.AltushkaError(f"{broken[0]}; отчёт не составлен")
    entries = journal.read(work)
    period = f"{when(entries[0]['time'])} — {when(entries[-1]['time'])}" if entries else "журнал пуст"
    lines = [
        f"# Отчёт по проекту «{work.name}» — черновик", "",
        f"- **Составлен:** {when(generated)}",
        f"- **Период по журналу:** {period}",
        f"- **Система:** Altushka-kali {system.version()}", "",
        "> Черновик собран автоматически из журнала проекта. Перед отправкой заказчику проверьте его и",
        "> допишите выводы. Команды приведены как есть: если в командной строке набирались пароли,",
        "> они есть и здесь.", "",
    ]
    lines += section_scope(work, entries) + section_notes(entries) + section_commands(entries)
    lines += section_traces(entries) + section_sessions(work, entries) + section_loot(work)
    lines += ["## Целостность журнала", "", message + ".", "",
              *([f"- {text}" for _, text in seals] + [""] if seals else []),
              "Совпадение последнего хеша с ранее переданным заказчику подтверждает, что журнал до этой",
              "точки не переписывали. Проверка: `altushka journal verify`.", ""]
    return "\n".join(lines)


def create(work: Path) -> Path:
    """Сохраняет черновик в reports/ проекта и отмечает это в журнале."""
    generated = journal.now()
    text = build(work, generated)
    stamp = datetime.fromisoformat(generated).astimezone(timezone.utc).strftime("%Y%m%d-%H%M%S")
    folder = work / FOLDER
    folder.mkdir(exist_ok=True)
    target = folder / f"report-{stamp}.md"
    target.write_text(text, encoding="utf-8")
    journal.append(work, "report", {"file": f"{FOLDER}/{target.name}", "sha256": sha256(target)})
    return target
