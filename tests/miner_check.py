"""Защита от майнинга в настоящем браузере: python tests/miner_check.py путь/к/браузеру

Майнер учебный: ведёт себя как CoinHive и Stratum, но ничего не добывает. Пул и сайты подменены
локальным сервером, профиль временный.
"""
import base64, hashlib, http.server, json, shutil, struct, sys, tempfile, threading, time

from chromium import POPUP, check, failed, launch

TASK = {"job_id": "77", "blob": "0606" + "ab" * 70, "target": "ffffff00"}
pool = []  # что получил пул

# Поток, который «добывает»: на задание отвечает решением.
HASHER = "onmessage = e => { if (e.data.job_id) postMessage({job_id: e.data.job_id, nonce: '0011', result: 'cd'.repeat(32)}) };"
# Майнер, который целиком живёт в потоке и сам говорит с пулом. cryptonight здесь только в названии.
ALONE = """const cryptonight = () => 'ef'.repeat(32), s = new WebSocket('ws://pool.test:PORT/');
s.onopen = () => s.send(JSON.stringify({id: 1, method: 'login', params: {login: 'wallet', pass: 'x'}}));
s.onmessage = e => { const job = JSON.parse(e.data).result?.job; if (job) s.send(JSON.stringify({method: 'submit', params: {job_id: job.job_id, nonce: '01', result: cryptonight()}})) };"""
FILES = {
    "/alone.js": ALONE,
    "/plain.js": "importScripts('part.js'); onmessage = e => postMessage([part, e.data, location.pathname, name])",
    "/part.js": "const part = 'part'",
    "/module.js": "export const twice = n => n * 2",
}


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self.headers.get("Upgrade"):
            return self.talk()
        body = FILES.get(self.path.split("?")[0], "<!doctype html><title>t</title><body>page").replace("PORT", str(PORT)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript" if self.path.split("?")[0] in FILES else "text/html")
        self.send_header("Access-Control-Allow-Origin", "*")
        if self.path == "/strict":
            self.send_header("Content-Security-Policy", "require-trusted-types-for 'script'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def talk(self):
        self.close_connection = True
        key = base64.b64encode(hashlib.sha1((self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101)
        for name, value in (("Upgrade", "websocket"), ("Connection", "Upgrade"), ("Sec-WebSocket-Accept", key)):
            self.send_header(name, value)
        self.end_headers()
        while head := self.rfile.read(2):
            kind, size = head[0] & 15, head[1] & 127
            if size > 125:
                size = struct.unpack("!H" if size == 126 else "!Q", self.rfile.read(2 if size == 126 else 8))[0]
            mask = self.rfile.read(4)
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(self.rfile.read(size)))
            if kind == 8:
                return
            answer = data
            if self.path != "/chat":  # пул
                message = json.loads(data)
                pool.append(message.get("type") or message["method"])
                answer = {"type": "job", "params": TASK} if pool[-1] == "auth" else {"id": 1, "result": {"job": TASK}} if pool[-1] == "login" else {"status": "OK"}
                answer = json.dumps(answer).encode()
            self.wfile.write(bytes([128 | kind]) + (bytes([len(answer)]) if len(answer) < 126 else b"\x7e" + struct.pack("!H", len(answer))) + answer)

    def log_message(self, *a): pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    def handle_error(self, *a): pass  # браузер обрывает соединения


web = Server(("127.0.0.1", 0), Site)
threading.Thread(target=web.serve_forever, daemon=True).start()
PORT = web.server_port

WS = f"ws://pool.test:{PORT}"
BLOB = "URL.createObjectURL(new Blob([%s], {type: 'text/javascript'}))"
START = "const wait = ms => new Promise(r => setTimeout(r, ms));"
# Как CoinHive: страница говорит с пулом, потоки считают.
COINHIVE = """(async () => { %s const w = new Worker(%s), s = new WebSocket('%s/proxy'); window.jobs = 0;
  w.onmessage = e => s.send(JSON.stringify({type: 'submit', params: e.data}));
  s.onmessage = e => { const {params} = JSON.parse(e.data); if (params) { jobs++; w.postMessage(params) } };
  s.onopen = () => s.send(JSON.stringify({type: 'auth', params: {site_key: 'k', type: 'anonymous', user: null, goal: 0}}));
  await wait(700); return s.readyState })()""" % (START, BLOB % json.dumps(HASHER), WS)
XMR = """(async () => { %s const s = new WebSocket('%s'); window.jobs = 0; s.addEventListener('message', () => jobs++);
  s.onopen = () => s.send(JSON.stringify({id: 1, method: 'login', params: {login: 'wallet', pass: 'x'}})); await wait(600); return jobs })()""" % (START, WS)
JOBS = """(async () => { %s let got = 0; const w = new Worker(%s); w.onmessage = () => got++; w.postMessage(%s); await wait(500); return got })()""" % (START, BLOB % json.dumps(HASHER), json.dumps(TASK))
def alone(url, options="{}"): return f"(async () => {{ {START} new Worker({url}, {options}); await wait(900); return 1 }})()"
CODE = json.dumps(ALONE.replace("PORT", str(PORT)))
NESTED = json.dumps(f"new Worker({BLOB % CODE})")


def wasm(name):
    """Модуль с одной функцией a + b под нужным именем."""
    text = name.encode()
    part = lambda number, body: bytes([number, len(body)]) + body
    code = b"\0asm\1\0\0\0" + part(1, b"\1\x60\2\x7f\x7f\1\x7f") + part(3, b"\1\0") + part(7, bytes([1, len(text)]) + text + b"\0\0") + part(10, b"\1\7\0\x20\0\x20\1\x6a\x0b")
    return f"new Uint8Array({list(code)})"


LOAD = """(async () => { const code = %s, out = []; for (const f of [() => WebAssembly.instantiate(code), () => WebAssembly.compile(code), async () => new WebAssembly.Module(code),
  () => WebAssembly.instantiateStreaming(new Response(code, {headers: {'Content-Type': 'application/wasm'}}))]) out.push(await f().then(() => 'ok', e => e.name)); return out.join() })()"""

# Обычные сайты: всё должно работать как без защиты.
ORDINARY = {
    "поток из файла: importScripts, адрес, имя": ("""new Promise(r => { const w = new Worker('plain.js?1', {name: 'n'}); w.onmessage = e => r(JSON.stringify(e.data)); w.postMessage(5) })""", '["part",5,"/plain.js","n"]'),
    "поток из blob, адрес сразу отозван": ("""new Promise(r => { const u = %s, w = new Worker(u, {name: 'b'}); URL.revokeObjectURL(u); w.onmessage = e => r(e.data); w.postMessage(20) })"""
        % (BLOB % "'\"use strict\"; const f = n => n < 2 ? n : f(n - 1) + f(n - 2); onmessage = e => postMessage([f(e.data), location.protocol, name].join())'"), "6765,blob:,b"),
    "модульный поток": ("""new Promise(r => { const w = new Worker(%s, {type: 'module'}); w.onmessage = e => r(e.data) })"""
        % (BLOB % "'import {twice} from \"http://site.test/module.js\"; postMessage(twice(21))'"), 42),
    "ошибка в потоке доходит до страницы": ("""new Promise(r => { const w = new Worker(%s); w.onerror = e => { e.preventDefault(); r(e.message.includes('oops')) } })""" % (BLOB % "'throw new Error(\"oops\")'"), True),
    "передача буфера": ("""new Promise(r => { const w = new Worker(%s), b = new ArrayBuffer(1e6); w.onmessage = e => r(e.data.byteLength + b.byteLength); w.postMessage(b, [b]) })"""
        % (BLOB % "'onmessage = e => postMessage(e.data, [e.data])'"), 1000000),
    "чат: вход, двоичные данные, похожие слова": (f"""(async () => {{ const s = new WebSocket('ws://pool.test:{PORT}/chat'); s.binaryType = 'arraybuffer'; await new Promise(r => s.onopen = r); const got = [];
        const say = m => new Promise(r => {{ s.onmessage = e => r(e.data); s.send(m) }});
        for (const m of [JSON.stringify({{method: 'login', params: {{login: 'ann', pass: 'x'}}}}), JSON.stringify({{job_id: 5, status: 'done'}}), JSON.stringify({{type: 'auth', site_key: 1}}), 'mining.notify is a method, job_id too']) got.push(await say(m) === m);
        got.push((await say(new Uint8Array([123, 1, 2]))).byteLength === 3, s instanceof WebSocket, s.constructor === WebSocket, s.readyState === 1); return got.join() }})()""", ",".join(["true"] * 8)),
    "наследники и вид функций": ("""(() => { class A extends WebSocket { hi() { return 1 } } class B extends Worker { hi() { return 2 } } const a = new A('ws://pool.test:%d/chat'), b = new B(%s);
        return [a.hi() + b.hi(), a instanceof WebSocket, b instanceof Worker, WebSocket.OPEN, WebSocket.name, Worker.length, /native code/.test(Function.prototype.toString.call(Worker)), /native code/.test(WebSocket.prototype.send.toString())].join() })()"""
        % (PORT, BLOB % "''"), "3,true,true,1,WebSocket,1,true,true"),
    "ошибки прежние": ("""(() => { const e = f => { try { f() } catch (x) { return x.name } }; return [e(() => WebSocket('ws://a')), e(() => new WebSocket('http//:')), e(() => new Worker()), e(() => WebSocket.prototype.send.call({}, 'a'))].join() })()""", None),
    "WebAssembly": (LOAD % wasm("add"), "ok,ok,ok,ok"),
    "WebAssembly считает": ("(async () => { const {instance} = await WebAssembly.instantiate(%s); const m = await WebAssembly.compile(%s); return instance.exports.add(2, 3) + (await WebAssembly.instantiate(m)).exports.add(1, 1) + new WebAssembly.Instance(m).exports.add(1, 0) })()" % (wasm("add"), wasm("add")), 8),
}

profile = tempfile.mkdtemp()
proc = None
try:
    proc, new_tab, worker = launch(sys.argv[1], profile, f"MAP pool.test 127.0.0.1,MAP *.test 127.0.0.1:{PORT}", "ru")
    background = worker()
    time.sleep(1)
    page, popup = new_tab(), new_tab()
    popup.go(POPUP)

    def visit(host, code, path="/"):
        page.go(f"http://{host}{path}", 0.5)
        pool.clear()
        value = page.js(code)
        time.sleep(0.4)
        return value, list(pool), background.js("shown.splice(0)")

    # Без защиты учебный майнер работает: иначе проверять было бы нечего.
    got = [visit("site.test", code)[1] for code in (COINHIVE, XMR, alone("'/alone.js'"), alone(BLOB % CODE), alone(BLOB % NESTED))]
    check("без защиты майнер работает", got == [["auth", "submit"], ["login"]] + [["login", "submit"]] * 3, got)
    check("без защиты задание доходит до потока", visit("site.test", JOBS)[0] == 1)
    check("без защиты модуль загружается", visit("site.test", LOAD % wasm("cryptonight_hash"))[0] == "ok,ok,ok,ok")
    plain = {name: visit("site.test", code)[0] for name, (code, _) in ORDINARY.items()}
    check("обычные страницы без защиты", all(want in (None, plain[n]) for n, (_, want) in ORDINARY.items()), plain)

    popup.js("document.getElementById('tab-security').click(); document.getElementById('guard-miner').click()")
    time.sleep(0.6)
    state, seen, notices = visit("a.test", COINHIVE)
    check("как CoinHive: пул ничего не получил", seen == [] and state in (2, 3) and page.js("jobs") == 0, [state, seen])
    check("одно уведомление с сайтом", len(notices) == 1 and notices[0][0] == "Майнер остановлен" and "a.test" in notices[0][1], notices)
    value, seen, notices = visit("b.test", XMR)
    check("Stratum: задание до страницы не дошло", value == 0 and len(notices) == 1, [value, seen])
    value, seen, notices = visit("c.test", JOBS)
    check("поток с заданием остановлен", value == 0 and len(notices) == 1, value)
    for host, name, code in (("d.test", "майнер целиком в потоке", alone(BLOB % CODE)), ("e.test", "поток внутри потока", alone(BLOB % NESTED)),
                             ("f.test", "майнер в модульном потоке", alone(BLOB % CODE, "{type: 'module'}"))):
        _, seen, notices = visit(host, code)
        check(name + ": решений нет", "submit" not in seen and len(notices) == 1, [seen, notices])
    _, seen, notices = visit("g.test", alone("'/alone.js?' + Math.random()"))
    check("майнер в отдельном файле сайта найден", len(notices) == 1 and seen.count("submit") <= 1, [seen, notices])
    value, _, notices = visit("h.test", LOAD % wasm("cryptonight_hash"))
    check("модуль с алгоритмом добычи не загружается", value == ",".join(["CompileError"] * 4) and len(notices) == 1, value)
    value, _, notices = visit("i.test", """new Promise(r => { const w = new Worker(%s); w.onmessage = e => r(e.data); setTimeout(() => r('stopped'), 600) })"""
                              % (BLOB % json.dumps(f"WebAssembly.compile({wasm('_randomx_create_vm')}).then(() => postMessage('ok'), e => postMessage(e.name))")))
    check("и внутри потока", value in ("CompileError", "stopped") and len(notices) == 1, value)

    guarded = {name: visit("site.test", code) for name, (code, _) in ORDINARY.items()}
    check("обычные страницы работают так же", not (bad := {n: (plain[n], v[0]) for n, v in guarded.items() if v[0] != plain[n]}), bad)
    check("ложных срабатываний нет", not (bad := {n: v[2] for n, v in guarded.items() if v[2]}), bad)
    value, _, notices = visit("site.test", """new Promise(r => { const p = trustedTypes.createPolicy('p', {createScriptURL: x => x}), w = new Worker(p.createScriptURL(%s)); w.onmessage = e => r(e.data) })"""
                              % (BLOB % "'postMessage(1)'"), "/strict") if page.js("!!window.trustedTypes") else (1, 0, [])
    check("сайт с Trusted Types работает", value == 1 and not notices, value)

    time.sleep(1.2)
    stats = popup.js("chrome.storage.local.get('stats').then(s => Object.values(s.stats).at(-1))")
    check("посчитано без адресов", stats == {"miner": 9, "hosts": {}}, stats)
    check("число видно в окне", popup.js("document.getElementById('miner-info').textContent").endswith(": 9"), popup.js("document.getElementById('miner-info').textContent"))
    popup.js("chrome.runtime.sendMessage({cmd: 'allowSite', site: 'a.test', allow: true})")
    time.sleep(0.4)
    check("сайт из исключений не трогаем", visit("a.test", COINHIVE)[1] == ["auth", "submit"])
    popup.js("document.getElementById('guard-miner').click()")
    time.sleep(0.5)
    check("защита выключается", visit("z.test", COINHIVE)[1] == ["auth", "submit"])
finally:
    if proc:
        proc.kill(); proc.wait()
    time.sleep(0.5)
    shutil.rmtree(profile, ignore_errors=True)
sys.exit(bool(failed))
