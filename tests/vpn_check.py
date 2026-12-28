"""VPN целиком: python tests/vpn_check.py путь/к/chromium путь/к/xray

Chromium с временным профилем -> расширение -> приложение -> Xray -> VLESS-сервер на 127.0.0.1.
Реестр не меняется: вместо Native Messaging сообщения передаёт этот скрипт.
"""
import http.server, json, os, shutil, struct, subprocess, sys, tempfile, threading, time
from pathlib import Path

from build_check import build
from chromium import FIREFOX, POPUP, ROOT, check, failed, launch
from helper import helper
import socket

CHROME, XRAY = sys.argv[1], str(Path(sys.argv[2]).resolve())
UUID = "11111111-2222-3333-4444-555555555555"


def site():
    """Сайт, который запоминает, кто к нему пришёл."""
    seen = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers["Host"].split(":")[0])
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b"hello")

        def log_message(self, *a): pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_port, seen


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Bridge:
    """Заменяет Native Messaging: запускает приложение и носит сообщения туда и обратно."""
    STUB = """
      globalThis.outbox = []; let listener;
      chrome.runtime.connectNative = () => { outbox.push('open'); return {
        onMessage: { addListener: f => listener = f }, onDisconnect: { addListener: () => {} },
        postMessage: m => outbox.push(m), disconnect: () => outbox.push('close') } };
      globalThis.deliver = m => listener(m);"""

    def __init__(self, worker, work):
        self.worker, self.work, self.host, self.running, self.old = worker, work, None, True, []
        self.poll = worker()
        self.poll.js(self.STUB)
        threading.Thread(target=self.pump, daemon=True).start()

    def pump(self):
        while self.running:
            for m in self.poll.js("outbox.splice(0)"):
                if m == "open":
                    env = dict(os.environ, VLESS_EXT_CORE=json.dumps([XRAY, "run", "-config", "stdin:"]))
                    self.host = subprocess.Popen(helper(self.work),
                                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)
                    threading.Thread(target=self.read, args=(self.host, self.worker()), daemon=True).start()
                elif m == "close":
                    self.close()
                else:
                    data = json.dumps(m).encode()
                    self.host.stdin.write(struct.pack("=I", len(data)) + data)
                    self.host.stdin.flush()
            time.sleep(0.03)

    def read(self, host, tab):
        while len(head := host.stdout.read(4)) == 4:
            text = host.stdout.read(struct.unpack("=I", head)[0]).decode()
            if host is self.host:
                tab.js(f"deliver({text})")

    def close(self):
        host, self.host = self.host, None
        if host:
            host.stdin.close()  # как и браузер, не ждём: следующее приложение запускается сразу
            self.old.append(host)


direct_port, direct = site()    # сюда браузер попадёт, если пойдёт мимо VPN
tunnel_port, tunnel = site()    # сюда ведёт VLESS-сервер
server_port, dead_port, socks_port = free_port(), free_port(), free_port()
config = {
    "log": {"loglevel": "warning"},
    "inbounds": [{"listen": "127.0.0.1", "port": server_port, "protocol": "vless",
                  "settings": {"clients": [{"id": UUID}], "decryption": "none"},
                  "streamSettings": {"network": "ws", "wsSettings": {"path": "/a"}}},
                 {"listen": "127.0.0.1", "port": socks_port, "protocol": "socks",
                  "settings": {"auth": "password", "accounts": [{"user": "u", "pass": "p@:"}]}}],
    "outbounds": [{"protocol": "freedom", "tag": "direct"},
                  {"protocol": "freedom", "tag": "site", "settings": {
                      "redirect": f"127.0.0.1:{tunnel_port}",
                      # Иначе Xray не пускает клиентов на локальные адреса.
                      "firewall": [{"action": "allow", "ip": ["127.0.0.1/32"]}]}}],
    "routing": {"rules": [{"type": "field", "domain": ["domain:test"], "outboundTag": "site"}]},
}
work = Path(tempfile.mkdtemp())
log = open(work / "server.log", "w+b")


def run_server():
    p = subprocess.Popen([XRAY, "run", "-config", "stdin:"], stdin=subprocess.PIPE, stdout=log, stderr=log)
    p.stdin.write(json.dumps(config).encode())
    p.stdin.close()
    return p


server = run_server()
proc = bridge = None


def visit(tab, host="news.test"):
    direct.clear(); tunnel.clear()
    tab.go(f"http://{host}/", 0.8)
    return "tunnel" if host in tunnel else "direct" if host in direct else "none"


def wait(tab, code, seconds=25):
    end = time.time() + seconds
    while time.time() < end:
        if tab.js(code):
            return True
        time.sleep(0.1)
    return False


try:
    proc, new_tab, worker = launch(CHROME, work / "profile", f"MAP *.test 127.0.0.1:{direct_port}", "ru")
    bridge = Bridge(worker, work)
    page, popup = new_tab(), new_tab()

    build(work / "check.html")
    page.go((work / "check.html").as_uri(), 0.5)
    wait(page, "!!window.result", 10)
    for line in page.js("window.result").splitlines():
        check("имитация: " + line[5:], line.startswith("ok"))

    popup.go(POPUP)
    popup.js("document.getElementById('toggle').click()")
    check("без серверов не включается", popup.js("document.body.dataset.view") == "add" and not popup.js("chrome.storage.local.get('enabled').then(s => s.enabled)"))
    check("без VPN сайт открывается напрямую", visit(page) == "direct")

    link = f"vless://{UUID}@127.0.0.1:{{}}?type=ws&path=%2Fa#{{}}"
    text = link.format(server_port, "Живой сервер") + "\\n" + link.format(dead_port, "Мёртвый")
    popup.js(f"document.getElementById('link').value = '{text}'; document.getElementById('link').dispatchEvent(new Event('input')); document.getElementById('save-link').click()")
    row = "[...document.querySelectorAll('#servers li')].map(l => [...l.querySelectorAll('span')].map(s => s.textContent))"
    wait(popup, "document.querySelectorAll('#servers li').length === 2 && !document.getElementById('check').disabled")
    rows = popup.js(row)
    check("серверы добавлены и проверены", len(rows) == 2 and rows[0][0] == "Живой сервер" and rows[0][1] not in ("", "—")
          and rows[0][2] == "WS" and rows[0][3].endswith("мс") and rows[1][3] == "нет связи", rows)
    time.sleep(0.5)
    check("после проверки приложение закрыто", bridge.host is None)

    state = "document.body.classList.contains('%s')"
    popup.js("document.getElementById('toggle').click()")
    check("VPN включился", wait(popup, state % "on"), popup.js("document.getElementById('detail').textContent"))
    if not FIREFOX:  # он ходит через SOCKS и паролей не спрашивает
        # До первого сайта: браузер уже знает пароль, даже если расширение ему не ответит: окна «Войти» быть не должно.
        worker().js("chrome.webRequest.onAuthRequired.removeListener(onProxyAuth)")
        silent_page = new_tab()
        silent_page.s.settimeout(6)
        try: got = visit(silent_page, "quiet.test")
        except TimeoutError: got = "браузер спросил пароль"
        check("пароль известен браузеру заранее", got == "tunnel", got)
        worker().js("chrome.webRequest.onAuthRequired.addListener(onProxyAuth, {urls: ['<all_urls>']}, ['asyncBlocking'])")
    check("сайт открылся через VPN", visit(page) == "tunnel")

    journal, recorded = work / "xray.log", lambda: "news.test" in journal.read_text("utf-8", "replace") if journal.exists() else None
    keep_log = lambda: popup.js("(() => { const el = document.getElementById('keep-log'); el.click(); return new Promise((done) => { const t = setInterval(() => { if (!el.disabled) { clearInterval(t); done(el.checked); } }, 30); }); })()")
    check("по умолчанию журнала нет", not journal.exists() and popup.js("document.getElementById('keep-log').checked") is False)
    turned = keep_log(), visit(page), time.sleep(0.3), recorded()
    check("журнал включается при работающем VPN", turned == (True, "tunnel", None, True), turned)
    before = recorded(), keep_log(), journal.exists(), popup.js("document.getElementById('toast-text').textContent")
    check("журнал выключается при работающем VPN и стирается", before == (True, False, False, "Журнал стёрт и больше не ведётся"), before)
    check("VPN продолжает работать, журнала нет", visit(page) == "tunnel" and not journal.exists())

    if FIREFOX:  # прокси выбирает само расширение: без приложения и при ошибке сайты должны быть закрыты
        code = "globalThis.kept ??= session; session = %s; 0"
        gone = [worker().js(code % x) or visit(page) for x in ("null", f"{{...session, port: {free_port()}}}", "{get port() { throw 1 }}")]
        worker().js("session = kept; 0")
        check("приложение пропало: мимо VPN ничего не идёт", gone == ["none"] * 3 and visit(page) == "tunnel", gone)

    # Сервер замолчал посреди работы, потом вернулся.
    server.kill(); server.wait()
    check("молчащий сервер замечен", worker().js("checkHealth().then(() => 1)") and popup.js(state % "error") and visit(page) == "none")
    server = run_server(); time.sleep(1)
    check("связь вернулась сама", worker().js("checkHealth().then(() => 1)") and popup.js(state % "on") and visit(page) == "tunnel")

    popup.js("document.getElementById('open-sites').click()")
    time.sleep(0.3)
    popup.js("document.querySelector('input[value=list]').click(); document.getElementById('sites').value = ' '; document.getElementById('save-sites').click()")
    check("пустой список сайтов не сохраняется", wait(popup, "!document.getElementById('sites-error').hidden", 3) and visit(page) == "tunnel")
    popup.js("document.querySelector('input[value=list]').click(); document.getElementById('sites').value = 'news.test'; document.getElementById('save-sites').click()")
    check("сайты меняются при включённом VPN", wait(popup, "document.body.dataset.view === 'vpn'", 3) and [visit(page), visit(page, "other.test")] == ["tunnel", "direct"])
    popup.js("document.getElementById('open-sites').click()")
    time.sleep(0.3)
    popup.js("document.querySelector('input[value=all]').click(); document.getElementById('save-sites').click()")
    check("снова все сайты", wait(popup, "document.body.dataset.view === 'vpn'", 3) and visit(page, "other.test") == "tunnel")

    popup.js("document.getElementById('open-sites').click()")
    time.sleep(0.3)
    popup.js("document.querySelector('input[value=except]').click(); document.getElementById('sites').value = 'https://www.news.test/page, 192.0.2.7 [2001:db8::1]'; document.getElementById('save-sites').click()")
    check("«Все, кроме этих»: исключения идут напрямую", wait(popup, "document.body.dataset.view === 'vpn'", 3)
          and [visit(page, h) for h in ("news.test", "sub.news.test", "mynews.test", "other.test")] == ["direct", "direct", "tunnel", "tunnel"])
    label = popup.js("document.getElementById('mode-label').textContent")
    kept = popup.js("chrome.storage.local.get().then(s => [s.sites, s.direct.split(/[\\s,]+/).length])")
    check("списки двух режимов не смешиваются", label == "Все, кроме 3 сайтов" and kept == ["news.test", 3], [label, kept])
    popup.js("chrome.runtime.sendMessage({cmd: 'setSites', mode: 'except', sites: '', direct: ' '}).then(r => globalThis.answer = r)")
    check("пустые исключения не сохраняются", wait(popup, "globalThis.answer?.error?.key === 'no_sites'", 3) and visit(page) == "direct")

    popup.js("document.querySelectorAll('#servers input')[1].click()")
    dead = wait(popup, state % "error")
    check("сервер упал: исключения работают, остальное закрыто", dead and [visit(page), visit(page, "other.test")] == ["direct", "none"])
    popup.js("document.getElementById('open-sites').click()")
    time.sleep(0.3)
    popup.js("document.querySelector('input[value=all]').click(); document.getElementById('save-sites').click()")
    wait(popup, "document.body.dataset.view === 'vpn'", 3)
    popup.js("document.querySelectorAll('#servers input')[0].click()")
    wait(popup, state % "on")

    popup.js("document.querySelectorAll('#servers input')[1].click()")
    check("переключение на мёртвый сервер: ошибка", wait(popup, state % "error"))
    check("напрямую ничего не ушло", visit(page) == "none")
    popup.js("document.querySelectorAll('#servers input')[0].click()")
    check("вернулись на живой сервер", wait(popup, state % "on") and visit(page) == "tunnel")

    popup.js("document.getElementById('toggle').click()")
    check("VPN выключился", wait(popup, state % "off") and visit(page) == "direct")
    check("журнал не появился после переподключений", not journal.exists())
    popup.js("chrome.runtime.sendMessage({cmd: 'setSites', mode: 'list', sites: 'news.test'}).then(() => document.getElementById('toggle').click())")
    check("режим «Только эти»", wait(popup, state % "on") and [visit(page), visit(page, "other.test")] == ["tunnel", "direct"])
    popup.js("document.getElementById('toggle').click()")
    wait(popup, state % "off")

    # Сервер, который принимает соединение и молчит: подключение можно прервать сразу.
    silent = socket.create_server(("127.0.0.1", 0))
    slow = link.format(silent.getsockname()[1], "Молчит")
    popup.js(f"chrome.storage.local.get('servers').then(s => chrome.storage.local.set({{servers: [...s.servers, {{id: 'slow', link: '{slow}', checked: 1}}], selected: 'slow'}}))")
    popup.js("chrome.runtime.sendMessage({cmd: 'on'}), 0")
    busy = wait(popup, state % "busy", 5)
    time.sleep(1)
    begin = time.time()
    popup.js("document.getElementById('toggle').click()")
    check("подключение прерывается сразу", busy and wait(popup, state % "off", 5) and visit(page) == "direct", f"{time.time() - begin:.1f} с")
    time.sleep(0.5)
    check("после отмены VPN не включился сам", popup.js(state % "off") and bridge.host is None)
    popup.js("chrome.runtime.sendMessage({cmd: 'on'}), 0")
    wait(popup, state % "busy", 5)
    popup.js("document.querySelectorAll('#servers input')[0].click()")
    check("смена сервера во время подключения", wait(popup, state % "on", 8) and visit(page) == "tunnel")
    popup.js("document.getElementById('toggle').click()")
    wait(popup, state % "off")
    silent.close()

    count = "document.querySelectorAll('#servers li').length"
    popup.js("document.getElementById('edit').click()")
    time.sleep(0.3)
    popup.js("document.querySelectorAll('.remove')[0].click()")
    gone = wait(popup, count + " === 2 && !document.getElementById('undo').hidden", 3)
    popup.js("document.getElementById('undo').click()")
    back = wait(popup, count + " === 3 && document.querySelector('#servers input').checked", 3)
    check("удаление и возврат на прежнее место", gone and back and popup.js(row)[0][0] == "Живой сервер", [gone, back])

    popup.js("document.getElementById('edit').click()")
    popup.js(f"document.getElementById('link').value = 'socks5://u:p%40%3A@127.0.0.1:{socks_port}#Прокси'; document.getElementById('link').dispatchEvent(new Event('input')); document.getElementById('save-link').click()")
    wait(popup, count + " === 4 && !document.getElementById('check').disabled")
    popup.js("document.querySelectorAll('#servers input')[3].click()")
    time.sleep(0.3)
    popup.js("document.getElementById('toggle').click()")
    check("SOCKS5 работает и предупреждает", wait(popup, state % "on") and visit(page) == "tunnel" and popup.js(row)[3][2] == "SOCKS5"
          and "без шифрования" in popup.js("document.getElementById('detail').textContent"), popup.js("document.getElementById('detail').textContent"))
    popup.js("document.getElementById('toggle').click()")
    wait(popup, state % "off")

    # До этого был режим «Только эти», в нём example.com открылся бы и без обхода.
    popup.js("chrome.runtime.sendMessage({cmd: 'setSites', mode: 'all'}).then(() => 1)")
    popup.js("document.getElementById('add').click(); document.getElementById('bypass-add').click()")
    wait(popup, count + " === 5 && !document.getElementById('check').disabled")
    popup.js("document.querySelectorAll('#servers input')[4].click()")
    time.sleep(0.3)
    popup.js("document.getElementById('toggle').click()")
    on = wait(popup, state % "on")
    page.go("https://example.com/", 2.5)
    wait(page, "document.title === 'Example Domain'", 8)
    check("обход без сервера: сайты открываются", on and page.js("document.title") == "Example Domain" and popup.js(row)[4][:3] == ["Без сервера", "—", "Обход"]
          and "IP не скрыт" in popup.js("document.getElementById('detail').textContent"), [on, page.js("document.title + ' ' + document.documentURI.slice(0, 120)"), popup.js(row)[4], popup.js("document.getElementById('detail').textContent")])
    popup.js("document.getElementById('toggle').click()")
    wait(popup, state % "off")

    popup.js("chrome.storage.local.remove(['servers', 'selected']).then(() => chrome.storage.local.set({link: 'vless://a@b.example:1#Old'}))")
    worker().js("updateServers(() => {})")
    check("ссылка из старой версии перенесена", popup.js("chrome.storage.local.get().then(s => s.servers.length === 1 && s.servers[0].link.endsWith('Old') && !s.link)"))
finally:
    if bridge:
        bridge.running = False
        time.sleep(0.1)
        bridge.close()
        for host in bridge.old:
            host.wait(15)
    for p in (proc, server):
        if p:
            p.kill(); p.wait()
    log.close()
    time.sleep(0.5)
    shutil.rmtree(work, ignore_errors=True)
sys.exit(bool(failed))
