#!/bin/bash
# Брендинг Altushka-kali. Вызывается chroot-хуком live-build.
# ROOT — корень файловой системы (пусто = «/»; в тестах — временный каталог).
set -euo pipefail

ROOT=${ROOT:-}
NAME="Altushka-kali"
SDDM_BACKGROUND=/usr/share/wallpapers/Altushka/contents/images/1920x1080.png

# В Kali /etc/os-release — ссылка на /usr/lib/os-release; правим настоящий файл.
os_release_path() {
    if [[ -f $ROOT/usr/lib/os-release ]]; then
        echo "$ROOT/usr/lib/os-release"
    else
        echo "$ROOT/etc/os-release"
    fi
}

brand_os_release() {
    local file
    file=$(os_release_path)
    sed -i -E '/^(PRETTY_NAME|LOGO)=/d' "$file"
    printf 'PRETTY_NAME="%s (Kali GNU/Linux Rolling)"\nLOGO=altushka-kali\n' "$NAME" >>"$file"
}

# Активная тема SDDM: последний Current= в порядке чтения конфигов SDDM.
sddm_current_theme() {
    local theme=breeze file value
    for file in "$ROOT"/usr/lib/sddm/sddm.conf.d/*.conf "$ROOT"/etc/sddm.conf.d/*.conf "$ROOT"/etc/sddm.conf; do
        [[ -f $file ]] || continue
        value=$(sed -n -E 's/^[[:space:]]*Current[[:space:]]*=[[:space:]]*([^[:space:]]+).*/\1/p' "$file" | tail -n 1)
        if [[ -n $value ]]; then
            theme=$value
        fi
    done
    echo "$theme"
}

brand_sddm() {
    local dir
    dir="$ROOT/usr/share/sddm/themes/$(sddm_current_theme)"
    if [[ ! -d $dir ]]; then
        echo "W: тема SDDM не найдена ($dir), фон экрана входа не изменён" >&2
        return 0
    fi
    printf '[General]\nbackground=%s\ntype=image\n' "$SDDM_BACKGROUND" >"$dir/theme.conf.user"
}

# initramfs пересобирает сам live-build после хуков (chroot_hacks), поэтому без -R.
set_plymouth_theme() {
    if command -v plymouth-set-default-theme >/dev/null 2>&1; then
        plymouth-set-default-theme altushka
    else
        echo "W: plymouth не установлен, экран загрузки не изменён" >&2
    fi
}

# Вместо KDE Welcome Center при первом входе показывается `altushka welcome`.
# В Plasma 6 его запускает модуль KDED, поэтому модуль отводится в сторону через dpkg-divert
# (обновления пакета его не вернут); само приложение остаётся в меню.
disable_kde_welcome() {
    local file found=0
    # Имя модуля менялось: kded_plasma-welcome.so в старых сборках, kded_plasma_welcome.so в новых.
    for file in "$ROOT"/usr/lib/*/qt6/plugins/kf6/kded/*plasma[-_]welcome*.so; do
        [[ -f $file ]] || continue
        found=1
        dpkg-divert --local --rename --divert "${file#"$ROOT"}.disabled" --add "${file#"$ROOT"}"
    done
    if ((found == 0)); then
        echo "W: модуль KDED для KDE Welcome Center не найден, отключать нечего" >&2
    fi
}

# Значки добавлены и подменены файлами, а не пакетами, поэтому кеши тем значков обновляем сами.
update_icon_cache() {
    local index theme
    if ! command -v gtk-update-icon-cache >/dev/null 2>&1; then
        echo "W: gtk-update-icon-cache не найден, кеш значков не обновлён" >&2
        return 0
    fi
    for index in "$ROOT"/usr/share/icons/*/index.theme; do
        [[ -f $index ]] || continue
        theme=$(dirname "$index")
        gtk-update-icon-cache -f -q "$theme" || echo "W: кеш значков $(basename "$theme") не обновлён" >&2
    done
}

main() {
    update_icon_cache
    brand_os_release
    brand_sddm
    set_plymouth_theme
    disable_kde_welcome
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main "$@"
fi
