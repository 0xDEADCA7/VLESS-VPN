# Чужие компоненты

| Что | Где | Лицензия |
|---|---|---|
| [Xray-core](https://github.com/XTLS/Xray-core) | Скачивается при сборке, попадает внутрь установщиков | MPL 2.0, текст лежит в архиве Xray |
| [AppImage type2-runtime](https://github.com/AppImage/type2-runtime) | Начало файлов AppImage, скачивается при сборке | MIT, внутри библиотеки со своими лицензиями |
| [rustls](https://github.com/rustls/rustls), [ring](https://github.com/briansmith/ring), [serde_json](https://github.com/serde-rs/json), [flate2](https://github.com/rust-lang/flate2-rs), [webpki-roots](https://github.com/rustls/webpki-roots) и их зависимости | Внутри приложения, точный список в `app/Cargo.lock` | Условия в репозиториях библиотек |
| [Golos Text](https://github.com/googlefonts/golos-text) | `extension/fonts` | SIL OFL 1.1, `extension/fonts/golos-OFL.txt` |
| [Unbounded](https://github.com/w3f/unbounded) | `extension/fonts` | SIL OFL 1.1, `extension/fonts/unbounded-OFL.txt` |
| [HaGeZi DNS Blocklists](https://github.com/hagezi/dns-blocklists) | Скачиваются с GitHub, когда вы включаете блокировку | Условия в репозитории списков |
