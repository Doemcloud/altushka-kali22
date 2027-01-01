"""Окно работ: часы и дни, в которые договор разрешает трогать цели заказчика."""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import journal, system

FILE = "window.txt"
DAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
DAY = 24 * 60
# На столько дней вперёд окна попадают в правила файрвола; дальше цели закрыты, пока не повторить enforce.
HORIZON = 31
HOURS_RE = re.compile(r"(\d{1,2}):(\d{2})-(\d{1,2}):(\d{2})")


@dataclass(frozen=True)
class Window:
    """start и end — минуты от полуночи дня, в который окно открылось; end может зайти на следующий день."""
    start: int
    end: int
    days: tuple[int, ...]

    def __str__(self) -> str:
        end = self.end if self.end <= DAY else self.end - DAY
        hours = f"{self.start // 60:02d}:{self.start % 60:02d}-{end // 60:02d}:{end % 60:02d}"
        return f"{hours} {','.join(DAYS[day] for day in self.days)}"


def parse_days(text: str) -> tuple[int, ...]:
    """Дни вида «пн-пт», «сб,вс», «пт-пн»; номера по возрастанию, понедельник — 0."""
    found = set()
    for part in text.lower().split(","):
        ends = part.split("-")
        if len(ends) > 2 or any(name not in DAYS for name in ends):
            raise system.AltushkaError(f"дни «{text}» непонятны: пн-пт, сб,вс или пн,ср,пт")
        first, last = DAYS.index(ends[0]), DAYS.index(ends[-1])
        found.update((first + shift) % 7 for shift in range((last - first) % 7 + 1))
    return tuple(sorted(found))


def parse(hours: str, days: str = "пн-вс") -> Window:
    match = HOURS_RE.fullmatch(hours)
    numbers = [int(value) for value in match.groups()] if match else []
    if not match or numbers[1] > 59 or numbers[3] > 59:
        raise system.AltushkaError(f"часы «{hours}» непонятны: нужно ЧЧ:ММ-ЧЧ:ММ, например 22:00-06:00")
    start, end = numbers[0] * 60 + numbers[1], numbers[2] * 60 + numbers[3]
    if start >= DAY or end > DAY or start == end:
        raise system.AltushkaError(f"часы «{hours}» непонятны: начало и конец — разное время от 00:00 до 24:00")
    return Window(start, end if end > start else end + DAY, parse_days(days))


def load(work: Path) -> Window | None:
    """Окно проекта; None — работать можно в любое время."""
    file = work / FILE
    if not file.is_file():
        return None
    words = file.read_text(encoding="utf-8").split()
    if len(words) not in (1, 2):
        raise system.AltushkaError(f"файл {FILE} испорчен: задайте окно заново (altushka scope window)")
    return parse(*words)


def save(work: Path, window: Window) -> None:
    (work / FILE).write_text(f"{window}\n", encoding="utf-8")
    journal.append(work, "scope-window", {"window": str(window)})


def clear(work: Path) -> bool:
    """Убирает ограничение по времени; False, если его не было."""
    if not (work / FILE).is_file():
        return False
    (work / FILE).unlink()
    journal.append(work, "scope-window", {"window": None})
    return True


def intervals(window: Window, now: datetime) -> list[tuple[int, int]]:
    """Открытые промежутки от текущего момента на HORIZON дней: секунды эпохи, местное время компьютера."""
    found = []
    midnight = datetime(now.year, now.month, now.day)
    for shift in range(-1, HORIZON):  # вчерашнее окно могло перейти через полночь
        day = midnight + timedelta(days=shift)
        start, end = (int((day + timedelta(minutes=m)).timestamp()) for m in (window.start, window.end))
        if day.weekday() in window.days and end > now.timestamp():
            found.append((start, end))
    return found


def status(window: Window, now: datetime) -> str:
    """«открыто до …» или «закрыто до …» для вывода в терминал."""
    start, end = intervals(window, now)[0]
    opened = start <= now.timestamp()
    moment = datetime.fromtimestamp(end if opened else start)
    return f"{'открыто' if opened else 'закрыто'} до {moment:%d.%m %H:%M}"


def describe(work: Path) -> str:
    """Строка об окне работ для `scope list` и `scope window`."""
    window = load(work)
    return "Окно работ: без ограничений" if window is None else f"Окно работ: {window}, {status(window, datetime.now())}"
