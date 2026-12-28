//! Запущенный Xray с одним сервером.

use crate::http::{get, Proxy};
use crate::links::{build_config, fail, parse_link, AppError, Server};
use ring::rand::{SecureRandom, SystemRandom};
use serde_json::{json, Value};
use std::fs::{remove_file, File};
use std::io::{self, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
#[cfg(windows)]
use std::sync::OnceLock;
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

const TIMEOUT: Duration = Duration::from_secs(10);

/// Паника в одном потоке не должна ломать остальные.
pub fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

pub fn folder() -> PathBuf {
    std::env::current_exe().ok().and_then(|exe| exe.parent().map(Path::to_path_buf)).unwrap_or_default()
}

fn command() -> Result<Command, AppError> {
    // Только для тестов.
    if let Some(list) = std::env::var("VLESS_EXT_CORE").ok().and_then(|text| serde_json::from_str::<Vec<String>>(&text).ok()) {
        let mut command = Command::new(&list[0]);
        command.args(&list[1..]);
        return Ok(command);
    }
    let exe = folder().join(if cfg!(windows) { "xray.exe" } else { "xray" });
    if !exe.exists() {
        return fail("core_missing", "");
    }
    let mut command = Command::new(exe);
    command.args(["run", "-config", "stdin:"]);
    Ok(command)
}

/// Xray завершится вместе с приложением, даже если того убьют.
#[cfg(windows)]
fn spawn(command: &mut Command) -> io::Result<Child> {
    use std::os::windows::{io::AsRawHandle, process::CommandExt};
    use windows_sys::Win32::System::JobObjects::*;
    use windows_sys::Win32::System::Threading::CREATE_NO_WINDOW;

    static JOB: OnceLock<usize> = OnceLock::new();
    let job = *JOB.get_or_init(|| unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(job, JobObjectExtendedLimitInformation, (&raw const info).cast(), size_of_val(&info) as u32);
        job as usize
    });
    let child = command.creation_flags(CREATE_NO_WINDOW).spawn()?;
    unsafe { AssignProcessToJobObject(job as _, child.as_raw_handle() as _) };
    Ok(child)
}

#[cfg(unix)]
fn spawn(command: &mut Command) -> io::Result<Child> {
    use std::os::unix::process::CommandExt;
    unsafe {
        command.pre_exec(|| {
            #[cfg(target_os = "linux")]
            libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGKILL);
            Ok(())
        })
    };
    command.spawn()
}

fn secret(bytes: usize) -> Result<String, AppError> {
    let mut data = vec![0; bytes];
    if SystemRandom::new().fill(&mut data).is_err() {
        return fail("raw", "random");
    }
    Ok(data.iter().map(|b| format!("{b:02x}")).collect())
}

/// Журнал основного соединения. Пусто, если вести его запретили в настройках.
static LOG: Mutex<Option<File>> = Mutex::new(None);

/// Начинает журнал заново или прекращает и стирает: в нём адреса открытых сайтов.
pub fn keep_log(keep: bool) -> io::Result<()> {
    let path = folder().join("xray.log");
    let mut log = lock(&LOG);
    *log = None; // сначала закрываем прежний файл
    if keep {
        *log = File::create(path).ok(); // без журнала VPN работает и так
        return Ok(());
    }
    match remove_file(path) {
        Err(e) if e.kind() != io::ErrorKind::NotFound => Err(e),
        _ => Ok(()),
    }
}

pub struct Core {
    pub server: Server,
    pub proxy: Proxy,
    child: Mutex<Child>,
    tail: Arc<Mutex<Vec<u8>>>,
    readers: Mutex<Vec<JoinHandle<()>>>,
}

impl Core {
    /// Запускает Xray для ссылки и ждёт, пока откроется локальный порт.
    pub fn launch(link: &str, logged: bool) -> Result<Self, AppError> {
        let server = parse_link(link)?;
        let raw = |e: io::Error| AppError { code: "core_failed", detail: e.to_string() };
        let port = TcpListener::bind("127.0.0.1:0").and_then(|l| l.local_addr()).map_err(raw)?.port();
        let (user, password) = (secret(8)?, secret(16)?);
        let config = build_config(&server, port, &user, &password);

        let mut child = spawn(command()?.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped())).map_err(raw)?;
        let tail = Arc::new(Mutex::new(Vec::new()));
        let mut readers = Vec::new();
        if let Some(out) = child.stdout.take() {
            readers.push(collect(out, tail.clone(), logged));
        }
        if let Some(out) = child.stderr.take() {
            readers.push(collect(out, tail.clone(), logged));
        }
        // Конфигурация с ключом передаётся через stdin и не пишется на диск.
        // Если процесс уже умер, запись не удастся, и это покажет проверка ниже.
        if let Some(mut input) = child.stdin.take() {
            let _ = input.write_all(config.to_string().as_bytes());
        }

        let core = Self { server, proxy: Proxy { port, user, password }, child: Mutex::new(child), tail, readers: Mutex::new(readers) };
        let begin = Instant::now();
        while begin.elapsed() < TIMEOUT && !core.exited() {
            if TcpStream::connect(("127.0.0.1", port)).is_ok() {
                return Ok(core);
            }
            thread::sleep(Duration::from_millis(50));
        }
        core.stop();
        fail("core_failed", &core.tail())
    }

    pub fn exited(&self) -> bool {
        !matches!(lock(&self.child).try_wait(), Ok(None))
    }

    pub fn stop(&self) {
        let mut child = lock(&self.child);
        let _ = child.kill();
        let _ = child.wait();
    }

    /// Последние строки вывода Xray. Вызывается, когда он уже завершился.
    pub fn tail(&self) -> String {
        for reader in lock(&self.readers).drain(..) {
            let _ = reader.join();
        }
        let text = String::from_utf8_lossy(&lock(&self.tail)).into_owned();
        let skip = text.chars().count().saturating_sub(600);
        text.chars().skip(skip).collect::<String>().trim().to_string()
    }

    /// Открывает проверочную страницу через прокси: отвечает ли сервер.
    pub fn check(&self) -> Value {
        let begin = Instant::now();
        match self.fetch("https://www.gstatic.com/generate_204") {
            Ok(_) => json!({"type": "check", "ok": true, "ms": begin.elapsed().as_millis() as u64}),
            Err(e) => {
                let code = if self.server.unverified { "no_cert" } else { "no_answer" };
                json!({"type": "check", "ok": false, "code": code, "error": e.to_string()})
            }
        }
    }

    /// Страна, из которой сервер выходит в интернет. Запрос идёт через сам сервер.
    pub fn country(&self) -> String {
        let page = self.fetch("https://www.cloudflare.com/cdn-cgi/trace").unwrap_or_default();
        let code = page.lines().find_map(|line| line.strip_prefix("loc=")).unwrap_or("").trim();
        let good = code.len() == 2 && code.bytes().all(|b| b.is_ascii_alphabetic()) && code != "XX";
        if good { code.to_string() } else { String::new() }
    }

    fn fetch(&self, url: &str) -> io::Result<String> {
        get(url, Some(&self.proxy), TIMEOUT, 4096).map(|page| String::from_utf8_lossy(&page).into_owned())
    }
}

impl Drop for Core {
    fn drop(&mut self) {
        self.stop();
    }
}

fn collect(mut out: impl Read + Send + 'static, tail: Arc<Mutex<Vec<u8>>>, logged: bool) -> JoinHandle<()> {
    thread::spawn(move || {
        let mut part = [0; 4096];
        while let Ok(size @ 1..) = out.read(&mut part) {
            if logged {
                if let Some(log) = lock(&LOG).as_mut() {
                    let _ = log.write_all(&part[..size]);
                }
            }
            let mut tail = lock(&tail);
            tail.extend_from_slice(&part[..size]);
            let extra = tail.len().saturating_sub(4096);
            tail.drain(..extra);
        }
    })
}
