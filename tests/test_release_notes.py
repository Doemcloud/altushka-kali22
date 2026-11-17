import sys

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "tools"))
import release_notes  # noqa: E402

ISO = "altushka-kali-0.2-test-amd64.iso"


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "SHA256SUMS").write_text(
        f"{'a' * 64}  {ISO}\n{'b' * 64}  {ISO}.part00\n{'c' * 64} *{ISO}.part01\n\n")
    return tmp_path


def test_read_sums(folder):
    assert release_notes.read_sums(folder) == {ISO: "a" * 64, f"{ISO}.part00": "b" * 64, f"{ISO}.part01": "c" * 64}


def test_notes_content(folder):
    text = release_notes.notes(folder, "0.2", "test", "3affccb0123456789")
    assert text.startswith("# Altushka-kali 0.2 — образ для установки\n")
    assert "Сборка из коммита `3affccb`. Набор: проверочный" in text
    assert "разбит на 2 части (`part00`…`part01`)" in text
    assert f"cat {ISO}.part* > {ISO}" in text
    assert f"copy /b {ISO}.part00+{ISO}.part01 {ISO}" in text
    assert f"SHA-256 целого образа: `{'a' * 64}`" in text
    assert "../../blob/3affccb0123456789/docs/INSTALL.md" in text


def test_notes_full_toolset(folder):
    assert "kali-linux-default`)" in release_notes.notes(folder, "0.2", "full", "abc")


@pytest.mark.parametrize("sums,error", [
    (f"{'a' * 64}  {ISO}\n", "нет частей"),
    (f"{'b' * 64}  {ISO}.part00\n", "нет суммы целого образа"),
])
def test_notes_errors(tmp_path, sums, error):
    (tmp_path / "SHA256SUMS").write_text(sums)
    with pytest.raises(ValueError, match=error):
        release_notes.notes(tmp_path, "0.2", "test", "abc")


def test_notes_unknown_toolset(folder):
    with pytest.raises(ValueError, match="неизвестный набор"):
        release_notes.notes(folder, "0.2", "huge", "abc")


def test_main(folder, tmp_path, capsys):
    assert release_notes.main(["x", str(folder), "0.2", "test", "abc"]) == 0
    assert capsys.readouterr().out.startswith("# Altushka-kali 0.2")
    assert release_notes.main(["x", str(tmp_path / "missing"), "0.2", "test", "abc"]) == 1
    assert "ошибка" in capsys.readouterr().err
    assert release_notes.main(["x"]) == 2


def test_split_parts_reassemble_to_original(tmp_path):
    """Те же команды, что в workflow и в тексте релиза: split, затем cat, сумма совпадает."""
    import hashlib
    import subprocess
    data = bytes(range(256)) * 4000
    (tmp_path / ISO).write_bytes(data)
    subprocess.run(["split", "-b", "300K", "-d", "-a", "2", ISO, f"{ISO}.part"], cwd=tmp_path, check=True)
    parts = sorted(p.name for p in tmp_path.glob(f"{ISO}.part*"))
    assert parts == [f"{ISO}.part00", f"{ISO}.part01", f"{ISO}.part02", f"{ISO}.part03"]
    (tmp_path / ISO).unlink()
    subprocess.run(["sh", "-c", f"cat {ISO}.part* > {ISO}"], cwd=tmp_path, check=True)
    assert hashlib.sha256((tmp_path / ISO).read_bytes()).hexdigest() == hashlib.sha256(data).hexdigest()
