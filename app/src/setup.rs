//! Запуск из AppImage: ставит приложение, Xray и расширение в домашнюю папку и показывает последний шаг.
//! Работать прямо из AppImage нельзя: браузеру нужна постоянная папка с расширением.

use crate::core::folder;
use crate::update::{list, numbers, replace, version_in, APP, XRAY};
use serde_json::json;
use std::io::{self, Read, Write};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};
use std::{env, fs, thread};

const OWN: &str = env!("CARGO_PKG_VERSION");
const HOST: &str = "com.vless_ext.host.json";
/// Папки настроек браузеров, которые смогут найти приложение.
const CONFIGS: [&str; 4] = ["google-chrome", "chromium", "microsoft-edge", "BraveSoftware/Brave-Browser"];
const BROWSERS: [&str; 8] = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser", "firefox", "firefox-esr"];

const FIREFOX_PAGE: &str = "about:debugging#/runtime/this-firefox";
const FOREVER: &str = "https://github.com/0xDEADCA7/VLESS-VPN/blob/main/docs/install.md#firefox";

struct Places {
    target: PathBuf,
    config: PathBuf,
    firefox: PathBuf,
}

fn places() -> io::Result<Places> {
    let absolute = |name: &str| env::var_os(name).map(PathBuf::from).filter(|path| path.is_absolute());
    let home = absolute("HOME").ok_or_else(|| io::Error::other("не найдена домашняя папка"))?;
    Ok(Places {
        target: absolute("XDG_DATA_HOME").unwrap_or_else(|| home.join(".local/share")).join("vless-ext"),
        config: absolute("XDG_CONFIG_HOME").unwrap_or_else(|| home.join(".config")),
        firefox: home.join(".mozilla/native-messaging-hosts"),
    })
}

pub fn run(arguments: &[String]) -> i32 {
    #[cfg(unix)]
    unsafe {
        if libc::geteuid() == 0 {
            eprintln!("Запустите без sudo: установка идёт в вашу домашнюю папку.");
            return 1;
        }
        // Браузер, который мы откроем, не должен держать AppImage смонтированным.
        for file in 3..1024 {
            libc::fcntl(file, libc::F_SETFD, libc::FD_CLOEXEC);
        }
    }
    let places = match places() {
        Ok(places) => places,
        Err(e) => {
            eprintln!("Не получилось: {e}");
            return 1;
        }
    };
    match arguments {
        [] => {}
        [one] if one == "--uninstall" => return match uninstall(&places) {
            Ok(()) => {
                println!("Удалено. Само расширение уберите на странице chrome://extensions, в Firefox about:addons.");
                0
            }
            Err(e) => {
                eprintln!("Не получилось удалить: {e}");
                1
            }
        },
        _ => {
            eprintln!("Запустите без параметров, чтобы установить, или с --uninstall, чтобы удалить.");
            return 1;
        }
    }

    let browser = find_browser();
    let result = install(&places);
    let extension = places.target.join("extension").to_string_lossy().into_owned();
    let title = match &result {
        Ok((before, true)) if before.is_empty() => format!("Версия {OWN} установлена. Остался один шаг в браузере"),
        Ok((before, true)) if numbers(before) < numbers(OWN) => format!("Обновлено до версии {OWN}. Откройте окно расширения и нажмите «Применить»"),
        Ok((_, true)) => format!("Файлы были повреждены, версия {OWN} установлена заново"),
        Ok((before, false)) if before == OWN => format!("Версия {OWN} уже установлена"),
        Ok((before, false)) => format!("У вас уже стоит версия новее: {before}"),
        Err(_) => "Не получилось установить".into(),
    };
    let problem = match &result {
        Err(e) => e.to_string(),
        Ok(_) if browser.is_none() => "Не найден подходящий браузер. Установите Chrome, Chromium, Edge, Brave или Firefox обычным пакетом: \
            из snap и flatpak браузер обычно не может запустить приложение.".into(),
        Ok(_) => String::new(),
    };
    println!("{title}.");
    if !problem.is_empty() {
        println!("{problem}");
    }
    let firefox = browser.as_ref().and_then(|path| path.file_name()).is_some_and(|name| name.to_string_lossy().starts_with("firefox"));
    let file = format!("{extension}/firefox/manifest.json");
    if result.is_ok() {
        println!("\nДля Chrome, Edge и Brave:\n1. Откройте chrome://extensions (в Edge edge://extensions).\n2. Включите «Режим разработчика».\n\
            3. Нажмите «Загрузить распакованное расширение» и выберите папку:\n   {extension}");
        println!("\nДля Firefox:\n1. Откройте {FIREFOX_PAGE}.\n2. Нажмите «Загрузить временное дополнение» и выберите файл:\n   {file}\n\
            После перезапуска Firefox это придётся повторить. Как поставить навсегда: {FOREVER}");
    }
    if ["DISPLAY", "WAYLAND_DISPLAY"].iter().any(|name| env::var_os(name).is_some_and(|value| !value.is_empty())) {
        if let Err(e) = show(&page(&title, &problem, result.is_ok(), &extension, firefox), browser) {
            eprintln!("Страница с подсказкой не открылась: {e}");
        }
    }
    i32::from(result.is_err())
}

/// Возвращает версию, которая стояла до этого (или пустую строку), и пришлось ли ставить файлы.
fn install(places: &Places) -> io::Result<(String, bool)> {
    let target = &places.target;
    let (app, xray) = (target.join(APP), target.join(XRAY));
    let works = || {
        check(&app, &[], b"\x0e\0\0\0{\"cmd\":\"stop\"}", "\"stopped\"")?;
        check(&xray, &["version"], b"", "Xray")
    };
    let before = version_in(target);
    // Расширение обновляется само, поэтому старый AppImage не должен вернуть старую версию.
    let ready = numbers(&before) >= numbers(OWN) && target.join("extension/manifest.json").is_file() && works().is_ok();
    if !ready {
        let staged = target.join("update");
        let _ = fs::remove_dir_all(&staged);
        copy(&folder(), &staged)?;
        replace(&staged, target)?;
        for old in ["host.sh", "host.py", "links.py"] {
            let _ = fs::remove_file(target.join(old)); // до версии 0.13 приложение было на Python
        }
        works()?;
    }
    let origin = format!("chrome-extension://{}/", include_str!("../../extension_id.txt").trim());
    for browser in CONFIGS {
        describe(&places.config.join(browser).join("NativeMessagingHosts"), &app, "allowed_origins", &origin)?;
    }
    describe(&places.firefox, &app, "allowed_extensions", include_str!("../../firefox_id.txt").trim())?;
    Ok((before, !ready))
}

/// По этому описанию браузер находит приложение.
fn describe(folder: &Path, app: &Path, allowed: &str, id: &str) -> io::Result<()> {
    let manifest = json!({
        "name": HOST.trim_end_matches(".json"), "description": "VLESS VPN", "path": app.to_string_lossy(), "type": "stdio", allowed: [id],
    });
    fs::create_dir_all(folder)?;
    fs::write(folder.join(HOST), format!("{manifest:#}\n"))
}

fn copy(from: &Path, to: &Path) -> io::Result<()> {
    fs::create_dir_all(to)?;
    fs::copy(env::current_exe()?, to.join(APP))?;
    for name in [XRAY, "version.txt"] {
        fs::copy(from.join(name), to.join(name))?;
    }
    let mut names = Vec::new();
    list(from, Path::new("extension"), &mut names)?;
    for name in names {
        let path = to.join(&name);
        fs::create_dir_all(path.parent().unwrap_or(to))?;
        fs::copy(from.join(&name), path)?;
    }
    Ok(())
}

/// Запускает программу так же, как потом браузер, и ждёт в ответе нужное слово.
fn check(program: &Path, arguments: &[&str], input: &[u8], expected: &str) -> io::Result<()> {
    let fail = |e: String| io::Error::other(format!("{} не запускается: {e}", program.display()));
    let mut child = Command::new(program).args(arguments).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().map_err(|e| fail(e.to_string()))?;
    if let Some(mut stdin) = child.stdin.take() {
        let _ = stdin.write_all(input);
    }
    let output = child.wait_with_output()?;
    if String::from_utf8_lossy(&output.stdout).contains(expected) { Ok(()) } else { Err(fail(output.status.to_string())) }
}

fn uninstall(places: &Places) -> io::Result<()> {
    let absent = |result: io::Result<()>| result.or_else(|e| if e.kind() == io::ErrorKind::NotFound { Ok(()) } else { Err(e) });
    for browser in CONFIGS {
        absent(fs::remove_file(places.config.join(browser).join("NativeMessagingHosts").join(HOST)))?;
    }
    absent(fs::remove_file(places.firefox.join(HOST)))?;
    absent(fs::remove_dir_all(&places.target))
}

/// Браузер, в который можно поставить расширение. Если их несколько, берём тот, что выбран в системе.
fn find_browser() -> Option<PathBuf> {
    let usual = Command::new("xdg-settings").args(["get", "default-web-browser"]).stderr(Stdio::null()).output()
        .map(|output| String::from_utf8_lossy(&output.stdout).trim().trim_end_matches(".desktop").to_string()).unwrap_or_default();
    let folders: Vec<PathBuf> = env::split_paths(&env::var_os("PATH")?).collect();
    let mut found = BROWSERS.iter().flat_map(|name| folders.iter().map(move |folder| folder.join(name))).filter(|path| {
        let Ok(real) = path.canonicalize() else { return false };
        if !real.is_file() {
            return false;
        }
        let place = real.to_string_lossy();
        // chromium-browser в Ubuntu это маленький скрипт, который запускает snap.
        let script = || fs::metadata(&real).is_ok_and(|data| data.len() < 10_000) && fs::read(&real).is_ok_and(|text| String::from_utf8_lossy(&text).contains("/snap/bin"));
        !place.contains("snap") && !place.contains("flatpak") && !script()
    }).collect::<Vec<_>>();
    let index = found.iter().position(|path| !usual.is_empty() && path.file_name().is_some_and(|name| name == usual.as_str())).unwrap_or(0);
    if found.is_empty() { None } else { Some(found.swap_remove(index)) }
}

fn page(title: &str, problem: &str, done: bool, extension: &str, firefox: bool) -> String {
    let safe = |text: &str| text.replace('&', "&amp;").replace('<', "&lt;").replace('"', "&quot;");
    include_str!("../../installer/linux/welcome.html")
        .replace("{{title}}", &safe(title))
        .replace("{{problem}}", &safe(problem))
        .replace("{{state}}", if done { "done" } else { "failed" })
        .replace("{{folder}}", &safe(extension))
        .replace("{{browser}}", if firefox { "firefox" } else { "chrome" })
        .replace("{{debugging}}", FIREFOX_PAGE)
        .replace("{{forever}}", FOREVER)
}

/// Показывает страницу один раз и заканчивает работу. Через 127.0.0.1, потому что
/// браузеру из snap нельзя читать файлы из скрытых папок.
fn show(page: &str, browser: Option<PathBuf>) -> io::Result<()> {
    let server = TcpListener::bind(("127.0.0.1", 0))?;
    server.set_nonblocking(true)?;
    let address = format!("http://{}/", server.local_addr()?);
    println!("\nЭто же с кнопками «Скопировать»: {address}");
    let mut command = Command::new(browser.unwrap_or_else(|| "xdg-open".into()));
    command.arg(&address).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    for name in ["APPDIR", "APPIMAGE", "ARGV0", "OWD"] {
        command.env_remove(name);
    }
    #[cfg(unix)]
    std::os::unix::process::CommandExt::process_group(&mut command, 0); // закрытый терминал не закроет браузер
    let opened = command.spawn();
    let mut end = Instant::now() + Duration::from_secs(60);
    let mut shown = false;
    while Instant::now() < end {
        let Ok((mut stream, _)) = server.accept() else {
            thread::sleep(Duration::from_millis(50));
            continue;
        };
        let _ = stream.set_nonblocking(false);
        let _ = stream.set_read_timeout(Some(Duration::from_secs(1)));
        // Браузер иногда открывает соединение заранее и ничего не просит, а ещё ищет значок сайта.
        let mut request = [0; 4096];
        let size = stream.read(&mut request).unwrap_or(0);
        let wanted = request[..size].starts_with(b"GET / ");
        let (status, body) = if wanted { ("200 OK", page) } else { ("404 Not Found", "") };
        let sent = write!(stream, "HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n{body}", body.len());
        if wanted && sent.is_ok() && !shown {
            shown = true;
            end = Instant::now() + Duration::from_secs(3);
        }
    }
    if shown { Ok(()) } else { opened.and(Err(io::Error::other("браузер не ответил"))) }
}
