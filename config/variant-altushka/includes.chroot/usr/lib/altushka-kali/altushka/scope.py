"""Границы работ: список разрешённых целей проекта и файрвол, который не выпускает трафик мимо них."""
import ipaddress
import os
import re
import socket
from datetime import datetime
from pathlib import Path

from . import journal, system, window

FILE = "scope.txt"
TABLE = "altushka_scope"
HEADER = "# Границы работ: по одной цели в строке — адрес, подсеть (CIDR) или домен.\n"
DOMAIN_RE = re.compile(r"(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
RESOLV_FILES = ("/etc/resolv.conf", "/run/systemd/resolve/resolv.conf")

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def network(target: str) -> Network | None:
    """Сеть для адреса или подсети; None, если это не IP (то есть домен)."""
    try:
        return ipaddress.ip_network(target, strict=False)
    except ValueError:
        return None


def normalize(target: str) -> str:
    """Приводит цель к каноническому виду или объясняет, почему она не подходит."""
    target = target.strip().lower()
    net = network(target)
    if net is not None:
        return str(net.network_address) if net.prefixlen == net.max_prefixlen else str(net)
    if DOMAIN_RE.fullmatch(target):
        return target
    raise system.AltushkaError(f"«{target}» — не адрес, не подсеть и не домен (маски вида *.example.com не поддерживаются)")


def load(work: Path) -> list[str]:
    file = work / FILE
    if not file.is_file():
        return []
    lines = (line.split("#", 1)[0].strip() for line in file.read_text(encoding="utf-8").splitlines())
    return [normalize(line) for line in lines if line]


def add(work: Path, target: str) -> bool:
    """Добавляет цель; False, если она уже в списке."""
    target = normalize(target)
    if target in load(work):
        return False
    file = work / FILE
    text = file.read_text(encoding="utf-8") if file.is_file() else HEADER
    file.write_text(text + ("" if text.endswith("\n") else "\n") + target + "\n", encoding="utf-8")
    journal.append(work, "scope-add", {"target": target})
    return True


def remove(work: Path, target: str) -> bool:
    """Убирает цель, сохраняя комментарии в файле; False, если её не было."""
    target = normalize(target)
    if target not in load(work):
        return False
    file = work / FILE
    kept = []
    for line in file.read_text(encoding="utf-8").splitlines():
        value = line.split("#", 1)[0].strip()
        if not value or normalize(value) != target:
            kept.append(line)
    file.write_text("\n".join(kept) + "\n", encoding="utf-8")
    journal.append(work, "scope-remove", {"target": target})
    return True


def contains(work: Path, target: str) -> bool:
    """Входит ли цель в границы: IP — в перечисленные адреса и подсети, домен — по точному совпадению."""
    target = normalize(target)
    net = network(target)
    if net is None:
        return target in load(work)
    listed = (network(item) for item in load(work))
    return any(item is not None and item.version == net.version and net.subnet_of(item) for item in listed)


def resolve(domain: str) -> list[str]:
    """IP-адреса домена на текущий момент; пустой список, если имя не разрешается."""
    try:
        found = socket.getaddrinfo(domain, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return []
    return sorted({info[4][0] for info in found})


def nameservers() -> list[str]:
    """Нелокальные DNS-серверы системы: без них инструменты не смогут разрешать имена."""
    servers = []
    for name in RESOLV_FILES:
        file = system.path(name)
        if not file.is_file():
            continue
        for line in file.read_text().splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] == "nameserver":
                address = parts[1].split("%", 1)[0]
                net = network(address)
                if net is not None and not net.is_loopback and address not in servers:
                    servers.append(address)
    return servers


def nft_set(name: str, version: int, items: list[str]) -> str:
    own = [item for item in items if network(item).version == version]
    elements = f" elements = {{ {', '.join(own)} }}" if own else ""
    family = "ipv4_addr" if version == 4 else "ipv6_addr"
    return f"    set {name} {{ type {family}; flags interval; auto-merge;{elements} }}\n"


def window_chain(targets: list[str], hours: list[tuple[int, int]]) -> str:
    """Цепочка, которая вне промежутков hours отклоняет всё к targets, в том числе уже открытые соединения."""
    return (
        nft_set("window4", 4, targets) + nft_set("window6", 6, targets)
        + "    chain window {\n"
        + "".join(f"        meta time {start}-{end} return\n" for start, end in hours)
        + "        ip daddr @window4 counter reject with icmpx type admin-prohibited\n"
        "        ip6 daddr @window6 counter reject with icmpx type admin-prohibited\n"
        "    }\n"
    )


def ruleset(allowed: list[str], dns: list[str], limit: str = "") -> str:
    """Правила nftables: исходящие соединения только к allowed, DNS — только к dns.

    limit — цепочка окна работ (window_chain) или пустая строка, если времени работ нет.
    """
    return (
        # Пустое объявление + delete: таблица заменяется атомарно, даже если её ещё не было.
        f"table inet {TABLE}\n"
        f"delete table inet {TABLE}\n"
        f"table inet {TABLE} {{\n"
        + nft_set("allowed4", 4, allowed) + nft_set("allowed6", 6, allowed)
        + nft_set("dns4", 4, dns) + nft_set("dns6", 6, dns)
        + limit
        + "    chain output {\n"
        "        type filter hook output priority filter; policy drop;\n"
        '        oifname "lo" accept\n'
        + ("        jump window\n" if limit else "")
        + "        ct state established,related accept\n"
        "        ip daddr @allowed4 accept\n"
        "        ip6 daddr @allowed6 accept\n"
        "        ip daddr @dns4 meta l4proto { tcp, udp } th dport 53 accept\n"
        "        ip6 daddr @dns6 meta l4proto { tcp, udp } th dport 53 accept\n"
        "        udp dport 67 accept\n"
        "        icmpv6 type { nd-neighbor-solicit, nd-neighbor-advert, nd-router-solicit } accept\n"
        "        counter reject with icmpx type admin-prohibited\n"
        "    }\n"
        "}\n"
    )


def marker() -> Path:
    """Файл-отметка «контроль включён»; живёт в каталоге сеанса и исчезает при перезагрузке, как и правила."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime) / "altushka-scope"


def enforced() -> Path | None:
    """Рабочий каталог проекта, для которого включён контроль границ, или None."""
    file = marker()
    return Path(file.read_text().strip()) if file.is_file() else None


def enforce(work: Path) -> int:
    """Включает контроль: домены разрешаются в адреса сейчас, правила действуют до release или перезагрузки."""
    targets = load(work)
    allowed, resolved = [], {}
    for target in targets:
        if network(target) is not None:
            allowed.append(target)
            continue
        resolved[target] = resolve(target)
        allowed += resolved[target]
        if not resolved[target]:
            print(f"Внимание: {target} не разрешается в адрес и останется недоступен")
    if not allowed:
        raise system.AltushkaError("в границах нет ни одного адреса: сначала altushka scope add ЦЕЛЬ")
    hours = window.load(work)
    limit = window_chain(allowed, window.intervals(hours, datetime.now())) if hours else ""
    from . import vpn  # здесь, а не наверху: vpn сам импортирует scope

    tunnel = [address for address in vpn.servers() if address not in allowed]
    if tunnel:
        print(f"Включён режим «только через VPN»: сервер VPN тоже разрешён ({', '.join(tunnel)})")
        allowed += tunnel
    dns = nameservers()
    code = system.run(system.privileged(["nft", "-f", "-"]), stdin_text=ruleset(allowed, dns, limit))
    if code == 0:
        marker().write_text(str(work) + "\n")
        record = {"targets": targets, "resolved": resolved, "dns": dns}
        if tunnel:
            record["vpn"] = tunnel
        if hours:
            record["window"] = str(hours)
        journal.append(work, "scope-enforce", record)
        print(f"Контроль границ включён: исходящие соединения разрешены только к {len(targets)} целям проекта")
        if hours:
            print(window.describe(work))
    return code


def release() -> int:
    """Снимает контроль. Правила удаляются всегда, даже если отметка потеряна."""
    work = enforced()
    code = system.run(system.privileged(["nft", "delete", "table", "inet", TABLE]))
    if code == 0 and work is not None:
        marker().unlink()
        if work.is_dir():
            journal.try_append(work, "scope-release", {})
    if code == 0:
        print("Контроль границ снят")
    return code


def print_list(work: Path) -> None:
    targets = load(work)
    for target in targets:
        print(target)
    state = "включён" if enforced() == work else "выключен"
    print(f"\nЦелей: {len(targets)}. Контроль границ {state}.\n{window.describe(work)}")
