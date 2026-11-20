"""Статические проверки конфигурации Calamares, профилей и защитных настроек."""
import configparser
import json
import re
import sys

import yaml
from PIL import Image

from conftest import CHROOT, OVERLAY

sys.path.insert(0, str(CHROOT / "usr/lib/altushka-kali"))
from altushka import doctor  # noqa: E402

CALAMARES = CHROOT / "etc/calamares"


def load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def packages():
    lines = (OVERLAY / "package-lists/kali.list.chroot").read_text().splitlines()
    return {line.strip() for line in lines if line.strip() and not line.startswith("#")}


def test_all_calamares_configs_are_valid_yaml():
    files = [CALAMARES / "settings.conf", *CALAMARES.glob("modules/*.conf"), *CALAMARES.glob("branding/*/branding.desc")]
    assert len(files) >= 12
    for file in files:
        assert isinstance(load(file), dict), file.name


def test_sequence_order_and_module_configs():
    settings = load(CALAMARES / "settings.conf")
    phases = [list(step.values())[0] for step in settings["sequence"]]
    show, execute, last = phases
    assert show[0] == "welcome" and "partition" in show and last == ["finished"]
    order = ["partition", "mount", "unpackfs", "fstab", "users", "luksbootkeyfile",
             "packages", "initramfscfg", "initramfs", "grubcfg", "bootloader", "umount"]
    assert [m for m in execute if m in order] == order
    used = set(show) | set(execute) | set(last)
    for conf in CALAMARES.glob("modules/*.conf"):
        assert conf.stem in used, f"{conf.name}: модуль не используется в sequence"


def test_branding_component_complete():
    settings = load(CALAMARES / "settings.conf")
    brand_dir = CALAMARES / "branding" / settings["branding"]
    desc = load(brand_dir / "branding.desc")
    assert desc["componentName"] == brand_dir.name
    for image in desc["images"].values():
        with Image.open(brand_dir / image) as img:
            assert img.width >= 256
    qml = (brand_dir / desc["slideshow"]).read_text()
    for source in re.findall(r'source:\s*"([^"]+)"', qml):
        assert (brand_dir / source).is_file()
    assert desc["strings"]["version"] == (CHROOT / "etc/altushka-release").read_text().strip()


def test_disk_encryption_is_default_and_grub_compatible():
    partition = load(CALAMARES / "modules/partition.conf")
    assert partition["enableLuksAutomatedPartitioning"] is True
    assert partition["preCheckEncryption"] is True
    assert partition["luksGeneration"] == "luks1"
    assert load(CALAMARES / "modules/grubcfg.conf")["defaults"]["GRUB_ENABLE_CRYPTODISK"] is True
    assert "keyscript=/bin/cat" in load(CALAMARES / "modules/fstab.conf")["crypttabOptions"]


def test_installer_removes_itself_and_live_packages_but_keeps_kali_repo():
    removed = load(CALAMARES / "modules/packages.conf")["operations"][0]["remove"]
    assert {"calamares", "live-boot", "live-config"} <= set(removed)
    # Скрипты calamares-settings-debian переписали бы sources.list на репозитории Debian.
    assert "calamares-settings-debian" not in packages()


def test_installer_dependencies_in_package_list():
    assert {"calamares", "cryptsetup-initramfs", "grub-pc-bin", "grub-efi-amd64-bin",
            "efibootmgr", "ufw", "apparmor"} <= packages()


def test_new_user_gets_zsh_sudo_and_strong_password():
    users = load(CALAMARES / "modules/users.conf")
    assert users["user"]["shell"] == "/usr/bin/zsh"
    assert users["sudoersGroup"] == "sudo" and "sudo" in users["defaultGroups"]
    assert users["setRootPassword"] is False and users["allowWeakPasswords"] is False
    assert users["passwordRequirements"]["minLength"] >= 8


def test_profiles_are_well_formed():
    files = sorted((CHROOT / "usr/share/altushka-kali/profiles").glob("*.json"))
    assert {"pentest", "dfir", "blue"} <= {f.stem for f in files}
    for file in files:
        data = json.loads(file.read_text(encoding="utf-8"))
        assert set(data) == {"title", "description", "packages"}
        assert data["packages"] and all(re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", p) for p in data["packages"])
        assert re.fullmatch(r"[a-z]+", file.stem)  # имя профиля = тег в kdialog, без пробелов


def test_sysctl_hardening_file():
    values = doctor.parse_sysctl((CHROOT / doctor.SYSCTL_FILE.lstrip("/")).read_text())
    assert values["kernel.kptr_restrict"] == "2"
    assert values["net.ipv4.conf.all.accept_redirects"] == "0"
    assert "net.ipv4.ip_forward" not in values  # не мешаем MITM-стендам и VPN
    assert all(re.fullmatch(r"\d+", v) for v in values.values())


def test_desktop_entries_and_lock_settings():
    def entry(path):
        cp = configparser.ConfigParser(interpolation=None)
        cp.optionxform = str
        cp.read(CHROOT / path, encoding="utf-8")
        return cp
    install = entry("usr/share/applications/altushka-install.desktop")["Desktop Entry"]
    assert install["Exec"] == "altushka install"
    assert install["TryExec"] == "calamares"  # значок исчезает, когда установщик удалён
    welcome = entry("etc/xdg/autostart/altushka-welcome.desktop")["Desktop Entry"]["Exec"].split()
    assert (CHROOT / welcome[0].lstrip("/")).is_file() and welcome[1:] == ["welcome", "--once"]
    assert entry("etc/xdg/kscreenlockerrc")["Daemon"]["Autolock"] == "true"


def test_hook_runs_branding_and_hardening():
    hook = (OVERLAY / "hooks/live/0900-altushka-branding.hook.chroot").read_text()
    targets = re.findall(r"^(/usr/\S+)$", hook, re.M)
    # Логотипы подменяются до branding.sh: он обновляет кеши тем значков уже с маскотом.
    assert [t.rsplit("/", 1)[1] for t in targets] == ["rebrand.py", "branding.sh", "hardening.sh"]
    for target in targets:
        file = CHROOT / target.lstrip("/")
        assert file.is_file() and file.stat().st_mode & 0o111


def test_kde_splash_package_is_wired():
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read(CHROOT / "etc/xdg/ksplashrc", encoding="utf-8")
    theme = cp["KSplash"]
    assert theme["Engine"] == "KSplashQML"
    package = CHROOT / "usr/share/plasma/look-and-feel" / theme["Theme"]
    meta = json.loads((package / "metadata.json").read_text())
    assert meta["KPlugin"]["Id"] == theme["Theme"] and meta["KPackageStructure"] == "Plasma/LookAndFeel"
    qml = (package / "contents/splash/Splash.qml").read_text()
    assert "property int stage" in qml
    for source in re.findall(r'source:\s*"([^"]+)"', qml):
        with Image.open(package / "contents/splash" / source) as img:
            assert img.width >= 220


def test_lock_screen_uses_our_wallpaper():
    text = (CHROOT / "etc/xdg/kscreenlockerrc").read_text()
    image = re.search(r"^Image=file://(\S+)$", text, re.M).group(1)
    assert (CHROOT / image.lstrip("/")).is_file()
    assert "WallpaperPlugin=org.kde.image" in text and "Autolock=true" in text


def test_grub_cryptodisk_enabled_for_grub_install():
    """grub-install отказывается ставиться на зашифрованный диск без GRUB_ENABLE_CRYPTODISK=y (именно y)."""
    text = (CHROOT / "etc/default/grub.d/zz-altushka.cfg").read_text()
    assert re.search(r"^GRUB_ENABLE_CRYPTODISK=y$", text, re.M)


def test_target_gets_dev_proc_sys_and_efivars_before_bootloader():
    """Без этих точек монтирования grub-install в chroot падает: «cannot find a device for /boot/efi»."""
    settings = load(CALAMARES / "settings.conf")
    execs = [m for step in settings["sequence"] if "exec" in step for m in step["exec"]]
    assert execs.index("mount") < execs.index("bootloader")
    mounts = {m["mountPoint"]: m for m in load(CALAMARES / "modules/mount.conf")["extraMounts"]}
    assert mounts["/dev"]["options"] == ["bind"]
    assert mounts["/proc"]["fs"] == "proc" and mounts["/sys"]["fs"] == "sysfs"
    assert mounts["/run/udev"]["options"] == ["bind"]
    efivars = mounts["/sys/firmware/efi/efivars"]
    assert efivars["fs"] == "efivarfs" and efivars["efi"] is True
