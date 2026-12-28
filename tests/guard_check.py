"""Вкладка «Безопасность» в настоящем Chromium: python tests/guard_check.py путь/к/chromium

Сайты подменены локальным сервером, профиль временный.
"""
import http.server, json, shutil, sys, tempfile, threading, time

from chromium import FIREFOX, POPUP, check, failed, launch

hits = []

# Что видно из фонового потока: сколько точек одноцветного холста изменилось и какая видеокарта.
INSIDE = """const look = () => { const x = new OffscreenCanvas(32, 32).getContext('2d'); x.fillStyle = 'rgb(120,60,200)'; x.fillRect(0, 0, 32, 32); const d = x.getImageData(0, 0, 32, 32).data;
let n = 0; for (let i = 0; i < d.length; i += 4) n += d[i] !== 120 || d[i + 1] !== 60 || d[i + 2] !== 200; const gl = new OffscreenCanvas(8, 8).getContext('webgl'), e = gl?.getExtension('WEBGL_debug_renderer_info');
return [n > 0, gl ? gl.getParameter(e.UNMASKED_RENDERER_WEBGL) : '', globalThis.part ?? '', /native code/.test(Function.prototype.toString.call(x.getImageData))] };"""
FILES = {
    "/thread.js": "importScripts('part.js'); " + INSIDE + " part += location.pathname; postMessage(look())",
    "/module.js": "import {part} from './export.js'; globalThis.part = part; " + INSIDE + " postMessage(look())",
    "/export.js": "export const part = 'export'",
    "/part.js": "var part = 'часть'",
    "/shared.js": INSIDE + " onconnect = e => e.ports[0].postMessage(look())",
    "/service.js": INSIDE + " onmessage = e => e.source.postMessage(look())",
}


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append(self.headers["Host"].split(":")[0] + self.path)
        name = self.path.split("?")[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/javascript" if name.endswith(".js") else "text/html")
        if name == "/strict": self.send_header("Content-Security-Policy", "require-trusted-types-for 'script'")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(FILES.get(name, "<!doctype html><title>t</title><body>page").encode())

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
PAINT = r"""const W = 120, H = 40, hash = (a) => { let h = 7; for (const v of a) h = Math.imul(h ^ v, 16777619); return h >>> 0 };
  const paint = (x, white) => { if (white) { x.fillStyle = '#fff'; x.fillRect(-20, -20, 300, 200) } x.font = '20px Arial'; x.fillStyle = '#069'; x.fillText('Cwm fjord 123', 4, 26); x.fillStyle = 'rgba(255,102,0,.6)'; x.beginPath(); x.arc(80, 20, 14, 0, 7); x.fill() };
  const make = (w, h, win = window) => Object.assign(win.document.createElement('canvas'), {width: w, height: h}).getContext('2d', {willReadFrequently: true});
  const shot = (dx = 0, dy = 0, win = window, white = true) => { const x = make(200, 120, win); x.translate(dx, dy); paint(x, white); return x.getImageData(dx, dy, W, H).data };"""
REMOVE = "(async () => {" + PAINT + r"""
  const usual = (all) => all[0].map((_, i) => { const n = {}; for (const a of all) n[a[i]] = (n[a[i]] ?? 0) + 1; return +Object.keys(n).sort((p, q) => n[q] - n[p])[0] });
  const one = shot(), out = {'одно чтение': one, 'округление': one.map(v => v & 254), 'грубое округление': one.map(v => v & 240), 'прозрачность': shot(0, 0, window, false).filter((_, i) => i % 4 === 3)};
  out['сдвиги'] = usual(Array.from({length: 16}, (_, i) => shot(i % 4 * 3, (i >> 2) * 3)));
  out['фреймы'] = usual(Array.from({length: 8}, () => shot(0, 0, document.body.appendChild(document.createElement('iframe')).contentWindow)));
  const small = make(W, H), big = make(W * 4, H * 4); paint(small, true); big.imageSmoothingEnabled = false; big.drawImage(small.canvas, 0, 0, W * 4, H * 4);
  const wide = big.getImageData(0, 0, W * 4, H * 4).data; out['увеличение'] = one.map((_, i) => { const p = i >> 2; return wide[(((p / W | 0) * 4 + 2) * W * 4 + p % W * 4 + 2) * 4 + i % 4] });
  out['по точке'] = one.map((_, i) => i % 4 ? 0 : small.getImageData((i >> 2) % W, (i >> 2) / W | 0, 1, 1).data[0]);
  for (const k in out) out[k] = hash(out[k]);
  const sound = async () => { const a = new OfflineAudioContext(1, 6000, 44100), o = a.createOscillator(), c = a.createDynamicsCompressor(); o.type = 'triangle'; o.frequency.value = 10000; o.connect(c); c.connect(a.destination); o.start(0); return (await a.startRendering()).getChannelData(0).slice(4500, 5000) };
  const many = await Promise.all(Array.from({length: 7}, sound)); out['звук'] = many[0].reduce((s, _, i) => s + Math.abs(many.map(a => a[i]).sort()[3]), 0);
  return out })()"""
DRIFT = "(() => {" + PAINT + " const x = make(W, H); paint(x, true); let first, max = 0; for (let i = 0; i < 10; i++) { const d = x.getImageData(0, 0, W, H); first ??= d.data.slice(); first.forEach((v, j) => { max = Math.max(max, Math.abs(v - d.data[j])) }); x.putImageData(d, 0, 0) } return max })()"
# Шейдеры разных видов: дописанная защитой строка не должна их ломать.
DRAWN = r"""(() => { const V1 = 'attribute vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }', V2 = '#version 300 es\nin vec2 p; void main() { gl_Position = vec4(p, 0., 1.); }', M = 'precision mediump float;\n', M2 = '#version 300 es\n' + M, C = 'vec4(.2, .4, .6, 1.)';
  const kinds = { 'обычный': [V1, M + `void main() { gl_FragColor = ${C}; }`], 'ранний выход': [V1, M + `void main() { gl_FragColor = ${C}; if (gl_FragCoord.x >= 0.) return; gl_FragColor = vec4(1.); }`],
    'gl_FragData': [V1, M + `void main ( void ) { gl_FragData[0] = ${C}; }`], 'комментарии': [V1 + ' // конец void main()', M + `/* gl_FragData void main() */ void main() { gl_FragColor = ${C}; } // void main() {}`],
    'два main': [V1, M + `#ifdef A\nvoid main() { gl_FragColor = vec4(1.); }\n#else\nvoid main() { gl_FragColor = ${C}; }\n#endif`], 'WebGL 2': [V2, M2 + `out vec4 color; void main() { color = ${C}; }`],
    'three.js': [V2, M2 + `layout(location = 0) out highp vec4 pc_fragColor;\n#define gl_FragColor pc_fragColor\nvoid main() { gl_FragColor = ${C}; }`], 'out под условием': [V2, M2 + `#ifdef B\nout vec4 no;\n#endif\n#ifndef B\nout vec4 yes;\n#endif\nvoid main() { yes = ${C}; }`],
    'два выхода': [V2, M2 + `layout(location = 0) out vec4 color; layout(location = 1) out uvec4 ids; void main() { color = ${C}; ids = uvec4(1u); }`], 'макрос': ['#define MAIN void main()\nattribute vec2 p; MAIN { gl_Position = vec4(p, 0., 1.); }', M + `void main() { gl_FragColor = ${C}; }`] };
  const out = {};
  for (const k in kinds) { const gl = document.createElement('canvas').getContext(kinds[k][0] === V2 ? 'webgl2' : 'webgl'), g = gl.createProgram(); let e = '';
    kinds[k].forEach((code, i) => { const s = gl.createShader(i ? gl.FRAGMENT_SHADER : gl.VERTEX_SHADER); gl.shaderSource(s, code); gl.compileShader(s); gl.attachShader(g, s); if (gl.getShaderSource(s) !== code) e += 'страница видит чужой текст '; if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) e += gl.getShaderInfoLog(s) });
    gl.linkProgram(g); if (!gl.getProgramParameter(g, gl.LINK_STATUS)) e += gl.getProgramInfoLog(g); gl.useProgram(g); gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
    const at = gl.getAttribLocation(g, 'p'); gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 2, gl.FLOAT, false, 0, 0); gl.drawArrays(gl.TRIANGLES, 0, 3); const d = new Uint8Array(4); gl.readPixels(4, 4, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, d); out[k] = e || d.join() }
  return out })()"""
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
    # Способы убрать искажение: каждый должен дать не настоящий рисунок, а при новом заходе другой.
    page.go("http://news.test/", 0.6)
    first = page.js(REMOVE)
    guard(canvas=False, audio=False); page.go("http://news.test/", 0.6)
    exact = page.js(REMOVE)
    guard(canvas=True, audio=True); page.go("http://news.test/", 0.6)
    second = page.js(REMOVE)
    check("искажение не убрать", not (weak := [k for k in exact if exact[k] in (first[k], second[k]) or first[k] == second[k]]), weak or list(exact))
    check("после перезаписей рисунок не портится", (drift := page.js(DRIFT)) <= 8, drift)
    drawn = page.js(DRAWN)
    check("дописанные шейдеры рисуют то же самое", all(v == "51,102,153,255" for v in drawn.values()), drawn)
    check("через пустой фрейм не обойти", clean["toDataURL"] != real["toDataURL"])

    # --- Фоновые потоки ---
    code = json.dumps(INSIDE + " postMessage(look())")
    blob = lambda text: f"URL.createObjectURL(new Blob([{text}], {{type: 'text/javascript'}}))"
    run = lambda url, options="{}": f"new Promise(r => {{ const w = new Worker({url}, {options}); w.onmessage = e => r(e.data); w.onerror = e => r('ошибка ' + e.message); setTimeout(() => r('тихо'), 5000) }})"
    THREADS = {
        "blob": run(blob(code)),
        "модульный blob": run(blob(code), "{type: 'module'}"),
        "data": run(f"'data:text/javascript,' + encodeURIComponent({code})"),
        "data base64": run(f"'data:text/javascript;base64,' + btoa({code})"),
        "поток внутри потока": run(blob(json.dumps(f"const w = new Worker({blob(code)}); w.onmessage = e => postMessage(e.data)"))),
        "blob из другого фрейма": f"(() => {{ const f = document.body.appendChild(document.createElement('iframe')), u = f.contentWindow.URL.createObjectURL(new Blob([{code}])); return {run('u')} }})()",
        "адрес сразу отозван": f"(() => {{ const u = {blob(code)}, p = {run('u')}; URL.revokeObjectURL(u); return p }})()",
        "общий поток": "new Promise(r => { const w = new SharedWorker(%s); w.port.onmessage = e => r(e.data); setTimeout(() => r('тихо'), 5000) })" % blob(json.dumps(FILES["/shared.js"])),
    }
    STRICT = f"(() => {{ const p = trustedTypes.createPolicy('p', {{createScriptURL: x => x}}); return {run(f'p.createScriptURL({blob(code)})')} }})()"
    FROM_FILE = {
        "файл": run("'thread.js?1'"), "модульный файл": run("'module.js'", "{type: 'module'}"),
        "общий файл": "new Promise(r => { const w = new SharedWorker('shared.js'); w.port.onmessage = e => r(e.data); setTimeout(() => r('тихо'), 5000) })",
        "service worker": "(async () => { const g = await navigator.serviceWorker.register('service.js?' + Math.random()); const s = g.installing ?? g.waiting ?? g.active; const a = new Promise(r => { navigator.serviceWorker.onmessage = e => r(e.data); setTimeout(() => r('тихо'), 5000) }); s.postMessage(1); const v = await a; await g.unregister(); return v })()",
    }
    def threads(codes, host="news.test", path="/"):
        page.go(f"http://{host}{path}", 0.6)
        return {name: page.js(js) for name, js in codes.items()}
    common = "HD Graphics 400" if FIREFOX else "UHD Graphics 630"
    hidden = lambda v: isinstance(v, list) and v[0] and v[3] and (not v[1] or common in v[1])
    plainly = lambda v: isinstance(v, list) and not v[0] and common not in v[1]
    got = threads(THREADS)
    check("подмена действует в фоновых потоках", all(map(hidden, got.values())), {k: v for k, v in got.items() if not hidden(v)} or list(got))
    if page.js("!!window.trustedTypes"):
        got = threads({"строгий": STRICT}, path="/strict")
        check("и на сайтах с Trusted Types", hidden(got["строгий"]), got)
    # В Chrome ответ сервера менять нельзя, в Firefox нельзя только у service worker.
    got = threads(FROM_FILE, f"localhost:{PORT}")
    working = [got["файл"][2:3], got["модульный файл"][2:3]] == [["часть/thread.js"], ["export"]] and all(isinstance(v, list) for v in got.values())
    check("потоки из файлов работают" + (" и защищены" if FIREFOX else ""), working and (not FIREFOX or all(hidden(v) for k, v in got.items() if k != "service worker")), got)
    allow("localhost", True)
    check("исключение действует и на потоки", all(map(plainly, (got := threads({**FROM_FILE, **THREADS}, f"localhost:{PORT}")).values())), {k: v for k, v in got.items() if not plainly(v)})
    allow("localhost", False)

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
    stats = popup.js("chrome.storage.local.get('stats').then(s => Object.values(s.stats ?? {}).at(-1) ?? null)")
    check("попытки нигде не записаны", stats is None, stats)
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
    def press(code, want):
        popup.js(code)
        for _ in range(50): # до пяти секунд: под нагрузкой запись настроек не мгновенная
            time.sleep(0.1)
            if (got := (popup.js(guards), popup.js(boxes))) == (want, want): return True
        return got
    check("«Включить всё» и «Выключить всё»", press("document.getElementById('guard-all').click()", "11111111111") is True and press("document.getElementById('guard-all').click()", "00000000000") is True)
    check("переключатель включает одну защиту", press("document.getElementById('guard-canvas').click()", "00000000100") is True and prints()[0]["gpu"] == real["gpu"])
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
    for _ in range(50):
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
