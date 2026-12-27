"""Уведомления в настоящем Chromium: python tests/notice_check.py путь/к/chromium

Сайты подменены локальным сервером, профиль временный. Сами уведомления не показываются:
проверка записывает, что расширение собиралось показать.
"""
import http.server, json, shutil, sys, tempfile, threading, time

from chromium import POPUP, check, failed, launch


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        # Страница пытается подслушать, как расширение сообщает о ней.
        self.wfile.write(b"""<!doctype html><title>t</title><script>window.heard = [];
          const real = EventTarget.prototype.dispatchEvent;
          EventTarget.prototype.dispatchEvent = function (e) { heard.push(e.type); return real.call(this, e) };
          const Old = CustomEvent; window.CustomEvent = function (...a) { heard.push(a[0]); return new Old(...a) };
          document.addEventListener('vless-name', e => heard.push('name ' + e.detail));
          document.dispatchEvent(new Event('vless-ready')); heard.length = 0;
          </script><body>page""")

    def log_message(self, *a): pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=web.serve_forever, daemon=True).start()
PORT = web.server_port
CANVAS = "(() => { const c = Object.assign(document.createElement('canvas'), {width: %d, height: %d}), x = c.getContext('2d'); %s; %s; return 1 })()"
TEXT = "x.fillText('Отпечаток', 2, 20)"
AUDIO = "(async () => { const a = new OfflineAudioContext(1, 5000, 44100), o = a.createOscillator(); o.connect(a.destination); o.start(); await a.startRendering(); return 1 })()"

profile = tempfile.mkdtemp()
proc = None
try:
    proc, new_tab, worker = launch(sys.argv[1], profile, f"MAP *.test 127.0.0.1:{PORT}", "ru")
    background = worker()
    background.js("ask = async () => ({ ok: true, ms: 84 })")
    time.sleep(1)
    page, popup = new_tab(), new_tab()
    popup.go(POPUP)
    size = background.js("fetch('icon.png').then(r => r.blob()).then(createImageBitmap).then(i => i.width)")
    check("значок уведомления на месте", size == 128, size)

    def shown(wait=0.6):
        time.sleep(wait)
        return background.js("shown.splice(0)")

    def visit(host, code):
        page.go(f"http://{host}/", 0.5)
        page.js(code)
        return shown()

    got = visit("a.test", CANVAS % (300, 60, TEXT, "c.toDataURL()"))
    check("отпечаток Canvas замечен, защита выключена", len(got) == 1 and got[0][0] == "Сайт снимает отпечаток" and "a.test" in got[0][1] and "выключена" in got[0][1], got)
    heard = page.js("heard.filter(x => /vless|-/.test(x))")
    check("страница ничего не узнала", heard == [], heard)
    check("о том же сайте второй раз не сообщаем", visit("a.test", CANVAS % (300, 60, TEXT, "c.toDataURL()")) == [])
    check("обычные рисунки не считаются", [visit("b.test", CANVAS % size_and) for size_and in
          ((300, 60, "x.fillRect(0, 0, 9, 9)", "c.toDataURL()"), (1200, 800, TEXT, "c.toDataURL()"), (300, 60, TEXT, "x.getImageData(0, 0, 9, 9)"))] == [[], [], []])
    popup.js("chrome.runtime.sendMessage({cmd: 'setGuard', values: {canvas: true, audio: true, ports: true}})")
    time.sleep(0.4)
    got = visit("c.test", CANVAS % (300, 60, TEXT, "c.toBlob(() => {})"))
    check("с защитой: данные подменены", len(got) == 1 and "подменённые" in got[0][1], got)
    page.go("http://i.test/", 0.5)
    page.js("new Promise(r => { const f = document.createElement('iframe'); f.onload = r; f.src = 'http://c.test/'; document.body.append(f) })")
    got = visit("d.test", AUDIO)
    check("отпечаток звука замечен", len(got) == 1 and "звука" in got[0][1], got)

    got = visit("e.test", f"fetch('http://127.0.0.1:{PORT}/', {{mode: 'no-cors'}}).then(() => 1, () => fetch('http://192.168.77.1/', {{mode: 'no-cors'}}).then(() => 1, () => 0))")
    check("сканирование портов: одно сообщение", len(got) == 1 and got[0][0] == "Сайт сканирует порты" and "e.test" in got[0][1], got)
    background.js("setRules('danger', makeRules('danger', ['evil.test']))")
    got = visit("f.test", "fetch('http://evil.test/', {mode: 'no-cors'}).then(() => 1, () => 0)")
    check("опасный сайт", len(got) == 1 and "evil.test" in got[0][1], got)

    # --- VPN ---
    popup.js("chrome.storage.local.set({enabled: true})")
    error = "setStatus('error', {key: 'no_answer', args: {error: 'timed out'}})"
    background.js("setStatus('on', {key: 'answered', args: {ms: 1}})")
    background.js(error)
    got = shown()
    check("VPN упал", len(got) == 1 and got[0][0] == "VPN перестал работать" and "не отвечает" in got[0][1], got)
    background.js("setStatus('off')"); background.js("setStatus('error', {key: 'core_failed', args: {detail: 'x '.repeat(300)}})")
    got = shown()
    check("подробности Xray в уведомление не попадают", len(got) == 1 and "x x" not in got[0][1] and "Xray не запустился." in got[0][1], got)
    background.js("setStatus('busy')"); background.js(error)
    check("о повторных сбоях не сообщаем", shown() == [])
    background.js("setStatus('on', {key: 'answered', args: {ms: 1}})")
    check("«снова работает» сначала выключено", shown() == [])
    popup.js("document.getElementById('notice-up').click()")
    time.sleep(0.2)
    background.js(error); background.js("setStatus('on', {key: 'answered', args: {ms: 1}})")
    check("«снова работает» включается в настройках", [x[0] for x in shown()] == ["VPN перестал работать", "VPN снова работает"])
    popup.js("document.getElementById('notice-down').click()")
    time.sleep(0.2)
    background.js(error)
    check("«перестал работать» выключается", shown() == [])
    background.js("setStatus('off')"); popup.js("chrome.storage.local.set({enabled: false})")
    background.js(error)
    check("без VPN о сбоях молчим", shown() == [])

    # --- Настройки ---
    popup.js("document.getElementById('test-notice').click()")
    check("пробное уведомление", [x[0] for x in shown()] == ["Уведомления работают"])
    popup.js("document.getElementById('notice-prints').click()")
    time.sleep(0.4)
    check("отпечатки: выключены, скрипт слежения снят", visit("g.test", CANVAS % (300, 60, TEXT, "c.toDataURL()")) == []
          and background.js("chrome.scripting.getRegisteredContentScripts().then(s => s.map(x => x.id + x.js.length).join())") == "prints2")
    popup.js("document.getElementById('notice-prints').click(); document.querySelector('input[name=lang][value=en]').click()")
    time.sleep(0.4)
    got = visit("h.test", CANVAS % (300, 60, TEXT, "c.toDataURL()"))
    check("язык уведомлений меняется вместе с окном", len(got) == 1 and got[0][0] == "Site takes a fingerprint", got)

    # --- Темы ---
    colour = "getComputedStyle(document.body).backgroundColor"
    popup.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])
    def theme(name):
        popup.js(f"document.querySelector('input[name=theme][value=\"{name}\"]').click()")
        popup.go(POPUP, 0.5)  # выбор должен пережить закрытие окна
        return popup.js(colour), popup.js("document.querySelector('input[name=theme]:checked').value")
    seen = [theme(n) for n in ("light", "dark", "terminal", "")]
    check("темы переключаются и запоминаются", seen == [("rgb(255, 255, 255)", "light"), ("rgb(23, 26, 36)", "dark"), ("rgb(5, 10, 6)", "terminal"), ("rgb(23, 26, 36)", "")], seen)
finally:
    if proc:
        proc.kill(); proc.wait()
    time.sleep(0.5)
    shutil.rmtree(profile, ignore_errors=True)
sys.exit(bool(failed))
