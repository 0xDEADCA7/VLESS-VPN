//! Разбор ссылок на серверы и сборка конфигурации Xray.
//! Для показа в окне те же ссылки разбирает extension/link.js.

use serde_json::{json, Map, Value};

/// Ошибка с кодом; текст на нужном языке подставляет расширение (i18n.js).
#[derive(Debug, Clone, PartialEq)]
pub struct AppError {
    pub code: &'static str,
    pub detail: String,
}

pub fn fail<T>(code: &'static str, detail: &str) -> Result<T, AppError> {
    Err(AppError { code, detail: detail.to_string() })
}

#[derive(Debug, Clone)]
pub struct Server {
    pub name: String,
    pub outbound: Value,
    pub dns: Option<Value>,
    /// Трафик до сервера ничем не зашифрован.
    pub open: bool,
    /// Ссылка просит не проверять сертификат. Xray этого не умеет, поэтому проверка остаётся.
    pub unverified: bool,
    pub bypass: bool,
}

const SS_METHODS: [&str; 9] = [
    "aes-128-gcm", "aes-256-gcm", "chacha20-poly1305", "chacha20-ietf-poly1305", "xchacha20-poly1305",
    "xchacha20-ietf-poly1305", "2022-blake3-aes-128-gcm", "2022-blake3-aes-256-gcm", "2022-blake3-chacha20-poly1305",
];

#[derive(Clone, Copy, PartialEq)]
enum Protocol { Vless, Trojan, Shadowsocks, Hysteria, Socks, Http }

impl Protocol {
    fn from_scheme(scheme: &str) -> Option<Self> {
        Some(match scheme {
            "vless" => Self::Vless,
            "trojan" => Self::Trojan,
            "ss" => Self::Shadowsocks,
            "hysteria2" | "hy2" => Self::Hysteria,
            "socks" | "socks5" | "socks5h" => Self::Socks,
            "http" | "https" => Self::Http,
            _ => return None,
        })
    }

    /// Название в Xray.
    fn name(self) -> &'static str {
        match self {
            Self::Vless => "vless",
            Self::Trojan => "trojan",
            Self::Shadowsocks => "shadowsocks",
            Self::Hysteria => "hysteria",
            Self::Socks => "socks",
            Self::Http => "http",
        }
    }
}

struct Link {
    protocol: Protocol,
    scheme: String,
    user: String,
    host: String,
    port: u16,
    params: Vec<(String, String)>,
    name: String,
}

impl Link {
    /// Пустых значений в параметрах нет, поэтому None означает «не указано».
    fn get(&self, name: &str) -> Option<&str> {
        self.params.iter().find(|(key, _)| key == name).map(|(_, value)| value.as_str())
    }
    fn or(&self, name: &str, default: &str) -> String {
        self.get(name).unwrap_or(default).to_string()
    }
}

fn unquote(text: &str) -> String {
    let bytes = text.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        let digit = |at: usize| bytes.get(at).and_then(|b| (*b as char).to_digit(16));
        match (bytes[i], digit(i + 1), digit(i + 2)) {
            (b'%', Some(high), Some(low)) => {
                out.push((high * 16 + low) as u8);
                i += 3;
            }
            (byte, ..) => {
                out.push(byte);
                i += 1;
            }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

/// Обычный и «адресный» base64, с дополнением и без. None, если это не он.
fn from_base64(text: &str) -> Option<String> {
    let text = unquote(text);
    let text = text.trim_end_matches('=');
    if text.len() % 4 == 1 {
        return None;
    }
    let (mut out, mut buffer, mut bits) = (Vec::new(), 0u32, 0);
    for c in text.bytes() {
        let value = match c {
            b'A'..=b'Z' => c - b'A',
            b'a'..=b'z' => c - b'a' + 26,
            b'0'..=b'9' => c - b'0' + 52,
            b'+' | b'-' => 62,
            b'/' | b'_' => 63,
            _ => return None,
        };
        buffer = buffer << 6 | u32::from(value);
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((buffer >> bits) as u8);
            buffer &= (1 << bits) - 1;
        }
    }
    String::from_utf8(out).ok()
}

fn cut<'a>(text: &'a str, mark: &str) -> (&'a str, &'a str) {
    text.split_once(mark).unwrap_or((text, ""))
}

/// «адрес:порт/путь» -> адрес, порт, путь.
fn split_place(place: &str) -> Option<(&str, &str, Option<&str>)> {
    let end = if place.starts_with('[') {
        let close = place.find(']')?;
        let inside = &place[1..close];
        if inside.is_empty() || !inside.chars().all(|c| c.is_ascii_hexdigit() || c == ':' || c == '.') {
            return None;
        }
        close + 1
    } else {
        let end = place.find([':', '/']).unwrap_or(place.len());
        if end == 0 || place[..end].contains(|c: char| c.is_whitespace() || c == '[' || c == ']') {
            return None;
        }
        end
    };
    let (host, rest) = place.split_at(end);
    let (port, path) = match rest.find('/') {
        Some(at) => (&rest[..at], Some(&rest[at..])),
        None => (rest, None),
    };
    if !port.is_empty() && !port.starts_with(':') || path.is_some_and(|p| p.contains('\n')) {
        return None;
    }
    Some((host, port.strip_prefix(':').unwrap_or(""), path))
}

fn split_link(text: &str) -> Result<Link, AppError> {
    // Режем по порядку: в названии и параметрах бывают «@», «/» и «?».
    let (link, name) = cut(text.trim(), "#");
    let (scheme, rest) = cut(link, "://");
    let scheme = scheme.to_lowercase();
    let Some(protocol) = Protocol::from_scheme(&scheme) else { return fail("link_scheme", "") };
    let (rest, query) = cut(rest, "?");
    let mut rest = rest.to_string();
    if protocol == Protocol::Shadowsocks && !rest.contains('@') {
        // Старый вид: ss://base64(всё)
        let whole = from_base64(&rest).filter(|t| !t.is_empty());
        rest = whole.or_else(|| from_base64(rest.trim_end_matches('/'))).unwrap_or_default();
    }
    let (user, place) = rest.rsplit_once('@').unwrap_or(("", &rest));
    let Some((host, port, path)) = split_place(place) else { return fail("link_incomplete", "") };
    if protocol == Protocol::Http && (port.is_empty() || path.is_some_and(|p| p != "/")) {
        return fail("link_page", ""); // обычная страница или подписка, а не прокси
    }
    let port = match (port, protocol) {
        ("", Protocol::Hysteria) => "443",
        ("", Protocol::Socks) => "1080",
        ("", _) => return fail("link_incomplete", ""),
        // «443,20000-30000»: основной порт первый
        (port, Protocol::Hysteria) => port.split([',', '-']).next().unwrap_or(""),
        (port, _) => port,
    };
    let digits = (1..=5).contains(&port.len()) && port.bytes().all(|b| b.is_ascii_digit());
    let Some(port) = port.parse::<u16>().ok().filter(|p| digits && *p > 0) else { return fail("link_port", "") };

    let host = host.trim_matches(['[', ']']).to_lowercase();
    let name = unquote(name).trim().to_string();
    let params = query.split('&').map(|pair| cut(pair, "=")).filter(|(_, value)| !value.is_empty())
        .map(|(key, value)| (unquote(&key.replace('+', " ")), unquote(&value.replace('+', " ")))).collect();
    Ok(Link {
        protocol, scheme, user: user.to_string(), port, params,
        name: if name.is_empty() { host.clone() } else { name },
        host,
    })
}

fn is_uuid(text: &str) -> bool {
    let hex = text.replace('-', "");
    hex.len() == 32 && hex.bytes().all(|b| b.is_ascii_hexdigit())
}

/// Настройки входа для протокола.
fn login(s: &Link) -> Result<Map<String, Value>, AppError> {
    let map = |value: Value| Ok(value.as_object().cloned().unwrap_or_default());
    if matches!(s.protocol, Protocol::Socks | Protocol::Http) {
        let packed = if s.protocol == Protocol::Socks && !s.user.contains(':') { from_base64(&s.user) } else { None };
        let (user, password) = match packed.as_deref().and_then(|t| t.split_once(':')) {
            Some((user, password)) => (user.to_string(), password.to_string()),
            None => {
                let (user, password) = cut(&s.user, ":");
                (unquote(user), unquote(password))
            }
        };
        return map(if user.is_empty() { json!({}) } else { json!({"user": user, "pass": password}) });
    }
    let user = unquote(&s.user);
    if user.is_empty() {
        return fail("link_incomplete", "");
    }
    match s.protocol {
        Protocol::Vless => {
            if user.chars().count() == 36 && !is_uuid(&user) {
                return fail("link_uuid", "");
            }
            let mut out = json!({"id": user, "encryption": s.or("encryption", "none")});
            if let Some(flow) = s.get("flow") {
                out["flow"] = json!(flow);
            }
            map(out)
        }
        Protocol::Trojan => map(json!({"password": user})),
        Protocol::Hysteria => map(json!({"version": 2})), // пароль уходит в hysteriaSettings
        _ => {
            if let Some(plugin) = s.get("plugin") {
                return fail("link_plugin", cut(plugin, ";").0);
            }
            let secret = if user.contains(':') { user } else { from_base64(&user).unwrap_or_default() };
            let (method, password) = cut(&secret, ":");
            if password.is_empty() {
                return fail("link_incomplete", "");
            }
            if !SS_METHODS.contains(&method.to_lowercase().as_str()) {
                return fail("link_method", method);
            }
            map(json!({"method": method.to_lowercase(), "password": password}))
        }
    }
}

fn tls_settings(s: &Link, alpn: &[&str]) -> Result<Value, AppError> {
    let server_name = s.get("sni").or(s.get("peer")).or(s.get("host")).unwrap_or(&s.host);
    let mut tls = json!({"serverName": server_name});
    if let Some(fingerprint) = s.get("fp") {
        tls["fingerprint"] = json!(fingerprint);
    }
    if let Some(list) = s.get("alpn") {
        tls["alpn"] = json!(list.split(',').collect::<Vec<_>>());
    } else if !alpn.is_empty() {
        tls["alpn"] = json!(alpn);
    }
    if let Some(pin) = s.get("pinSHA256").or(s.get("pcs")) {
        let pin = pin.replace(':', "").to_lowercase();
        if pin.len() != 64 || !pin.bytes().all(|b| b.is_ascii_hexdigit()) {
            return fail("link_pin", "");
        }
        tls["pinnedPeerCertSha256"] = json!(pin);
    }
    Ok(tls)
}

fn hysteria_stream(s: &Link) -> Result<Value, AppError> {
    let mut tls = tls_settings(s, &["h3"])?;
    if let Some(tls) = tls.as_object_mut() {
        tls.remove("fingerprint"); // к QUIC не относится
    }
    let mut out = json!({
        "network": "hysteria", "security": "tls", "tlsSettings": tls,
        "hysteriaSettings": {"version": 2, "auth": unquote(&s.user)},
    });
    match s.or("obfs", "none").to_lowercase().as_str() {
        "none" => {}
        "salamander" => out["finalmask"] = json!({"udp": [{"type": "salamander", "settings": {"password": s.or("obfs-password", "")}}]}),
        other => return fail("link_obfs", other),
    }
    Ok(out)
}

fn stream_settings(s: &Link) -> Result<Value, AppError> {
    if s.protocol == Protocol::Hysteria {
        return hysteria_stream(s);
    }
    if s.protocol == Protocol::Socks || s.scheme == "http" {
        return Ok(json!({"network": "tcp", "security": "none"}));
    }
    if s.scheme == "https" {
        // Без этого Xray предлагает HTTP/2, а его понимают не все прокси.
        return Ok(json!({"network": "tcp", "security": "tls", "tlsSettings": tls_settings(s, &["http/1.1"])?}));
    }

    let transport = s.or("type", "tcp").to_lowercase();
    let security = s.or("security", if s.protocol == Protocol::Trojan { "tls" } else { "none" }).to_lowercase();
    if !["tcp", "raw", "ws", "grpc", "httpupgrade", "xhttp"].contains(&transport.as_str()) {
        return fail("link_transport", &transport);
    }
    if !["none", "tls", "reality"].contains(&security.as_str()) {
        return fail("link_security", &security);
    }
    if security == "reality" && s.get("pbk").is_none() {
        return fail("link_pbk", "");
    }
    if transport == "tcp" && s.or("headerType", "none") != "none" {
        return fail("link_header", "");
    }
    let mut out = json!({"network": transport, "security": security});
    match security.as_str() {
        "tls" => out["tlsSettings"] = tls_settings(s, &[])?,
        "reality" => out["realitySettings"] = json!({
            "serverName": s.or("sni", &s.host), "fingerprint": s.or("fp", "chrome"), "publicKey": s.or("pbk", ""),
            "shortId": s.or("sid", ""), "spiderX": s.or("spx", "/"),
        }),
        _ => {}
    }
    match transport.as_str() {
        "ws" | "httpupgrade" | "xhttp" => {
            let mut options = json!({"path": s.or("path", "/")});
            if let Some(host) = s.get("host") {
                options["host"] = json!(host);
            }
            if let Some(mode) = s.get("mode").filter(|_| transport == "xhttp") {
                options["mode"] = json!(mode);
            }
            out[format!("{transport}Settings")] = options;
        }
        "grpc" => out["grpcSettings"] = json!({"serviceName": s.or("serviceName", ""), "multiMode": s.get("mode") == Some("multi")}),
        _ => {}
    }
    Ok(out)
}

/// «Без сервера»: соединение идёт напрямую, но его начало с именем сайта режется на мелкие
/// куски, и фильтру провайдера труднее его прочитать. Имена сайтов узнаём по шифрованному DNS.
fn bypass() -> Server {
    Server {
        name: "bypass".into(),
        outbound: json!({"protocol": "freedom", "streamSettings": {
            "sockopt": {"domainStrategy": "UseIPv4v6"},
            "finalmask": {"tcp": [{"type": "fragment", "settings": {"packets": "tlshello", "length": "20-60", "delay": "3-6"}}]},
        }}),
        dns: Some(json!({"servers": ["https://1.1.1.1/dns-query", "https://8.8.8.8/dns-query", "localhost"]})),
        open: false, unverified: false, bypass: true,
    }
}

pub fn parse_link(text: &str) -> Result<Server, AppError> {
    if text.trim() == "bypass://tls" {
        return Ok(bypass());
    }
    let s = split_link(text)?;
    let login = login(&s)?;
    let stream = stream_settings(&s)?;
    let skips = ["insecure", "allowInsecure"].iter().any(|k| ["1", "true"].contains(&s.or(k, "").to_lowercase().as_str()));
    let encryption = login.get("encryption").and_then(Value::as_str).unwrap_or("none");
    let open = stream["security"] == "none" && s.protocol != Protocol::Shadowsocks && encryption == "none";
    let unverified = skips && stream.get("tlsSettings").is_some_and(|tls| tls.get("pinnedPeerCertSha256").is_none());
    let mut settings = json!({"address": s.host, "port": s.port});
    for (key, value) in login {
        settings[key] = value;
    }
    Ok(Server {
        name: s.name.clone(),
        outbound: json!({"protocol": s.protocol.name(), "settings": settings, "streamSettings": stream}),
        dns: None, open, unverified, bypass: false,
    })
}

pub fn build_config(server: &Server, port: u16, user: &str, password: &str) -> Value {
    let mut config = json!({
        "log": {"loglevel": "warning"},
        "inbounds": [{
            "listen": "127.0.0.1", "port": port, "protocol": "mixed", // Chrome подключается как к HTTP-прокси, Firefox как к SOCKS5
            "settings": {"auth": "password", "accounts": [{"user": user, "pass": password}]},
        }],
        "outbounds": [server.outbound, {"tag": "own", "protocol": "freedom", "settings": {"redirect": "127.0.0.1:1"}}],
        // Первый запрос расширения, чтобы браузер запомнил пароль: на сервер он не уходит, Xray сразу его закрывает.
        "routing": {"rules": [{"type": "field", "domain": ["full:vless-ext.invalid"], "outboundTag": "own"}]},
    });
    if let Some(dns) = &server.dns {
        config["dns"] = dns.clone();
    }
    config
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: &str = "11111111-2222-3333-4444-555555555555";

    fn ok(link: &str) -> (Value, Value, Server) {
        let s = parse_link(link).unwrap_or_else(|e| panic!("{link}: {e:?}"));
        (s.outbound["settings"].clone(), s.outbound["streamSettings"].clone(), s)
    }

    #[test]
    fn reality() {
        let (settings, stream, s) = ok(&format!("vless://{ID}@example.com:443?type=tcp&security=reality&pbk=KEY&sid=ab&sni=www.example.org&flow=xtls-rprx-vision#%D0%A2%D0%B5%D1%81%D1%82"));
        assert_eq!(s.name, "Тест");
        assert_eq!(settings["flow"], "xtls-rprx-vision");
        assert_eq!(stream["realitySettings"]["publicKey"], "KEY");
    }

    #[test]
    fn websocket_and_ipv6() {
        let (settings, stream, _) = ok(&format!("vless://{ID}@[2001:db8::1]:8443?type=ws&security=tls&path=%2Fa&host=h.example"));
        assert_eq!(settings["address"], "2001:db8::1");
        assert_eq!(stream["wsSettings"], json!({"path": "/a", "host": "h.example"}));
        assert_eq!(stream["tlsSettings"]["serverName"], "h.example");
    }

    #[test]
    fn local_proxy_is_protected() {
        let config = build_config(&ok("socks5://h").2, 1, "u", "p");
        assert_eq!(config["inbounds"][0]["listen"], "127.0.0.1");
        assert_eq!(config["inbounds"][0]["settings"]["accounts"], json!([{"user": "u", "pass": "p"}]));
    }

    #[test]
    fn trojan() {
        let (settings, stream, s) = ok("trojan://p%40ss@h.example:443?type=ws&path=/a@b&sni=s.example#@канал");
        assert_eq!(settings, json!({"address": "h.example", "port": 443, "password": "p@ss"}));
        assert_eq!((&stream["security"], &stream["wsSettings"]["path"]), (&json!("tls"), &json!("/a@b")));
        assert_eq!((s.name.as_str(), s.open), ("@канал", false));
    }

    #[test]
    fn shadowsocks() {
        let want = json!({"address": "1.2.3.4", "port": 8388, "method": "aes-256-gcm", "password": "a:b/?ю"});
        for link in ["ss://YWVzLTI1Ni1nY206YTpiLz_RjiE@1.2.3.4:8388", "ss://aes-256-gcm:a%3Ab%2F%3F%D1%8E@1.2.3.4:8388/?plugin=#x"] {
            let (settings, _, s) = ok(link);
            assert!(!s.open);
            assert_eq!(settings["method"], want["method"]);
        }
        assert_eq!(ok("ss://aes-256-gcm:a%3Ab%2F%3F%D1%8E@1.2.3.4:8388").0, want);
        assert_eq!(ok("ss://YWVzLTI1Ni1nY206cEBoOjE=#n").0, json!({"address": "h", "port": 1, "method": "aes-256-gcm", "password": "p"}));
    }

    #[test]
    fn hysteria() {
        let pin = ["AB"; 32].join(":");
        let (settings, stream, s) = ok(&format!("hy2://user:p%3A@h.example:443,20000-30000/?insecure=1&obfs=salamander&obfs-password=o&pinSHA256={pin}"));
        assert_eq!((&settings["port"], &stream["hysteriaSettings"]["auth"]), (&json!(443), &json!("user:p:")));
        assert_eq!(stream["finalmask"]["udp"][0]["settings"], json!({"password": "o"}));
        assert_eq!((&stream["tlsSettings"]["pinnedPeerCertSha256"], s.unverified), (&json!("ab".repeat(32)), false));
        assert!(ok("hysteria2://p@h.example?insecure=1").2.unverified);
    }

    #[test]
    fn proxies() {
        assert_eq!(ok("socks5://u:p%3A%40@h:1").0, json!({"address": "h", "port": 1, "user": "u", "pass": "p:@"}));
        assert_eq!(ok("socks://dTpw@h").0, json!({"address": "h", "port": 1080, "user": "u", "pass": "p"}));
        assert_eq!(ok("http://h:8080").0, json!({"address": "h", "port": 8080}));
        assert_eq!(ok("https://u:p@h:443/").1["tlsSettings"], json!({"serverName": "h", "alpn": ["http/1.1"]}));
        assert_eq!(["socks5://h", "http://h:1", "https://h:1"].map(|l| ok(l).2.open), [true, true, false]);
    }

    #[test]
    fn reasons() {
        let id = |rest: &str| format!("vless://{ID}@{rest}");
        for (link, code) in [
            (id("host"), "link_incomplete"), (id("h:99999"), "link_port"), (id("h:1?security=reality"), "link_pbk"), (id("h:1?type=kcp"), "link_transport"),
            ("https://sub.example/abc".into(), "link_page"), ("http://h".into(), "link_page"), ("https://h:443/sub".into(), "link_page"),
            ("ss://rc4-md5:p@h:1".into(), "link_method"), ("ss://aes-256-gcm:p@h:1?plugin=v2ray-plugin%3Btls".into(), "link_plugin"),
            ("hy2://p@h?obfs=x".into(), "link_obfs"), ("hy2://p@h?pinSHA256=zz".into(), "link_pin"), ("trojan://h:1".into(), "link_incomplete"),
            ("socks4://h:1".into(), "link_scheme"), ("trojan://p@h:0".into(), "link_port"), ("ss://!!!".into(), "link_incomplete"),
        ] {
            assert_eq!(parse_link(&link).map(|s| s.name).unwrap_err().code, code, "{link}");
        }
    }
}
