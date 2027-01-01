# Altushka-kali

Дистрибутив для инженеров по кибербезопасности на базе Kali Linux. Инструменты и репозитории — от Kali;
своё — то, что вокруг них: зашифрованные проекты заказчиков, контроль границ работ, журнал действий,
установщик с шифрованием диска и защита по умолчанию.

![Меню загрузки](docs/images/vm-boot-menu.jpg)

**Установка:** образы в разделе Releases, инструкция — [docs/INSTALL.md](docs/INSTALL.md)

**Документация:** [docs/](docs/README.md) · [проекты](docs/ENGAGEMENTS.md) · [границы работ](docs/SCOPE-GUARD.md) ·
[журнал](docs/JOURNAL.md) · [следы](docs/TRACE.md) · [отчёт](docs/REPORT.md) · [VPN](docs/VPN-LOCK.md) · [doctor](docs/DOCTOR.md) · [команды](docs/CLI.md) · [проверка образа](docs/TESTING.md)

## Чем отличается от Kali

| | Kali | Altushka-kali |
|---|---|---|
| Данные заказчиков | Общий домашний каталог | Отдельное зашифрованное хранилище на проект: `altushka engage` |
| Границы работ | На совести инженера | Файрвол не выпускает трафик мимо согласованных целей: `altushka scope enforce` |
| Часы работ | Помнить самому | Вне согласованного окна файрвол закрывает цели: `altushka scope window` |
| Что делалось | История оболочки | Журнал с цепочкой хешей и записи сеансов: `altushka journal` |
| Доказать, что журнал не переписан | Нечем | Метка времени постороннего сервера: `altushka journal seal` |
| Что осталось у заказчика | По памяти | Список следов; с неубранными проект не сдать: `altushka trace` |
| Отчёт | Вручную | Черновик из журнала одной командой: `altushka report` |
| Упал VPN | Трафик идёт напрямую | Трафик останавливается: `altushka vpn lock` |
| Входящие соединения | Открыты | Закрыты; порт под листенер — `altushka port open` |
| Установка | Шифрование по желанию | Шифрование диска отмечено по умолчанию |

![Проект заказчика](docs/images/workspace.png)

```console
$ altushka engage new acme && altushka engage shell acme
[acme] $ altushka scope add 10.10.20.0/24 && altushka scope enforce
[acme] $ nmap -sV 10.10.20.15        # команда и код выхода уходят в журнал
[acme] $ nmap -sV 10.10.21.15        # опечатка: пакеты не уйдут дальше файрвола
```

![Контроль границ работ](docs/images/example-scope.png)

![Следы у заказчика](docs/images/example-trace.png)

## Возможности

| Что | Как |
|---|---|
| Установка на диск | Calamares с брендингом Altushka-kali; шифрование LUKS отмечено по умолчанию. Запуск: значок «Установить Altushka-kali», окно приветствия или `altushka install` |
| Проекты заказчиков | `altushka engage new / open / shell / close / list`: хранилище gocryptfs на проект, оболочка с записью сеанса |
| Контроль границ работ | `altushka scope add / check / enforce / release`: исходящий трафик только к целям проекта (nftables) |
| Окно работ | `altushka scope window 22:00-06:00 пн-пт`: вне этих часов цели закрыты, в том числе для открытых соединений |
| Журнал действий | `altushka journal show / note / verify`: команды с кодами выхода, цепочка хешей SHA-256 |
| Метки времени | `altushka journal seal`: подпись RFC 3161; `verify` находит переписанный или укороченный журнал |
| Следы у заказчика | `altushka trace add / list / clean / keep`, сдача проекта — `altushka engage close ИМЯ --final` |
| Только через VPN | `altushka vpn lock / unlock / status`: упал туннель — трафик не уходит в открытую сеть (nftables) |
| Черновик отчёта | `altushka report`: границы работ, заметки, хронология команд, проверка записей сеансов, находки с SHA-256 |
| Профили инструментов | `altushka profile list / show / install / remove`: pentest, web, wireless, reverse, dfir, blue, cloud, report (метапакеты `kali-tools-*`) |
| Защита по умолчанию | ufw (входящие закрыты), sysctl-hardening, AppArmor, автоблокировка экрана через 10 минут, случайный MAC при сканировании Wi-Fi, запрет root по SSH, отключены dccp/rds/tipc/FireWire |
| Порт под листенер | `sudo altushka port open 4444` / `sudo altushka port close 4444` |
| Диагностика | `altushka doctor`: защита по умолчанию, забытые листенеры, секреты в истории команд, открытые проекты |
| Обновление | `sudo altushka update` (apt full-upgrade из kali-rolling) |

Версия дистрибутива хранится в `/etc/altushka-release` и в `branding.desc` установщика (тест следит, что они совпадают).

## Как это выглядит

Снимки сделаны автоматически при сборке образа в GitHub Actions (QEMU).

| Экран загрузки | Установщик |
|---|---|
| ![Экран загрузки](docs/images/vm-boot-splash.jpg) | ![Установщик](docs/images/vm-installer.jpg) |

| Первый вход: предложение установить | `altushka doctor` |
|---|---|
| ![Приветствие](docs/images/vm-welcome.jpg) | ![altushka doctor](docs/images/vm-doctor.jpg) |

| Экран блокировки |
|---|
| ![Экран блокировки](docs/images/vm-lockscreen.jpg) |

## Что меняется

| Где | Что |
|---|---|
| Рабочий стол | обои Altushka с маскотом (1080p / 1440p / 4K), цветовая схема KDE `Altushka`, маскот на кнопке меню приложений |
| Экран загрузки KDE и блокировка | свой экран загрузки после входа, обои с маскотом на экране блокировки |
| Логотипы Kali | дракон заменяется маскотом везде, где Kali его рисует: значки меню, системный логотип, картинки фона; имена ищутся при сборке, оригиналы отводятся `dpkg-divert` |
| Konsole | профиль и цвета `Altushka` по умолчанию |
| Экран входа SDDM | фон с персонажем |
| Загрузка | тема Plymouth с логотипом, полосой прогресса и вводом пароля LUKS |
| GRUB | фон меню установленной системы, заставка и заголовок «Altushka-kali live menu» в меню live-образа |
| Система | `PRETTY_NAME="Altushka-kali (Kali GNU/Linux Rolling)"`, иконка в «О системе», `fastfetch` с ASCII-логотипом |

Совместимость с Kali сохранена: `ID=kali`, репозитории и пакеты — штатные.

## Сборка ISO

Нужна машина на Kali (или Debian testing), ~50 ГБ свободного места и интернет.

```bash
sudo apt install git live-build cdebootstrap
./build.sh                 # или ./build.sh --arch amd64
```

Скрипт клонирует официальный `live-build-config`, добавляет вариант `altushka`,
подменяет заставку загрузчика и запускает сборку. ISO появится в
`work/live-build-config/output/`.

Нужен инструментарий побольше — замените в `config/variant-altushka/package-lists/kali.list.chroot`
`kali-linux-default` на `kali-linux-large` или `kali-linux-everything`.

## Структура

```
assets/src/            исходники оформления (SVG) и портрет маскота mascot.png
assets/build/          заставка загрузчика
config/variant-altushka/
  package-lists/       пакеты образа
  hooks/live/          хук брендинга и защиты внутри chroot
  includes.chroot/     файлы, которые попадут в систему
    etc/calamares/               установщик: последовательность, модули, брендинг
    usr/lib/altushka-kali/       команда altushka (Python) и скрипты хука
    usr/share/altushka-kali/profiles/   профили инструментов (JSON)
tools/render_assets.py SVG -> PNG (rsvg-convert + Pillow)
tools/render_docs.py   картинки документации: схемы и примеры из настоящего вывода команд
docs/                  документация
tests/                 pytest
```

После правки SVG: `python3 tools/render_assets.py`. Тесты: `python3 -m pytest tests` (они же запускаются в GitHub Actions на каждый push).
Новая версия: `python3 tools/set_version.py 0.4` и запись в `CHANGELOG.md`.

## Как применяется тема

* Системные части (SDDM, Plymouth, GRUB, os-release) ставятся при сборке хуком
  `0900-altushka-branding.hook.chroot` → `/usr/lib/altushka-kali/branding.sh`.
* Пользовательские (обои, цвета, профиль Konsole) — при первом входе в Plasma скриптом
  `/usr/bin/altushka-firstrun` из автозапуска; после успеха он ставит маркер
  `~/.config/altushka-kali/applied` и больше не запускается. Удалите маркер, чтобы применить тему заново.

Обновление `base-files` может вернуть стандартное имя системы в `/usr/lib/os-release` —
это косметика, на работу не влияет.

## Маскот

Портрет — `assets/src/mascot.png` (квадрат). Чтобы сменить маскота, замените файл
и запустите `python3 tools/render_assets.py`: обои, логотип, экран загрузки и заставка обновятся сами.

## Что ещё не проверено

Образ собирается и загружается в виртуальной машине, команды проверены автотестами. Вручную ещё не
подтверждено (полный список — в `docs/TESTING.md`):

* установку Calamares в BIOS и UEFI, с шифрованием и без (Secure Boot должен быть выключен);
* проекты, контроль границ, окно работ, метки времени и журнал в собранном образе (раздел в `docs/TESTING.md`);
* снятие галочки шифрования: в части версий Calamares с `preCheckEncryption` её нельзя снять без ручной разметки.
