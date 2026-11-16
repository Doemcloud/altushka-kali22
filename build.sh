#!/bin/bash
# Сборка ISO Altushka-kali поверх официального live-build-config Kali.
#
#   ./build.sh [--workdir DIR] [любые параметры для build.sh Kali]
#
# Пример: ./build.sh --arch amd64
set -euo pipefail

PROJECT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
UPSTREAM_URL=${UPSTREAM_URL:-https://gitlab.com/kalilinux/build-scripts/live-build-config.git}
VARIANT=altushka

log() { echo "[altushka] $*"; }
die() {
    echo "[altushka] ошибка: $*" >&2
    exit 1
}

usage() {
    cat <<EOF
Использование: $0 [--workdir DIR] [параметры build.sh Kali]

  --workdir DIR   где держать клон live-build-config (по умолчанию ./work/live-build-config)
  -h, --help      эта справка

Остальные параметры передаются в build.sh Kali (например --arch amd64).
Нужны пакеты: git live-build cdebootstrap. Готовый ISO появится в DIR/images/.
EOF
}

require_cmds() {
    local cmd missing=()
    for cmd in "$@"; do
        command -v "$cmd" >/dev/null 2>&1 || missing+=("$cmd")
    done
    if ((${#missing[@]})); then
        die "не хватает программ: ${missing[*]} (sudo apt install git live-build cdebootstrap)"
    fi
}

# Клонирует live-build-config или подтягивает обновления в существующий клон.
fetch_upstream() {
    local dir=$1 url=$2
    if [[ -d $dir/.git ]]; then
        log "обновляю $dir"
        git -C "$dir" pull --ff-only --quiet
    else
        log "клонирую $url"
        git clone --depth 1 --quiet "$url" "$dir"
    fi
}

# Кладёт наш вариант в kali-config/, заменяя старую копию целиком.
install_variant() {
    local project=$1 upstream=$2
    local target=$upstream/kali-config/variant-$VARIANT
    rm -rf "$target"
    cp -a "$project/config/variant-$VARIANT" "$target"
}

# Подменяет картинку загрузочного меню live-образа (isolinux/grub).
install_splash() {
    local png=$1 upstream=$2 file count=0
    while IFS= read -r -d '' file; do
        cp "$png" "$file"
        count=$((count + 1))
    done < <(find "$upstream/kali-config" -name splash.png -print0)
    if ((count == 0)); then
        echo "[altushka] предупреждение: splash.png в kali-config не найден, меню загрузки останется стандартным" >&2
    else
        log "заставка загрузчика заменена: $count файл(ов)"
    fi
}

main() {
    local workdir=$PROJECT_DIR/work/live-build-config
    local args=()
    while (($#)); do
        case $1 in
        --workdir)
            (($# >= 2)) || die "--workdir требует путь"
            workdir=$2
            shift 2
            ;;
        -h | --help)
            usage
            return 0
            ;;
        *)
            args+=("$1")
            shift
            ;;
        esac
    done

    require_cmds git lb
    fetch_upstream "$workdir" "$UPSTREAM_URL"
    install_variant "$PROJECT_DIR" "$workdir"
    install_splash "$PROJECT_DIR/assets/build/splash.png" "$workdir"

    log "запускаю сборку варианта $VARIANT (долго; build.sh Kali попросит sudo)"
    cd "$workdir"
    ./build.sh --variant "$VARIANT" --verbose "${args[@]}"
    log "готово, ISO лежит в $workdir/images/"
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main "$@"
fi
