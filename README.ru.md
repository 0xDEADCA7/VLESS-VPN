<p align="center">
  <img src="docs/images/ru/banner.png" alt="VLESS VPN: VPN, блокировка рекламы и защита от слежки в одном расширении для браузера">
</p>

<p align="center">
  <a href="https://github.com/0xDEADCA7/VLESS-VPN/releases/latest"><img src="https://img.shields.io/github/v/release/0xDEADCA7/VLESS-VPN?style=flat-square&label=%D0%B2%D0%B5%D1%80%D1%81%D0%B8%D1%8F&color=1f45ff" alt="Последняя версия"></a>
  <a href="https://github.com/0xDEADCA7/VLESS-VPN/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/0xDEADCA7/VLESS-VPN/build.yml?branch=main&style=flat-square&label=%D1%81%D0%B1%D0%BE%D1%80%D0%BA%D0%B0" alt="Состояние сборки"></a>
  <img src="https://img.shields.io/badge/Windows%20%7C%20Linux-5a6072?style=flat-square" alt="Windows и Linux">
  <img src="https://img.shields.io/badge/Chrome%20%7C%20Edge%20%7C%20Brave%20%7C%20Firefox-5a6072?style=flat-square" alt="Chrome, Edge, Brave и Firefox">
</p>

<p align="center"><a href="README.md">English</a> · <b>Русский</b></p>

<p align="center">
  <a href="#скачать">Скачать</a> ·
  <a href="#быстрый-старт">Быстрый старт</a> ·
  <a href="#возможности">Возможности</a> ·
  <a href="#как-это-работает">Как это работает</a> ·
  <a href="#документация">Документация</a>
</p>

---

**VLESS VPN** направляет трафик браузера через ваш сервер, блокирует рекламу и мешает
сайтам узнавать ваш IP и снимать отпечаток браузера. Работает на [Xray](https://github.com/XTLS/Xray-core),
не требует прав администратора и не затрагивает остальные программы.

> [!NOTE]
> Серверов в проекте нет. Понадобится ссылка на сервер: свой или от провайдера VPN.

## Скачать

| Система | Файл |
|---|---|
| Windows 10 и 11 | [VLESS-VPN-Setup.exe](https://github.com/0xDEADCA7/VLESS-VPN/releases/latest/download/VLESS-VPN-Setup.exe) |
| Linux x64 | [VLESS-VPN-x86_64.AppImage](https://github.com/0xDEADCA7/VLESS-VPN/releases/latest/download/VLESS-VPN-x86_64.AppImage) |
| Linux arm64 | [VLESS-VPN-aarch64.AppImage](https://github.com/0xDEADCA7/VLESS-VPN/releases/latest/download/VLESS-VPN-aarch64.AppImage) |

Расширение, ретранслятор команд и Xray уже внутри. Прошлые версии и контрольные суммы: [Releases](https://github.com/0xDEADCA7/VLESS-VPN/releases).

## Быстрый старт

1. **Запустите файл.** В Windows нажмите «Установить», в Linux сначала разрешите выполнение: `chmod +x VLESS-VPN-*.AppImage`.
2. **Подключите расширение.** На странице `chrome://extensions` включите «Режим разработчика», нажмите
   «Загрузить распакованное расширение» и выберите папку, которую показал установщик.
3. **Добавьте сервер.** Вставьте ссылку в окне расширения и нажмите круглую кнопку.

<details>
<summary><b>Firefox</b></summary>

Шаги 1 и 3 такие же. Вместо шага 2 откройте `about:debugging#/runtime/this-firefox`, нажмите «Загрузить
временное дополнение» и выберите файл, который показал установщик на вкладке «Firefox».

Расширение не подписано Mozilla, поэтому обычный Firefox удаляет его при перезапуске вместе с
серверами. Как установить навсегда: [инструкция](docs/install.md#firefox).

</details>

<details>
<summary><b>Windows предупреждает о неизвестном издателе</b></summary>

У файла нет платной цифровой подписи. Нажмите «Подробнее», затем «Выполнить в любом случае».
Файл собирает [GitHub Actions](https://github.com/0xDEADCA7/VLESS-VPN/actions) из кода этого репозитория,
контрольная сумма лежит рядом с ним в Releases.

</details>

## Возможности

<table>
  <tr>
    <th width="33%">VPN</th>
    <th width="33%">Блокировка</th>
    <th width="33%">Безопасность</th>
  </tr>
  <tr>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/ru/vpn-dark.png"><img src="docs/images/ru/vpn.png" alt="Вкладка VPN: подключение и список серверов"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/ru/blocking-dark.png"><img src="docs/images/ru/blocking.png" alt="Вкладка «Блокировка»: статистика и списки"></picture></td>
    <td><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/ru/security-dark.png"><img src="docs/images/ru/security.png" alt="Вкладка «Безопасность»: переключатели защиты"></picture></td>
  </tr>
</table>

**VPN**
- Весь браузер, все сайты кроме выбранных или только выбранные
- Список серверов со страной и задержкой, переключение одним нажатием
- При обрыве связи сайты не открываются в обход VPN
- Обход блокировок без сервера: работает не у всех провайдеров, IP не скрывает

**Блокировка**
- Реклама, трекеры, вредоносные и мошеннические сайты по спискам [HaGeZi](https://github.com/hagezi/dns-blocklists)
- Собственный список по ссылке, исключения для отдельных сайтов, статистика за неделю

**Безопасность**
- **IP-адрес:** утечка через WebRTC, IP-логгеры, невидимые пиксели
- **Отпечаток браузера:** Canvas, WebGL, видеокарта и её кэш, класс процессора, звук, часовой пояс
- **Отслеживание:** сторонние cookie, метки в ссылках
- **Компьютер:** сканирование портов и локальной сети, скрытый майнинг
- **Короткие ссылки:** конечный адрес виден до перехода, даже через цепочку сокращений

**Интерфейс**
- Светлая, тёмная и терминальная темы, русский и английский языки
- Уведомления об обрыве VPN и о действиях сайтов
- Обновления с GitHub, при желании автоматические

### Протоколы

| Протокол | Транспорт и защита |
|---|---|
| VLESS, Trojan | TCP, WebSocket, gRPC, HTTPUpgrade, XHTTP; Reality или TLS |
| Hysteria 2 | QUIC, маскировка salamander |
| Shadowsocks | AES-GCM, ChaCha20, шифры 2022 |
| SOCKS5, HTTP, HTTPS | Обычные прокси. SOCKS5 и HTTP трафик не шифруют |

Форматы ссылок и ограничения: [docs/protocols.md](docs/protocols.md).

## Как это работает

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/ru/scheme-dark.png">
  <img src="docs/images/ru/scheme.png" alt="Управление: расширение, ретранслятор команд, Xray. Трафик: браузер, Xray, VPN-сервер, сайты.">
</picture>

Подключение к серверу держит [Xray](https://github.com/XTLS/Xray-core): сам браузер не поддерживает VLESS, Trojan и
Hysteria 2. Запускать программы расширениям запрещено, поэтому Xray запускает и останавливает
ретранслятор команд, небольшая программа на Rust.

1. Расширение передаёт ретранслятору ссылку на сервер через Native Messaging.
2. Ретранслятор собирает из ссылки конфигурацию и запускает с ней Xray. Конфигурация передаётся через stdin и
   не записывается на диск. Xray открывает прокси на `127.0.0.1` со случайным портом и паролем.
3. Расширение прописывает этот прокси в браузере: HTTP в Chrome, SOCKS5 в Firefox. Дальше трафик идёт из браузера
   прямо в Xray, минуя расширение и ретранслятор.
4. Xray отправляет трафик на сервер по протоколу из ссылки, а сервер обращается к сайтам.

При отключении VPN расширение убирает прокси, а ретранслятор завершает Xray.

## Ограничения

- Через VPN идёт только браузер, а не вся система.
- Окна инкогнито идут мимо VPN, пока расширению не разрешена работа в них.
- Ссылки на серверы хранятся в профиле браузера без шифрования.
- Защита от отпечатков снижает узнаваемость, но не заменяет Tor Browser.

Проект не собирает данные и не имеет своих серверов.

## Документация

| Раздел | О чём |
|---|---|
| [Установка](docs/install.md) | Windows, Linux, Firefox, обновление, удаление, решение проблем |
| [Использование](docs/usage.md) | Все функции и настройки |
| [Протоколы](docs/protocols.md) | Форматы ссылок |
| [Разработка](docs/development.md) | Устройство, сборка, проверки, выпуск версий |

## Сборка

Нужны [Rust](https://rustup.rs) и Python 3.8 или новее. Для Linux ещё `musl-tools` и `squashfs-tools`,
[подробнее](docs/development.md#сборка).

```sh
git clone https://github.com/0xDEADCA7/VLESS-VPN.git
cd VLESS-VPN
python build.py
```

Готовые файлы появятся в папке `dist`. Каждое изменение собирается и проверяется в Windows и Linux.

## Обратная связь

Ошибки и предложения: [Issues](https://github.com/0xDEADCA7/VLESS-VPN/issues). Перед отправкой уберите из
текста и снимков ссылки на серверы и содержимое `xray.log`: в них пароли и адреса сайтов.

## Лицензии

Сторонние компоненты и их лицензии: [THIRD_PARTY.md](THIRD_PARTY.md).
