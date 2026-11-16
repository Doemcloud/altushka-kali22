"""Профили инструментов: именованные наборы пакетов из репозитория Kali."""
import json
from dataclasses import dataclass

from . import system

PROFILE_DIR = "/usr/share/altushka-kali/profiles"


@dataclass(frozen=True)
class Profile:
    name: str
    title: str
    description: str
    packages: tuple[str, ...]


def load_all() -> dict[str, Profile]:
    profiles = {}
    for file in sorted(system.path(PROFILE_DIR).glob("*.json")):
        data = json.loads(file.read_text(encoding="utf-8"))
        profiles[file.stem] = Profile(file.stem, data["title"], data["description"], tuple(data["packages"]))
    return profiles


def get(name: str) -> Profile:
    profiles = load_all()
    if name not in profiles:
        raise system.AltushkaError(f"нет профиля «{name}»; доступны: {', '.join(profiles)}")
    return profiles[name]


def is_installed(profile: Profile) -> bool:
    for package in profile.packages:
        code, out = system.capture(["dpkg-query", "-W", "-f=${Status}", package])
        if code != 0 or "install ok installed" not in out:
            return False
    return True


def split_available(packages: list[str]) -> tuple[list[str], list[str]]:
    """Делит пакеты на (есть в репозитории, нет в репозитории)."""
    present, missing = [], []
    for package in packages:
        code, out = system.capture(["apt-cache", "show", package])
        (present if code == 0 and out.strip() else missing).append(package)
    return present, missing


def _packages_of(names: list[str]) -> list[str]:
    packages = []
    for name in names:
        packages.extend(p for p in get(name).packages if p not in packages)
    return packages


def install(names: list[str]) -> int:
    packages = _packages_of(names)
    system.require_root()
    present, missing = split_available(packages)
    if missing:
        print(f"Пропускаю пакеты, которых нет в репозитории: {', '.join(missing)}")
    if not present:
        raise system.AltushkaError("ни одного пакета профиля нет в репозитории (выполните: sudo altushka update)")
    return system.run(["apt-get", "install", "-y", *present])


def remove(names: list[str]) -> int:
    packages = _packages_of(names)
    system.require_root()
    code = system.run(["apt-get", "remove", "-y", *packages])
    if code == 0:
        print("Метапакеты удалены. Чтобы убрать сами инструменты: sudo apt autoremove")
    return code


def print_list() -> None:
    for profile in load_all().values():
        mark = "*" if is_installed(profile) else " "
        print(f"[{mark}] {profile.name:<10} {profile.title}")
    print("\n[*] — установлен. Подробнее: altushka profile show ИМЯ")


def print_details(name: str) -> None:
    profile = get(name)
    print(f"{profile.title} ({profile.name})\n{profile.description}\n\nПакеты:")
    for package in profile.packages:
        print(f"  {package}")
