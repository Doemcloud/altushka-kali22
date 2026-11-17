"""Режим «только через VPN»: весь исходящий трафик идёт через туннель, иначе не идёт никуда."""
import json
import os
from pathlib import Path

from . import scope, system

TABLE = "altushka_vpn"
TUNNELS = ("tun*", "wg*", "ppp*", "tap*")
LAN4 = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
LAN6 = ("fc00::/7", "fe80::/10")


def marker() -> Path:
    """Отметка «режим включён» с его параметрами; живёт до перезагрузки, как и правила."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return Path(runtime) / "altushka-vpn.json"


def state() -> dict | None:
    """Параметры включённого режима ({"servers": [...], "lan": bool}) или None."""
    file = marker()
    return json.loads(file.read_text()) if file.is_file() else None


def servers() -> list[str]:
    """Адреса серверов VPN, если режим включён; их же разрешает контроль границ."""
    current = state()
    return current["servers"] if current else []


def detect_wireguard() -> list[str]:
    """Адреса серверов из активных туннелей WireGuard (`wg show all endpoints`)."""
    code, out = system.capture(system.privileged(["wg", "show", "all", "endpoints"]))
    if code != 0:
        return []
    found = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 3 or parts[2] == "(none)":
            continue
        host = parts[2].rsplit(":", 1)[0].strip("[]")
        if scope.network(host) is not None and host not in found:
            found.append(host)
    return found


def resolve_servers(names: list[str]) -> list[str]:
    """Адреса серверов: IP как есть, домены — разрешённые сейчас (потом DNS вне туннеля будет закрыт)."""
    found = []
    for name in names:
        target = scope.normalize(name)
        net = scope.network(target)
        if net is not None and net.num_addresses != 1:
            raise system.AltushkaError(f"сервер VPN — это один адрес, а не подсеть: {name}")
        addresses = [target] if net is not None else scope.resolve(target)
        if not addresses:
            raise system.AltushkaError(f"не удалось разрешить {target}: укажите адрес сервера VPN")
        found += [address for address in addresses if address not in found]
    return found


def ruleset(addresses: list[str], lan: bool) -> str:
    """Правила nftables: наружу — только в туннель, к серверу VPN и (по желанию) в локальную сеть."""
    tunnels = "".join(f'        oifname "{name}" accept\n' for name in TUNNELS)
    local = ""
    if lan:
        local = (f"        ip daddr {{ {', '.join(LAN4)} }} accept\n"
                 f"        ip6 daddr {{ {', '.join(LAN6)} }} accept\n")
    return (
        f"table inet {TABLE}\n"
        f"delete table inet {TABLE}\n"
        f"table inet {TABLE} {{\n"
        + scope.nft_set("servers4", 4, addresses) + scope.nft_set("servers6", 6, addresses)
        + "    chain output {\n"
        "        type filter hook output priority filter; policy drop;\n"
        '        oifname "lo" accept\n'
        + tunnels
        + "        ip daddr @servers4 accept\n"
        "        ip6 daddr @servers6 accept\n"
        + local
        + "        udp dport { 67, 547 } accept\n"
        "        icmpv6 type { nd-neighbor-solicit, nd-neighbor-advert, nd-router-solicit } accept\n"
        "        counter reject with icmpx type admin-prohibited\n"
        "    }\n"
        "}\n"
    )


def lock(names: list[str], lan: bool) -> int:
    addresses = resolve_servers(names) if names else detect_wireguard()
    if not addresses:
        raise system.AltushkaError("не указан сервер VPN и нет активного WireGuard: altushka vpn lock АДРЕС_СЕРВЕРА")
    code = system.run(system.privileged(["nft", "-f", "-"]), stdin_text=ruleset(addresses, lan))
    if code != 0:
        return code
    marker().write_text(json.dumps({"servers": addresses, "lan": lan}) + "\n")
    print(f"Режим «только через VPN» включён. Вне туннеля разрешены только: {', '.join(addresses)}"
          + (" и локальная сеть" if lan else ""))
    if scope.enforced() is not None:
        print("Включён контроль границ: выполните altushka scope enforce, чтобы он тоже пропускал сервер VPN")
    return 0


def unlock() -> int:
    """Снимает режим. Правила удаляются всегда, даже если отметка потеряна."""
    code = system.run(system.privileged(["nft", "delete", "table", "inet", TABLE]))
    if code == 0:
        marker().unlink(missing_ok=True)
        print("Режим «только через VPN» выключен")
    return code


def print_status() -> int:
    current = state()
    if current is None:
        print("Режим «только через VPN» выключен")
        return 1
    print(f"Режим «только через VPN» включён\nСерверы VPN: {', '.join(current['servers'])}\n"
          f"Локальная сеть: {'разрешена' if current['lan'] else 'закрыта'}")
    return 0
