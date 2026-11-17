import shutil
import sys

import pytest
import yaml

from conftest import REPO

sys.path.insert(0, str(REPO / "tools"))
import set_version  # noqa: E402


CURRENT = (REPO / set_version.RELEASE_FILE).read_text().strip()


@pytest.fixture
def tree(tmp_path):
    for rel in (set_version.RELEASE_FILE, set_version.BRANDING_FILE):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / rel, tmp_path / rel)
    return tmp_path


def strings(tree):
    return yaml.safe_load((tree / set_version.BRANDING_FILE).read_text())["strings"]


def test_set_version_updates_release_and_branding(tree):
    old = set_version.set_version(tree, "2026.1")
    assert old == (REPO / set_version.RELEASE_FILE).read_text().strip()
    assert (tree / set_version.RELEASE_FILE).read_text() == "2026.1\n"
    s = strings(tree)
    assert s["version"] == s["shortVersion"] == "2026.1"
    assert s["versionedName"] == "Altushka-kali 2026.1" and s["shortVersionedName"] == "Altushka 2026.1"
    assert s["productName"] == "Altushka-kali"


def test_set_version_rejects_bad_version(tree):
    with pytest.raises(ValueError):
        set_version.set_version(tree, "v2")
    assert (tree / set_version.RELEASE_FILE).read_text() == (REPO / set_version.RELEASE_FILE).read_text()


def test_set_version_detects_desynced_branding(tree):
    path = tree / set_version.BRANDING_FILE
    path.write_text(path.read_text().replace(f'shortVersion: "{CURRENT}"', 'shortVersion: "9"'))
    with pytest.raises(RuntimeError, match="найдена 3 раз"):
        set_version.set_version(tree, "9.9")


def test_main(tree, capsys):
    assert set_version.main(["set_version.py", "9.9", str(tree)]) == 0
    assert capsys.readouterr().out == f"{CURRENT} -> 9.9\n"
    assert set_version.main(["set_version.py", "bad", str(tree)]) == 1
    assert set_version.main(["set_version.py"]) == 2
