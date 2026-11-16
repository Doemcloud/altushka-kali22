"""Точка входа команды `altushka`."""
import argparse
import sys

from . import doctor, firewall, installer, profiles, system, welcome


def update() -> int:
    system.require_root()
    return system.run(["apt-get", "update"]) or system.run(["apt-get", "full-upgrade"])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="altushka", description="Утилиты Altushka-kali")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("version", help="версия дистрибутива")
    sub.add_parser("doctor", help="проверить защитные настройки системы")
    sub.add_parser("update", help="обновить систему (apt full-upgrade)")
    sub.add_parser("install", help="установить систему на диск (из live-режима)")

    w = sub.add_parser("welcome", help="окно приветствия")
    w.add_argument("--once", action="store_true", help="не показывать, если уже показывалось")

    p = sub.add_parser("profile", help="наборы инструментов").add_subparsers(dest="action", required=True)
    p.add_parser("list", help="список профилей")
    p.add_parser("show", help="состав профиля").add_argument("name")
    for action, text in (("install", "установить профили"), ("remove", "удалить профили")):
        p.add_parser(action, help=text).add_argument("names", nargs="+", metavar="name")

    port = sub.add_parser("port", help="открыть или закрыть входящий порт").add_subparsers(dest="action", required=True)
    for action in ("open", "close"):
        a = port.add_parser(action)
        a.add_argument("port", type=int)
        a.add_argument("proto", nargs="?", default="tcp", choices=firewall.PROTOCOLS)
    return parser


def dispatch(args: argparse.Namespace) -> int:
    if args.command == "version":
        print(f"Altushka-kali {system.version()}")
        return 0
    if args.command == "doctor":
        return doctor.run()
    if args.command == "update":
        return update()
    if args.command == "install":
        return installer.launch()
    if args.command == "welcome":
        return welcome.run(args.once)
    if args.command == "port":
        action = firewall.open_port if args.action == "open" else firewall.close_port
        return action(args.port, args.proto)
    if args.action == "list":
        profiles.print_list()
        return 0
    if args.action == "show":
        profiles.print_details(args.name)
        return 0
    return profiles.install(args.names) if args.action == "install" else profiles.remove(args.names)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return dispatch(args)
    except system.AltushkaError as error:
        print(f"altushka: {error}", file=sys.stderr)
        return 1
