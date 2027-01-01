"""Метки времени RFC 3161: посторонний сервер подтверждает, что журнал в таком виде уже существовал."""
import http.client
import re
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import journal, scope, system

FOLDER = "seals"
DEFAULT_TSA = "http://timestamp.digicert.com"
CA_BUNDLE = "/etc/ssl/certs/ca-certificates.crt"
TIMEOUT = 20
MAX_REPLY = 1 << 20
TIME_RE = re.compile(r"^Time stamp: (\w{3}) +(\d+) (\d\d:\d\d:\d\d)(?:\.\d+)? (\d{4}) GMT$", re.M)


def post(url: str, query: bytes) -> bytes:
    """Отправляет запрос серверу меток. Уходит только хеш: ни команд, ни имён проекта в нём нет."""
    if not url.startswith(("http://", "https://")):
        raise system.AltushkaError(f"адрес сервера меток должен начинаться с http:// или https://: {url}")
    request = urllib.request.Request(url, data=query, headers={"Content-Type": "application/timestamp-query"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as reply:
            return reply.read(MAX_REPLY)
    except (OSError, http.client.HTTPException) as error:
        hint = ""
        if scope.enforced() is not None:
            hint = "; включён контроль границ — сначала altushka scope release"
        raise system.AltushkaError(f"сервер меток {url} недоступен: {error}{hint}") from None


def token_time(token: Path) -> datetime | None:
    """Время внутри метки; None, если это не метка или сервер отказал."""
    code, text = system.capture(["openssl", "ts", "-reply", "-in", str(token), "-text"])
    if code == 127:
        raise system.AltushkaError("не найдена программа: openssl")
    match = TIME_RE.search(text)
    if code != 0 or match is None:
        return None
    return datetime.strptime(" ".join(match.groups()), "%b %d %H:%M:%S %Y").replace(tzinfo=timezone.utc)


def verify_token(token: Path, subject: list[str]) -> datetime | None:
    """Проверяет подпись метки по корневым сертификатам системы; возвращает её время или None.

    subject — с чем сверять: ["-digest", ХЕШ] или ["-queryfile", ЗАПРОС].
    Сертификаты проверяются на момент метки: она остаётся верной и после истечения их срока.
    """
    moment = token_time(token)
    if moment is None:
        return None
    code, _ = system.capture(["openssl", "ts", "-verify", *subject, "-in", str(token), "-attime",
                              str(int(moment.timestamp())), "-CAfile", str(system.path(CA_BUNDLE))])
    return moment if code == 0 else None


def create(work: Path, url: str) -> Path:
    """Получает метку на последнюю запись журнала и сохраняет её в проекте."""
    intact, message = journal.verify(work)
    if not intact:
        raise system.AltushkaError(f"журнал нарушен ({message}); метка не запрошена")
    entries = journal.read(work)
    if not entries:
        raise system.AltushkaError("журнал пуст: подтверждать нечего")
    last = entries[-1]
    with tempfile.TemporaryDirectory() as tmp:
        query, reply = Path(tmp) / "query.tsq", Path(tmp) / "reply.tsr"
        code, _ = system.capture(["openssl", "ts", "-query", "-digest", last["hash"], "-sha256", "-cert",
                                  "-out", str(query)])
        if code != 0:
            raise system.AltushkaError("openssl не смог составить запрос метки")
        reply.write_bytes(post(url, query.read_bytes()))
        moment = verify_token(reply, ["-queryfile", str(query)])
        if moment is None:
            raise system.AltushkaError(f"ответ {url} не прошёл проверку; метка не сохранена")
        target = work / FOLDER / f"{last['n']:06d}.tsr"
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(reply.read_bytes())
    journal.append(work, "seal", {"entry": last["n"], "file": f"{FOLDER}/{target.name}", "tsa": url,
                                  "time": moment.isoformat()})
    return target


def check(work: Path) -> list[tuple[bool, str]]:
    """Сверяет метки с журналом; цепочка журнала к этому моменту уже проверена."""
    entries = journal.read(work)
    hashes = {entry["n"]: entry["hash"] for entry in entries}
    files = {file.name: file for file in (work / FOLDER).glob("*.tsr")}
    expected = {Path(entry["data"]["file"]).name for entry in entries if entry["type"] == "seal"}
    results = []
    for name in sorted(expected | set(files)):
        label = f"метка {name}"
        number = int(name[:-4]) if name[:-4].isdecimal() else None
        if name not in files:
            results.append((False, f"{label}: файла нет, хотя журнал о ней помнит"))
        elif number not in hashes:
            results.append((False, f"{label}: такой записи в журнале нет — журнал укорочен"))
        else:
            moment = verify_token(files[name], ["-digest", hashes[number]])
            results.append((True, f"{label}: записи 1–{number} существовали не позже {moment:%Y-%m-%d %H:%M:%S} UTC")
                           if moment else (False, f"{label}: не подходит к записи {number} — журнал переписан"
                                                  " или метка испорчена"))
    return results
