"""Черновик отчёта по проекту."""
import hashlib
import itertools
import os
import sys

import pytest

from conftest import CHROOT

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
from altushka import cli, engage, journal, report, scope, system  # noqa: E402


@pytest.fixture
def work(tmp_path, monkeypatch):
    """Открытый проект acme с часами, которые идут по минуте на запись."""
    home = tmp_path / "home"
    path = home / "engagements/acme"
    path.mkdir(parents=True)
    (home / ".local/share/altushka-kali/engagements/acme").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.delenv(engage.ENV_NAME, raising=False)
    monkeypatch.setattr(os.path, "ismount", lambda p: str(p) == str(path))
    monkeypatch.setattr(system, "ROOT", tmp_path / "root")
    clock = (f"2026-11-17T04:{minute:02d}:00+00:00" for minute in itertools.count(1))
    monkeypatch.setattr(journal, "now", lambda: next(clock))
    return path


# ---------- помощники ----------

@pytest.mark.parametrize("stamp,expected", [
    ("2026-11-17T04:01:00+00:00", "2026-11-17 04:01 UTC"),
    ("2026-11-17T11:30:00+07:00", "2026-11-17 04:30 UTC"),
])
def test_when(stamp, expected):
    assert report.when(stamp) == expected


@pytest.mark.parametrize("text,expected", [
    ("nmap -sV 10.0.0.5", "`nmap -sV 10.0.0.5`"),
    ("grep a | wc -l", "`grep a \\| wc -l`"),
    ("echo `id`", "`` echo `id` ``"),
    ("a ``b`` c", "```a ``b`` c```"),
    ("line1\nline2", "`line1 line2`"),
])
def test_code(text, expected):
    assert report.code(text) == expected


def test_cell():
    assert report.cell("a | b\nc") == "a \\| b c"


@pytest.mark.parametrize("count,expected", [(0, "0 Б"), (1023, "1023 Б"), (1536, "1.5 КБ"),
                                            (5 * 1024 * 1024, "5.0 МБ"), (3 * 1024 ** 3, "3072.0 МБ")])
def test_size(count, expected):
    assert report.size(count) == expected


def test_sha256(tmp_path):
    file = tmp_path / "f"
    file.write_bytes(b"x" * 3_000_000)
    assert report.sha256(file) == hashlib.sha256(b"x" * 3_000_000).hexdigest()


# ---------- разделы ----------

def test_multiline_note_stays_one_list_item(work):
    journal.append(work, "note", {"text": "первая\n## не заголовок"})
    assert "— первая ## не заголовок" in report.section_notes(journal.read(work))[2]


def test_section_scope_lists_targets_and_events(work):
    scope.add(work, "10.10.20.0/24")
    scope.add(work, "portal.acme.example")
    scope.add(work, "gone.acme.example")
    journal.append(work, "scope-enforce", {"targets": scope.load(work), "dns": [],
                                           "resolved": {"portal.acme.example": ["203.0.113.40"], "gone.acme.example": []}})
    journal.append(work, "scope-release", {})
    lines = report.section_scope(work, journal.read(work))
    assert "- `10.10.20.0/24`" in lines and "- `portal.acme.example`" in lines
    assert ("| 2026-11-17 04:04 UTC | включён | 10.10.20.0/24; portal.acme.example → 203.0.113.40; "
            "gone.acme.example → не разрешился |") in lines
    assert "| 2026-11-17 04:05 UTC | снят | — |" in lines


def test_section_scope_empty(work):
    lines = report.section_scope(work, [])
    assert "Цели не заданы." in lines and "Контроль границ в этом проекте не включался." in lines


def test_section_notes(work):
    assert "Заметок нет." in report.section_notes([])
    journal.append(work, "note", {"text": "открыт SSH"})
    assert "- **2026-11-17 04:01 UTC** — открыт SSH" in report.section_notes(journal.read(work))


def test_section_commands(work):
    assert "Команд в журнале нет." in report.section_commands([])
    journal.add_command(work, "nmap -sV 10.0.0.5", 0, 1794888000)
    journal.add_command(work, "cat a | grep b", 1, None)
    lines = report.section_commands(journal.read(work))
    assert "Команд: 2, из них завершились с ошибкой: 1." in lines
    assert "| 1 | 2026-11-17 04:00 UTC | 0 | `nmap -sV 10.0.0.5` |" in lines
    assert "| 2 | 2026-11-17 04:02 UTC | 1 | `cat a \\| grep b` |" in lines  # без started — время записи


def test_section_sessions_statuses(work):
    sessions = work / "sessions"
    sessions.mkdir()
    for name, content in (("ok.log", b"ok"), ("edited.log", b"orig"), ("open.log", b"x"), ("nosum.log", b"y")):
        (sessions / name).write_bytes(content)
    for name in ("ok.log", "edited.log", "open.log", "nosum.log", "missing.log"):
        journal.append(work, "session-start", {"recording": name})
    for name in ("ok.log", "edited.log", "missing.log"):
        digest = hashlib.sha256((sessions / name).read_bytes()).hexdigest() if (sessions / name).exists() else "0"
        journal.append(work, "session-end", {"recording": name, "exit": 0, "sha256": digest})
    journal.append(work, "session-end", {"recording": "nosum.log", "exit": 0})
    (sessions / "edited.log").write_bytes(b"changed")
    text = "\n".join(report.section_sessions(work, journal.read(work)))
    assert "| `ok.log` | 2026-11-17 04:01 UTC | 2026-11-17 04:06 UTC | совпадает |" in text
    assert "`edited.log`" in text and "**файл изменён после сеанса**" in text
    assert "| `open.log` | 2026-11-17 04:03 UTC | — | сеанс не завершён |" in text
    assert "`nosum.log`" in text and "сумма не записана" in text
    assert "`missing.log`" in text and "файла нет" in text


def test_section_sessions_empty(work):
    assert "Сеансов оболочки проекта не было." in report.section_sessions(work, [])


def test_section_loot(work):
    assert "Каталог пуст." in report.section_loot(work)
    (work / "loot/web").mkdir(parents=True)
    (work / "loot/web/dump.sql").write_bytes(b"a" * 2048)
    (work / "loot/hashes.txt").write_bytes(b"")
    lines = report.section_loot(work)
    assert lines.index(f"| `hashes.txt` | 0 Б | `{hashlib.sha256(b'').hexdigest()}` |") < len(lines)
    assert f"| `web/dump.sql` | 2.0 КБ | `{hashlib.sha256(b'a' * 2048).hexdigest()}` |" in lines


# ---------- отчёт целиком ----------

def test_build_full_report(work):
    scope.add(work, "10.10.20.0/24")
    journal.add_command(work, "nmap -sV 10.10.20.15", 0, None)
    journal.append(work, "note", {"text": "слабый пароль SSH"})
    text = report.build(work, "2026-11-17T05:00:00+00:00")
    assert text.startswith("# Отчёт по проекту «acme» — черновик\n")
    assert "- **Составлен:** 2026-11-17 05:00 UTC" in text
    assert "- **Период по журналу:** 2026-11-17 04:01 UTC — 2026-11-17 04:03 UTC" in text
    assert "- **Система:** Altushka-kali unknown" in text
    order = ["## Границы работ", "## Заметки", "## Хронология команд", "## Записи сеансов",
             "## Находки (loot/)", "## Целостность журнала"]
    assert [text.index(h) for h in order] == sorted(text.index(h) for h in order)
    assert "записей: 3, цепочка цела" in text


def test_build_empty_journal(work):
    assert "- **Период по журналу:** журнал пуст" in report.build(work, "2026-11-17T05:00:00+00:00")


def test_build_refuses_broken_journal(work):
    journal.append(work, "note", {"text": "a"})
    journal.append(work, "note", {"text": "b"})
    file = work / journal.FILE
    file.write_text(file.read_text(encoding="utf-8").replace('"a"', '"z"'), encoding="utf-8")
    with pytest.raises(system.AltushkaError, match="журнал нарушен .*запись 1.*отчёт не составлен"):
        report.build(work, "2026-11-17T05:00:00+00:00")


def test_create_saves_file_and_records_it(work):
    journal.append(work, "note", {"text": "старт"})
    target = report.create(work)
    assert target == work / "reports/report-20261117-040200.md"
    entry = journal.read(work)[-1]
    assert entry["type"] == "report"
    assert entry["data"] == {"file": "reports/report-20261117-040200.md",
                             "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}
    assert journal.verify(work)[0]
    assert report.create(work) != target  # второй черновик не затирает первый


# ---------- CLI ----------

def test_cli_report(work, capsys):
    journal.append(work, "note", {"text": "старт"})
    assert cli.main(["report", "-e", "acme"]) == 0
    assert capsys.readouterr().out.startswith(f"Черновик отчёта: {work}/reports/report-")
    count = len(journal.read(work))
    assert cli.main(["report", "-e", "acme", "--stdout"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Отчёт по проекту «acme»") and out.endswith("\n")
    assert len(journal.read(work)) == count  # печать не пишет в журнал


def test_cli_report_errors(work, capsys):
    assert cli.main(["report"]) == 1
    assert "проект не выбран" in capsys.readouterr().err
    (work / journal.FILE).write_text("мусор\n", encoding="utf-8")
    assert cli.main(["report", "-e", "acme"]) == 1
    assert "журнал нарушен" in capsys.readouterr().err


@pytest.mark.parametrize("raw", ["grep a | wc -l", "echo `id`", "a ``b`` c", "x|y`z", "`start", "plain"])
def test_code_renders_exactly_in_markdown_table(raw):
    markdown_it = pytest.importorskip("markdown_it")
    import html
    import re
    table = f"| n | cmd |\n|---|---|\n| 1 | {report.code(raw)} |\n"
    cells = re.findall(r"<td>(.*?)</td>", markdown_it.MarkdownIt("commonmark").enable("table").render(table))
    assert len(cells) == 2
    assert html.unescape(re.sub(r"</?code>", "", cells[1])) == raw
