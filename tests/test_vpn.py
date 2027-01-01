"""Режим «только через VPN»."""
import json
import os
import shutil
import sys

import pytest

from conftest import CHROOT, in_netns

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
from altushka import cli, engage, journal, scope, system, vpn  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch, stubs):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PATH", stubs.path)
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(system, "ROOT", tmp_path / "root")
    return tmp_path


def sudo_stub(stubs, stdout="", exit_code=0):
    path = stubs.bindir / "sudo"
    path.write_text(f'#!/bin/sh\necho "sudo $*" >> {stubs.bindir}/sudo.args\ncat > {stubs.bindir}/sudo.stdin\n'
                    f"printf '%b' '{stdout}'\nexit {exit_code}\n")
    path.chmod(0o755)
    return lambda: (stubs.bindir / "sudo.args").read_text().splitlines()


# ---------- состояние ----------

def test_marker_state_servers(env, monkeypatch):
    assert vpn.marker() == env / "altushka-vpn.json"
    assert vpn.state() is None and vpn.servers() == []
    vpn.marker().write_text('{"servers": ["198.51.100.7"], "lan": false}')
    assert vpn.state() == {"servers": ["198.51.100.7"], "lan": False}
    assert vpn.servers() == ["198.51.100.7"]
    monkeypatch.delenv("XDG_RUNTIME_DIR")
    assert vpn.marker().name == "altushka-vpn.json" and str(os.getuid()) in str(vpn.marker())


# ---------- серверы ----------

def test_detect_wireguard(env, stubs):
    calls = sudo_stub(stubs, "wg0\\tKEY1=\\t198.51.100.7:51820\\nwg1\\tKEY2=\\t[2001:db8::7]:51820\\n"
                             "wg1\\tKEY3=\\t(none)\\nwg2\\tKEY4=\\t198.51.100.7:51820\\n")
    assert vpn.detect_wireguard() == ["198.51.100.7", "2001:db8::7"]
    assert calls() == ["sudo wg show all endpoints"]


def test_detect_wireguard_without_wg(env, stubs):
    sudo_stub(stubs, exit_code=1)
    assert vpn.detect_wireguard() == []


def test_resolve_servers(env, monkeypatch):
    monkeypatch.setattr(scope, "resolve", lambda name: {"vpn.example.com": ["198.51.100.7", "198.51.100.8"]}[name])
    assert vpn.resolve_servers(["198.51.100.7/32", "vpn.example.com", "2001:DB8::7"]) == [
        "198.51.100.7", "198.51.100.8", "2001:db8::7"]


def test_resolve_servers_errors(env, monkeypatch):
    monkeypatch.setattr(scope, "resolve", lambda name: [])
    with pytest.raises(system.AltushkaError, match="один адрес, а не подсеть"):
        vpn.resolve_servers(["198.51.100.0/24"])
    with pytest.raises(system.AltushkaError, match="не удалось разрешить vpn.example.com"):
        vpn.resolve_servers(["vpn.example.com"])
    with pytest.raises(system.AltushkaError):
        vpn.resolve_servers(["не адрес"])


# ---------- правила ----------

def test_ruleset_structure():
    text = vpn.ruleset(["198.51.100.7", "2001:db8::7"], lan=False)
    assert text.startswith("table inet altushka_vpn\ndelete table inet altushka_vpn\ntable inet altushka_vpn {")
    assert "policy drop;" in text and 'oifname "lo" accept' in text
    for name in vpn.TUNNELS:
        assert f'oifname "{name}" accept' in text
    assert "elements = { 198.51.100.7 }" in text and "elements = { 2001:db8::7 }" in text
    assert "192.168.0.0/16" not in text and "ct state established" not in text  # старые соединения мимо туннеля рвутся
    assert text.index("@servers4 accept") < text.index("reject with")
    lan = vpn.ruleset(["198.51.100.7"], lan=True)
    assert "ip daddr { 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16 } accept" in lan
    assert "ip6 daddr { fc00::/7, fe80::/10 } accept" in lan


TRAFFIC = """
import socket, time
for ip in __TARGETS__:
    s = socket.socket(); s.settimeout(1.5); t = time.time()
    try:
        s.connect((ip, 80)); kind = "connected"
    except Exception as error:
        kind = type(error).__name__
    print(ip, "passed" if kind == "TimeoutError" else "rejected" if time.time() - t < 1 else "slow-" + kind)
"""
NETWORK = ("ip link set lo up; "
           "ip link add d0 type bridge; ip addr add 10.9.0.1/24 dev d0; ip link set d0 up; "
           "ip link add tun0 type bridge; ip addr add 10.8.0.2/24 dev tun0; ip link set tun0 up; "
           "ip route add 203.0.113.0/24 dev d0; "
           "for n in 5 6; do ip neigh add 10.9.0.$n lladdr 02:00:00:00:00:0$n dev d0; done; "
           "ip neigh add 203.0.113.9 lladdr 02:00:00:00:00:09 dev d0; "
           "for n in 20 21; do ip neigh add 10.8.0.$n lladdr 02:00:00:00:01:$n dev tun0; done; ")


def traffic(tmp_path, rules_script, stdin_text, targets):
    if shutil.which("ip") is None:
        pytest.skip("нет iproute2 (в CI ставится)")
    probe = tmp_path / "probe.py"
    probe.write_text(TRAFFIC.replace("__TARGETS__", repr(targets)))
    os.chmod(tmp_path, 0o755)
    result = in_netns(NETWORK + rules_script + f"; {sys.executable} {probe}", stdin_text)
    if result is None:
        pytest.skip("нет nft, unshare или прав на сетевое пространство имён")
    assert result.returncode == 0, result.stderr
    return dict(line.split() for line in result.stdout.splitlines())


TARGETS = ["10.8.0.20", "10.9.0.5", "10.9.0.6", "203.0.113.9"]


def test_kernel_only_tunnel_and_server_pass(tmp_path):
    seen = traffic(tmp_path, "nft -f -", vpn.ruleset(["10.9.0.5"], lan=False), TARGETS)
    assert seen == {"10.8.0.20": "passed", "10.9.0.5": "passed", "10.9.0.6": "rejected", "203.0.113.9": "rejected"}


def test_kernel_allow_lan(tmp_path):
    seen = traffic(tmp_path, "nft -f -", vpn.ruleset(["10.9.0.5"], lan=True), TARGETS)
    assert seen["10.9.0.6"] == "passed" and seen["203.0.113.9"] == "rejected"


def test_kernel_vpn_and_scope_both_must_allow(tmp_path):
    """Обе таблицы с политикой drop: пакет уходит, только если его пропускают обе."""
    rules = vpn.ruleset(["10.9.0.5"], lan=False) + scope.ruleset(["10.8.0.20", "10.9.0.5"], [])
    seen = traffic(tmp_path, "nft -f -", rules, ["10.8.0.20", "10.8.0.21", "10.9.0.5", "10.9.0.6"])
    assert seen == {"10.8.0.20": "passed", "10.8.0.21": "rejected", "10.9.0.5": "passed", "10.9.0.6": "rejected"}


# ---------- lock / unlock / status ----------

def test_lock_with_servers(env, stubs, capsys):
    calls = sudo_stub(stubs)
    assert vpn.lock(["198.51.100.7"], lan=True) == 0
    assert calls() == ["sudo nft -f -"]
    assert "elements = { 198.51.100.7 }" in (stubs.bindir / "sudo.stdin").read_text()
    assert vpn.state() == {"servers": ["198.51.100.7"], "lan": True}
    assert "только: 198.51.100.7 и локальная сеть" in capsys.readouterr().out


def test_lock_detects_wireguard_and_hints_about_scope(env, stubs, monkeypatch, capsys):
    monkeypatch.setattr(vpn, "detect_wireguard", lambda: ["198.51.100.7"])
    sudo_stub(stubs)
    scope.marker().write_text("/some/work\n")
    assert vpn.lock([], lan=False) == 0
    assert vpn.servers() == ["198.51.100.7"]
    assert "altushka scope enforce" in capsys.readouterr().out


def test_lock_errors(env, stubs, monkeypatch):
    monkeypatch.setattr(vpn, "detect_wireguard", lambda: [])
    with pytest.raises(system.AltushkaError, match="не указан сервер VPN"):
        vpn.lock([], lan=False)
    sudo_stub(stubs, exit_code=1)
    assert vpn.lock(["198.51.100.7"], lan=False) == 1
    assert vpn.state() is None


def test_unlock(env, stubs, capsys):
    calls = sudo_stub(stubs)
    vpn.marker().write_text('{"servers": ["198.51.100.7"], "lan": false}')
    assert vpn.unlock() == 0
    assert calls() == ["sudo nft delete table inet altushka_vpn"]
    assert vpn.state() is None
    assert vpn.unlock() == 0  # отметки уже нет — не ошибка
    assert "выключен" in capsys.readouterr().out


def test_unlock_failure_keeps_marker(env, stubs):
    sudo_stub(stubs, exit_code=1)
    vpn.marker().write_text('{"servers": [], "lan": false}')
    assert vpn.unlock() == 1
    assert vpn.state() is not None


def test_print_status(env, capsys):
    assert vpn.print_status() == 1
    assert "выключен" in capsys.readouterr().out
    vpn.marker().write_text('{"servers": ["198.51.100.7"], "lan": false}')
    assert vpn.print_status() == 0
    assert capsys.readouterr().out == ("Режим «только через VPN» включён\nСерверы VPN: 198.51.100.7\n"
                                       "Локальная сеть: закрыта\n")


# ---------- контроль границ пропускает сервер VPN ----------

def test_scope_enforce_allows_vpn_server(env, stubs, capsys):
    sudo_stub(stubs)
    work = env / "work"
    work.mkdir()
    scope.add(work, "10.8.0.0/24")
    vpn.marker().write_text('{"servers": ["198.51.100.7"], "lan": false}')
    assert scope.enforce(work) == 0
    assert "elements = { 10.8.0.0/24, 198.51.100.7 }" in (stubs.bindir / "sudo.stdin").read_text()
    assert journal.read(work)[-1]["data"]["vpn"] == ["198.51.100.7"]
    assert "сервер VPN тоже разрешён (198.51.100.7)" in capsys.readouterr().out


def test_scope_enforce_without_vpn_records_no_vpn(env, stubs):
    sudo_stub(stubs)
    work = env / "work"
    work.mkdir()
    scope.add(work, "10.8.0.0/24")
    assert scope.enforce(work) == 0
    assert "vpn" not in journal.read(work)[-1]["data"]


# ---------- CLI ----------

def test_cli_vpn(env, stubs, capsys):
    sudo_stub(stubs)
    assert cli.main(["vpn", "status"]) == 1
    assert cli.main(["vpn", "lock", "198.51.100.7", "--allow-lan"]) == 0
    assert json.loads(vpn.marker().read_text()) == {"servers": ["198.51.100.7"], "lan": True}
    assert cli.main(["vpn", "status"]) == 0
    assert cli.main(["vpn", "unlock"]) == 0
    assert cli.main(["vpn", "lock", "198.51.100.0/24"]) == 1
    assert "не подсеть" in capsys.readouterr().err
    assert engage.ENV_NAME  # модуль проектов не мешает команде vpn
