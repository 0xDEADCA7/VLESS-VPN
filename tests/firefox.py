"""То же, что chromium.py, но для Firefox: проверки одни и те же, браузер выбирает путь в первом параметре.

Вкладками управляет WebDriver BiDi, фоновой страницей расширения протокол инструментов разработчика.
Расширение ставится временно, профиль временный, настоящий профиль Firefox не затрагивается.
"""
import atexit, json, os, re, shutil, socket, struct, subprocess, sys, tempfile, threading, time, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ID = (ROOT / "firefox_id.txt").read_text().strip()
UUID = "7d1f3c52-7a0b-4a51-9f59-3f1f0a5b1c2d"  # обычно случайный, здесь задан в профиле
POPUP = f"moz-extension://{UUID}/popup.html"
TABS = """chrome.tabs.query = async () => [{ id: 1, url: "http://www.news.test/" }];
chrome.tabs.reload = () => { globalThis.reloaded = true };
"""
PREFS = {
    "browser.cache.disk.enable": False, "browser.safebrowsing.downloads.enabled": False, "browser.safebrowsing.malware.enabled": False,
    "browser.safebrowsing.phishing.enabled": False, "services.settings.server": "data:,", "extensions.getAddons.cache.enabled": False,
    "extensions.webextensions.uuids": json.dumps({ID: UUID}), "network.dns.forceResolve": "127.0.0.1",
    "devtools.debugger.remote-enabled": True, "devtools.debugger.prompt-connection": False, "devtools.chrome.enabled": True,
    "remote.prefs.recommended": True, "app.update.disabledForTesting": True, "browser.shell.checkDefaultBrowser": False,
    "datareporting.policy.dataSubmissionEnabled": False, "toolkit.telemetry.reportingpolicy.firstRun": False,
    # Временные дополнения Firefox забывает при выходе вместе с их данными, а проверкам нужен перезапуск.
    "extensions.webextensions.keepStorageOnUninstall": True, "extensions.webextensions.keepUuidOnUninstall": True,
    "dom.security.https_first": False, "dom.security.https_only_mode": False, "browser.fixup.fallback-to-https": False,
    "layout.css.devPixelsPerPx": "1", "ui.prefersReducedMotion": 1,
    "extensions.background.idle.timeout": 600000,  # подменённое приложение не держит фоновую страницу, как настоящее "alerts.useSystemBackend": False, "browser.aboutwelcome.enabled": False,
}


def value(remote):
    """Ответ BiDi -> обычное значение Python."""
    kind, data = remote["type"], remote.get("value")
    if kind in ("array", "set", "nodelist", "htmlcollection"):
        return [value(x) for x in data or []]
    if kind == "object":
        return {k if isinstance(k, str) else value(k): value(v) for k, v in data or []}
    return data if kind in ("string", "number", "boolean") else None


class Bidi:
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), 60)
        self.s.sendall((f"GET /session HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.f = self.s.makefile("rb")
        status = self.f.readline()
        if b" 101 " not in status: raise OSError(status)  # ещё запускается
        while self.f.readline() != b"\r\n": pass
        self.n, self.lock = 0, threading.Lock()

    def call(self, method, **params):
        with self.lock:
            self.n += 1
            data = json.dumps({"id": self.n, "method": method, "params": params}).encode()
            size = len(data)  # Firefox требует самой короткой записи длины
            head = struct.pack("!BB", 0x81, 0x80 | size) if size < 126 else struct.pack("!BBH", 0x81, 0xFE, size) if size < 65536 else struct.pack("!BBQ", 0x81, 0xFF, size)
            self.s.sendall(head + b"\1\1\1\1" + bytes(x ^ 1 for x in data))  # нулевую маску Firefox не принимает
            while True:
                body, fin = b"", False
                while not fin:
                    a, b = self.f.read(2) or (0x88, 0)
                    if a & 15 == 8: raise RuntimeError(f"Firefox закрыл соединение: {self.f.read(b & 127)}")
                    fin, size = a & 0x80, b & 0x7F
                    if size > 125:
                        size = struct.unpack("!H" if size == 126 else "!Q", self.f.read(2 if size == 126 else 8))[0]
                    body += self.f.read(size)
                msg = json.loads(body)
                if msg.get("id") == self.n:
                    if msg["type"] == "error": raise RuntimeError(f"{method}: {msg['error']}: {msg['message']}")
                    return msg["result"]


class Tab:
    def __init__(self, bidi, context, port, hosts=()):
        self.bidi, self.context, self.port, self.s = bidi, context, port, bidi.s
        self.names = "|".join([r"(?:[\w-]+\.)*test"] + [r"(?:[\w-]+\.)*" + re.escape(h) for h in hosts])

    def system(self, code):
        """Код в окне самого Firefox: страницам расширений размер, тему и снимок обычными командами не задать."""
        window = self.bidi.call("browsingContext.getTree", **{"moz:scope": "chrome"})["contexts"][0]["context"]
        r = self.bidi.call("script.evaluate", target={"context": window}, awaitPromise=True, expression=code)
        if r["type"] == "exception": raise RuntimeError(r["exceptionDetails"]["text"])
        return value(r["result"])

    def ports(self, text):
        """В Chromium адреса *.test сами ведут на порт проверки, здесь порт надо написать."""
        return re.sub(rf"(?<=//)({self.names})(?=[/'\"`?#])", rf"\1:{self.port}", text) if self.port else text

    def call(self, method, **p):
        """Команды DevTools, которыми пользуются проверки."""
        if method == "Emulation.setEmulatedMedia":
            # Уменьшенное движение задано настройкой браузера, здесь меняется только тема.
            theme = next(x["value"] for x in p["features"] if x["name"] == "prefers-color-scheme")
            self.system(f"Services.prefs.setIntPref('layout.css.prefers-color-scheme.content-override', {int(theme == 'light')})")
            return time.sleep(0.1)
        if method == "Emulation.setTimezoneOverride":
            return self.bidi.call("emulation.setTimezoneOverride", timezone=p["timezoneId"] or None, contexts=[self.context])
        if method == "Page.bringToFront":
            return self.bidi.call("browsingContext.activate", context=self.context)
        if method == "Browser.close":
            return self.bidi.call("browser.close")
        # Открытую вкладку news.test окну подставляет TABS.
        if method not in ("Page.enable", "Emulation.setFocusEmulationEnabled", "Page.addScriptToEvaluateOnNewDocument"): raise ValueError(method)

    def js(self, code):
        r = self.bidi.call("script.evaluate", expression=self.ports(code), target={"context": self.context}, awaitPromise=True, userActivation=True)
        if r["type"] == "exception": raise RuntimeError(r["exceptionDetails"]["text"])
        result = value(r["result"])
        return result.replace(f".test:{self.port}", ".test") if isinstance(result, str) else result

    def go(self, url, wait=1.2):
        end, error = time.time() + wait, ""
        try: self.bidi.call("browsingContext.navigate", context=self.context, url=self.ports(url), wait="none")
        except RuntimeError as e:
            if "unsupported" in str(e): raise
            error = str(e)
        time.sleep(max(0, end - time.time()))
        while url != "about:blank" and self.js("location.href") == "about:blank" and time.time() < end + 2:
            time.sleep(0.05)  # новой вкладке иногда нужно больше
        return error or ("BLOCKED" if self.js("location.pathname") == "/blocked.html" else "")

    def shot(self, folder, name, height=600):
        if folder:
            import base64
            data = self.system(f"""(async () => {{
              const b = gBrowser.browsers.find((b) => b.currentURI.spec.startsWith("moz-extension:"));
              gBrowser.selectedTab = gBrowser.getTabForBrowser(b);
              b.style.cssText = "flex: none; width: 420px; min-width: 420px; height: {height}px; min-height: {height}px";
              await new Promise((done) => setTimeout(done, 250));
              const image = await b.browsingContext.currentWindowGlobal.drawSnapshot(new DOMRect(0, 0, 420, {height}), 1, "white");
              const c = document.createElementNS("http://www.w3.org/1999/xhtml", "canvas"); c.width = image.width; c.height = image.height;
              c.getContext("2d").drawImage(image, 0, 0); return c.toDataURL().split(",")[1] }})()""")
            (Path(folder) / name).write_bytes(base64.b64decode(data))


class Background:
    """Фоновая страница расширения. Так же к ней подключается about:debugging."""
    def __init__(self, port):
        self.events, self.lock = [], threading.Lock()
        self.count = 0
        self.s = socket.create_connection(("127.0.0.1", port), 60)
        self.f = self.s.makefile("rb")
        self.read()  # приветствие
        addon = next(a for a in self.ask("root", "listAddons")["addons"] if a["id"] == ID)
        watcher = self.ask(addon["actor"], "getWatcher", isServerTargetSwitchingEnabled=True)["actor"]
        self.send(watcher, "watchTargets", targetType="frame")
        while True:
            target = self.wait(lambda m: m.get("type") == "target-available-form")["target"]
            if "background" in target.get("url", ""): break
        self.console = target["consoleActor"]

    def read(self):
        size = b""
        while (c := self.f.read(1)) != b":": size += c
        return json.loads(self.f.read(int(size)))

    def send(self, to, kind, **params):
        data = json.dumps({"to": to, "type": kind, **params}).encode()
        self.s.sendall(str(len(data)).encode() + b":" + data)

    def wait(self, fits):
        while True:
            for i, m in enumerate(self.events):
                if fits(m): return self.events.pop(i)
            self.events = self.events[-50:] + [self.read()]

    def ask(self, to, kind, **params):
        self.send(to, kind, **params)
        # У ответа нет type, у событий он есть.
        m = self.wait(lambda m: m.get("from") == to and "type" not in m)
        if "error" in m: raise RuntimeError(m)
        return m

    def evaluate(self, text):
        id = self.ask(self.console, "evaluateJSAsync", text=text)["resultID"]
        m = self.wait(lambda m: m.get("type") == "evaluationResult" and m["resultID"] == id)
        if m.get("hasException"): raise RuntimeError(m.get("exceptionMessage"))
        return m["result"]

    def js(self, code):
        # Проверка VPN зовёт сюда из нескольких потоков, поэтому, пока ответ не готов, связь свободна для других.
        with self.lock:
            self.count += 1
            name = f"testAnswer{self.count}"
            self.evaluate(code)
            # $_ это прошлый ответ. Он может быть обещанием, а длинные строки читаются по частям.
            self.evaluate(f"globalThis.{name} = null; Promise.resolve($_).then(v => {{ {name} = [JSON.stringify(v) ?? 'null'] }}, e => {{ {name} = [null, String(e)] }}); 0")
        end = time.time() + 60
        while True:
            with self.lock: size = self.evaluate(f"{name} ? {name}[1] ?? {name}[0].length : -1")
            if size != -1: break
            if time.time() > end: raise RuntimeError("нет ответа: " + code[:100])
            time.sleep(0.03)
        if isinstance(size, str): raise RuntimeError(size)
        with self.lock:
            text = "".join(self.evaluate(f"{name}[0].slice({i}, {i + 900})") for i in range(0, size, 900))
            self.evaluate(f"delete globalThis.{name}")
        return json.loads(text)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Process:
    """Firefox в Windows запускает себя ещё раз, поэтому закрываем его вместе с дочерними процессами."""
    def __init__(self, *args, **kw):
        self.p = subprocess.Popen(*args, **kw)
        self.wait, self.poll, self.pid = self.p.wait, self.p.poll, self.p.pid

    def kill(self):
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            self.p.kill()


def package(target):
    sys.path.insert(0, str(ROOT))
    import build
    for name, data in build.firefox_extension().items():
        path = Path(target) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    # Окну в проверках нужна открытая вкладка сайта, а подменить её до загрузки страницы расширения Firefox не даёт.
    page = Path(target) / "popup.html"
    page.write_text(page.read_text("utf-8").replace("<script", '<script src="test-tabs.js"></script>\n<script', 1), "utf-8")
    # Сайты в проверках без https, а сама политика расширения в Firefox переводит все запросы на https.
    manifest = Path(target) / "manifest.json"
    manifest.write_text(json.dumps({**json.loads(manifest.read_text("utf-8")), "content_security_policy": {"extension_pages": "script-src 'self'"}}), "utf-8")
    (Path(target) / "test-tabs.js").write_text(TABS, "utf-8")
    return Path(target)


def connect(p, bidi_port, tools_port):
    end = time.time() + 30
    while time.time() < end and p.poll() is None:
        try:
            bidi = Bidi(bidi_port)
            socket.create_connection(("127.0.0.1", tools_port), 2).close()
            return bidi
        except OSError:
            time.sleep(0.25)
    raise RuntimeError("Firefox не запустился")


def launch(firefox, profile, rules, lang, extension=None, env=None, prefs=None):
    names = re.findall(r"MAP (\S+) 127\.0\.0\.1:(\d+)", rules)
    web_port = names[0][1] if names and names[0][0] == "*.test" else None
    hosts = [name for name, _ in names if "*" not in name]
    settings = {**PREFS, **(prefs or {})}
    if hosts:  # остальные адреса должны вести в настоящий интернет
        settings |= {"network.dns.forceResolve": "", "network.dns.localDomains": ",".join(
            [f"{x}.test" for x in ("news", "ok", "own-list", "lists")] + hosts + ["sub." + h for h in hosts])}
    profile = Path(profile)
    profile.mkdir(parents=True, exist_ok=True)
    # Дальше профиль не трогаем: некоторые антивирусы не пускают в профили браузеров чужие программы.
    if not (profile / "user.js").exists():
        (profile / "user.js").write_text("".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in settings.items()), "utf-8")
    if extension is None:
        extension = package(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, extension, ignore_errors=True)
    bidi_port, tools_port = free_port(), free_port()
    p = Process([firefox, "--headless", "--no-remote", "--wait-for-browser", "--profile", str(profile), f"--remote-debugging-port={bidi_port}",
                 "--start-debugger-server", str(tools_port)], stdout=subprocess.DEVNULL, stderr=None if os.environ.get("FFDEBUG") else subprocess.DEVNULL,
                env={**(env or os.environ), "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1"})  # иначе страницы расширения тесту недоступны
    try:
        bidi = connect(p, bidi_port, tools_port)
        bidi.call("session.new", capabilities={})
        bidi.call("browsingContext.getTree")  # без этого первая новая вкладка не открывается
        first = Tab(bidi, None, None)
        first.system(f"Services.locale.requestedLocales = ['{lang}']; Services.prefs.setStringPref('intl.accept_languages', '{lang}')")
        bidi.call("webExtension.install", extensionData={"type": "path", "path": str(extension)})
    except BaseException:
        p.kill()  # иначе браузер без окна остался бы работать
        raise

    def tab():
        for attempt in range(8):  # сразу после запуска окно ещё перестраивается
            try: return Tab(bidi, bidi.call("browsingContext.create", type="tab")["context"], web_port, hosts)
            except RuntimeError as e: error = e; time.sleep(0.4)
        raise error

    known = []

    def worker():
        # Связь одна на весь запуск: когда она закрывается, Firefox перезапускает фоновую страницу.
        if not known:
            known.append(Background(tools_port))
            known[0].js("globalThis.shown ??= []; chrome.notifications.create = async (id, o) => { shown.push([o.title, o.message]); return id }; 0")
        return known[0]

    return p, tab, worker
