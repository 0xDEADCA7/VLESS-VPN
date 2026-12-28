//! Приложение для Windows и Linux. Браузер запускает его через Native Messaging,
//! а оно запускает и останавливает Xray.

mod core;
mod http;
mod links;
#[cfg(any(unix, debug_assertions))] // в Windows ставит Setup.exe, а отладочная сборка нужна для проверки
mod setup;
mod update;

use crate::core::{keep_log, lock, Core};
use links::{fail, AppError};
use serde_json::{json, Value};
use std::io::{self, Read, Write};
use std::sync::{Arc, Condvar, Mutex};
use std::thread;
use std::time::Duration;

/// Основное соединение.
static CORE: Mutex<Option<Arc<Core>>> = Mutex::new(None);

/// Столько серверов можно проверять ещё, кроме уже начатых.
static PROBES: (Mutex<u32>, Condvar) = (Mutex::new(4), Condvar::new());

fn send(message: &Value) {
    let data = message.to_string();
    let mut out = io::stdout().lock();
    // Ошибка значит, что браузер уже закрыл соединение: скоро закончится и ввод.
    let _ = out.write_all(&(data.len() as u32).to_ne_bytes()).and_then(|()| out.write_all(data.as_bytes())).and_then(|()| out.flush());
}

fn receive() -> Option<Value> {
    let mut input = io::stdin().lock();
    let mut head = [0; 4];
    input.read_exact(&mut head).ok()?;
    let size = u32::from_ne_bytes(head) as usize;
    if size > 1_000_000 {
        return None;
    }
    let mut body = vec![0; size];
    input.read_exact(&mut body).ok()?;
    serde_json::from_slice(&body).ok()
}

fn stop() {
    let core = lock(&CORE).take();
    if let Some(core) = core {
        core.stop();
    }
}

fn start(link: &str, log: bool) -> Result<Value, AppError> {
    stop();
    let _ = keep_log(log); // не стёрся старый журнал: включить VPN это не мешает
    let core = Arc::new(Core::launch(link, true)?);
    *lock(&CORE) = Some(core.clone());
    let reply = json!({
        "type": "started", "port": core.proxy.port, "user": core.proxy.user, "password": core.proxy.password,
        "insecure": core.server.open, "bypass": core.server.bypass, "socks": true,
    });
    thread::spawn(move || {
        while !core.exited() {
            thread::sleep(Duration::from_millis(200));
        }
        // Если соединение всё ещё считается основным, остановили его не мы.
        if lock(&CORE).as_ref().is_some_and(|current| Arc::ptr_eq(current, &core)) {
            send(&json!({"type": "exited", "detail": core.tail()}));
        }
    });
    Ok(reply)
}

/// Проверяет сервер отдельным Xray, не трогая основное соединение.
fn probe(link: &str) -> Result<Value, AppError> {
    let (free, freed) = &PROBES;
    let mut left = freed.wait_while(lock(free), |left| *left == 0).unwrap_or_else(|poisoned| poisoned.into_inner());
    *left -= 1;
    drop(left);
    let result = Core::launch(link, false).map(|core| {
        let mut first = core.check();
        first["type"] = json!("probe");
        if first["ok"] == true {
            // Без сервера страна была бы вашей, показывать её как страну сервера нельзя.
            first["country"] = json!(if core.server.bypass { String::new() } else { core.country() });
            // Первый запрос медленнее из-за установки соединения.
            let second = core.check();
            if second["ms"].as_u64().is_some_and(|ms| first["ms"].as_u64().is_some_and(|before| ms < before)) {
                first["ms"] = second["ms"].clone();
            }
        }
        first
    });
    *lock(free) += 1;
    freed.notify_one();
    result
}

fn answer(message: &Value, action: impl FnOnce(&str) -> Result<Value, AppError>) {
    let subject = message["link"].as_str().or(message["version"].as_str()).unwrap_or("");
    let mut reply = action(subject)
        .unwrap_or_else(|e| json!({"type": "error", "code": e.code, "detail": e.detail}));
    reply["seq"] = message["seq"].clone();
    send(&reply);
}

/// vless-vpn show ССЫЛКА: что Xray получит из этой ссылки. Ничего не запускает.
fn show(link: &str) {
    println!("{:#}", match links::parse_link(link) {
        Ok(s) => json!({
            "name": s.name, "open": s.open, "unverified": s.unverified, "bypass": s.bypass,
            "config": links::build_config(&s, 1080, "user", "password"),
        }),
        Err(e) => json!({"error": e.code, "detail": e.detail}),
    });
}

fn main() {
    // Браузер первым параметром передаёт адрес расширения, с командой он не совпадёт.
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    if let [command, link] = arguments.as_slice() {
        if command == "show" {
            return show(link);
        }
    }
    // Под именем AppRun программа лежит только внутри AppImage: значит, его запустил человек.
    #[cfg(any(unix, debug_assertions))]
    if std::env::current_exe().is_ok_and(|exe| exe.file_stem().is_some_and(|name| name == "AppRun")) {
        std::process::exit(setup::run(&arguments));
    }
    update::clean();
    while let Some(message) = receive() {
        let running = lock(&CORE).clone();
        // Проверки идут в фоне, чтобы не задерживать включение VPN и смену сервера.
        match (message["cmd"].as_str().unwrap_or(""), running) {
            ("probe", _) => drop(thread::spawn(move || answer(&message, probe))),
            ("check", Some(core)) => drop(thread::spawn(move || answer(&message, |_| Ok(core.check())))),
            // При включённом VPN скачиваем через него: напрямую GitHub может быть недоступен.
            ("download", core) => drop(thread::spawn(move || answer(&message, |version| update::download(version, core.as_deref().map(|c| &c.proxy))))),
            ("apply", _) => answer(&message, update::apply),
            ("start", _) => answer(&message, |link| start(link, message["log"] != false)),
            ("log", _) => answer(&message, |_| match keep_log(message["keep"] != false) {
                Ok(()) => Ok(json!({"type": "log"})),
                Err(e) => fail("log_failed", &e.to_string()),
            }),
            ("stop", _) => answer(&message, |_| {
                stop();
                Ok(json!({"type": "stopped"}))
            }),
            _ => answer(&message, |_| fail("raw", "bad command")),
        }
    }
    stop();
}
