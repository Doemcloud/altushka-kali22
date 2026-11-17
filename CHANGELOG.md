# Журнал изменений

## Не выпущено

- Черновик отчёта (`altushka report`): границы работ, заметки, хронология команд, проверка записей сеансов,
  находки с SHA-256; отказ при нарушенном журнале; запись `report` в журнале.
- KDE Welcome Center отключается и в новых сборках Plasma, где модуль называется `kded_plasma_welcome`.
- Проверка образа: отключён ли KDE Welcome Center, работают ли `engage` и `scope`, есть ли gocryptfs, nftables, zsh.

## 0.2

- Проекты заказчиков (`altushka engage`): хранилище gocryptfs на проект, оболочка проекта с записью сеанса.
- Контроль границ работ (`altushka scope`): список целей и таблица nftables, не выпускающая трафик мимо них.
- Журнал действий (`altushka journal`): команды с кодами выхода, заметки, цепочка хешей SHA-256, проверка.
- Документация в `docs/` со схемами и примерами; `tools/render_docs.py` собирает картинки из настоящего вывода команд.
- KDE Welcome Center отключается при сборке; заставка меню загрузки не перекрывается заголовком.
- Сборка ISO и проверка загрузки в GitHub Actions (workflow `iso`), `tools/check_image.py`.

## 0.1

- Вариант live-build `altushka`: KDE Plasma и `kali-linux-default` из репозиториев Kali.
- Оформление и маскот: обои, цветовая схема KDE, Konsole, SDDM, Plymouth, GRUB.
- Установщик Calamares с брендингом; шифрование диска (LUKS1) отмечено по умолчанию.
- Защита по умолчанию: ufw, sysctl, AppArmor, автоблокировка экрана, приватность NetworkManager.
- Команда `altushka`: профили инструментов, `doctor`, `port`, `update`, `install`, `welcome`.
