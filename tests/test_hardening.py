from conftest import CHROOT, run_bash

HARDENING = CHROOT / "usr/lib/altushka-kali/hardening.sh"


def test_enable_firewall_sets_flag_and_enables_unit(tmp_path, stubs):
    conf = tmp_path / "etc/ufw/ufw.conf"
    conf.parent.mkdir(parents=True)
    conf.write_text("# ufw\nENABLED=no\nLOGLEVEL=low\n")
    stubs("systemctl")
    r = run_bash(HARDENING, "enable_firewall", {"ROOT": str(tmp_path), "PATH": stubs.path})
    assert r.returncode == 0, r.stderr
    assert conf.read_text() == "# ufw\nENABLED=yes\nLOGLEVEL=low\n"
    assert stubs.calls() == ["systemctl enable ufw.service"]


def test_enable_firewall_without_ufw_warns(tmp_path, stubs):
    stubs("systemctl")
    r = run_bash(HARDENING, "enable_firewall", {"ROOT": str(tmp_path), "PATH": stubs.path})
    assert r.returncode == 0
    assert "ufw не установлен" in r.stderr
    assert stubs.calls() == []


def test_main_enables_firewall(tmp_path, stubs):
    conf = tmp_path / "etc/ufw/ufw.conf"
    conf.parent.mkdir(parents=True)
    conf.write_text("ENABLED=no\n")
    stubs("systemctl")
    assert run_bash(HARDENING, "main", {"ROOT": str(tmp_path), "PATH": stubs.path}).returncode == 0
    assert "ENABLED=yes" in conf.read_text()
