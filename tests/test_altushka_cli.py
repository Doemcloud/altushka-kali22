import json
import os
import subprocess
import sys

import pytest

from conftest import CHROOT

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
from altushka import cli, doctor, firewall, installer, profiles, system, welcome  # noqa: E402

SYSCTL = "/etc/sysctl.d/60-altushka-hardening.conf"


@pytest.fixture
def root(tmp_path, monkeypatch, stubs):
    """Пустая поддельная система + PATH с заглушками команд."""
    r = tmp_path / "root"
    (r / "usr/share/altushka-kali/profiles").mkdir(parents=True)
    for name, pkgs in (("web", ["pkg-web", "pkg-db"]), ("dfir", ["pkg-dfir"])):
        (r / f"usr/share/altushka-kali/profiles/{name}.json").write_text(
            json.dumps({"title": name.upper(), "description": f"desc {name}", "packages": pkgs}))
    monkeypatch.setattr(system, "ROOT", r)
    monkeypatch.setenv("PATH", stubs.path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    return r


def put(root, path, text):
    file = root / path.lstrip("/")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


# ---------- system ----------

def test_path_is_inside_root(root):
    assert system.path("/etc/x") == root / "etc/x"


def test_run_returns_code_and_reports_missing_program(root, stubs):
    stubs("tool", exit_code=3)
    assert system.run(["tool", "a"]) == 3
    with pytest.raises(system.AltushkaError, match="не найдена программа: nope-x"):
        system.run(["nope-x"])


def test_capture_output_and_missing_program(root):
    assert system.capture(["echo", "hi"]) == (0, "hi\n")
    assert system.capture(["nope-x"]) == (127, "")


def test_require_root(root, monkeypatch):
    system.require_root()
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    with pytest.raises(system.AltushkaError, match="sudo"):
        system.require_root()


def test_is_live_and_version(root):
    assert not system.is_live()
    assert system.version() == "unknown"
    (root / "run/live/medium").mkdir(parents=True)
    put(root, "/etc/altushka-release", "0.1\n")
    assert system.is_live()
    assert system.version() == "0.1"


# ---------- profiles ----------

def test_load_all_and_get(root):
    assert list(profiles.load_all()) == ["dfir", "web"]
    assert profiles.get("web").packages == ("pkg-web", "pkg-db")
    with pytest.raises(system.AltushkaError, match="нет профиля «zzz»; доступны: dfir, web"):
        profiles.get("zzz")


def script(stubs, name, body):
    path = stubs.bindir / name
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)


def test_is_installed(root, stubs):
    script(stubs, "dpkg-query", 'case "$3" in pkg-dfir) printf "install ok installed";; *) exit 1;; esac\n')
    assert profiles.is_installed(profiles.get("dfir"))
    assert not profiles.is_installed(profiles.get("web"))


def test_split_available(root, stubs):
    script(stubs, "apt-cache", '[ "$2" = pkg-web ] && echo "Package: pkg-web" || exit 100\n')
    assert profiles.split_available(["pkg-web", "pkg-db"]) == (["pkg-web"], ["pkg-db"])


def test_install_skips_missing_packages(root, stubs, capsys):
    script(stubs, "apt-cache", '[ "$2" = pkg-db ] && exit 100; echo "Package: $2"\n')
    stubs("apt-get")
    assert profiles.install(["web", "dfir"]) == 0
    assert stubs.calls() == ["apt-get install -y pkg-web pkg-dfir"]
    assert "pkg-db" in capsys.readouterr().out


def test_install_fails_when_nothing_available_or_not_root(root, stubs, monkeypatch):
    script(stubs, "apt-cache", "exit 100\n")
    with pytest.raises(system.AltushkaError, match="ни одного пакета"):
        profiles.install(["web"])
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    with pytest.raises(system.AltushkaError, match="sudo"):
        profiles.install(["web"])


def test_remove(root, stubs, capsys):
    stubs("apt-get")
    assert profiles.remove(["web"]) == 0
    assert stubs.calls() == ["apt-get remove -y pkg-web pkg-db"]
    assert "autoremove" in capsys.readouterr().out


def test_print_list_and_details(root, stubs, capsys):
    script(stubs, "dpkg-query", 'case "$3" in pkg-dfir) printf "install ok installed";; *) exit 1;; esac\n')
    profiles.print_list()
    out = capsys.readouterr().out
    assert "[*] dfir" in out and "[ ] web" in out
    profiles.print_details("web")
    assert "pkg-db" in capsys.readouterr().out


# ---------- firewall ----------

def test_open_and_close_port(root, stubs):
    stubs("ufw")
    assert firewall.open_port(4444, "tcp") == 0
    assert firewall.close_port(53, "udp") == 0
    assert stubs.calls() == ["ufw allow 4444/tcp", "ufw delete allow 53/udp"]


@pytest.mark.parametrize("port,proto", [(0, "tcp"), (70000, "tcp"), (80, "icmp")])
def test_port_validation(root, stubs, port, proto):
    stubs("ufw")
    with pytest.raises(system.AltushkaError):
        firewall.open_port(port, proto)
    assert stubs.calls() == []


# ---------- doctor ----------

def test_parse_sysctl():
    assert doctor.parse_sysctl("# c\na.b = 1\n\nx=2 3\n") == {"a.b": "1", "x": "2 3"}


def test_check_firewall(root):
    assert not doctor.check_firewall().ok
    put(root, "/etc/ufw/ufw.conf", "ENABLED=no\n")
    assert not doctor.check_firewall().ok
    put(root, "/etc/ufw/ufw.conf", "ENABLED=yes\n")
    assert doctor.check_firewall().ok


def test_check_sysctl(root):
    assert not doctor.check_sysctl().ok
    put(root, SYSCTL, "kernel.kptr_restrict = 2\nfs.suid_dumpable = 0\n")
    put(root, "/proc/sys/kernel/kptr_restrict", "2\n")
    result = doctor.check_sysctl()
    assert not result.ok and "fs.suid_dumpable" in result.detail and "kptr" not in result.detail
    put(root, "/proc/sys/fs/suid_dumpable", "0\n")
    assert doctor.check_sysctl().ok


def test_check_apparmor(root):
    assert not doctor.check_apparmor().ok
    put(root, "/sys/module/apparmor/parameters/enabled", "Y\n")
    assert doctor.check_apparmor().ok


def test_check_encryption(root, stubs):
    script(stubs, "lsblk", "printf 'disk\\npart\\n'\n")
    assert not doctor.check_encryption().ok
    script(stubs, "lsblk", "printf 'disk\\npart\\ncrypt\\n'\n")
    assert doctor.check_encryption().ok
    script(stubs, "lsblk", "printf 'disk\\n'\n")
    (root / "run/live/medium").mkdir(parents=True)
    assert doctor.check_encryption().ok  # в live-режиме не проверяется


def test_check_ssh(root, stubs):
    stubs("systemctl", exit_code=3)
    assert doctor.check_ssh().ok
    stubs("systemctl", exit_code=0)
    assert not doctor.check_ssh().ok


def test_check_repo(root):
    assert not doctor.check_repo().ok
    put(root, "/etc/apt/sources.list.d/kali.sources", "Suites: kali-rolling\n")
    assert doctor.check_repo().ok


def test_doctor_run_exit_codes(root, monkeypatch, capsys):
    good = lambda: doctor.Check("a", True, "fine")
    bad = lambda: doctor.Check("b", False, "broken")
    monkeypatch.setattr(doctor, "CHECKS", (good,))
    assert doctor.run() == 0
    monkeypatch.setattr(doctor, "CHECKS", (good, bad))
    assert doctor.run() == 1
    assert "[!!] b: broken" in capsys.readouterr().out


# ---------- installer ----------

def test_installer_refuses_outside_live(root):
    with pytest.raises(system.AltushkaError, match="live"):
        installer.launch()


def test_installer_runs_calamares_between_xhost_calls(root, stubs):
    (root / "run/live/medium").mkdir(parents=True)
    stubs("xhost")
    stubs("pkexec", exit_code=5)
    assert installer.launch() == 5
    assert stubs.calls() == ["xhost +si:localuser:root", "pkexec calamares", "xhost -si:localuser:root"]


# ---------- welcome ----------

def test_welcome_without_kdialog_prints_hint(root, capsys):
    assert welcome.run(once=False) == 0
    assert "altushka profile list" in capsys.readouterr().out


def test_choose_profiles_offers_only_missing(root, stubs):
    script(stubs, "dpkg-query", 'case "$3" in pkg-dfir) printf "install ok installed";; *) exit 1;; esac\n')
    script(stubs, "kdialog", f'echo "$@" > {stubs.bindir}/kd.args; printf "web\\n"\n')
    assert welcome.choose_profiles() == ["web"]
    args = (stubs.bindir / "kd.args").read_text()
    assert "--checklist" in args and "web WEB" in args and "dfir DFIR" not in args


def test_choose_profiles_cancel_and_all_installed(root, stubs):
    script(stubs, "dpkg-query", "exit 1\n")
    stubs("kdialog", exit_code=1)
    assert welcome.choose_profiles() == []
    script(stubs, "dpkg-query", 'printf "install ok installed"\n')
    assert welcome.choose_profiles() == []
    assert "--msgbox" in stubs.calls()[-1]


def test_welcome_installs_selection_and_sets_marker(root, stubs):
    script(stubs, "dpkg-query", "exit 1\n")
    script(stubs, "kdialog", 'printf "web\\ndfir\\n"\n')
    stubs("konsole")
    assert welcome.run(once=True) == 0
    assert stubs.calls() == ["konsole -e sudo altushka profile install web dfir"]
    assert welcome.marker().exists()
    assert welcome.run(once=True) == 0  # повторно не показывается
    assert len(stubs.calls()) == 1


def test_welcome_in_live_offers_installer(root, stubs):
    (root / "run/live/medium").mkdir(parents=True)
    stubs("kdialog")
    stubs("pkexec")
    assert welcome.run(once=True) == 0
    assert "pkexec calamares" in stubs.calls()
    assert not welcome.marker().exists()


def test_welcome_in_live_declined(root, stubs):
    (root / "run/live/medium").mkdir(parents=True)
    stubs("kdialog", exit_code=1)
    stubs("pkexec")
    assert welcome.run(once=True) == 0
    assert "pkexec calamares" not in stubs.calls()


# ---------- cli ----------

def test_cli_version_and_profile_commands(root, stubs, capsys):
    put(root, "/etc/altushka-release", "0.1\n")
    script(stubs, "dpkg-query", "exit 1\n")
    assert cli.main(["version"]) == 0
    assert capsys.readouterr().out == "Altushka-kali 0.1\n"
    assert cli.main(["profile", "list"]) == 0
    assert cli.main(["profile", "show", "web"]) == 0
    assert "pkg-web" in capsys.readouterr().out


def test_cli_profile_install_remove_and_error(root, stubs, capsys):
    script(stubs, "apt-cache", 'echo "Package: $2"\n')
    stubs("apt-get")
    assert cli.main(["profile", "install", "dfir"]) == 0
    assert cli.main(["profile", "remove", "dfir"]) == 0
    assert stubs.calls() == ["apt-get install -y pkg-dfir", "apt-get remove -y pkg-dfir"]
    assert cli.main(["profile", "show", "zzz"]) == 1
    assert "altushka: нет профиля" in capsys.readouterr().err


def test_cli_port_update_doctor_install_welcome(root, stubs, monkeypatch):
    stubs("ufw")
    stubs("apt-get")
    assert cli.main(["port", "open", "4444"]) == 0
    assert cli.main(["port", "close", "53", "udp"]) == 0
    assert cli.main(["update"]) == 0
    assert stubs.calls() == ["ufw allow 4444/tcp", "ufw delete allow 53/udp", "apt-get update", "apt-get full-upgrade"]
    monkeypatch.setattr(doctor, "CHECKS", ())
    assert cli.main(["doctor"]) == 0
    assert cli.main(["install"]) == 1  # не live
    assert cli.main(["welcome"]) == 0


def test_update_stops_when_apt_update_fails(root, stubs):
    stubs("apt-get", exit_code=100)
    assert cli.update() == 100
    assert stubs.calls() == ["apt-get update"]


def test_launcher_script_runs(root):
    r = subprocess.run([sys.executable, str(CHROOT / "usr/bin/altushka"), "--help"], capture_output=True, text=True,
                       env={"PYTHONPATH": str(CHROOT / "usr/lib/altushka-kali"), "PATH": os.environ["PATH"]})
    # sys.path.insert в лаунчере указывает на /usr/lib/altushka-kali установленной системы;
    # здесь пакет подставлен через PYTHONPATH.
    assert r.returncode == 0 and "profile" in r.stdout
