"""Диагностика: проверяет, что защитные настройки Altushka-kali действуют."""
from dataclasses import dataclass

from . import system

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


CHECKS = (check_firewall, check_sysctl, check_apparmor, check_encryption, check_ssh, check_repo)


def run() -> int:
    """Печатает отчёт; возвращает 0, если все проверки пройдены, иначе 1."""
    results = [check() for check in CHECKS]
    for result in results:
        print(f"[{'OK' if result.ok else '!!'}] {result.name}: {result.detail}")
    return 0 if all(r.ok for r in results) else 1
