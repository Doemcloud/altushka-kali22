"""Временное открытие входящих портов в ufw (листенеры, reverse shell в лаборатории)."""
from . import system

PROTOCOLS = ("tcp", "udp")


def _rule(port: int, proto: str) -> str:
    if not 1 <= port <= 65535:
        raise system.AltushkaError(f"порт вне диапазона 1–65535: {port}")
    if proto not in PROTOCOLS:
        raise system.AltushkaError(f"протокол должен быть tcp или udp, а не «{proto}»")
    return f"{port}/{proto}"


def open_port(port: int, proto: str) -> int:
    rule = _rule(port, proto)
    system.require_root()
    return system.run(["ufw", "allow", rule])


def close_port(port: int, proto: str) -> int:
    rule = _rule(port, proto)
    system.require_root()
    return system.run(["ufw", "delete", "allow", rule])
