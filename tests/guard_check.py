"""Вкладка «Безопасность» в настоящем Chromium: python tests/guard_check.py путь/к/chromium

Сайты подменены локальным сервером, профиль временный.
"""
import http.server, json, shutil, sys, tempfile, threading, time

from chromium import FIREFOX, POPUP, check, failed, launch

hits = []


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append(self.headers["Host"].split(":")[0] + self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b"<!doctype html><title>t</title><body>page")

    def log_message(self, *a): pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=web.serve_forever, daemon=True).start()
PORT = web.server_port

# Собирает отпечатки так же, как это делают сайты. win: окно, чьи функции используются.
PRINTS = r"""(async (win = window) => {
  const hash = (a) => { let h = 5381; for (const x of a) h = Math.imul(h, 33) ^ (typeof x === 'number' ? Math.round(x * 1e9) : x.charCodeAt(0)); return h };
  // Firefox дописывает в PNG свою метку, разную для каждого сайта. Сравниваем саму картинку.
  const plain = (bytes) => hash(bytes.replace(/....deBG[^]{20}/s, '')), png = (url) => plain(atob(url.split(',')[1]));
  const file = (data) => plain(String.fromCharCode(...new Uint8Array(data)));
  const paint = (c) => { const x = c.getContext('2d'); x.font = '18px Arial'; x.fillStyle = '#f60'; x.fillRect(90, 1, 80, 30); x.fillStyle = '#069'; x.fillText('Отпечаток, 123', 4, 24); return x };
  const canvas = Object.assign(document.createElement('canvas'), {width: 220, height: 40}), x = paint(canvas);
  const off = new win.OffscreenCanvas(220, 40), ox = paint(off);
  const P = win.HTMLCanvasElement.prototype, C = win.CanvasRenderingContext2D.prototype;
  const out = {};
  out.toDataURL = png(P.toDataURL.call(canvas));
  out.toBlob = file(await (await new Promise(r => P.toBlob.call(canvas, r))).arrayBuffer());
  out.getImageData = hash(C.getImageData.call(x, 0, 0, 220, 40).data);
  out.offscreen = hash(ox.getImageData(0, 0, 220, 40).data);
  out.convertToBlob = file(await (await off.convertToBlob()).arrayBuffer());
  out.measureText = hash([x.measureText('mmmmmmmmmmlli').width]);
  for (const kind of ['webgl', 'webgl2']) {
    const c = Object.assign(document.createElement('canvas'), {width: 64, height: 64}), gl = c.getContext(kind);
    if (!gl) { out[kind] = null; continue }
    gl.clearColor(.2, .5, .7, 1); gl.clear(gl.COLOR_BUFFER_BIT);
    const px = new Uint8Array(64 * 64 * 4); gl.readPixels(0, 0, 64, 64, gl.RGBA, gl.UNSIGNED_BYTE, px); out[kind] = hash(px);
    gl.clear(gl.COLOR_BUFFER_BIT); out[kind + ' toDataURL'] = png(c.toDataURL());
    const one = new Uint8Array(4); gl.clear(gl.COLOR_BUFFER_BIT); gl.readPixels(3, 3, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, one); out.pick = [...one].join();
    const e = gl.getExtension('WEBGL_debug_renderer_info'); out.gpu = gl.getParameter(e.UNMASKED_VENDOR_WEBGL) + ' / ' + gl.getParameter(e.UNMASKED_RENDERER_WEBGL);
  }
  const audio = new OfflineAudioContext(1, 6000, 44100), osc = audio.createOscillator(), comp = audio.createDynamicsCompressor();
  osc.type = 'triangle'; osc.frequency.value = 10000; osc.connect(comp); comp.connect(audio.destination); osc.start(0);
  const buffer = await audio.startRendering(), part = new Float32Array(500);
  buffer.copyFromChannel(part, 0, 4500); out.audio = hash(part); out.audioSame = hash(buffer.getChannelData(0).slice(4500, 5000)) === out.audio;
  return out
})"""
NATIVE = r"""[HTMLCanvasElement.prototype.toDataURL, CanvasRenderingContext2D.prototype.getImageData, WebGLRenderingContext.prototype.readPixels, WebGLRenderingContext.prototype.getParameter,
  AudioBuffer.prototype.getChannelData, Object.getOwnPropertyDescriptor(TextMetrics.prototype, 'width').get].every(f => /\[native code\]/.test(Function.prototype.toString.call(f)))"""
IFRAME = """(() => { const f = document.body.appendChild(document.createElement('iframe')); return f.contentWindow.HTMLCanvasElement.prototype.toDataURL })()"""

profile = tempfile.mkdtemp()
proc = None
try:
    proc, new_tab, worker = launch(sys.argv[1], profile, f"MAP *.test 127.0.0.1:{PORT}", "ru")
    background = worker()
    background.js("ask = async () => ({ ok: true, ms: 84, country: 'NL' })")
    time.sleep(1)
    page, popup = new_tab(), new_tab()
    popup.go(POPUP)
    guard = lambda **v: popup.js(f"chrome.runtime.sendMessage({{cmd: 'setGuard', values: {json.dumps(v)}}}).then(r => r.error ? JSON.stringify(r.error) : 'ok')")
    allow = lambda site, on: popup.js(f"chrome.runtime.sendMessage({{cmd: 'allowSite', site: '{site}', allow: {str(on).lower()}}})")

    def prints(host="news.test"):
        page.go(f"http://{host}/", 0.6)
        first, second = page.js(PRINTS + "()"), page.js(PRINTS + "()")
        return first, first == second

    real, stable = prints()
    check("без защиты отпечаток постоянный", stable and prints()[0] == real, real["gpu"])
    check("защита включается", guard(canvas=True, gpu=True, audio=True) == "ok")
    a, stable = prints()
    b, _ = prints()
    kinds = [k for k in real if k not in ("gpu", "pick", "audioSame")]
    check("все отпечатки подменены", not (same := [k for k in kinds if a[k] == real[k]]), same or kinds)
    check("после обновления страницы они другие", not (same := [k for k in kinds if a[k] == b[k]]), same)
    check("в пределах страницы одинаковые", stable and a["audioSame"])
    check("видеокарта подменена", a["gpu"] != real["gpu"] and ("HD Graphics 400" if FIREFOX else "UHD Graphics 630") in a["gpu"])
    check("одиночная точка WebGL не меняется", a["pick"] == real["pick"], a["pick"])
    check("функции выглядят встроенными", page.js(NATIVE))
    check("искажение незаметно", page.js("""(() => { const c = Object.assign(document.createElement('canvas'), {width: 300, height: 300}), x = c.getContext('2d'); x.fillStyle = 'rgb(100,150,200)'; x.fillRect(0, 0, 300, 300);
        const d = x.getImageData(0, 0, 300, 300); let max = 0, n = 0; d.data.forEach((v, i) => { const e = Math.abs(v - [100, 150, 200, 255][i % 4]); max = Math.max(max, e); n += e > 0 });
        const before = d.data.join(); for (let i = 0; i < 5; i++) x.putImageData(x.getImageData(0, 0, 300, 300), 0, 0); return max === 1 && n > 100 && before === x.getImageData(0, 0, 300, 300).data.join() })()"""))
    check("часть холста совпадает с целым", page.js("""(() => { const c = Object.assign(document.createElement('canvas'), {width: 90, height: 90}), x = c.getContext('2d'); x.fillStyle = '#48a'; x.fillRect(0, 0, 90, 90);
        const all = x.getImageData(0, 0, 90, 90).data, p = x.getImageData(20, 30, 40, 1).data; return p.every((v, i) => v === all[(30 * 90 + 20) * 4 + i]) })()"""))
    check("ошибки прежние", page.js("""(async () => { const c = document.createElement('canvas'); c.width = 0; const i = new Image(); i.src = 'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg"/>'; let n = ''; try { HTMLCanvasElement.prototype.toDataURL.call({}) } catch (e) { n = e.name } return c.toDataURL() + n })()""") == "data:,TypeError")
    clean = page.js(PRINTS + f"({{ HTMLCanvasElement: {{ prototype: {{ toDataURL: {IFRAME}, toBlob: HTMLCanvasElement.prototype.toBlob }} }}, CanvasRenderingContext2D, OffscreenCanvas }})")
    check("через пустой фрейм не обойти", clean["toDataURL"] != real["toDataURL"])

    allow("news.test", True)
    check("исключение: сайт видит настоящее", prints()[0] == real and prints("sub.news.test")[0]["toDataURL"] == real["toDataURL"])
    check("остальные сайты защищены", prints("other.test")[0]["toDataURL"] != real["toDataURL"])
    allow("news.test", False)
    check("исключение снято", prints()[0]["toDataURL"] != real["toDataURL"])
    guard(canvas=False, gpu=False, audio=False)
    check("защита выключается", prints()[0] == real)

    # --- Порты ---
    SCAN = """(async () => { const go = u => fetch(u, {mode: 'no-cors'}).then(() => 1, () => 0);
        const img = u => new Promise(r => { const i = new Image(); i.onload = i.onerror = () => r(0); i.src = u });
        const ws = u => new Promise(r => { const w = new WebSocket(u); w.onopen = w.onerror = () => r(0) });
        const r = [await go('http://127.0.0.1:%d/fetch'), await go('http://localhost:%d/local')]; await img('http://127.0.0.1:%d/img'); await ws('ws://127.0.0.1:%d/ws'); r.push(await go('http://other.test/ok')); return r })()""" % ((PORT,) * 4)

    def scan(host="news.test"):
        page.go(f"http://{host}/", 0.5)
        hits.clear()
        page.js(SCAN)
        return sorted(h.split("/")[1] for h in hits if "favicon" not in h)

    everything = ["fetch", "img", "local", "ok", "ws"]
    check("без защиты порты доступны", scan() == everything, hits)
    answer = guard(ports=True)
    check("защита от сканирования включается", answer == "ok", answer)
    check("порты закрыты, сайты работают", scan() == ["ok"], hits)
    time.sleep(1.5)
    stats = popup.js("chrome.storage.local.get('stats').then(s => Object.values(s.stats).at(-1))")
    check("попытки посчитаны без адресов", stats == {"ports": 4, "hosts": {}}, stats)
    check("локальная страница работает сама с собой", scan(f"localhost:{PORT}") == everything, hits)
    check("переход на локальный адрес разрешён", page.go(f"http://news.test/") == "" and page.js(f"location.href = 'http://127.0.0.1:{PORT}/open'; 1") and (time.sleep(0.6) or page.js("location.pathname") == "/open"))
    matches = lambda url: background.js(f"LOCAL_URLS.some(r => new RegExp(r).test({json.dumps(url)}))")
    local = ["http://10.1.2.3/", "http://172.16.0.1:80/", "http://172.31.9.9/", "ws://192.168.1.1:22/", "http://[::1]:9/", "http://[fd00::1]/", "http://router/", "http://nas.local/", "http://a.localhost:3/", "http://169.254.1.1/"]
    public = ["https://172.32.0.1/", "https://example.com/", "https://100.1.1.1/", "https://10.example.com/", "https://localhost.example.com/", "https://my.local.example.com/a", "https://example.com/x.local/", "https://[2a00::1]/", "https://1.127.0.1/"]
    check("распознаются все виды адресов", all(map(matches, local)) and not any(map(matches, public)),
          [u for u in local if not matches(u)] + [u for u in public if matches(u)])
    allow("news.test", True)
    check("исключение действует и на порты", scan() == everything, hits)
    allow("news.test", False)

    # --- Окно ---
    popup.call("Page.enable")
    popup.call("Page.addScriptToEvaluateOnNewDocument",
               source="if (chrome.tabs) { chrome.tabs.query = async () => [{ id: 1, url: 'http://www.news.test/' }]; chrome.tabs.reload = () => { globalThis.reloaded = true } }")
    popup.go(POPUP)
    popup.js("document.getElementById('tab-security').click()")
    guards = "chrome.storage.local.get('guard').then(s => ['ports', 'miner', 'webrtc', 'links', 'shorts', 'loggers', 'cookies', 'timezone', 'canvas', 'gpu', 'audio'].map(n => +!!s.guard[n]).join(''))"
    boxes = "['ports', 'miner', 'webrtc', 'links', 'shorts', 'loggers', 'cookies', 'timezone', 'canvas', 'gpu', 'audio'].map(n => +document.getElementById('guard-' + n).checked).join('')"
    def press(code):
        popup.js(code); time.sleep(0.5)
        return popup.js(guards), popup.js(boxes)
    check("«Включить всё» и «Выключить всё»", press("document.getElementById('guard-all').click()") == ("11111111111",) * 2 and press("document.getElementById('guard-all').click()") == ("00000000000",) * 2)
    check("переключатель включает одну защиту", press("document.getElementById('guard-canvas').click()") == ("00000000100",) * 2 and prints()[0]["gpu"] == real["gpu"])
    names = "[...document.querySelectorAll('#allowed-list span')].map(e => e.textContent).join()"
    def add(text):
        popup.js(f"document.getElementById('allowed-input').value = '{text}'; document.querySelector('#allowed-form button').click()"); time.sleep(0.4)
        return popup.js(names), popup.js("document.getElementById('allowed-error').textContent")
    popup.js("document.querySelector('.open-allowed').click()")
    check("адрес очищается до домена", add("https://www.Other.test/page?x=1") == ("other.test", ""), popup.js(names))
    check("повтор и ерунда объясняются", "уже" in add("sub.other.test")[1] and "не похоже" in add("что-то")[1] and popup.js("document.getElementById('allowed-input').value") == "что-то")
    check("исключение из окна действует", prints("other.test")[0]["toDataURL"] == real["toDataURL"])
    popup.js("document.getElementById('allow-current').click()"); time.sleep(0.4)
    check("открытый сайт добавляется кнопкой и обновляется", popup.js(names) == "news.test,other.test" and popup.js("globalThis.reloaded === true"))
    popup.js("document.querySelectorAll('#allowed-list .remove')[1].click()"); time.sleep(0.4)
    gone = popup.js(names)
    for _ in range(30):
        if popup.js("!document.getElementById('toast').hidden && !document.getElementById('undo').hidden"): break
        time.sleep(0.1)
    popup.js("document.getElementById('undo').click()")
    for _ in range(20):
        time.sleep(0.1)
        if "," in popup.js(names): break
    check("удаление и возврат исключения", gone == "news.test" and popup.js(names) == "news.test,other.test", gone)

    # Перезапуск браузера: защита и исключения остаются.
    guard(ports=True)
    try: popup.call("Browser.close")
    except Exception: pass
    proc.wait(15)
    proc, new_tab, worker = launch(sys.argv[1], profile, f"MAP *.test 127.0.0.1:{PORT}", "ru")
    worker(); time.sleep(1)
    page = new_tab()
    check("защита пережила перезапуск", prints("third.test")[0]["toDataURL"] != real["toDataURL"] and prints()[0]["toDataURL"] == real["toDataURL"] and scan("third.test") == ["ok"], hits)
finally:
    if proc:
        proc.kill(); proc.wait()
    time.sleep(0.5)
    shutil.rmtree(profile, ignore_errors=True)
sys.exit(bool(failed))
