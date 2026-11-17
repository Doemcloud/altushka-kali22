"""Диагностика: проверяет, что защитные настройки Altushka-kali действуют."""
import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path

from . import engage, system

SYSCTL_FILE = "/etc/sysctl.d/60-altushka-hardening.conf"


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


def parse_sysctl(text: str) -> dict[str, str]:
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def check_firewall() -> Check:
    conf = system.path("/etc/ufw/ufw.conf")
    enabled = conf.is_file() and "ENABLED=yes" in conf.read_text().split()
    return Check("Файрвол ufw", enabled, "включён" if enabled else "выключен: sudo ufw enable")


def check_sysctl() -> Check:
    conf = system.path(SYSCTL_FILE)
    if not conf.is_file():
        return Check("Параметры ядра", False, f"нет файла {SYSCTL_FILE}")
    wrong = []
    for key, expected in parse_sysctl(conf.read_text()).items():
        live = system.path("/proc/sys/" + key.replace(".", "/"))
        actual = live.read_text().split() if live.is_file() else None
        if actual != expected.split():
            wrong.append(key)
    if wrong:
        return Check("Параметры ядра", False, "не применены: " + ", ".join(wrong) + " (sudo sysctl --system)")
    return Check("Параметры ядра", True, "применены")


def check_apparmor() -> Check:
    flag = system.path("/sys/module/apparmor/parameters/enabled")
    enabled = flag.is_file() and flag.read_text().strip() == "Y"
    return Check("AppArmor", enabled, "включён" if enabled else "не активен")


def check_encryption() -> Check:
    if system.is_live():
        return Check("Шифрование диска", True, "live-режим, проверка не нужна")
    code, out = system.capture(["lsblk", "-rno", "TYPE"])
    encrypted = code == 0 and "crypt" in out.split()
    return Check("Шифрование диска", encrypted, "LUKS используется" if encrypted else "диск не зашифрован")


def check_ssh() -> Check:
    code, _ = system.capture(["systemctl", "is-active", "--quiet", "ssh"])
    stopped = code != 0
    return Check("SSH-сервер", stopped, "остановлен" if stopped else "запущен: проверьте, что он нужен")


def check_repo() -> Check:
    sources = [system.path("/etc/apt/sources.list"), *sorted(system.path("/etc/apt/sources.list.d").glob("*"))]
    found = any("kali-rolling" in f.read_text(errors="replace") for f in sources if f.is_file())
    return Check("Репозиторий Kali", found, "kali-rolling подключён" if found else "kali-rolling не найден в sources")


TCP_LISTEN = "0A"
HISTORY_FILES = (".zsh_history", ".bash_history")
# Признаки секретов в командной строке. Сами значения в отчёт не попадают.
SECRET_PATTERNS = (
    ("пароль в аргументе -p", re.compile(r"(?:^|\s)(?:mysql|mariadb|mysqladmin|mysqldump)\b.*\s-p\S")),
    ("пароль в аргументе -p", re.compile(r"(?:^|\s)(?:sshpass|hydra)\b.*\s-p\s*[^-\s]")),
    ("пароль в --password", re.compile(r"--pass(?:word)?[= ]\S")),
    ("логин:пароль в адресе", re.compile(r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@", re.I)),
    ("логин:пароль в curl -u", re.compile(r"\bcurl\b.*\s(?:-u|--user)\s+\S+:\S")),
    ("ключ доступа AWS", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("токен GitHub", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("токен Slack", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("закрытый ключ", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)


def parse_proc_address(value: str) -> tuple[str, int]:
    """Адрес из /proc/net/tcp{,6} («0100007F:0016») в вид (ip, порт)."""
    host, port = value.split(":")
    raw = bytes.fromhex(host)
    # Ядро печатает адрес 32-битными словами в порядке байтов процессора (x86 — little-endian).
    swapped = b"".join(raw[i:i + 4][::-1] for i in range(0, len(raw), 4))
    return str(ipaddress.ip_address(swapped)), int(port, 16)


def listening_ports() -> list[tuple[str, int]]:
    """TCP-порты, которые слушаются не только на loopback."""
    found = set()
    for name in ("/proc/net/tcp", "/proc/net/tcp6"):
        table = system.path(name)
        if not table.is_file():
            continue
        for line in table.read_text().splitlines()[1:]:
            fields = line.split()
            if len(fields) < 4 or fields[3] != TCP_LISTEN:
                continue
            address, port = parse_proc_address(fields[1])
            ip = ipaddress.ip_address(address)
            if ip.is_loopback or (ip.version == 6 and ip.ipv4_mapped is not None and ip.ipv4_mapped.is_loopback):
                continue
            found.add((address, port))
    return sorted(found, key=lambda item: (item[1], item[0]))


def check_listening() -> Check:
    ports = listening_ports()
    if not ports:
        return Check("Слушающие порты", True, "снаружи ничего не слушает")
    shown = ", ".join(f"{port}/tcp" for port in sorted({port for _, port in ports}))
    return Check("Слушающие порты", False, f"слушают {shown}: если это не листенер для работы, остановите программу")


def scan_history(text: str) -> list[tuple[int, str]]:
    """Строки истории с признаками секретов: (номер строки, вид секрета)."""
    hits = []
    for number, line in enumerate(text.splitlines(), start=1):
        command = line.split(";", 1)[1] if line.startswith(": ") and ";" in line else line
        for kind, pattern in SECRET_PATTERNS:
            if pattern.search(command):
                hits.append((number, kind))
                break
    return hits


def check_history_secrets() -> Check:
    found = []
    for name in HISTORY_FILES:
        file = Path.home() / name
        if file.is_file():
            for number, kind in scan_history(file.read_text(encoding="utf-8", errors="replace")):
                found.append(f"~/{name}:{number} ({kind})")
    if not found:
        return Check("Секреты в истории команд", True, "не найдены")
    more = f" и ещё {len(found) - 3}" if len(found) > 3 else ""
    return Check("Секреты в истории команд", False,
                 "похоже на секреты: " + ", ".join(found[:3]) + more + " — удалите эти строки")


def check_open_engagements() -> Check:
    opened = [name for name in engage.names() if engage.is_open(name)]
    if not opened:
        return Check("Проекты заказчиков", True, "все закрыты и зашифрованы")
    return Check("Проекты заказчиков", False,
                 "открыты: " + ", ".join(opened) + " — закройте те, с которыми сейчас не работаете")


CHECKS = (check_firewall, check_sysctl, check_apparmor, check_encryption, check_ssh, check_repo,
          check_listening, check_history_secrets, check_open_engagements)


def run() -> int:
    """Печатает отчёт; возвращает 0, если все проверки пройдены, иначе 1."""
    results = [check() for check in CHECKS]
    for result in results:
        print(f"[{'OK' if result.ok else '!!'}] {result.name}: {result.detail}")
    return 0 if all(r.ok for r in results) else 1
