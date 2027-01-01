"""Проекты заказчиков: журнал, границы работ, хранилища, команды CLI."""
import concurrent.futures
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import CHROOT, in_netns

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
from altushka import cli, engage, journal, scope, system  # noqa: E402

ZSHRC = CHROOT / "usr/share/altushka-kali/zdotdir/.zshrc"


@pytest.fixture
def env(tmp_path, monkeypatch, stubs):
    """Поддельные домашний каталог, корень системы и набор «смонтированных» каталогов."""
    home = tmp_path / "home"
    runtime = tmp_path / "run"
    runtime.mkdir()
    mounted = set()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("PATH", stubs.path)
    monkeypatch.delenv(engage.ENV_NAME, raising=False)
    monkeypatch.setattr(system, "ROOT", tmp_path / "root")
    monkeypatch.setattr(os.path, "ismount", lambda path: str(path) in mounted)
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(journal, "now", lambda: "2026-11-17T04:00:00+00:00")
    return mounted


@pytest.fixture
def work(env):
    """Открытый проект acme."""
    engage.vault("acme").mkdir(parents=True)
    path = engage.mountpoint("acme")
    path.mkdir(parents=True)
    env.add(str(path))
    return path


# ---------- system ----------

def test_run_passes_stdin_env_and_cwd(env, tmp_path):
    out = tmp_path / "out"
    code = system.run(["sh", "-c", f'cat > {out}; echo "$X $PWD" >> {out}'], stdin_text="hello\n",
                      env={"X": "42", "PATH": os.environ["PATH"]}, cwd=tmp_path)
    assert code == 0
    assert out.read_text() == f"hello\n42 {tmp_path}\n"


def test_privileged_adds_sudo_only_for_non_root(env, monkeypatch):
    assert system.privileged(["nft", "-f", "-"]) == ["sudo", "nft", "-f", "-"]
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert system.privileged(["nft"]) == ["nft"]


# ---------- journal ----------

def test_now_is_utc_iso(monkeypatch):
    monkeypatch.undo()
    assert journal.now().endswith("+00:00") and "T" in journal.now()


def test_append_builds_hash_chain(work):
    first = journal.append(work, "note", {"text": "старт"})
    second = journal.append(work, "note", {"text": "дальше"})
    assert (first["n"], first["prev"]) == (1, journal.GENESIS)
    assert (second["n"], second["prev"]) == (2, first["hash"])
    assert second["hash"] == journal.digest(second) != first["hash"]
    assert journal.read(work) == [first, second]


def test_digest_ignores_hash_field_and_depends_on_content():
    entry = {"n": 1, "time": "t", "type": "note", "data": {"text": "a"}, "prev": journal.GENESIS}
    assert journal.digest(entry) == journal.digest({**entry, "hash": "x"})
    assert journal.digest(entry) != journal.digest({**entry, "data": {"text": "b"}})


def test_read_without_file(work):
    assert journal.read(work) == []


def test_add_command_records_exit_and_start(work):
    entry = journal.add_command(work, "nmap -sV 10.0.0.5", 1, 1794888000)
    assert entry["data"] == {"command": "nmap -sV 10.0.0.5", "exit": 1, "started": "2026-11-17T04:00:00+00:00"}
    assert "started" not in journal.add_command(work, "ls", 0, None)["data"]


def test_verify_intact_and_empty(work):
    assert journal.verify(work) == (True, f"записей: 0, цепочка цела, последний хеш {journal.GENESIS}")
    last = [journal.append(work, "note", {"text": str(i)}) for i in range(3)][-1]
    assert journal.verify(work) == (True, f"записей: 3, цепочка цела, последний хеш {last['hash']}")


def rewrite(work, change):
    file = work / journal.FILE
    lines = file.read_text(encoding="utf-8").splitlines()
    file.write_text("\n".join(change(lines)) + "\n", encoding="utf-8")


def test_verify_detects_edit_deletion_and_garbage(work):
    for i in range(3):
        journal.append(work, "note", {"text": f"запись {i}"})
    original = (work / journal.FILE).read_text(encoding="utf-8")

    rewrite(work, lambda lines: [lines[0], lines[1].replace("запись 1", "запись X"), lines[2]])
    assert journal.verify(work) == (False, "запись 2: изменена, удалена или переставлена")

    (work / journal.FILE).write_text(original, encoding="utf-8")
    rewrite(work, lambda lines: [lines[0], lines[2]])
    assert journal.verify(work)[0] is False

    (work / journal.FILE).write_text(original, encoding="utf-8")
    rewrite(work, lambda lines: [lines[0], "не json", lines[2]])
    assert journal.verify(work) == (False, "запись 2: повреждена, не читается")


def test_summary_and_print_entries(work, capsys):
    journal.add_command(work, "whoami", 0, None)
    journal.append(work, "note", {"text": "нашёл панель"})
    journal.append(work, "open", {})
    journal.append(work, "scope-add", {"target": "10.0.0.5"})
    journal.print_entries(work, 0)
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "   1  2026-11-17T04:00:00+00:00  command        [0] whoami"
    assert lines[1].endswith("note           нашёл панель")
    assert lines[2].endswith("open")
    assert lines[3].endswith('{"target": "10.0.0.5"}')
    journal.print_entries(work, 1)
    assert capsys.readouterr().out.count("\n") == 1


def test_summary_truncates_long_service_entries():
    entry = {"type": "scope-enforce", "data": {"targets": ["10.0.0.%d" % i for i in range(40)]}}
    text = journal.summary(entry)
    assert len(text) == journal.SUMMARY_WIDTH and text.endswith("…")
    long_command = {"type": "command", "data": {"command": "x" * 200, "exit": 0}}
    assert journal.summary(long_command) == "[0] " + "x" * 200  # команды не обрезаются


# ---------- scope: список целей ----------

def test_network():
    assert str(scope.network("10.0.0.7/24")) == "10.0.0.0/24"
    assert scope.network("example.com") is None


@pytest.mark.parametrize("raw,expected", [
    (" 10.0.0.5 ", "10.0.0.5"), ("10.0.0.7/24", "10.0.0.0/24"), ("10.0.0.5/32", "10.0.0.5"),
    ("2001:DB8::1", "2001:db8::1"), ("App.Example.COM", "app.example.com"),
])
def test_normalize(raw, expected):
    assert scope.normalize(raw) == expected


@pytest.mark.parametrize("bad", ["*.example.com", "localhost", "http://example.com", "10.0.0.300", "exa mple.com", ""])
def test_normalize_rejects(bad):
    with pytest.raises(system.AltushkaError):
        scope.normalize(bad)


def test_add_load_remove_keep_comments(work):
    (work / scope.FILE).write_text(scope.HEADER + "10.0.0.0/24  # офисная сеть\n", encoding="utf-8")
    assert scope.add(work, "App.example.com") is True
    assert scope.add(work, "app.example.com") is False
    assert scope.load(work) == ["10.0.0.0/24", "app.example.com"]
    assert scope.remove(work, "10.0.0.0/24") is True
    assert scope.remove(work, "10.0.0.0/24") is False
    assert (work / scope.FILE).read_text(encoding="utf-8") == scope.HEADER + "app.example.com\n"
    assert [e["type"] for e in journal.read(work)] == ["scope-add", "scope-remove"]


def test_add_creates_file_with_header_and_load_without_file(work):
    assert scope.load(work) == []
    scope.add(work, "10.0.0.5")
    assert (work / scope.FILE).read_text(encoding="utf-8") == scope.HEADER + "10.0.0.5\n"


def test_contains(work):
    for target in ("10.0.0.0/24", "192.168.1.10", "2001:db8::/32", "app.example.com"):
        scope.add(work, target)
    assert scope.contains(work, "10.0.0.77") and scope.contains(work, "10.0.0.128/25")
    assert scope.contains(work, "192.168.1.10") and scope.contains(work, "2001:db8::5")
    assert scope.contains(work, "APP.example.com")
    assert not scope.contains(work, "10.0.1.1") and not scope.contains(work, "10.0.0.0/16")
    assert not scope.contains(work, "192.168.1.11") and not scope.contains(work, "api.example.com")


# ---------- scope: файрвол ----------

def test_resolve(monkeypatch):
    answers = [(socket.AF_INET, 0, 0, "", ("93.184.216.34", 0)), (socket.AF_INET6, 0, 0, "", ("2606:2800::1", 0, 0, 0)),
               (socket.AF_INET, 0, 0, "", ("93.184.216.34", 0))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: answers)
    assert scope.resolve("example.com") == ["2606:2800::1", "93.184.216.34"]

    def fail(*a, **k):
        raise socket.gaierror("no such host")
    monkeypatch.setattr(socket, "getaddrinfo", fail)
    assert scope.resolve("nope.example.com") == []


def test_nameservers_skip_loopback_and_duplicates(env):
    root = system.ROOT
    (root / "etc").mkdir(parents=True)
    (root / "etc/resolv.conf").write_text("# dns\nnameserver 127.0.0.53\nnameserver 192.168.1.1\nsearch lan\n")
    (root / "run/systemd/resolve").mkdir(parents=True)
    (root / "run/systemd/resolve/resolv.conf").write_text("nameserver 192.168.1.1\nnameserver fe80::1%eth0\n")
    assert scope.nameservers() == ["192.168.1.1", "fe80::1"]


def test_nameservers_without_files(env):
    assert scope.nameservers() == []


def test_nft_set():
    items = ["10.0.0.0/24", "2001:db8::1", "1.2.3.4"]
    assert scope.nft_set("a4", 4, items) == (
        "    set a4 { type ipv4_addr; flags interval; auto-merge; elements = { 10.0.0.0/24, 1.2.3.4 } }\n")
    assert "elements = { 2001:db8::1 }" in scope.nft_set("a6", 6, items)
    assert scope.nft_set("a6", 6, ["1.2.3.4"]) == "    set a6 { type ipv6_addr; flags interval; auto-merge; }\n"


def test_ruleset_structure():
    text = scope.ruleset(["10.0.0.0/24", "2001:db8::1"], ["192.168.1.1"])
    assert text.startswith("table inet altushka_scope\ndelete table inet altushka_scope\ntable inet altushka_scope {")
    assert "policy drop;" in text and 'oifname "lo" accept' in text
    assert "ip daddr @allowed4 accept" in text and "ip6 daddr @allowed6 accept" in text
    assert "set dns4 { type ipv4_addr; flags interval; auto-merge; elements = { 192.168.1.1 } }" in text
    assert text.index("@allowed4 accept") < text.index("reject with")


def nft_check_command():
    if shutil.which("nft") is None:
        return None
    return ["nft", "-c", "-f", "-"] if os.geteuid() == 0 else ["sudo", "-n", "nft", "-c", "-f", "-"]


@pytest.mark.parametrize("allowed,dns", [
    (["10.0.0.0/24", "10.0.0.5", "2001:db8::/32"], ["192.168.1.1", "fe80::1"]),
    (["192.0.2.7"], []),
])
def test_ruleset_is_valid_nftables(allowed, dns):
    command = nft_check_command()
    if command is None:
        pytest.skip("nft не установлен")
    result = subprocess.run(command, input=scope.ruleset(allowed, dns), capture_output=True, text=True)
    if result.returncode != 0 and ("sudo" in result.stderr or "not permitted" in result.stderr):
        pytest.skip(f"нет прав для nft: {result.stderr.strip()}")
    assert result.returncode == 0, result.stderr


def test_ruleset_loads_reloads_and_deletes_in_kernel():
    script = ("cat > /tmp/altushka-test.nft; nft -f /tmp/altushka-test.nft; nft -f /tmp/altushka-test.nft; "
              "nft list table inet altushka_scope; nft delete table inet altushka_scope; "
              "! nft list table inet altushka_scope 2>/dev/null")
    result = in_netns(script, scope.ruleset(["10.9.0.5", "2001:db8::/32"], ["192.168.1.1"]))
    if result is None:
        pytest.skip("нет nft, unshare или прав на сетевое пространство имён")
    assert result.returncode == 0, result.stderr
    assert "elements = { 10.9.0.5 }" in result.stdout and "policy drop" in result.stdout


TRAFFIC_PROBE = """
import socket, time
for ip in ("10.9.0.5", "10.9.0.6", "127.0.0.1"):
    s = socket.socket(); s.settimeout(1.5); t = time.time()
    try:
        s.connect((ip, 80)); kind = "connected"
    except Exception as error:
        kind = type(error).__name__
    print(ip, kind, "fast" if time.time() - t < 1 else "slow")
"""


@pytest.mark.skipif(shutil.which("ip") is None, reason="нет iproute2")
def test_rules_block_out_of_scope_traffic_in_kernel(tmp_path):
    """Настоящие пакеты: к цели из границ уходят (и теряются в пустом мосту), мимо границ — отклоняются сразу."""
    probe = tmp_path / "probe.py"
    probe.write_text(TRAFFIC_PROBE)
    os.chmod(tmp_path, 0o755)
    script = ("ip link set lo up; ip link add d0 type bridge; ip addr add 10.9.0.1/24 dev d0; ip link set d0 up; "
              "ip neigh add 10.9.0.5 lladdr 02:00:00:00:00:05 dev d0; ip neigh add 10.9.0.6 lladdr 02:00:00:00:00:06 dev d0; "
              f"nft -f -; {sys.executable} {probe}")
    result = in_netns(script, scope.ruleset(["10.9.0.5"], []))
    if result is None:
        pytest.skip("нет nft, unshare или прав на сетевое пространство имён")
    assert result.returncode == 0, result.stderr
    allowed, blocked, local = (line.split() for line in result.stdout.splitlines())
    assert allowed == ["10.9.0.5", "TimeoutError", "slow"]      # пакет выпущен, ответа от пустышки нет
    assert blocked[0] == "10.9.0.6" and blocked[1] != "TimeoutError" and blocked[2] == "fast"
    assert local == ["127.0.0.1", "ConnectionRefusedError", "fast"]  # loopback не ограничивается


def test_marker_and_enforced(env, monkeypatch):
    assert scope.marker() == Path(os.environ["XDG_RUNTIME_DIR"]) / "altushka-scope"
    assert scope.enforced() is None
    scope.marker().write_text("/some/work\n")
    assert scope.enforced() == Path("/some/work")
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    assert scope.marker() == Path(f"/run/user/{os.getuid()}/altushka-scope")


def nft_stub(stubs, exit_code=0):
    """Заглушка sudo: сохраняет аргументы и переданные на вход правила."""
    path = stubs.bindir / "sudo"
    path.write_text(f'#!/bin/sh\necho "sudo $*" >> {stubs.bindir}/sudo.args\ncat > {stubs.bindir}/sudo.stdin\n'
                    f"exit {exit_code}\n")
    path.chmod(0o755)


def test_enforce_applies_rules_and_records(work, stubs, monkeypatch, capsys):
    nft_stub(stubs)
    monkeypatch.setattr(scope, "resolve", lambda name: {"app.example.com": ["93.184.216.34"]}.get(name, []))
    for target in ("10.0.0.0/24", "app.example.com", "gone.example.com"):
        scope.add(work, target)
    assert scope.enforce(work) == 0
    assert (stubs.bindir / "sudo.args").read_text() == "sudo nft -f -\n"
    rules = (stubs.bindir / "sudo.stdin").read_text()
    assert "elements = { 10.0.0.0/24, 93.184.216.34 }" in rules
    assert scope.enforced() == work
    entry = journal.read(work)[-1]
    assert entry["type"] == "scope-enforce"
    assert entry["data"]["resolved"] == {"app.example.com": ["93.184.216.34"], "gone.example.com": []}
    out = capsys.readouterr().out
    assert "gone.example.com не разрешается" in out and "только к 3 целям" in out


def test_enforce_refuses_empty_scope_and_keeps_state_on_failure(work, stubs, monkeypatch):
    nft_stub(stubs, exit_code=1)
    with pytest.raises(system.AltushkaError, match="нет ни одного адреса"):
        scope.enforce(work)
    monkeypatch.setattr(scope, "resolve", lambda name: [])
    scope.add(work, "gone.example.com")
    with pytest.raises(system.AltushkaError, match="нет ни одного адреса"):
        scope.enforce(work)
    scope.add(work, "10.0.0.5")
    assert scope.enforce(work) == 1
    assert scope.enforced() is None
    assert journal.read(work)[-1]["type"] == "scope-add"


def test_release_removes_rules_marker_and_records(work, stubs, capsys):
    nft_stub(stubs)
    scope.marker().write_text(str(work) + "\n")
    assert scope.release() == 0
    assert (stubs.bindir / "sudo.args").read_text() == "sudo nft delete table inet altushka_scope\n"
    assert scope.enforced() is None
    assert journal.read(work)[-1]["type"] == "scope-release"
    assert "снят" in capsys.readouterr().out


def test_release_without_marker_still_deletes_rules(work, stubs):
    nft_stub(stubs)
    assert scope.release() == 0
    assert "delete table" in (stubs.bindir / "sudo.args").read_text()
    assert journal.read(work) == []


def test_release_failure_keeps_marker_and_closed_project_is_not_journaled(work, stubs):
    nft_stub(stubs, exit_code=1)
    scope.marker().write_text(str(work) + "\n")
    assert scope.release() == 1
    assert scope.enforced() == work
    nft_stub(stubs)
    scope.marker().write_text(str(work.parent / "closed") + "\n")
    assert scope.release() == 0
    assert scope.enforced() is None


def test_print_list(work, capsys):
    scope.add(work, "10.0.0.5")
    scope.print_list(work)
    assert capsys.readouterr().out == ("10.0.0.5\n\nЦелей: 1. Контроль границ выключен.\n"
                                      "Окно работ: без ограничений\n")
    scope.marker().write_text(str(work) + "\n")
    scope.print_list(work)
    assert "Контроль границ включён." in capsys.readouterr().out


# ---------- engage ----------

def test_paths(env):
    home = Path(os.environ["HOME"])
    assert engage.vault("acme") == home / ".local/share/altushka-kali/engagements/acme"
    assert engage.mountpoint("acme") == home / "engagements/acme"


@pytest.mark.parametrize("bad", ["", "Acme", "../x", "a b", "-x", "x" * 33])
def test_validate_rejects(bad):
    with pytest.raises(system.AltushkaError):
        engage.validate(bad)


def test_validate_accepts():
    engage.validate("acme-2026_q4")


def test_names_is_open_require(env, work):
    assert engage.names() == ["acme"]
    assert engage.is_open("acme") and not engage.is_open("other")
    engage.require("acme")
    with pytest.raises(system.AltushkaError, match="нет проекта «other»"):
        engage.require("other")


def test_names_without_projects(env):
    assert engage.names() == []


def test_current(env, work, monkeypatch):
    with pytest.raises(system.AltushkaError, match="проект не выбран"):
        engage.current(None)
    assert engage.current("acme") == work
    monkeypatch.setenv(engage.ENV_NAME, "acme")
    assert engage.current(None) == work
    env.clear()
    with pytest.raises(system.AltushkaError, match="закрыт"):
        engage.current(None)


def test_create_initializes_vault_and_skeleton(env, stubs, capsys):
    stubs("gocryptfs")
    assert engage.create("acme") == 0
    vault, work = engage.vault("acme"), engage.mountpoint("acme")
    assert stubs.calls() == [f"gocryptfs -init {vault}", f"gocryptfs -q {vault} {work}"]
    assert (work / "loot").is_dir() and (work / "sessions").is_dir()
    assert (work / "notes.md").read_text(encoding="utf-8") == engage.NOTES
    assert (work / scope.FILE).read_text(encoding="utf-8") == scope.HEADER
    assert journal.read(work)[0]["type"] == "open"
    assert "altushka engage shell acme" in capsys.readouterr().out


def test_create_rejects_duplicate_and_cleans_up_on_failure(env, stubs):
    stubs("gocryptfs", exit_code=1)
    assert engage.create("acme") == 1
    assert not engage.vault("acme").exists()
    engage.vault("acme").mkdir(parents=True)
    with pytest.raises(system.AltushkaError, match="уже существует"):
        engage.create("acme")


def test_prepare_fills_gaps_without_overwriting(work):
    (work / "notes.md").write_text("мои заметки", encoding="utf-8")
    engage.prepare(work)
    engage.prepare(work)
    assert (work / "notes.md").read_text(encoding="utf-8") == "мои заметки"
    assert (work / scope.FILE).read_text(encoding="utf-8") == scope.HEADER
    assert (work / "loot").is_dir() and (work / "sessions").is_dir()


def test_open(env, stubs, capsys):
    stubs("gocryptfs")
    engage.vault("acme").mkdir(parents=True)
    assert engage.open_("acme") == 0
    assert journal.read(engage.mountpoint("acme"))[-1]["type"] == "open"
    assert (engage.mountpoint("acme") / "sessions").is_dir()
    env.add(str(engage.mountpoint("acme")))
    assert engage.open_("acme") == 0
    assert len(stubs.calls()) == 1
    assert "уже открыт" in capsys.readouterr().out


def test_open_wrong_password_writes_nothing(env, stubs):
    stubs("gocryptfs", exit_code=12)
    engage.vault("acme").mkdir(parents=True)
    assert engage.open_("acme") == 12
    assert journal.read(engage.mountpoint("acme")) == []


def test_close_unmounts_and_releases_scope(work, stubs, capsys):
    stubs("fusermount")
    nft_stub(stubs)
    scope.marker().write_text(str(work) + "\n")
    assert engage.close("acme") == 0
    assert stubs.calls() == [f"fusermount -u {work}"]
    assert scope.enforced() is None
    assert [e["type"] for e in journal.read(work)] == ["scope-release", "close"]
    assert "данные зашифрованы" in capsys.readouterr().out


def test_close_stops_when_scope_release_fails_and_requires_open(work, stubs, env):
    stubs("fusermount")
    nft_stub(stubs, exit_code=1)
    scope.marker().write_text(str(work) + "\n")
    assert engage.close("acme") == 1
    assert stubs.calls() == []
    env.clear()
    with pytest.raises(system.AltushkaError, match="не открыт"):
        engage.close("acme")


def test_close_failure_is_journaled_and_explained(work, stubs, capsys):
    stubs("fusermount", exit_code=1)
    assert engage.close("acme") == 1
    assert [e["type"] for e in journal.read(work)] == ["close", "close-failed"]
    assert "остался открыт" in capsys.readouterr().out


def test_close_from_project_shell_keeps_scope_guard(work, stubs, monkeypatch):
    """Из оболочки проекта закрыть его нельзя — значит, и файрвол границ снимать нельзя."""
    stubs("fusermount")
    nft_stub(stubs)
    scope.marker().write_text(f"{work}\n")
    monkeypatch.setenv(engage.ENV_NAME, "acme")
    with pytest.raises(system.AltushkaError, match="сначала выйдите"):
        engage.close("acme")
    assert scope.enforced() == work and stubs.calls() == [] and journal.read(work) == []


def test_failed_close_warns_that_guard_is_off(work, stubs, capsys):
    stubs("fusermount", exit_code=1)
    nft_stub(stubs)
    scope.marker().write_text(f"{work}\n")
    assert engage.close("acme") == 1
    assert "Контроль границ уже снят" in capsys.readouterr().out


def test_summary_is_one_line():
    command = {"type": "command", "data": {"exit": 0, "command": "echo 'a\nb'"}}
    assert journal.summary(command) == "[0] echo 'a⏎b'"
    assert journal.summary({"type": "note", "data": {"text": "a\nb"}}) == "a⏎b"


def test_parallel_appends_keep_chain(tmp_path):
    with concurrent.futures.ProcessPoolExecutor(8) as pool:
        list(pool.map(journal.append, [tmp_path] * 40, ["note"] * 40, [{"text": "x"}] * 40))
    assert journal.verify(tmp_path)[1].startswith("записей: 40, цепочка цела")


def test_damaged_journal_does_not_block_closing(work, stubs, capsys):
    stubs("fusermount")
    (work / journal.FILE).write_text('{"n": 1, "обрыв')
    with pytest.raises(system.AltushkaError, match="журнал повреждён"):
        journal.append(work, "note", {"text": "x"})
    with pytest.raises(system.AltushkaError, match="журнал повреждён"):
        journal.read(work)
    assert engage.close("acme") == 0
    assert "событие «close» не записано" in capsys.readouterr().out
    assert stubs.calls() == [f"fusermount -u {work}"]


def test_sha256(tmp_path):
    file = tmp_path / "f"
    file.write_bytes(b"abc")
    assert engage.sha256(file) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_shell_records_session(work, stubs):
    (work / "sessions").mkdir()
    script = stubs.bindir / "script"
    script.write_text('#!/bin/sh\necho "$ALTUSHKA_ENGAGEMENT|$ALTUSHKA_WORKSPACE|$ZDOTDIR|$PWD|$*" > "$3"\nexit 7\n')
    script.chmod(0o755)
    assert engage.shell("acme") == 7
    start, end = journal.read(work)
    recording = work / "sessions" / start["data"]["recording"]
    assert recording.read_text() == f"acme|{work}|{engage.ZDOTDIR}|{work}|-q -f {recording} -c zsh\n"
    assert (start["type"], end["type"]) == ("session-start", "session-end")
    assert end["data"] == {"recording": recording.name, "exit": 7, "sha256": engage.sha256(recording)}


def test_shell_opens_closed_project_first(env, stubs):
    stubs("gocryptfs", exit_code=12)
    stubs("script")
    engage.vault("acme").mkdir(parents=True)
    assert engage.shell("acme") == 12
    assert not any(call.startswith("script") for call in stubs.calls())
    stubs("gocryptfs")
    assert engage.shell("acme") == 0
    assert "sha256" not in journal.read(engage.mountpoint("acme"))[-1]["data"]  # заглушка не создала запись сеанса


def test_print_list_of_projects(env, work, capsys):
    engage.vault("beta").mkdir(parents=True)
    engage.print_list()
    assert capsys.readouterr().out == "[открыт] acme\n[закрыт] beta\n"


def test_print_list_empty(env, capsys):
    engage.print_list()
    assert "altushka engage new" in capsys.readouterr().out


# ---------- cli ----------

def test_cli_engage_commands(env, stubs, capsys):
    stubs("gocryptfs")
    stubs("fusermount")
    assert cli.main(["engage", "new", "acme"]) == 0
    assert cli.main(["engage", "list"]) == 0
    assert "acme" in capsys.readouterr().out
    env.add(str(engage.mountpoint("acme")))
    assert cli.main(["engage", "open", "acme"]) == 0
    assert cli.main(["engage", "close", "acme"]) == 0
    assert cli.main(["engage", "new", "Bad Name"]) == 1
    assert "имя проекта" in capsys.readouterr().err


def test_cli_scope_commands(work, stubs, monkeypatch, capsys):
    nft_stub(stubs)
    assert cli.main(["scope", "-e", "acme", "add", "10.0.0.0/24"]) == 0
    assert cli.main(["scope", "-e", "acme", "add", "10.0.0.0/24"]) == 0
    assert capsys.readouterr().out == "Добавлено\nУже в списке\n"
    monkeypatch.setenv(engage.ENV_NAME, "acme")
    assert cli.main(["scope", "check", "10.0.0.9"]) == 0
    assert cli.main(["scope", "check", "8.8.8.8"]) == 1
    assert capsys.readouterr().out == "10.0.0.9: в границах работ\n8.8.8.8: ВНЕ границ работ\n"
    assert cli.main(["scope", "list"]) == 0
    assert cli.main(["scope", "enforce"]) == 0
    capsys.readouterr()
    assert cli.main(["scope", "add", "10.0.1.5"]) == 0
    assert "Обновить правила: altushka scope enforce" in capsys.readouterr().out
    assert cli.main(["scope", "remove", "10.0.1.5"]) == 0
    assert cli.main(["scope", "remove", "10.0.1.5"]) == 0
    assert "Такой цели нет" in capsys.readouterr().out
    assert cli.main(["scope", "release"]) == 0
    assert scope.enforced() is None


def test_cli_scope_needs_project_but_release_does_not(env, stubs, capsys):
    nft_stub(stubs)
    assert cli.main(["scope", "list"]) == 1
    assert "проект не выбран" in capsys.readouterr().err
    assert cli.main(["scope", "release"]) == 0


def test_cli_journal_commands(work, capsys):
    assert cli.main(["journal", "-e", "acme", "note", "нашёл", "админку"]) == 0
    assert cli.main(["journal", "-e", "acme", "add", "--exit", "2", "--started", "1794888000", "--", "-weird cmd"]) == 0
    assert [e["data"].get("text") or e["data"]["command"] for e in journal.read(work)] == ["нашёл админку", "-weird cmd"]
    assert cli.main(["journal", "-e", "acme", "show", "-n", "1"]) == 0
    assert capsys.readouterr().out.strip().endswith("[2] -weird cmd")
    assert cli.main(["journal", "-e", "acme", "verify"]) == 0
    assert "цепочка цела" in capsys.readouterr().out
    rewrite(work, lambda lines: [lines[0].replace("админку", "ничего"), lines[1]])
    assert cli.main(["journal", "-e", "acme", "verify"]) == 1
    assert "запись 1" in capsys.readouterr().out


# ---------- оболочка проекта (zsh) ----------

@pytest.mark.skipif(shutil.which("zsh") is None, reason="zsh не установлен")
def test_zsh_hooks_log_finished_command(tmp_path, stubs):
    stubs("altushka")
    code = (f'source {ZSHRC}; print -r -- "$HISTFILE|$RPROMPT"; _altushka_precmd; '
            '_altushka_preexec "nmap -sV 10.0.0.5"; (exit 3); _altushka_precmd; _altushka_precmd')
    result = subprocess.run(["zsh", "-f", "-c", code], capture_output=True, text=True, env={
        "PATH": stubs.path, "HOME": str(tmp_path), "ALTUSHKA_ENGAGEMENT": "acme", "ALTUSHKA_WORKSPACE": "/w"})
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "/w/zsh_history|%F{magenta}[acme]%f"
    (call,) = stubs.calls()
    words = call.split()
    assert words[:4] == ["altushka", "journal", "add", "--exit"] and words[4] == "3"
    assert words[5] == "--started" and words[6].isdigit() and words[7:] == ["--", "nmap", "-sV", "10.0.0.5"]


def test_zshrc_is_wired_to_cli_and_engage():
    text = ZSHRC.read_text(encoding="utf-8")
    assert f"${engage.ENV_NAME}" in text and f"${engage.ENV_WORK}" in text
    assert "altushka journal add --exit $code --started $_altushka_started --" in text
    assert engage.ZDOTDIR == "/" + str(ZSHRC.parent.relative_to(CHROOT))


# ---------- настоящие gocryptfs и FUSE (в CI) ----------

def altushka(home, *args, password=None):
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "PYTHONPATH": str(CHROOT / "usr/lib/altushka-kali")}
    return subprocess.run([sys.executable, str(CHROOT / "usr/bin/altushka"), *args], input=password,
                          capture_output=True, text=True, env=env)


@pytest.mark.skipif(shutil.which("gocryptfs") is None or not os.access("/dev/fuse", os.R_OK | os.W_OK),
                    reason="нужны gocryptfs и доступ к /dev/fuse")
def test_real_vault_roundtrip(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    work = home / "engagements/it"
    altushka(home, "engage", "new", "it", password="s3cret-pw\ns3cret-pw\n")
    if not os.path.ismount(work):  # gocryptfs мог забрать обе строки пароля при создании
        opened = altushka(home, "engage", "open", "it", password="s3cret-pw\n")
        assert opened.returncode == 0, opened.stderr
    try:
        assert os.path.ismount(work) and (work / "scope.txt").is_file()
        assert altushka(home, "journal", "-e", "it", "note", "секретная находка").returncode == 0
    finally:
        closed = altushka(home, "engage", "close", "it")
    assert closed.returncode == 0, closed.stderr
    assert not os.path.ismount(work) and list(work.iterdir()) == []
    stored = home / ".local/share/altushka-kali/engagements/it"
    assert "journal.jsonl" not in {item.name for item in stored.iterdir()}  # имена файлов тоже зашифрованы
    assert all("секретная".encode() not in item.read_bytes() for item in stored.rglob("*") if item.is_file())

    assert altushka(home, "engage", "open", "it", password="wrong-pw\n").returncode != 0
    assert altushka(home, "engage", "open", "it", password="s3cret-pw\n").returncode == 0
    try:
        verified = altushka(home, "journal", "-e", "it", "verify")
        assert verified.returncode == 0 and "цепочка цела" in verified.stdout
    finally:
        altushka(home, "engage", "close", "it")
