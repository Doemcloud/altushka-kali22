"""Следы у заказчика: учёт, сдача проекта, раздел отчёта."""
import sys

import pytest

from conftest import CHROOT
from test_engagements import env, work  # noqa: F401  (фикстуры)

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
from altushka import cli, engage, journal, report, system, trace  # noqa: E402


def test_collect_pending_settle(work):
    first = trace.add(work, "file", "10.0.0.5", "/tmp/agent.sh")
    journal.append(work, "note", {"text": "между следами"})
    second = trace.add(work, "account", "DC01", "pentest_svc")
    assert (first, second) == (1, 3)
    trace.settle(work, second, "trace-clean", "удалена")
    assert [item.number for item in trace.pending(work)] == [first]
    cleaned = trace.collect(journal.read(work))[1]
    assert (cleaned.state, cleaned.note, cleaned.host, cleaned.what) == ("убрано", "удалена", "DC01", "pentest_svc")
    for number in (second, 2, 99):  # уже убран; не след; нет такой записи
        with pytest.raises(system.AltushkaError, match=f"с номером {number}"):
            trace.settle(work, number, "trace-clean", "")


def test_empty_fields_are_refused(work):
    for host, what in (("", "/tmp/x"), ("10.0.0.5", " ")):
        with pytest.raises(system.AltushkaError, match="где оставлен"):
            trace.add(work, "file", host, what)
    number = trace.add(work, "file", "10.0.0.5", "/tmp/x")
    with pytest.raises(system.AltushkaError, match="почему"):
        trace.settle(work, number, "trace-keep", " ")
    trace.settle(work, number, "trace-clean", "")  # для убранного пояснение не нужно


def test_print_list_exit_code(work, capsys):
    assert trace.print_list(work) == 0
    assert capsys.readouterr().out == "Следов: 0, не убрано: 0\n"
    number = trace.add(work, "config", "fw1", "правило any/any")
    assert trace.print_list(work) == 1
    trace.settle(work, number, "trace-keep", "снимет заказчик")
    assert trace.print_list(work) == 0
    out = capsys.readouterr().out
    assert "не убрано  настройка" in out and "правило any/any (снимет заказчик)" in out


def test_final_close_requires_clean_targets(work, stubs, capsys):
    stubs("fusermount")
    number = trace.add(work, "file", "10.0.0.5", "/tmp/agent.sh")
    with pytest.raises(system.AltushkaError, match="остались следы"):
        engage.close("acme", final=True)
    assert stubs.calls() == [] and journal.read(work)[-1]["type"] == "trace-add"
    assert engage.close("acme") == 0  # обычное закрытие на ночь следы не держат
    trace.settle(work, number, "trace-clean", "")
    assert engage.close("acme", final=True) == 0
    assert journal.read(work)[-1]["data"] == {"final": True}


def test_report_section(work):
    assert trace.PENDING not in "\n".join(report.section_traces([]))
    trace.add(work, "file", "10.0.0.5", "a|b")
    number = trace.add(work, "process", "web1", "nc -l")
    trace.settle(work, number, "trace-keep", "нужен|заказчику")
    text = "\n".join(report.section_traces(journal.read(work)))
    assert "Следов: 2, не убрано: 1." in text
    assert "`a\\|b` | **не убрано** |" in text and "| процесс | `nc -l` | оставлено: нужен\\|заказчику |" in text
    assert "## Следы у заказчика" in report.build(work, journal.now())


def test_cli_trace(work, stubs, monkeypatch, capsys):
    stubs("fusermount")
    monkeypatch.setenv(engage.ENV_NAME, "acme")
    assert cli.main(["trace", "add", "file", "10.0.0.5", "/tmp/my", "file"]) == 0
    assert capsys.readouterr().out == "След отмечен под номером 1\n"
    assert cli.main(["trace", "list"]) == 1
    monkeypatch.delenv(engage.ENV_NAME)
    assert cli.main(["engage", "close", "acme", "--final"]) == 1
    assert "trace clean" in capsys.readouterr().err
    monkeypatch.setenv(engage.ENV_NAME, "acme")
    with pytest.raises(SystemExit):  # причина обязательна
        cli.main(["trace", "keep", "1"])
    assert cli.main(["trace", "clean", "1"]) == 0
    assert capsys.readouterr().out.endswith("След 1: убрано\n")
    assert cli.main(["trace", "clean", "1"]) == 1
    monkeypatch.delenv(engage.ENV_NAME)
    assert cli.main(["engage", "close", "acme", "--final"]) == 0
