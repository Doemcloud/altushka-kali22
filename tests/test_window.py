"""Окно работ: разбор часов и дней, промежутки, правила файрвола."""
import json
import os
import shutil
import sys
import time
from datetime import datetime

import pytest

from conftest import CHROOT, in_netns
from test_engagements import env, nft_stub, work  # noqa: F401  (фикстуры)

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
from altushka import cli, engage, journal, report, scope, system, window  # noqa: E402

FRIDAY = datetime(2027, 1, 1, 12, 0)


@pytest.fixture
def novosibirsk(monkeypatch):
    monkeypatch.setenv("TZ", "Asia/Novosibirsk")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


@pytest.mark.parametrize("text,expected", [
    ("пн-пт", (0, 1, 2, 3, 4)), ("сб,вс", (5, 6)), ("пт-пн", (0, 4, 5, 6)), ("СР", (2,)), ("пн-вс", tuple(range(7))),
])
def test_parse_days(text, expected):
    assert window.parse_days(text) == expected


@pytest.mark.parametrize("bad", ["", "mon", "пн-ср-пт", "пн,,вт", "пн-"])
def test_parse_days_rejects(bad):
    with pytest.raises(system.AltushkaError, match="непонятны"):
        window.parse_days(bad)


def test_parse_and_str_roundtrip():
    night = window.parse("22:00-6:00", "пн-пт")
    assert (night.start, night.end) == (22 * 60, 30 * 60)
    assert str(night) == "22:00-06:00 пн,вт,ср,чт,пт"
    for hours in ("22:00-06:00", "09:00-18:30", "00:00-24:00", "18:00-24:00", "18:00-00:00"):
        parsed = window.parse(hours, "сб")
        assert window.parse(*str(parsed).split()) == parsed


@pytest.mark.parametrize("bad", ["22-06", "25:00-06:00", "24:00-06:00", "10:60-11:00", "10:00-24:30", "10:00-10:00", "завтра"])
def test_parse_rejects(bad):
    with pytest.raises(system.AltushkaError, match="непонятны"):
        window.parse(bad)


def test_intervals_and_status(novosibirsk):
    hours = window.parse("22:00-06:00", "пт")
    first = window.intervals(hours, FRIDAY)[0]
    assert first == (int(datetime(2027, 1, 1, 22).timestamp()), int(datetime(2027, 1, 2, 6).timestamp()))
    assert window.status(hours, FRIDAY) == "закрыто до 01.01 22:00"
    after_midnight = datetime(2027, 1, 2, 3)  # суббота, но окно открылось в пятницу
    assert window.status(hours, after_midnight) == "открыто до 02.01 06:00"
    assert window.status(hours, datetime(2027, 1, 2, 6)) == "закрыто до 08.01 22:00"
    assert len(window.intervals(window.parse("10:00-11:00"), FRIDAY)) == window.HORIZON - 1


def test_intervals_survive_clock_change(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    try:
        (start, end), *_ = window.intervals(window.parse("22:00-06:00", "сб"), datetime(2027, 3, 27, 12))
        assert end - start == 7 * 3600  # ночь перевода часов на летнее время на час короче
    finally:
        monkeypatch.undo()
        time.tzset()


def test_save_load_clear_describe(work):
    assert window.load(work) is None and window.clear(work) is False
    assert window.describe(work) == "Окно работ: без ограничений"
    hours = window.parse("22:00-06:00", "пн-пт")
    window.save(work, hours)
    assert window.load(work) == hours
    assert window.describe(work).startswith("Окно работ: 22:00-06:00 пн,вт,ср,чт,пт, ")
    (work / window.FILE).write_text("22:00-06:00 пн пт\n")
    with pytest.raises(system.AltushkaError, match="испорчен"):
        window.load(work)
    assert window.clear(work) is True
    assert [e["data"] for e in journal.read(work)] == [{"window": str(hours)}, {"window": None}]


def test_enforce_adds_window_to_rules_journal_and_report(work, stubs, capsys):
    nft_stub(stubs)
    scope.add(work, "10.0.0.0/24")
    window.save(work, window.parse("00:00-24:00"))
    scope.marker().parent.joinpath("altushka-vpn.json").write_text(json.dumps({"servers": ["198.51.100.7"], "lan": False}))
    assert scope.enforce(work) == 0
    rules = (stubs.bindir / "sudo.stdin").read_text()
    assert "jump window" in rules and rules.index("jump window") < rules.index("ct state established")
    assert "set window4 { type ipv4_addr; flags interval; auto-merge; elements = { 10.0.0.0/24 } }" in rules  # без сервера VPN
    assert journal.read(work)[-1]["data"]["window"] == "00:00-24:00 пн,вт,ср,чт,пт,сб,вс"
    assert "открыто до" in capsys.readouterr().out
    assert "Окно работ: 00:00-24:00" in report.build(work, journal.now())


def test_cli_window(work, stubs, monkeypatch, capsys):
    monkeypatch.setenv(engage.ENV_NAME, "acme")
    assert cli.main(["scope", "window"]) == 0
    assert capsys.readouterr().out == "Окно работ: без ограничений\n"
    scope.marker().write_text(f"{work}\n")
    assert cli.main(["scope", "window", "22:00-06:00", "пн-пт"]) == 0
    out = capsys.readouterr().out
    assert "Окно работ: 22:00-06:00" in out and "altushka scope enforce" in out
    assert cli.main(["scope", "window", "off"]) == 0
    assert "без ограничений" in capsys.readouterr().out
    assert cli.main(["scope", "window", "полночь"]) == 1


PROBE = """
import socket, time
for ip in ("10.9.0.5", "10.9.0.6"):
    s = socket.socket(); s.settimeout(1); t = time.time()
    try:
        s.connect((ip, 80)); kind = "passed"
    except TimeoutError:
        kind = "passed"
    except OSError:
        kind = "rejected"
    print(ip, kind)
"""


@pytest.mark.skipif(shutil.which("ip") is None, reason="нет iproute2")
@pytest.mark.parametrize("shift,expected", [(-60, "passed"), (3600, "rejected"), (-7200, "rejected")])
def test_kernel_closes_targets_outside_window(tmp_path, shift, expected):
    """Настоящие пакеты: к цели из границ они уходят только внутри промежутка."""
    probe = tmp_path / "probe.py"
    probe.write_text(PROBE)
    os.chmod(tmp_path, 0o755)
    start = int(time.time()) + shift
    limit = scope.window_chain(["10.9.0.5", "2001:db8::/32"], [(start, start + 3600)])
    script = ("ip link set lo up; ip link add d0 type bridge; ip addr add 10.9.0.1/24 dev d0; ip link set d0 up; "
              "ip neigh add 10.9.0.5 lladdr 02:00:00:00:00:05 dev d0; ip neigh add 10.9.0.6 lladdr 02:00:00:00:00:06 dev d0; "
              f"nft -f -; {sys.executable} {probe}")
    result = in_netns(script, scope.ruleset(["10.9.0.5"], [], limit))
    if result is None:
        pytest.skip("нет nft, unshare или прав на сетевое пространство имён")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [f"10.9.0.5 {expected}", "10.9.0.6 rejected"]


ESTABLISHED = """
import socket, time
server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); server.bind(("10.9.0.1", 0))
deadline = time.time() + 6
results = []
while time.time() < deadline:
    try:
        server.sendto(b"x", ("10.9.0.5", 9)); results.append("passed")
    except OSError:
        results.append("rejected")
    time.sleep(0.5)
print(results[0], results[-1])
"""


@pytest.mark.skipif(shutil.which("ip") is None, reason="нет iproute2")
def test_kernel_window_closes_by_itself(tmp_path):
    """Окно закончилось во время работы — пакеты перестают уходить без участия программы."""
    probe = tmp_path / "probe.py"
    probe.write_text(ESTABLISHED)
    os.chmod(tmp_path, 0o755)
    now = int(time.time())
    script = ("ip link set lo up; ip link add d0 type bridge; ip addr add 10.9.0.1/24 dev d0; ip link set d0 up; "
              f"ip neigh add 10.9.0.5 lladdr 02:00:00:00:00:05 dev d0; nft -f -; {sys.executable} {probe}")
    result = in_netns(script, scope.ruleset(["10.9.0.5"], [], scope.window_chain(["10.9.0.5"], [(now - 60, now + 3)])))
    if result is None:
        pytest.skip("нет nft, unshare или прав на сетевое пространство имён")
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["passed", "rejected"]
