#!/usr/bin/env python3
"""Собирает изображения для документации (docs/images).

Схемы рисуются из docs/images/src/*.svg. Примеры работы в терминале не нарисованы вручную:
команды `altushka` выполняются во временной «песочнице», а их настоящий вывод превращается в картинку.
В песочнице подменены только шифрование, файрвол, DNS, сервер меток времени и часы.

Запуск:  python3 tools/render_docs.py [корень_репозитория]
"""
import contextlib
import io
import itertools
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

import render_assets

LIB = Path("config/variant-altushka/includes.chroot/usr/lib/altushka-kali")
IMAGES = Path("docs/images")
CHAR_WIDTH, LINE_HEIGHT, PADDING, TITLE_BAR = 8.45, 20, 18, 34
DIAGRAM_WIDTH = 1200


def terminal_svg(title: str, lines: list[str], comments: bool = True) -> tuple[str, int, int]:
    """Рисует окно терминала с текстом; возвращает (svg, ширина, высота).

    comments: строки «# …» — пояснения к примеру, их текст приглушается.
    """
    width = round(max(len(line) for line in [title, *lines]) * CHAR_WIDTH) + 2 * PADDING
    height = TITLE_BAR + len(lines) * LINE_HEIGHT + 2 * PADDING
    rows = []
    for index, line in enumerate(lines):
        y = TITLE_BAR + PADDING + index * LINE_HEIGHT + 14
        if line.startswith("$ "):
            body = f'<tspan fill="#ff4fa3">$</tspan><tspan fill="#ffffff"> {escape(line[2:])}</tspan>'
        else:
            color = "#9a86ad" if comments and line.startswith("# ") else "#ecdff5"
            body = f'<tspan fill="{color}">{escape(line)}</tspan>'
        rows.append(f'<text x="{PADDING}" y="{y}">{body}</text>')
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">\n'
        f'<rect width="{width}" height="{height}" rx="10" fill="#10081a" stroke="#a259ff" stroke-width="2"/>\n'
        f'<path d="M1 {TITLE_BAR} V11 a10 10 0 0 1 10 -10 H{width - 11} a10 10 0 0 1 10 10 V{TITLE_BAR} Z" fill="#241336"/>\n'
        '<circle cx="20" cy="17" r="6" fill="#ff5470"/><circle cx="40" cy="17" r="6" fill="#ffb86b"/>'
        '<circle cx="60" cy="17" r="6" fill="#5ff2a8"/>\n'
        f'<text x="{width / 2}" y="22" text-anchor="middle" font-family="DejaVu Sans Mono, monospace" '
        f'font-size="13" fill="#9a86ad">{escape(title)}</text>\n'
        '<g font-family="DejaVu Sans Mono, monospace" font-size="14" xml:space="preserve">\n'
        + "\n".join(rows) + "\n</g>\n</svg>\n"
    )
    return svg, width, height


class DemoClock(datetime):
    """Часы для примера окна работ: вечер вторника, до начала окна."""

    @classmethod
    def now(cls, tz=None):
        return cls(2026, 11, 17, 21, 15, tzinfo=tz)


def demo_scenes(sandbox: Path) -> dict[str, list[str]]:
    """Выполняет настоящие команды altushka в песочнице; возвращает строки терминала по сценам."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / LIB))
    from altushka import cli, engage, journal, scope, seal, system, window

    home = sandbox / "home/kali"
    runtime = sandbox / "run"
    for directory in (home, runtime, sandbox / "etc"):
        directory.mkdir(parents=True)
    (sandbox / "etc/resolv.conf").write_text("nameserver 192.168.1.1\n")
    release = Path(__file__).resolve().parent.parent / LIB.parents[2] / "etc/altushka-release"
    (sandbox / "etc/altushka-release").write_text(release.read_text())
    clock = (f"2026-11-17T04:{minute:02d}:00+00:00" for minute in itertools.count(1))
    mounted = set()

    def fake_run(cmd, stdin_text=None, env=None, cwd=None):
        if cmd[0] == "gocryptfs" and "-init" not in cmd:
            mounted.add(cmd[-1])
        return 0

    def call(*argv: str) -> list[str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            cli.main(list(argv))
        return ["$ altushka " + " ".join(argv), *out.getvalue().replace(str(sandbox), "").splitlines()]

    patches = (
        mock.patch.dict(os.environ, {"HOME": str(home), "XDG_RUNTIME_DIR": str(runtime)}),
        mock.patch.object(system, "ROOT", sandbox),
        mock.patch.object(system, "run", fake_run),
        mock.patch.object(os.path, "ismount", lambda path: str(path) in mounted),
        mock.patch.object(journal, "now", lambda: next(clock)),
        mock.patch.object(window, "datetime", DemoClock),
        mock.patch.object(seal, "post", lambda url, query: b""),
        mock.patch.object(seal, "verify_token",
                          lambda token, subject: datetime(2026, 11, 17, 4, 15, 2, tzinfo=timezone.utc)),
        mock.patch.object(scope, "resolve", lambda name: {"vpn.acme.example": ["198.51.100.7"]}.get(name, ["203.0.113.40"])),
    )
    with contextlib.ExitStack() as stack:
        for patch in patches:
            stack.enter_context(patch)
        scenes = {"example-engage": call("engage", "new", "acme") + [""] + call("engage", "list")}
        stack.enter_context(mock.patch.dict(os.environ, {engage.ENV_NAME: "acme"}))
        scenes["example-scope"] = (
            call("scope", "add", "10.10.20.0/24") + call("scope", "add", "portal.acme.example")
            + call("scope", "check", "10.10.20.15") + call("scope", "check", "10.10.21.15") + [""]
            + call("scope", "enforce") + [""] + call("scope", "list")
        )
        work = engage.current(None)
        for command, code in (("nmap -sV 10.10.20.15", 0), ("curl -sI https://portal.acme.example", 0),
                              ("hydra -L users.txt -P top100.txt ssh://10.10.20.15", 255)):
            journal.add_command(work, command, code, None)
        call("journal", "note", "на 10.10.20.15 открыт SSH со слабым паролем")
        scenes["example-journal"] = call("journal", "show") + [""] + call("journal", "verify")
        scenes["example-trace"] = (
            call("trace", "add", "file", "10.10.20.15", "/tmp/linpeas.sh")
            + call("trace", "add", "account", "dc01", "pentest_svc") + call("trace", "clean", "9", "удалён")
            + [""] + call("trace", "list")
        )
        with mock.patch.dict(os.environ):
            del os.environ[engage.ENV_NAME]
            scenes["example-trace"] += [""] + call("engage", "close", "acme", "--final")
        scenes["example-seal"] = call("journal", "seal") + [""] + call("journal", "verify")
        scenes["example-window"] = (call("scope", "window", "22:00-06:00", "пн-пт") + [""] + call("scope", "enforce"))
        call("scope", "window", "off")
        saved = call("report")
        draft = sorted((work / "reports").glob("*.md"))[-1]
        body = draft.read_text(encoding="utf-8").splitlines()
        cut = body.index("## Записи сеансов")
        scenes["example-report"] = saved + ["", f"$ cat reports/{draft.name}", *body[:cut - 1], "…"]
        # Для примера проверки журнал портится уже после отчёта.
        file = work / journal.FILE
        file.write_text(file.read_text(encoding="utf-8").replace('"exit": 255', '"exit": 0'), encoding="utf-8")
        scenes["example-journal"] += ["", "# кто-то исправил в файле журнала код выхода hydra с 255 на 0",
                                      *call("journal", "verify")]
        scenes["example-vpn"] = (call("vpn", "lock", "vpn.acme.example") + [""] + call("vpn", "status") + [""]
                                 + call("scope", "enforce"))
        prepare_doctor(sandbox, home)
        stack.enter_context(mock.patch.object(system, "capture", fake_capture))
        scenes["example-doctor"] = call("doctor")
    return scenes


def prepare_doctor(sandbox: Path, home: Path) -> None:
    """Система для примера `altushka doctor`: защита включена, но есть что исправить."""
    chroot = Path(__file__).resolve().parent.parent / LIB.parents[2]
    files = {
        "etc/ufw/ufw.conf": "ENABLED=yes\n",
        "sys/module/apparmor/parameters/enabled": "Y\n",
        "etc/apt/sources.list": "deb http://http.kali.org/kali kali-rolling main non-free non-free-firmware contrib\n",
        # слушает 0.0.0.0:4444 — забытый листенер
        "proc/net/tcp": "  sl  local_address rem_address   st\n   0: 00000000:115C 00000000:0000 0A 0\n",
    }
    sysctl = "etc/sysctl.d/60-altushka-hardening.conf"
    files[sysctl] = (chroot / sysctl).read_text()
    for line in files[sysctl].splitlines():
        if "=" in line and not line.startswith("#"):
            key, value = (part.strip() for part in line.split("=", 1))
            files["proc/sys/" + key.replace(".", "/")] = value + "\n"
    for name, text in files.items():
        (sandbox / name).parent.mkdir(parents=True, exist_ok=True)
        (sandbox / name).write_text(text)
    (home / ".zsh_history").write_text(": 1794888000:0;nmap -sV 10.10.20.15\n: 1794888060:0;mysql -u root -pWinter2026 crm\n")


def fake_capture(cmd: list[str]) -> tuple[int, str]:
    """Ответы системных команд для примера doctor: диск зашифрован, SSH остановлен."""
    if cmd[0] == "lsblk":
        return 0, "disk\npart\ncrypt\n"
    return 3, ""


def svg_size(file: Path) -> tuple[int, int]:
    """Размер PNG для схемы: ширина DIAGRAM_WIDTH, высота по пропорциям viewBox."""
    head = file.read_text(encoding="utf-8").split(">", 1)[0]
    _, _, width, height = (float(value) for value in head.split('viewBox="', 1)[1].split('"', 1)[0].split())
    return DIAGRAM_WIDTH, round(DIAGRAM_WIDTH * height / width)


def build(root: Path) -> list[Path]:
    """Рендерит все схемы и примеры; возвращает созданные PNG."""
    created = []
    for source in sorted((root / IMAGES / "src").glob("*.svg")):
        target = root / IMAGES / (source.stem + ".png")
        render_assets.render_svg(source, target, *svg_size(source))
        created.append(target)
    with tempfile.TemporaryDirectory() as tmp:
        for name, lines in demo_scenes(Path(tmp) / "sandbox").items():
            title = "kali@altushka: ~" if name == "example-doctor" else "kali@altushka: ~/engagements/acme"
            svg, width, height = terminal_svg(title, lines,
                                              comments=name != "example-report")
            source = Path(tmp) / f"{name}.svg"
            source.write_text(svg, encoding="utf-8")
            target = root / IMAGES / f"{name}.png"
            render_assets.render_svg(source, target, width * 2, height * 2)
            created.append(target)
    return created


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    for path in build(root):
        print(path.relative_to(root))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
