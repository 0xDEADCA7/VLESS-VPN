# Разработка

## Как устроено

    Браузер → 127.0.0.1 (Xray, пароль на каждый запуск) → ваш сервер

| Часть | Что делает |
|---|---|
| `extension/` | Расширение Manifest V3: окно, список серверов, прокси браузера, блокировка, защита от отпечатков |
| `firefox/` | Прокси, правила сети и страница «сайт закрыт» для Firefox. Остальное у него общее с Chrome |
| `app/` | Приложение на Rust для Windows и Linux. Браузер запускает его через Native Messaging, а оно запускает Xray и ставит обновления |
| Xray | Подключается к серверу. Скачивается при сборке, в репозитории его нет |
| `installer/windows/` | Окно установщика, C# и WPF. Собирается компилятором, который есть в самой Windows |
| `installer/linux/` | Значок, описание и страница с последним шагом для AppImage |
| `build.py` | Сборка всего |
| `tests/` | Проверки |

Файлы приложения:

| Файл | Что в нём |
|---|---|
| `main.rs` | Сообщения от расширения |
| `links.rs` | Разбор ссылок и конфигурация Xray |
| `core.rs` | Запуск Xray и проверка сервера |
| `update.rs`, `http.rs` | Обновление с GitHub |
| `setup.rs` | Запуск из AppImage: установка в домашнюю папку. В обычной сборке для Windows его нет |

Главные файлы расширения:

| Файл | Что в нём |
|---|---|
| `background.js` | Включение VPN |
| `proxy.js` | Прокси браузера и пароль к нему |
| `rules.js` | Правила сети: блокировка, порты, ссылки, cookie |
| `servers.js`, `link.js` | Список серверов и разбор ссылок для показа |
| `health.js`, `notify.js`, `updates.js` | Проверка связи, уведомления, поиск новых версий |
| `blocker.js`, `stats.js` | Списки блокировки и статистика |
| `guard.js`, `guards/` | Вкладка «Безопасность» и скрипты, которые работают на страницах |
| `popup*.js`, `popup.html`, `popup.css`, `theme.js` | Окно |
| `i18n.js` | Все тексты, русские и английские |

`build.py` собирает расширение для Firefox из той же папки: берёт `proxy.js` и `rules.js` из
`firefox/`, склеивает фоновые скрипты в один файл и меняет манифест. ID для Firefox лежит в
`firefox_id.txt`.

Поле `key` в `manifest.json` это открытый ключ. Он закрепляет ID расширения, по которому браузер
пускает его к приложению (`extension_id.txt`). Секретом не является.

Что Xray получит из ссылки, покажет `vless-vpn show "ссылка"`. В ответе есть пароль от сервера,
не публикуйте его.

## Сборка

    python build.py

Нужны Rust и Python 3.8 или новее. В Linux ещё `musl-tools`, `squashfs-tools` и цель для Rust:

    rustup target add x86_64-unknown-linux-musl

Xray и [начало AppImage](https://github.com/AppImage/type2-runtime) скачиваются с официального
GitHub и сверяются по сумме. Уже скачанный архив можно указать:
`--xray путь/к/файлу`. Результат в папке `dist`: установщик или AppImage, пакет для обновления, архив
расширения и контрольные суммы.

## Выпуск новой версии

1. Поменяйте версию в `extension/manifest.json` и `app/Cargo.toml`, она должна совпадать.
   Потом выполните `cargo check` в папке `app`: он обновит `Cargo.lock`.
2. Отправьте изменения и поставьте метку:

       git tag v0.15.0
       git push origin main v0.15.0

3. GitHub Actions соберёт и проверит файлы в Windows и Linux и создаст выпуск. После этого
   расширение у пользователей само найдёт новую версию.

Приложение берёт пакет `update-*.tar.gz` из выпуска и сверяет его с `SHA256SUMS.txt` из того же
выпуска. Это защищает от повреждённой загрузки, но не от чужого доступа к репозиторию: включите
на GitHub двухфакторную защиту.

## Проверки

    cd app && cargo test
    python tests/app_check.py
    python tests/setup_check.py dist/VLESS-VPN-Setup.exe
    python tests/linux_check.py dist/VLESS-VPN-x86_64.AppImage
    python tests/real_core.py путь/к/xray
    python tests/vpn_check.py путь/к/chromium путь/к/xray

И для расширения, каждая с путём к Chromium: `popup_check.py`, `chrome_check.py`,
`guard_check.py`, `privacy_check.py`, `notice_check.py`, `update_check.py`.

Проверки расширения работают и в Firefox: укажите путь к нему вместо Chromium. Профиль при этом
временный. Антивирус может не дать удалить его папку, тогда она останется во временной папке системы.
`firefox_linux.py` проверяет Firefox вместе с установленным приложением, только в Linux:

    python tests/firefox_linux.py dist/VLESS-VPN-x86_64.AppImage путь/к/firefox

| Проверка | Что проверяет |
|---|---|
| `app_check` | Запуск и остановка Xray, обновление приложения |
| `setup_check`, `linux_check` | Установка, обновление и удаление |
| `real_core` | Все протоколы с настоящим Xray. Нужна перед сменой его версии |
| `vpn_check` | Весь путь VPN в браузере |
| `popup_check` | Вид окна |
| `chrome_check` | Блокировка |
| `guard_check` | Порты, отпечатки, исключения |
| `privacy_check` | WebRTC, ссылки, cookie, часовой пояс |
| `notice_check` | Уведомления и темы |
| `update_check` | Предложение обновиться |

Все используют временные папки и профили и не меняют реестр. Проверкам нужна сборка: сначала
выполните `python build.py`.
