"""Общее для проверок в Chromium: запуск с временным профилем и управление через DevTools."""
import base64, json, os, socket, struct, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = (ROOT / "extension_id.txt").read_text().strip()
POPUP = f"chrome-extension://{EXT}/popup.html"
failed = []


def check(name, ok, extra=""):
    if not ok:
        failed.append(name)
    print(("ok   " if ok else "FAIL ") + name, extra, flush=True)


class Tab:
    """Минимальный клиент DevTools поверх WebSocket."""
    def __init__(self, ws):
        host, path = ws[5:].split("/", 1)
        name, port = host.split(":")
        self.s = socket.create_connection((name, int(port)), 40)
        self.s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n"
                        "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        self.f = self.s.makefile("rb")
        while self.f.readline() != b"\r\n": pass
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        data = json.dumps({"id": self.n, "method": method, "params": params}).encode()
        self.s.sendall(struct.pack("!BBQ", 0x81, 0xFF, len(data)) + b"\0\0\0\0" + data)
        while True:
            body, fin = b"", False
            while not fin:
                a, b = self.f.read(2)
                fin, size = a & 0x80, b & 0x7F
                if size > 125:
                    size = struct.unpack("!H" if size == 126 else "!Q", self.f.read(2 if size == 126 else 8))[0]
                body += self.f.read(size)
            msg = json.loads(body)
            if msg.get("id") == self.n:
                if "error" in msg: raise RuntimeError(msg["error"])
                return msg["result"]

    def js(self, code):
        r = self.call("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r: raise RuntimeError(r["exceptionDetails"])
        return r["result"].get("value")

    def go(self, url, wait=1.2):
        r = self.call("Page.navigate", url=url)
        time.sleep(wait)
        return r.get("errorText", "")

    def shot(self, folder, name, height=600):
        if folder:
            self.call("Emulation.setDeviceMetricsOverride", width=420, height=height, deviceScaleFactor=1, mobile=False)
            (Path(folder) / name).write_bytes(base64.b64decode(self.call("Page.captureScreenshot")["data"]))


def launch(chrome, profile, rules, lang, extension=ROOT / "extension"):
    # Firefox этих параметров не понимает и открыл бы настоящий профиль пользователя.
    if "firefox" in Path(chrome).name.lower(): raise ValueError("для Firefox запуск в firefox.py")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    p = subprocess.Popen([
        chrome, "--headless=new", f"--user-data-dir={profile}", f"--remote-debugging-port={port}",
        "--remote-allow-origins=*", f"--load-extension={extension}", "--no-first-run", f"--lang={lang}",
        "--disable-features=DisableLoadExtensionCommandLineSwitch,HttpsUpgrades,HttpsFirstBalancedModeAutoEnable",
        f"--host-resolver-rules={rules}",
        "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def tab():
        q = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?about:blank", method="PUT")
        return Tab(json.load(urllib.request.urlopen(q, timeout=5))["webSocketDebuggerUrl"])
    def worker():
        """Фоновый процесс расширения."""
        for _ in range(40):
            for x in json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5)):
                if x["type"] == "service_worker" and EXT in x["url"]:
                    tab = Tab(x["webSocketDebuggerUrl"])
                    if tab.js("typeof chrome === 'object' && !!chrome.storage"):  # уже загрузился
                        # Тестовый браузер не должен показывать уведомления на экране пользователя.
                        tab.js("globalThis.shown ??= []; chrome.notifications && (chrome.notifications.create = async (id, o) => { shown.push([o.title, o.message]); return id }); 0")
                        return tab
            time.sleep(0.25)
        raise RuntimeError("фоновый процесс не найден")

    for _ in range(60):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=2).close()
            return p, tab, worker
        except OSError:
            time.sleep(0.25)
    p.kill()
    raise RuntimeError("Chromium не запустился")


FIREFOX = len(sys.argv) > 1 and "firefox" in Path(sys.argv[1]).name.lower()
if FIREFOX:  # те же проверки в Firefox
    from firefox import POPUP, launch
