#!/bin/bash
# Защита по умолчанию для Altushka-kali. Вызывается chroot-хуком live-build.
# Статические настройки лежат файлами в /etc; здесь только то, что требует команд.
# ROOT — корень файловой системы (пусто = «/»; в тестах — временный каталог).
set -euo pipefail

ROOT=${ROOT:-}

# ufw: входящие закрыты (политика пакета по умолчанию), исходящие открыты.
# Порт под листенер открывается командой: sudo altushka port open 4444
enable_firewall() {
    local conf=$ROOT/etc/ufw/ufw.conf
    if [[ ! -f $conf ]]; then
        echo "W: ufw не установлен, файрвол не включён" >&2
        return 0
    fi
    sed -i 's/^ENABLED=.*/ENABLED=yes/' "$conf"
    systemctl enable ufw.service
}

main() {
    enable_firewall
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    main "$@"
fi
