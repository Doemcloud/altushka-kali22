"""Точка входа команды `altushka`."""
import argparse
import sys

from . import doctor, engage, firewall, installer, journal, profiles, report, scope, system, vpn, welcome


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

    e = sub.add_parser("engage", help="проекты заказчиков в зашифрованных хранилищах").add_subparsers(
        dest="action", required=True)
    e.add_parser("list", help="список проектов")
    for action, text in (("new", "создать проект"), ("open", "открыть"), ("close", "закрыть и зашифровать"),
                         ("shell", "оболочка проекта с журналом команд")):
        e.add_parser(action, help=text).add_argument("name")

    s = sub.add_parser("scope", help="границы работ проекта")
    s.add_argument("-e", "--engagement", metavar="ИМЯ", help="проект (по умолчанию — текущая оболочка проекта)")
    s = s.add_subparsers(dest="action", required=True)
    s.add_parser("list", help="цели проекта")
    for action, text in (("add", "добавить цель"), ("remove", "убрать цель"), ("check", "входит ли цель в границы")):
        s.add_parser(action, help=text).add_argument("target")
    s.add_parser("enforce", help="выпускать трафик только к целям проекта")
    s.add_parser("release", help="снять ограничение трафика")

    j = sub.add_parser("journal", help="журнал действий проекта")
    j.add_argument("-e", "--engagement", metavar="ИМЯ", help="проект (по умолчанию — текущая оболочка проекта)")
    j = j.add_subparsers(dest="action", required=True)
    show = j.add_parser("show", help="показать журнал")
    show.add_argument("-n", "--last", type=int, default=0, metavar="N", help="только последние N записей")
    j.add_parser("verify", help="проверить, что журнал не правили")
    j.add_parser("note", help="добавить заметку").add_argument("text", nargs="+")
    add = j.add_parser("add", help="записать команду (вызывается оболочкой проекта)")
    add.add_argument("--exit", type=int, default=0, dest="exit_code")
    add.add_argument("--started", type=int)
    add.add_argument("text")

    r = sub.add_parser("report", help="черновик отчёта по проекту в Markdown")
    r.add_argument("-e", "--engagement", metavar="ИМЯ", help="проект (по умолчанию — текущая оболочка проекта)")
    r.add_argument("--stdout", action="store_true", help="напечатать, а не сохранять в reports/")

    v = sub.add_parser("vpn", help="режим «только через VPN»").add_subparsers(dest="action", required=True)
    lock = v.add_parser("lock", help="выпускать трафик только через туннель VPN")
    lock.add_argument("servers", nargs="*", metavar="СЕРВЕР", help="адрес или домен сервера VPN (по умолчанию — из WireGuard)")
    lock.add_argument("--allow-lan", action="store_true", help="разрешить локальную сеть (принтер, NAS)")
    v.add_parser("unlock", help="выключить режим")
    v.add_parser("status", help="включён ли режим; код 0 — да, 1 — нет")
    return parser


def run_vpn(args: argparse.Namespace) -> int:
    if args.action == "lock":
        return vpn.lock(args.servers, args.allow_lan)
    return vpn.unlock() if args.action == "unlock" else vpn.print_status()


def run_report(args: argparse.Namespace) -> int:
    work = engage.current(args.engagement)
    if args.stdout:
        print(report.build(work, journal.now()), end="")
        return 0
    target = report.create(work)
    print(f"Черновик отчёта: {target}")
    return 0


def run_engage(args: argparse.Namespace) -> int:
    if args.action == "list":
        engage.print_list()
        return 0
    actions = {"new": engage.create, "open": engage.open_, "close": engage.close, "shell": engage.shell}
    return actions[args.action](args.name)


def run_scope(args: argparse.Namespace) -> int:
    if args.action == "release":
        return scope.release()
    work = engage.current(args.engagement)
    if args.action == "enforce":
        return scope.enforce(work)
    if args.action == "list":
        scope.print_list(work)
        return 0
    if args.action == "check":
        inside = scope.contains(work, args.target)
        print(f"{args.target}: {'в границах работ' if inside else 'ВНЕ границ работ'}")
        return 0 if inside else 1
    changed = (scope.add if args.action == "add" else scope.remove)(work, args.target)
    print({("add", True): "Добавлено", ("add", False): "Уже в списке",
           ("remove", True): "Убрано", ("remove", False): "Такой цели нет"}[args.action, changed])
    if changed and scope.enforced() == work:
        print("Контроль границ включён со старым списком. Обновить правила: altushka scope enforce")
    return 0


def run_journal(args: argparse.Namespace) -> int:
    work = engage.current(args.engagement)
    if args.action == "show":
        journal.print_entries(work, args.last)
    elif args.action == "note":
        journal.append(work, "note", {"text": " ".join(args.text)})
    elif args.action == "add":
        journal.add_command(work, args.text, args.exit_code, args.started)
    else:
        intact, message = journal.verify(work)
        print(message)
        return 0 if intact else 1
    return 0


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
    if args.command == "engage":
        return run_engage(args)
    if args.command == "scope":
        return run_scope(args)
    if args.command == "journal":
        return run_journal(args)
    if args.command == "report":
        return run_report(args)
    if args.command == "vpn":
        return run_vpn(args)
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
