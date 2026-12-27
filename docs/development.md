# Разработка

## Как устроено

    Браузер → 127.0.0.1 (Xray, пароль на каждый запуск) → ваш сервер

| Часть | Что делает |
|---|---|
| `extension/` | Расширение Manifest V3: окно, список серверов, прокси браузера, блокировка, защита от отпечатков |
| `host/` | Посредник на Python. Браузер запускает его через Native Messaging, а он запускает Xray |
| Xray | Подключается к серверу. Скачивается при установке, в репозитории его нет |
| `installer/`, `build.py` | Установщик для Windows с окном и сборка установщиков в один файл |
| `install.py` | Сама установка: файлы, проверка суммы Xray, регистрация посредника в браузерах |
| `install-windows.*`, `install-linux.sh` | Меню в терминале поверх `install.py` |
| `tests/` | Проверки |

Главные файлы расширения:

| Файл | Что в нём |
|---|---|
| `background.js` | Включение VPN, настройка прокси, пароль |
| `servers.js`, `link.js` | Список серверов и разбор ссылок для показа |
| `health.js`, `notify.js` | Проверка связи раз в минуту и уведомления |
| `blocker.js`, `stats.js` | Списки блокировки и статистика |
| `guard.js`, `guards/` | Вкладка «Безопасность» и скрипты, которые работают на страницах |
| `popup*.js`, `popup.html`, `popup.css`, `theme.js` | Окно |
| `i18n.js` | Все тексты, русские и английские |

Поле `key` в `manifest.json` это открытый ключ. Он закрепляет ID расширения, по которому
браузер пускает его к посреднику (`host/extension_id.txt`). Секретом не является.

## Сборка установщиков

    python build.py --xray путь/к/Xray-windows-64.zip

Готовые файлы появятся в `dist`. `.exe` собирается только в Windows, компилятором, который
есть в самой системе. Архив Xray берётся с официального GitHub, его сумма сверяется.
Лицензии: [THIRD_PARTY.md](../THIRD_PARTY.md).

## Проверка

Сторонних пакетов не нужно. Всё проверялось в Windows на Python 3.12, в Linux проверки ещё
не запускались.

    python tests/test_all.py
    python tests/test_install.py
    python tests/setup_check.py dist/VLESS-VPN-Setup.exe
    python tests/real_core.py путь/к/xray
    python tests/popup_check.py путь/к/chromium
    python tests/chrome_check.py путь/к/chromium
    python tests/guard_check.py путь/к/chromium
    python tests/privacy_check.py путь/к/chromium
    python tests/notice_check.py путь/к/chromium
    python tests/vpn_check.py путь/к/chromium путь/к/xray
    python tests/update_check.py путь/к/chromium

`popup_check.py` проверяет вид окна, `chrome_check.py` блокировку,
`guard_check.py` порты, отпечатки и исключения, `privacy_check.py` WebRTC, ссылки,
cookie и часовой пояс, `notice_check.py` уведомления и темы, `vpn_check.py` весь путь VPN.
`update_check.py` случай, когда файлы обновили, а расширение нет.
Все используют временный профиль и не меняют реестр.
`setup_check.py` проверяет окно установщика: ставит, обновляет и удаляет всё во временной
папке и временном реестре.
`real_core.py` поднимает на `127.0.0.1` серверы всех протоколов и нужна перед
сменой версии Xray в `install.py`: формат его конфигурации меняется.
