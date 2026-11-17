"""Новые проверки altushka doctor: слушающие порты, секреты в истории, открытые проекты."""
import os
import socket
import sys

import pytest

from conftest import CHROOT

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
from altushka import doctor, engage, system  # noqa: E402

HEADER = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"


def proc_line(local: str, state: str) -> str:
    return f"   0: {local} 00000000:0000 {state} 00000000:00000000 00:00000000 00000000     0        0 1 1 0\n"


@pytest.mark.parametrize("value,expected", [
    ("0100007F:0016", ("127.0.0.1", 22)),
    ("00000000:115C", ("0.0.0.0", 4444)),
    ("0A00000A:01BB", ("10.0.0.10", 443)),
    ("00000000000000000000000001000000:0277", ("::1", 631)),
    ("0000000000000000FFFF00000100007F:1F90", ("::ffff:127.0.0.1", 8080)),
    ("00000000000000000000000000000000:0050", ("::", 80)),
])
def test_parse_proc_address(value, expected):
    assert doctor.parse_proc_address(value) == expected


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(system, "ROOT", tmp_path)
    (tmp_path / "proc/net").mkdir(parents=True)
    return tmp_path


def test_listening_ports_skips_loopback_and_non_listen(root):
    (root / "proc/net/tcp").write_text(HEADER + proc_line("0100007F:0016", "0A") + proc_line("00000000:115C", "0A")
                                       + proc_line("0A00000A:01BB", "01") + "мусор\n")
    (root / "proc/net/tcp6").write_text(HEADER + proc_line("00000000000000000000000001000000:0277", "0A")
                                        + proc_line("0000000000000000FFFF00000100007F:1F90", "0A")
                                        + proc_line("00000000000000000000000000000000:115C", "0A"))
    assert doctor.listening_ports() == [("0.0.0.0", 4444), ("::", 4444)]


def test_listening_ports_without_proc(root):
    assert doctor.listening_ports() == []


def test_check_listening(root):
    assert doctor.check_listening().ok
    (root / "proc/net/tcp").write_text(HEADER + proc_line("00000000:115C", "0A") + proc_line("00000000:0050", "0A"))
    (root / "proc/net/tcp6").write_text(HEADER + proc_line("00000000000000000000000000000000:115C", "0A"))
    result = doctor.check_listening()
    assert not result.ok and "слушают 80/tcp, 4444/tcp:" in result.detail


@pytest.mark.skipif(not os.path.isfile("/proc/net/tcp"), reason="нет /proc/net/tcp")
def test_listening_ports_sees_real_socket():
    server = socket.socket()
    server.bind(("0.0.0.0", 0))
    server.listen()
    port = server.getsockname()[1]
    try:
        assert ("0.0.0.0", port) in doctor.listening_ports()
    finally:
        server.close()
    local = socket.socket()
    local.bind(("127.0.0.1", 0))
    local.listen()
    try:
        assert local.getsockname()[1] not in {p for _, p in doctor.listening_ports()}
    finally:
        local.close()


SECRETS = [
    ("mysql -u root -pSuperSecret db", "пароль в аргументе -p"),
    ("mysqldump -uroot -phunter2 shop > dump.sql", "пароль в аргументе -p"),
    ("sshpass -p 'hunter2' ssh admin@10.0.0.5", "пароль в аргументе -p"),
    ("hydra -l admin -p Winter2026 ssh://10.0.0.5", "пароль в аргументе -p"),
    ("psql --password=hunter2", "пароль в --password"),
    ("evil-winrm -i 10.0.0.5 -u admin --pass hunter2", "пароль в --password"),
    ("git clone https://user:tok3n@git.example.com/repo.git", "логин:пароль в адресе"),
    ("curl -u admin:hunter2 https://10.0.0.5/api", "логин:пароль в curl -u"),
    ("export AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE", "ключ доступа AWS"),
    ("gh auth login --with-token ghp_" + "a" * 36, "токен GitHub"),
    ("curl -H 'Authorization: Bearer xoxb-1234567890-abcdef' slack.com", "токен Slack"),
    ("echo '-----BEGIN OPENSSH PRIVATE KEY-----' > id", "закрытый ключ"),
]
CLEAN = [
    "mysql -u root -p shop", "ls -p", "hydra -l admin -P rockyou.txt ssh://10.0.0.5", "sshpass -f pass.txt ssh x",
    "curl https://example.com", "ssh admin@10.0.0.5", "curl -u admin https://x", "git push origin main",
    "nmap -p 22,80 10.0.0.5", "passwd", "grep --password-file x",
]


@pytest.mark.parametrize("line,kind", SECRETS)
def test_scan_history_finds_secrets(line, kind):
    assert doctor.scan_history(line) == [(1, kind)]


@pytest.mark.parametrize("line", CLEAN)
def test_scan_history_ignores_clean_commands(line):
    assert doctor.scan_history(line) == []


def test_scan_history_zsh_extended_format_and_line_numbers():
    text = ": 1794888000:0;ls\n: 1794888001:0;mysql -pHunter2\nwhoami\ncurl -u a:b http://x\n"
    assert doctor.scan_history(text) == [(2, "пароль в аргументе -p"), (4, "логин:пароль в curl -u")]


def test_check_history_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert doctor.check_history_secrets().ok
    (tmp_path / ".bash_history").write_text("ls\nmysql -pHunter2\n")
    (tmp_path / ".zsh_history").write_text("\n".join(f"curl -u a:b{i} http://x" for i in range(4)) + "\n")
    result = doctor.check_history_secrets()
    assert not result.ok
    assert result.detail.startswith("похоже на секреты: ~/.zsh_history:1 (логин:пароль в curl -u)")
    assert "и ещё 2" in result.detail and "Hunter2" not in result.detail and "b0" not in result.detail


def test_check_open_engagements(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert doctor.check_open_engagements().ok
    for name in ("acme", "beta"):
        engage.vault(name).mkdir(parents=True)
    monkeypatch.setattr(os.path, "ismount", lambda p: str(p) == str(engage.mountpoint("beta")))
    result = doctor.check_open_engagements()
    assert not result.ok and result.detail.startswith("открыты: beta —")


def test_new_checks_are_registered():
    for check in (doctor.check_listening, doctor.check_history_secrets, doctor.check_open_engagements):
        assert check in doctor.CHECKS
