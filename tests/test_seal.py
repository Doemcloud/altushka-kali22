"""Метки времени RFC 3161: настоящий openssl и локальный сервер меток со своим корневым сертификатом."""
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone

import pytest

from conftest import CHROOT
from test_engagements import env, work  # noqa: F401  (фикстуры)

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
from altushka import cli, engage, journal, report, scope, seal, system  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="нет openssl")

CONFIG = """
[req]
distinguished_name = dn
prompt = no
[dn]
CN = test
[ca]
basicConstraints = critical,CA:TRUE
[tsa_cert]
extendedKeyUsage = critical,timeStamping
[tsa]
default_tsa = main
[main]
serial = {folder}/serial
signer_digest = sha256
default_policy = 1.2.3.4
digests = sha256
"""


def openssl(*args, **kwargs):
    return subprocess.run(["openssl", *map(str, args)], check=True, capture_output=True, **kwargs)


@pytest.fixture(scope="module")
def authority(tmp_path_factory):
    """Каталог с корневым сертификатом ca.pem и сертификатом сервера меток tsa.pem."""
    folder = tmp_path_factory.mktemp("tsa")
    config = folder / "tsa.cnf"
    config.write_text(CONFIG.format(folder=folder))
    (folder / "serial").write_text("01\n")
    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", folder / "ca.key", "-out", folder / "ca.pem",
            "-subj", "/CN=Test CA", "-days", "30", "-config", config, "-extensions", "ca")
    openssl("req", "-newkey", "rsa:2048", "-nodes", "-keyout", folder / "tsa.key", "-out", folder / "tsa.csr",
            "-subj", "/CN=Test TSA", "-config", config)
    openssl("x509", "-req", "-in", folder / "tsa.csr", "-CA", folder / "ca.pem", "-CAkey", folder / "ca.key",
            "-CAcreateserial", "-out", folder / "tsa.pem", "-days", "30", "-extfile", config, "-extensions", "tsa_cert")
    return folder


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        query = self.server.folder / "in.tsq"
        query.write_bytes(self.server.replay or self.rfile.read(int(self.headers["Content-Length"])))
        reply = openssl("ts", "-reply", "-config", self.server.folder / "tsa.cnf", "-queryfile", query,
                        "-signer", self.server.folder / "tsa.pem", "-inkey", self.server.folder / "tsa.key").stdout
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.server.garbage or reply)

    def log_message(self, *args):
        pass


@pytest.fixture
def tsa(authority, work):
    """Запущенный сервер меток; его корневой сертификат — единственный доверенный в «системе»."""
    bundle = system.path(seal.CA_BUNDLE)
    bundle.parent.mkdir(parents=True)
    shutil.copy(authority / "ca.pem", bundle)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.folder, server.garbage, server.replay = authority, None, None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.url = f"http://127.0.0.1:{server.server_port}"
    yield server
    server.shutdown()
    server.server_close()


def rewrite(work, entries):
    """Пересчитывает всю цепочку, как сделал бы тот, кто подделывает журнал."""
    prev, lines = journal.GENESIS, []
    for number, entry in enumerate(entries, start=1):
        entry = {**entry, "n": number, "prev": prev}
        entry["hash"] = prev = journal.digest(entry)
        lines.append(json.dumps(entry, ensure_ascii=False))
    (work / journal.FILE).write_text("\n".join(lines) + "\n")


def test_create_and_check(work, tsa):
    journal.append(work, "note", {"text": "раз"})
    journal.append(work, "note", {"text": "два"})
    target = seal.create(work, tsa.url)
    assert target == work / "seals/000002.tsr"
    entry = journal.read(work)[-1]
    assert entry["type"] == "seal" and entry["data"]["entry"] == 2 and entry["data"]["tsa"] == tsa.url
    moment = datetime.fromisoformat(entry["data"]["time"])
    assert abs((datetime.now(timezone.utc) - moment).total_seconds()) < 60
    journal.append(work, "note", {"text": "после метки"})
    ((ok, text),) = seal.check(work)
    assert ok and "записи 1–2 существовали не позже" in text


def test_check_exposes_recalculated_journal(work, tsa):
    """Главное: пересчитанная цепочка проходит journal.verify, но не проходит сверку с меткой."""
    journal.add_command(work, "hydra ssh://10.0.0.5", 255, None)
    seal.create(work, tsa.url)
    entries = journal.read(work)
    entries[0]["data"]["exit"] = 0
    rewrite(work, entries)
    assert journal.verify(work)[0] is True
    ((ok, text),) = seal.check(work)
    assert not ok and "журнал переписан" in text
    with pytest.raises(system.AltushkaError, match="отчёт не составлен"):
        report.build(work, journal.now())


def test_check_exposes_truncation_lost_and_foreign_files(work, tsa):
    for text in ("раз", "два", "три"):
        journal.append(work, "note", {"text": text})
    target = seal.create(work, tsa.url)
    full = journal.read(work)
    rewrite(work, full[:2])
    assert [ok for ok, _ in seal.check(work)] == [False] and "укорочен" in seal.check(work)[0][1]
    rewrite(work, full)
    target.rename(target.with_name("чужое.tsr"))
    texts = [text for ok, text in seal.check(work) if not ok]
    assert len(texts) == 2 and any("файла нет" in text for text in texts)


def test_untrusted_garbage_and_replayed_replies_are_rejected(work, tsa, authority):
    journal.append(work, "note", {"text": "раз"})
    tsa.garbage = b"<html>captive portal</html>"
    with pytest.raises(system.AltushkaError, match="не прошёл проверку"):
        seal.create(work, tsa.url)
    tsa.garbage = None
    openssl("ts", "-query", "-digest", "0" * 64, "-sha256", "-cert", "-out", authority / "old.tsq")
    tsa.replay = (authority / "old.tsq").read_bytes()  # подпись верная, но чужого хеша
    with pytest.raises(system.AltushkaError, match="не прошёл проверку"):
        seal.create(work, tsa.url)
    tsa.replay = None
    system.path(seal.CA_BUNDLE).write_text("")  # корневого сертификата сервера в системе нет
    with pytest.raises(system.AltushkaError, match="не прошёл проверку"):
        seal.create(work, tsa.url)
    assert not (work / "seals").exists() and len(journal.read(work)) == 1


def test_expired_certificate_keeps_old_seal_valid(work, tsa, authority, monkeypatch):
    """Сертификат сверяется на момент метки, а не на сегодня."""
    journal.append(work, "note", {"text": "раз"})
    target = seal.create(work, tsa.url)
    calls = []
    real = system.capture
    monkeypatch.setattr(system, "capture", lambda cmd: calls.append(cmd) or real(cmd))
    moment = seal.token_time(target)
    assert seal.verify_token(target, ["-digest", journal.read(work)[0]["hash"]]) == moment
    command = calls[-1]
    assert command[command.index("-attime") + 1] == str(int(moment.timestamp()))


def test_create_refuses_empty_or_broken_journal(work, tsa):
    with pytest.raises(system.AltushkaError, match="журнал пуст"):
        seal.create(work, tsa.url)
    journal.append(work, "note", {"text": "раз"})
    file = work / journal.FILE
    file.write_text(file.read_text().replace("раз", "два"))
    with pytest.raises(system.AltushkaError, match="журнал нарушен"):
        seal.create(work, tsa.url)


def test_post_errors(work):
    with pytest.raises(system.AltushkaError, match="http://"):
        seal.post("file:///etc/passwd", b"")
    with pytest.raises(system.AltushkaError, match="недоступен") as plain:
        seal.post("http://127.0.0.1:1", b"")
    assert "scope release" not in str(plain.value)
    scope.marker().write_text(str(work))
    with pytest.raises(system.AltushkaError, match="scope release"):
        seal.post("http://127.0.0.1:1", b"")


def test_missing_openssl(work, monkeypatch):
    monkeypatch.setattr(system, "capture", lambda cmd: (127, ""))
    with pytest.raises(system.AltushkaError, match="openssl"):
        seal.token_time(work / "x.tsr")


def test_cli_seal_and_verify(work, tsa, monkeypatch, capsys):
    monkeypatch.setenv(engage.ENV_NAME, "acme")
    assert cli.main(["journal", "note", "раз"]) == 0
    assert cli.main(["journal", "seal", "--tsa", tsa.url]) == 0
    assert cli.main(["journal", "verify"]) == 0
    assert "не позже" in capsys.readouterr().out
    assert "- метка 000001.tsr" in report.build(work, journal.now())
    (work / "seals/000001.tsr").write_bytes(b"x")
    assert cli.main(["journal", "verify"]) == 1


@pytest.mark.skipif("ALTUSHKA_NET_TESTS" not in os.environ, reason="нужен интернет (включено в CI)")
def test_default_server_works_with_system_certificates(work, monkeypatch):
    """Настоящий сервер по умолчанию и корневые сертификаты Debian."""
    monkeypatch.setattr(system, "ROOT", type(work)("/"))
    journal.append(work, "note", {"text": "раз"})
    try:
        seal.post(seal.DEFAULT_TSA, b"")
    except system.AltushkaError as error:
        if "HTTP Error" not in str(error):
            pytest.skip(str(error))
    seal.create(work, seal.DEFAULT_TSA)
    assert [ok for ok, _ in seal.check(work)] == [True]
