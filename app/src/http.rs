//! Простые запросы HTTPS: напрямую или через локальный прокси Xray.

use rustls::pki_types::ServerName;
use std::io::{self, Read, Write};
use std::net::{TcpStream, ToSocketAddrs};
use std::sync::{Arc, OnceLock};
use std::time::Duration;

pub struct Proxy {
    pub port: u16,
    pub user: String,
    pub password: String,
}

trait Channel: Read + Write {}
impl<T: Read + Write> Channel for T {}

fn error<T>(text: impl Into<String>) -> io::Result<T> {
    Err(io::Error::other(text.into()))
}

/// Скачивает страницу, проходя по перенаправлениям.
pub fn get(url: &str, proxy: Option<&Proxy>, timeout: Duration, limit: u64) -> io::Result<Vec<u8>> {
    let mut url = url.to_string();
    for _ in 0..5 {
        let (mut channel, head) = request(&url, proxy, timeout)?;
        let code = status(&head);
        match (code, header(&head, "location")) {
            (300..=399, Some(next)) => {
                // С защищённого адреса на незащищённый не переходим.
                if url.starts_with("https://") && !next.starts_with("https://") {
                    return error("bad redirect");
                }
                url = next.to_string();
            }
            (200..=299, _) => {
                let size = header(&head, "content-length").and_then(|size| size.parse::<u64>().ok());
                let mut body = Vec::new();
                // Сервер может закрыть соединение без прощания, поэтому полноту проверяем по длине.
                let end = (&mut channel).take(size.unwrap_or(limit).min(limit)).read_to_end(&mut body);
                return match size {
                    Some(size) if size > limit => error("too long"),
                    Some(size) if size != body.len() as u64 => Err(end.err().unwrap_or_else(|| io::ErrorKind::UnexpectedEof.into())),
                    _ => Ok(body),
                };
            }
            _ => return error(head.lines().next().unwrap_or("no answer")),
        }
    }
    error("too many redirects")
}

fn request(url: &str, proxy: Option<&Proxy>, timeout: Duration) -> io::Result<(Box<dyn Channel>, String)> {
    let Some((scheme, rest)) = url.split_once("://") else { return error("bad address") };
    let (place, path) = rest.find('/').map_or((rest, "/"), |at| rest.split_at(at));
    let secure = scheme == "https";
    let (host, port) = place.split_once(':').unwrap_or((place, if secure { "443" } else { "80" }));

    let mut socket = match proxy {
        Some(proxy) => TcpStream::connect(("127.0.0.1", proxy.port))?,
        None => connect(&format!("{host}:{port}"), timeout)?,
    };
    socket.set_read_timeout(Some(timeout))?;
    socket.set_write_timeout(Some(timeout))?;
    if let Some(proxy) = proxy {
        let login = to_base64(format!("{}:{}", proxy.user, proxy.password).as_bytes());
        write!(socket, "CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\nProxy-Authorization: Basic {login}\r\n\r\n")?;
        let head = read_head(&mut socket)?;
        if status(&head) != 200 {
            return error(format!("proxy: {}", head.lines().next().unwrap_or("")));
        }
    }
    let mut channel: Box<dyn Channel> = if secure {
        let name = ServerName::try_from(host.to_string()).map_err(io::Error::other)?;
        let session = rustls::ClientConnection::new(tls_config()?, name).map_err(io::Error::other)?;
        Box::new(rustls::StreamOwned::new(session, socket))
    } else {
        Box::new(socket)
    };
    write!(channel, "GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: Mozilla/5.0\r\nAccept: */*\r\nConnection: close\r\n\r\n")?;
    let head = read_head(&mut channel)?;
    Ok((channel, head))
}

fn connect(place: &str, timeout: Duration) -> io::Result<TcpStream> {
    let mut last = io::ErrorKind::NotFound.into();
    for address in place.to_socket_addrs()? {
        match TcpStream::connect_timeout(&address, timeout) {
            Ok(socket) => return Ok(socket),
            Err(e) => last = e,
        }
    }
    Err(last)
}

fn tls_config() -> io::Result<Arc<rustls::ClientConfig>> {
    static CONFIG: OnceLock<Arc<rustls::ClientConfig>> = OnceLock::new();
    if let Some(config) = CONFIG.get() {
        return Ok(config.clone());
    }
    let roots = rustls::RootCertStore { roots: webpki_roots::TLS_SERVER_ROOTS.to_vec() };
    // ring собирается без лишних инструментов в обеих системах, а его ключей для этих проверок достаточно.
    #[allow(deprecated)]
    let provider = Arc::new(rustls::crypto::ring::default_provider());
    let config = rustls::ClientConfig::builder_with_provider(provider)
        .with_safe_default_protocol_versions().map_err(io::Error::other)?
        .with_root_certificates(roots).with_no_client_auth();
    Ok(CONFIG.get_or_init(|| Arc::new(config)).clone())
}

/// Начало ответа до пустой строки.
fn read_head(from: &mut impl Read) -> io::Result<String> {
    let (mut head, mut byte) = (Vec::new(), [0]);
    while !head.ends_with(b"\r\n\r\n") {
        from.read_exact(&mut byte)?;
        head.push(byte[0]);
        if head.len() > 65536 {
            return error("long answer");
        }
    }
    Ok(String::from_utf8_lossy(&head).into_owned())
}

fn status(head: &str) -> u16 {
    head.split(' ').nth(1).and_then(|code| code.trim().parse().ok()).unwrap_or(0)
}

fn header<'a>(head: &'a str, name: &str) -> Option<&'a str> {
    head.lines().skip(1).filter_map(|line| line.split_once(':')).find(|(key, _)| key.eq_ignore_ascii_case(name)).map(|(_, value)| value.trim())
}

fn to_base64(data: &[u8]) -> String {
    const ALPHABET: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    data.chunks(3).flat_map(|part| {
        let bits = (0..3).fold(0, |sum, i| sum << 8 | u32::from(*part.get(i).unwrap_or(&0)));
        (0..4).map(move |i| if i > part.len() { '=' } else { ALPHABET[(bits >> (18 - 6 * i) & 63) as usize] as char })
    }).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn base64() {
        for (text, want) in [("", ""), ("f", "Zg=="), ("fo", "Zm8="), ("foo", "Zm9v"), ("u:p", "dTpw")] {
            assert_eq!(to_base64(text.as_bytes()), want);
        }
    }

    #[test]
    fn answers() {
        let head = "HTTP/1.1 302 Found\r\nLocation: https://a/b:c\r\nContent-Length: 5\r\n\r\n";
        assert_eq!((status(head), header(head, "location"), header(head, "age")), (302, Some("https://a/b:c"), None));
    }
}
