"""Разбор ссылок на серверы и сборка конфигурации Xray.

Для показа в окне те же ссылки разбирает extension/link.js.
"""
import base64
import re
import uuid
from urllib.parse import parse_qs, unquote

# Начало ссылки -> протокол в Xray.
SCHEMES = {
    "vless": "vless", "trojan": "trojan", "ss": "shadowsocks",
    "hysteria2": "hysteria", "hy2": "hysteria",
    "socks": "socks", "socks5": "socks", "socks5h": "socks",
    "http": "http", "https": "http",
}
DEFAULT_PORTS = {"hysteria": "443", "socks": "1080"}
TRANSPORTS = {"tcp", "raw", "ws", "grpc", "httpupgrade", "xhttp"}
SECURITY = {"none", "tls", "reality"}
# «Без сервера»: соединение идёт напрямую, но его начало с именем сайта режется на мелкие
# куски, и фильтру провайдера труднее его прочитать. Имена сайтов узнаём по шифрованному DNS.
BYPASS = "bypass://tls"
BYPASS_SERVER = {
    "name": "bypass", "open": False, "unverified": False, "bypass": True,
    "outbound": {
        "protocol": "freedom",
        "streamSettings": {
            "sockopt": {"domainStrategy": "UseIPv4v6"},
            "finalmask": {"tcp": [{"type": "fragment", "settings": {
                "packets": "tlshello", "length": "20-60", "delay": "3-6"}}]},
        },
    },
    "dns": {"servers": ["https://1.1.1.1/dns-query", "https://8.8.8.8/dns-query", "localhost"]},
}
SS_METHODS = {
    "aes-128-gcm", "aes-256-gcm", "chacha20-poly1305", "chacha20-ietf-poly1305",
    "xchacha20-poly1305", "xchacha20-ietf-poly1305",
    "2022-blake3-aes-128-gcm", "2022-blake3-aes-256-gcm", "2022-blake3-chacha20-poly1305",
}


class AppError(ValueError):
    """Ошибка с кодом; текст на нужном языке подставляет расширение (i18n.js)."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code} {detail}".strip())
        self.code, self.detail = code, detail


def from_base64(text):
    """Обычный и «адресный» base64, с дополнением и без. None, если это не он."""
    text = unquote(text).rstrip("=").replace("-", "+").replace("_", "/")
    try:
        return base64.b64decode(text + "=" * (-len(text) % 4), validate=True).decode()
    except ValueError:
        return None


def split_link(link):
    """Протокол, начало ссылки, данные входа, адрес, порт, параметры и название."""
    # Режем по порядку: в названии и параметрах бывают «@», «/» и «?».
    link, _, name = link.strip().partition("#")
    scheme, _, rest = link.partition("://")
    scheme = scheme.lower()
    protocol = SCHEMES.get(scheme)
    if not protocol:
        raise AppError("link_scheme")
    rest, _, query = rest.partition("?")
    if protocol == "shadowsocks" and "@" not in rest:  # старый вид: ss://base64(всё)
        rest = from_base64(rest) or from_base64(rest.rstrip("/")) or ""
    user, _, place = rest.rpartition("@")
    match = re.fullmatch(r"(\[[0-9a-fA-F:.]+\]|[^\s\[\]:/]+)(?::([^/]*))?(/.*)?", place)
    if not match:
        raise AppError("link_incomplete")
    host, port, path = match.groups()
    if protocol == "http" and (not port or path not in (None, "/")):
        raise AppError("link_page")  # обычная страница или подписка, а не прокси
    port = port or DEFAULT_PORTS.get(protocol)
    if not port:
        raise AppError("link_incomplete")
    if protocol == "hysteria":
        port = re.split("[,-]", port)[0]  # «443,20000-30000»: основной порт первый
    if not re.fullmatch("[0-9]{1,5}", port) or not 0 < int(port) < 65536:
        raise AppError("link_port")
    return {
        "protocol": protocol, "scheme": scheme, "user": user,
        "host": host.strip("[]").lower(), "port": int(port),
        "params": {k: v[0] for k, v in parse_qs(query).items()},
        "name": unquote(name).strip() or host.strip("[]").lower(),
    }


def read_login(s):
    """Настройки входа для протокола."""
    protocol, user = s["protocol"], s["user"]
    if protocol in ("socks", "http"):
        if protocol == "socks" and ":" not in user and ":" in (from_base64(user) or ""):
            login, _, password = from_base64(user).partition(":")
        else:
            login, _, password = map(unquote, user.partition(":"))
        return {"user": login, "pass": password} if login else {}

    user = unquote(user)
    if not user:
        raise AppError("link_incomplete")
    if protocol == "vless":
        if len(user) == 36:
            try:
                uuid.UUID(user)
            except ValueError:
                raise AppError("link_uuid") from None
        return {"id": user, "encryption": s["params"].get("encryption") or "none",
                **({"flow": s["params"]["flow"]} if s["params"].get("flow") else {})}
    if protocol == "trojan":
        return {"password": user}
    if protocol == "hysteria":
        return {"version": 2}  # пароль уходит в hysteriaSettings
    if s["params"].get("plugin"):
        raise AppError("link_plugin", s["params"]["plugin"].split(";")[0])
    method, colon, password = (user if ":" in user else from_base64(user) or "").partition(":")
    if not colon or not password:
        raise AppError("link_incomplete")
    if method.lower() not in SS_METHODS:
        raise AppError("link_method", method)
    return {"method": method.lower(), "password": password}


def tls_settings(s):
    q = s["params"]
    tls = {"serverName": q.get("sni") or q.get("peer") or q.get("host") or s["host"]}
    if q.get("fp"):
        tls["fingerprint"] = q["fp"]
    if q.get("alpn"):
        tls["alpn"] = q["alpn"].split(",")
    pin = q.get("pinSHA256") or q.get("pcs")
    if pin:
        pin = pin.replace(":", "").lower()
        if not re.fullmatch("[0-9a-f]{64}", pin):
            raise AppError("link_pin")
        tls["pinnedPeerCertSha256"] = pin
    return tls


def hysteria_stream(s):
    q = s["params"]
    out = {
        "network": "hysteria", "security": "tls",
        "tlsSettings": {"alpn": ["h3"], **tls_settings(s)},
        "hysteriaSettings": {"version": 2, "auth": unquote(s["user"])},
    }
    out["tlsSettings"].pop("fingerprint", None)  # к QUIC не относится
    obfs = q.get("obfs", "none").lower()
    if obfs == "salamander":
        out["finalmask"] = {"udp": [{"type": "salamander", "settings": {"password": q.get("obfs-password", "")}}]}
    elif obfs not in ("none", ""):
        raise AppError("link_obfs", obfs)
    return out


def stream_settings(s):
    q, protocol = s["params"], s["protocol"]
    if protocol == "hysteria":
        return hysteria_stream(s)
    if protocol == "socks" or s["scheme"] == "http":
        return {"network": "tcp", "security": "none"}
    if s["scheme"] == "https":
        # Без этого Xray предлагает HTTP/2, а его понимают не все прокси.
        return {"network": "tcp", "security": "tls", "tlsSettings": {"alpn": ["http/1.1"], **tls_settings(s)}}

    transport = (q.get("type") or "tcp").lower()
    security = (q.get("security") or ("tls" if protocol == "trojan" else "none")).lower()
    if transport not in TRANSPORTS:
        raise AppError("link_transport", transport)
    if security not in SECURITY:
        raise AppError("link_security", security)
    if security == "reality" and not q.get("pbk"):
        raise AppError("link_pbk")
    if transport == "tcp" and q.get("headerType", "none") != "none":
        raise AppError("link_header")
    out = {"network": transport, "security": security}

    if security == "tls":
        out["tlsSettings"] = tls_settings(s)
    elif security == "reality":
        out["realitySettings"] = {
            "serverName": q.get("sni") or s["host"],
            "fingerprint": q.get("fp") or "chrome",
            "publicKey": q["pbk"],
            "shortId": q.get("sid", ""),
            "spiderX": q.get("spx", "/"),
        }

    if transport in ("ws", "httpupgrade", "xhttp"):
        opts = {"path": q.get("path", "/")}
        if q.get("host"):
            opts["host"] = q["host"]
        if transport == "xhttp" and q.get("mode"):
            opts["mode"] = q["mode"]
        out[transport + "Settings"] = opts
    elif transport == "grpc":
        out["grpcSettings"] = {
            "serviceName": q.get("serviceName", ""),
            "multiMode": q.get("mode") == "multi",
        }
    return out


def parse_link(link):
    """Название, исходящее соединение Xray и две оговорки для пользователя."""
    if link.strip() == BYPASS:
        return BYPASS_SERVER
    s = split_link(link)
    login, stream = read_login(s), stream_settings(s)
    tls = stream.get("tlsSettings", {})
    skips_check = any(s["params"].get(k, "").lower() in ("1", "true") for k in ("insecure", "allowInsecure"))
    return {
        "name": s["name"],
        "outbound": {
            "protocol": s["protocol"],
            "settings": {"address": s["host"], "port": s["port"], **login},
            "streamSettings": stream,
        },
        # Трафик до сервера ничем не зашифрован.
        "open": stream["security"] == "none" and s["protocol"] != "shadowsocks"
                and login.get("encryption", "none") == "none",
        # Ссылка просит не проверять сертификат. Xray этого не умеет, поэтому проверка остаётся.
        "unverified": skips_check and bool(tls) and "pinnedPeerCertSha256" not in tls,
        "bypass": False,
    }


def build_config(server, port, user, password):
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [{
            "listen": "127.0.0.1",
            "port": port,
            "protocol": "http",
            "settings": {"accounts": [{"user": user, "pass": password}]},
        }],
        "outbounds": [server["outbound"], {
            "tag": "own", "protocol": "freedom", "settings": {"redirect": "127.0.0.1:1"}}],
        # Первый запрос расширения, чтобы браузер запомнил пароль: на сервер он не уходит,
        # Xray сразу его закрывает.
        "routing": {"rules": [{"type": "field", "domain": ["full:vless-ext.invalid"], "outboundTag": "own"}]},
        **({"dns": server["dns"]} if "dns" in server else {}),
    }
