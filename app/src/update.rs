//! Обновления: пакет из выпуска на GitHub скачивается, сверяется по сумме и заменяет файлы.
//! Адрес репозитория записан здесь, расширение передаёт только номер версии.

use crate::core::folder;
use crate::http::{get, Proxy};
use crate::links::{fail, AppError};
use serde_json::{json, Value};
use std::fs;
use std::io::{self, Read};
use std::path::{Component, Path, PathBuf};
use std::time::Duration;

const RELEASES: &str = "https://github.com/0xDEADCA7/VLESS-VPN/releases/download/";
const TIMEOUT: Duration = Duration::from_secs(30);
pub const APP: &str = if cfg!(windows) { "vless-vpn.exe" } else { "vless-vpn" };
pub const XRAY: &str = if cfg!(windows) { "xray.exe" } else { "xray" };

fn failed(e: io::Error) -> AppError {
    AppError { code: "update_failed", detail: e.to_string() }
}

pub fn numbers(version: &str) -> Option<[u32; 3]> {
    let parts: Vec<u32> = version.split('.').map(|part| part.parse().ok()).collect::<Option<_>>()?;
    parts.try_into().ok()
}

/// Пакет для этой системы.
fn package() -> String {
    let system = if cfg!(windows) { "windows" } else { "linux" };
    let processor = if cfg!(target_arch = "aarch64") { "arm64" } else { "x64" };
    format!("update-{system}-{processor}.tar.gz")
}

fn staged() -> PathBuf {
    folder().join("update")
}

pub fn version_in(folder: &Path) -> String {
    fs::read_to_string(folder.join("version.txt")).unwrap_or_default().trim().to_string()
}

/// Скачивает и проверяет новую версию, но ничего не заменяет.
pub fn download(version: &str, proxy: Option<&Proxy>) -> Result<Value, AppError> {
    let own = numbers(env!("CARGO_PKG_VERSION"));
    if numbers(version).is_none() || numbers(version) <= own {
        return fail("update_failed", "version");
    }
    if version_in(&staged()) != version {
        let releases = std::env::var("VLESS_EXT_RELEASES").unwrap_or_else(|_| RELEASES.into()); // меняют только тесты
        let load = |name: &str| get(&format!("{releases}v{version}/{name}"), proxy, TIMEOUT, 100_000_000).map_err(failed);
        let (name, sums) = (package(), load("SHA256SUMS.txt")?);
        let sums = String::from_utf8_lossy(&sums).into_owned();
        let Some(sum) = sums.lines().filter_map(|line| line.split_once("  ")).find(|(_, file)| *file == name).map(|(sum, _)| sum) else {
            return fail("update_failed", &name);
        };
        let data = load(&name)?;
        let real: String = ring::digest::digest(&ring::digest::SHA256, &data).as_ref().iter().map(|b| format!("{b:02x}")).collect();
        if real != sum {
            return fail("update_failed", "SHA-256");
        }
        let fresh = folder().join("update.new");
        let _ = fs::remove_dir_all(&fresh);
        unpack(&data, &fresh).map_err(failed)?;
        let whole = [APP, XRAY, "extension/manifest.json"].iter().all(|name| fresh.join(name).is_file());
        if !whole || version_in(&fresh) != version {
            let _ = fs::remove_dir_all(&fresh);
            return fail("update_failed", &name);
        }
        let _ = fs::remove_dir_all(staged());
        fs::rename(&fresh, staged()).map_err(failed)?;
    }
    Ok(json!({"type": "downloaded", "version": version}))
}

/// Разбирает .tar.gz, который собрал build.py: только обычные файлы с короткими именами.
fn unpack(data: &[u8], to: &Path) -> io::Result<()> {
    let bad = || io::Error::from(io::ErrorKind::InvalidData);
    let mut tar = Vec::new();
    flate2::read::GzDecoder::new(data).take(300_000_000).read_to_end(&mut tar)?;
    let mut rest = tar.as_slice();
    while rest.len() >= 512 && rest[0] != 0 {
        let (head, after) = rest.split_at(512);
        let text = |from: usize, to: usize| std::str::from_utf8(&head[from..to]).map(|t| t.trim_matches(['\0', ' '])).map_err(|_| bad());
        let name = Path::new(text(0, 100)?);
        let size = usize::from_str_radix(text(124, 136)?, 8).map_err(|_| bad())?;
        let inside = name.components().all(|part| matches!(part, Component::Normal(_)));
        let known = name.starts_with("extension") || [APP, XRAY, "version.txt"].iter().any(|own| name == Path::new(own));
        if !inside || !known || head[156] != b'0' || size > after.len() {
            return Err(bad());
        }
        let path = to.join(name);
        fs::create_dir_all(path.parent().unwrap_or(to))?;
        fs::write(&path, &after[..size])?;
        #[cfg(unix)]
        if name.parent() == Some(Path::new("")) {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&path, fs::Permissions::from_mode(0o755))?;
        }
        rest = &after[size.next_multiple_of(512).min(after.len())..];
    }
    Ok(())
}

/// Ставит скачанную версию.
pub fn apply(version: &str) -> Result<Value, AppError> {
    if version.is_empty() || version_in(&staged()) != version {
        return fail("update_failed", "version");
    }
    replace(&staged(), &folder()).map_err(failed)?;
    Ok(json!({"type": "applied", "version": version}))
}

/// Переносит файлы из одной папки в другую поверх прежних. При ошибке всё возвращается как было.
pub fn replace(from: &Path, to: &Path) -> io::Result<()> {
    let mut names = Vec::new();
    list(from, Path::new(""), &mut names)?;
    let mut done: Vec<(PathBuf, PathBuf)> = Vec::new();
    for name in &names {
        let (fresh, target) = (from.join(name), to.join(name));
        let old = old_name(&target);
        // Работающую программу Windows не даёт перезаписать, но переименовать разрешает.
        let result = (|| {
            fs::create_dir_all(target.parent().unwrap_or(&target))?;
            let had = target.exists();
            if had {
                let _ = fs::remove_file(&old);
                fs::rename(&target, &old)?;
            }
            fs::rename(&fresh, &target).inspect_err(|_| if had { let _ = fs::rename(&old, &target); })
        })();
        if let Err(e) = result {
            for (fresh, target) in done.into_iter().rev() {
                let _ = fs::rename(&target, &fresh);
                let _ = fs::rename(old_name(&target), &target);
            }
            return Err(e);
        }
        done.push((fresh, target));
    }
    for (_, target) in &done {
        let _ = fs::remove_file(old_name(target));
    }
    let _ = fs::remove_dir_all(from);
    Ok(())
}

fn old_name(path: &Path) -> PathBuf {
    let mut name = path.as_os_str().to_owned();
    name.push(".old");
    name.into()
}

pub fn list(root: &Path, inside: &Path, names: &mut Vec<PathBuf>) -> io::Result<()> {
    for entry in fs::read_dir(root.join(inside))? {
        let entry = entry?;
        let name = inside.join(entry.file_name());
        if entry.file_type()?.is_dir() {
            list(root, &name, names)?;
        } else {
            names.push(name);
        }
    }
    Ok(())
}

/// Прежние программы нельзя удалить, пока они работают, поэтому убираем их при следующем запуске.
pub fn clean() {
    for name in [APP, XRAY] {
        let _ = fs::remove_file(old_name(&folder().join(name)));
    }
}

#[cfg(test)]
mod tests {
    use super::numbers;

    #[test]
    fn versions() {
        assert!(numbers("0.13.10") > numbers("0.13.9") && numbers("1.0.0") > numbers("0.99.99"));
        for bad in ["1.0", "1.0.0.0", "1.0.x", "", "../1.0.0"] {
            assert_eq!(numbers(bad), None);
        }
    }
}
