"""Проверка с настоящим Xray: python tests/real_core.py путь/к/xray

Для каждого протокола поднимает на 127.0.0.1 свой сервер и проходит весь путь:
посредник -> Xray-клиент -> Xray-сервер -> интернет. С неверным паролем путь должен быть закрыт.
"""
import base64, hashlib, json, os, shutil, socket, ssl, struct, subprocess, sys, tempfile, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
XRAY = str(Path(sys.argv[1]).resolve())
UUID = "11111111-2222-3333-4444-555555555555"
TARGET = "www.microsoft.com"


def free_port():
    """Порт, свободный и для TCP, и для UDP."""
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if not udp_taken(port):
            return port


def is_open(port):
    try:
        socket.create_connection(("127.0.0.1", port), 0.5).close()
        return True
    except OSError:
        return False


def wait_for(port, state):
    for _ in range(50):
        if is_open(port) == state:
            return True
        time.sleep(0.1)
    return False


def udp_taken(port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return False
        except OSError:
            return True


def case(name, inbound, link, wrong):
    """link и wrong: верная ссылка и ссылка с неверным паролем, вместо порта PORT."""
    port = free_port()
    link, wrong = link.replace("PORT", str(port)), wrong.replace("PORT", str(port))
    config = {
        "log": {"loglevel": "warning"},
        "inbounds": [{"listen": "127.0.0.1", "port": port, **inbound}],
        "outbounds": [{"protocol": "freedom"}],
    }
    env = dict(os.environ, VLESS_EXT_CORE=json.dumps([XRAY, "run", "-config", "stdin:"]))
    log = tempfile.TemporaryFile()
    # Своя копия посредника: у параллельных проверок не пересекаются журналы.
    work = Path(tempfile.mkdtemp())
    for f in ("host.py", "links.py"):
        shutil.copy2(ROOT / "host" / f, work / f)
    server = subprocess.Popen([XRAY, "run", "-config", "stdin:"],
                              stdin=subprocess.PIPE, stdout=log, stderr=log)
    server.stdin.write(json.dumps(config).encode())
    server.stdin.close()
    host = None
    problems = []
    try:
        if inbound["protocol"] == "hysteria":  # работает по UDP
            ready = any(udp_taken(port) or time.sleep(0.1) for _ in range(50))
        else:
            ready = wait_for(port, True)
        if not ready or server.poll() is not None:
            log.seek(0)
            raise RuntimeError("сервер не запустился: " + log.read().decode("utf-8", "replace")[-500:])
        host = subprocess.Popen([sys.executable, "-B", "-u", str(work / "host.py")],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)

        def ask(**msg):
            data = json.dumps(msg).encode()
            host.stdin.write(struct.pack("=I", len(data)) + data)
            host.stdin.flush()
            size = struct.unpack("=I", host.stdout.read(4))[0]
            return json.loads(host.stdout.read(size))

        started = ask(cmd="start", link=link)
        if started["type"] != "started":
            raise RuntimeError(started)
        result = ask(cmd="check")
        if not result["ok"]:
            problems.append("страница не открылась: " + result["error"])
        again = ask(cmd="check")
        if not again["ok"]:
            problems.append("повторный запрос не прошёл: " + again["error"])

        denied = ask(cmd="probe", link=wrong)
        if denied.get("ok") is not False:
            problems.append(f"сервер пустил с неверным паролем: {denied}")
        elif denied["code"] != ("no_cert" if "insecure=1" in wrong else "no_answer"):
            problems.append(f"не та причина: {denied}")

        # Без пароля локальный прокси должен отказать.
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{started['port']}"}))
        try:
            opener.open("http://example.com/", timeout=10).close()
            problems.append("прокси пустил без пароля")
        except urllib.error.HTTPError as e:
            if e.code != 407:
                problems.append(f"без пароля код {e.code}, ожидался 407")

        host.kill()
        if not wait_for(started["port"], False):
            problems.append("Xray остался работать после гибели посредника")
        if not problems:
            print(f"ok   {name}, {result['ms']} мс, повторно {again['ms']} мс")
    except Exception as e:
        problems.append(repr(e))
    finally:
        if problems:
            log.seek(0)
            client = work / "xray.log"
            print(f"--- {name}, сервер:", log.read().decode("utf-8", "replace")[-800:],
                  "--- клиент:", client.read_text("utf-8", "replace")[-800:] if client.exists() else "", sep="\n")
        if host:
            host.kill()
            host.wait()
        server.kill()
        server.wait()
        shutil.rmtree(work, ignore_errors=True)
    for p in problems:
        print(f"FAIL {name}: {p}")
    return not problems


keys = [l.split(":", 1)[1].strip() for l in
        subprocess.check_output([XRAY, "x25519"], text=True).splitlines() if ":" in l]
reality = {"network": "raw", "security": "reality", "realitySettings": {
    "target": TARGET + ":443", "serverNames": [TARGET],
    "privateKey": keys[0], "shortIds": ["ab12"]}}
made = json.loads(subprocess.check_output([XRAY, "tls", "cert", "-domain=a.example", "-name=a.example"], text=True))
PIN = hashlib.sha256(base64.b64decode("".join(l for l in made["certificate"] if "-----" not in l))).hexdigest()
TLS = {"security": "tls", "tlsSettings": {"certificates": [made]}}
TLS_LINK = f"sni=a.example&pcs={PIN}"
KEY = base64.b64encode(b"k" * 32).decode()


def vless(stream, query, flow=""):
    link = f"vless://{UUID}@127.0.0.1:PORT?{query}#test"
    return ({"protocol": "vless", "streamSettings": stream,
             "settings": {"clients": [{"id": UUID, "flow": flow}], "decryption": "none"}},
            link, link.replace("5555@", "5556@"))


def trojan(stream, query):
    link = "trojan://p%40ss@127.0.0.1:PORT?" + query
    return {"protocol": "trojan", "settings": {"clients": [{"password": "p@ss"}]}, "streamSettings": stream}, link, link.replace("p%40ss", "no")


def shadowsocks(method, password):
    link = lambda p: "ss://" + base64.urlsafe_b64encode(f"{method}:{p}".encode()).decode() + "@127.0.0.1:PORT#test"
    return ({"protocol": "shadowsocks", "settings": {"method": method, "password": password, "network": "tcp,udp"}},
            link(password), link(base64.b64encode(b"x" * 32).decode()))


def hysteria(query, wrong=None, **stream):
    link = f"hysteria2://p%40ss@127.0.0.1:PORT/?{TLS_LINK}{query}".replace("pcs=", "pinSHA256=")
    return ({"protocol": "hysteria", "settings": {"version": 2, "clients": [{"auth": "p@ss"}]},
             "streamSettings": {"network": "hysteria", "security": "tls", "hysteriaSettings": {"version": 2}, **stream,
                                "tlsSettings": {"alpn": ["h3"], "certificates": [made]}}},
            link, wrong or link.replace("p%40ss", "no"))


def proxy(scheme, query="", **inbound):
    link = f"{scheme}://u:p%40%3A@127.0.0.1:PORT{query}"
    return {"settings": {"auth": "password", "accounts": [{"user": "u", "pass": "p@:"}]}, **inbound}, link, link.replace("u:", "x:")


cases = [
    ("Reality + Vision", *vless(reality,
         f"type=tcp&security=reality&pbk={keys[1]}&sid=ab12&sni={TARGET}&fp=chrome&flow=xtls-rprx-vision",
         "xtls-rprx-vision")),
    ("WebSocket", *vless({"network": "ws", "wsSettings": {"path": "/a"}}, "type=ws&path=%2Fa")),
    ("gRPC", *vless({"network": "grpc", "grpcSettings": {"serviceName": "g"}}, "type=grpc&serviceName=g")),
    ("HTTPUpgrade", *vless({"network": "httpupgrade", "httpupgradeSettings": {"path": "/a"}}, "type=httpupgrade&path=%2Fa")),
    ("XHTTP", *vless({"network": "xhttp", "xhttpSettings": {"path": "/a"}}, "type=xhttp&path=%2Fa")),
    ("Trojan TLS", *trojan({"network": "raw", **TLS}, TLS_LINK)),
    ("Trojan WS TLS", *trojan({"network": "ws", "wsSettings": {"path": "/a"}, **TLS}, TLS_LINK + "&type=ws&path=/a&security=tls")),
    ("Shadowsocks", *shadowsocks("chacha20-ietf-poly1305", "p:ass")),
    ("Shadowsocks 2022", *shadowsocks("2022-blake3-aes-256-gcm", KEY)),
    ("Hysteria 2", *hysteria("")),
    ("Hysteria 2 salamander", *hysteria("&obfs=salamander&obfs-password=mask",
         finalmask={"udp": [{"type": "salamander", "settings": {"password": "mask"}}]})),
    ("Hysteria 2, чужой сертификат", *hysteria("", "hysteria2://p%40ss@127.0.0.1:PORT/?sni=a.example&insecure=1")),
    ("SOCKS5", *proxy("socks5", protocol="socks")),
    ("HTTP-прокси", *proxy("http", protocol="http")),
    ("HTTPS-прокси", *proxy("https", "?" + TLS_LINK, protocol="http", streamSettings={"network": "raw", **TLS})),
]


def bypass():
    """Режим «Без сервера»: начало соединения должно уйти мелкими кусками."""
    sys.path.insert(0, str(ROOT / "host"))
    from links import BYPASS, build_config, parse_link
    port, pieces = free_port(), []
    config = build_config(parse_link(BYPASS), port, "u", "p")
    # Приёмник стоит на этом же компьютере, туда Xray обычно не пускает.
    config["outbounds"][0]["settings"] = {"firewall": [{"action": "allow", "ip": ["127.0.0.1/32"]}]}
    core = subprocess.Popen([XRAY, "run", "-config", "stdin:"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    core.stdin.write(json.dumps(config).encode())
    core.stdin.close()
    try:
        wait_for(port, True)
        with socket.create_server(("127.0.0.1", 0)) as target, socket.create_connection(("127.0.0.1", port), 5) as s:
            login = base64.b64encode(b"u:p").decode()
            s.sendall(f"CONNECT 127.0.0.1:{target.getsockname()[1]} HTTP/1.1\r\nHost: x\r\nProxy-Authorization: Basic {login}\r\n\r\n".encode())
            s.recv(4096)
            hello = ssl.MemoryBIO()
            try:
                ssl.create_default_context().wrap_bio(ssl.MemoryBIO(), hello, server_hostname="blocked.example").do_handshake()
            except ssl.SSLWantReadError:
                pass
            hello = hello.read()
            s.sendall(hello)
            peer = target.accept()[0]
            peer.settimeout(1)
            try:
                while data := peer.recv(65536):
                    pieces.append(data)
            except TimeoutError:
                pass
            peer.close()
    finally:
        core.kill()
        core.wait()
        warnings = [l for l in core.stdout.read().decode("utf-8", "replace").splitlines() if "deprecated" in l]
        core.stdout.close()
    records, data = [], b"".join(pieces)
    while data:
        size = int.from_bytes(data[3:5], "big")
        records.append(data[5:5 + size])
        data = data[5 + size:]
    ok = len(pieces) > 5 and max(map(len, records)) <= 60 and b"".join(records) == hello[5:] and not warnings
    print("ok  " if ok else "FAIL", f"Без сервера: начало соединения разрезано на {len(records)}, дошло кусками: {len(pieces)}", *warnings)
    return ok


with ThreadPoolExecutor(6) as pool:
    results = [*pool.map(lambda c: case(*c), cases), bypass()]
sys.exit(not all(results))
