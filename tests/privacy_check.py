"""WebRTC, ссылки, cookie и часовой пояс в настоящем Chromium: python tests/privacy_check.py путь/к/chromium

Сайты подменены локальным сервером, профиль временный. Подмену пояса сверяем
с вкладкой, которой тот же пояс задан средствами самого браузера.
"""
import http.server, json, re, shutil, sys, tempfile, threading, time
from pathlib import Path

from chromium import FIREFOX, POPUP, check, failed, launch

seen = []


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        seen.append((self.headers["Host"].split(":")[0], self.path, self.headers.get("Cookie") or ""))
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Cache-Control", "no-store")
        if self.path == "/set":
            self.send_header("Set-Cookie", "k=1; SameSite=None; Secure; Path=/")
        self.end_headers()
        self.wfile.write(b"<!doctype html><title>t</title><body>page")

    def log_message(self, *a): pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=web.serve_forever, daemon=True).start()
PORT = web.server_port

DATES = r"""(() => { const out = {}, put = (k, f) => { try { out[k] = String(f()) } catch (e) { out[k] = e.name } };
  const stamps = [0, 1711846799000, 1711846800000, 1729990799000, 1729990800000, 1712419200000, 1735689599999, 951782400000, -1e12, 4102444800000, 1759600000000, 1743868800000];
  for (const ms of stamps) { const d = new Date(ms);
    for (const m of ['getFullYear', 'getMonth', 'getDate', 'getDay', 'getHours', 'getMinutes', 'getSeconds', 'getMilliseconds', 'getYear', 'getTimezoneOffset', 'toString', 'toDateString', 'toTimeString', 'toLocaleString', 'toLocaleDateString', 'toLocaleTimeString', 'toISOString', 'toUTCString', 'toJSON']) put(ms + m, () => d[m]());
    for (const [m, ...a] of [['setHours', 2, 30], ['setHours', 0], ['setMinutes', 75, 3], ['setDate', 31], ['setMonth', 2, 31], ['setFullYear', 2024, 9, 27], ['setSeconds', 5, 6], ['setMilliseconds', 7], ['setYear', 99]]) put(ms + m + a, () => { const x = new Date(ms); return x[m](...a) + '|' + x.getTime() });
    put(ms + 'intl', () => new Intl.DateTimeFormat('en', {dateStyle: 'full', timeStyle: 'long'}).format(d)); put(ms + 'own', () => d.toLocaleString('en', {timeZone: 'Asia/Tokyo'}));
    put(ms + 'temporal', () => Temporal.Instant.fromEpochMilliseconds(ms).toLocaleString('en')) }
  for (let h = 0; h < 5; h++) for (const [y, m, d] of [[2024, 2, 31], [2024, 9, 27], [2024, 3, 7], [2024, 9, 6], [2025, 2, 9], [2025, 10, 2]]) put('new' + [y, m, d, h], () => new Date(y, m, d, h, 30).getTime());
  for (const s of ['2024-03-31', '2024-03-31T02:30', '2024-10-27T02:30:15.123', '2024-07-01T10:00Z', '2024-07-01T10:00+03:00', 'Jul 1 2024 10:00', '7/1/2024', '01-02-2024', '1 July 2024 10:00 GMT', 'Mon, 01 Jul 2024 10:00:00 GMT+0300 (x)', '2024-07-01 10:00', '2024', '2024-07', 'July 4, 2024 5:00 PM', 'Jul 1 2024 10:00 EST', 'ерунда']) { put('p' + s, () => Date.parse(s)); put('n' + s, () => new Date(s).getTime()) }
  put('nan', () => { const x = new Date(NaN); return [x.getHours(), x.toString(), x.setHours(1), x.setFullYear(2020), x.getTimezoneOffset()] });
  put('sub', () => { class D extends Date { z() { return this.getHours() } } const d = new D(2024, 0, 1, 5); return [d.z(), d instanceof D, d instanceof Date, d.getTime()] });
  put('prim', () => `${new Date(0)}` + (new Date(0) + 1) + (new Date(5) - 1)); put('call', () => typeof Date() + Date().replace(/^.*GMT/, '')); put('bad', () => Date.prototype.getHours.call({})); put('nullopt', () => new Date(0).toLocaleString('en', null));
  put('zone', () => Intl.DateTimeFormat().resolvedOptions().timeZone); put('tzid', () => Temporal.Now.timeZoneId()); put('now', () => Temporal.Now.zonedDateTimeISO().timeZoneId + Temporal.Now.plainDateTimeISO().hour);
  put('ctor', () => [new Date().constructor === Date, Date.prototype.constructor === Date, Date.length, Date.name, Intl.DateTimeFormat.prototype.constructor === Intl.DateTimeFormat, Date.UTC(2020, 1), Math.abs(Date.now() - new Date()) < 50]);
  put('native', () => [Date, Date.prototype.getHours, Date.prototype.toString, Date.parse, Intl.DateTimeFormat].every(f => /\[native code\]/.test(Function.prototype.toString.call(f))));
  put('modified', () => document.lastModified.slice(0, 13)); put('leftovers', () => Object.getOwnPropertyNames(window).filter(n => /vless/i.test(n)).length);
  return out })()"""

profile = tempfile.mkdtemp()
# Некоторые сборки Chromium закрывают WebRTC и сторонние cookie сами. Начинаем с обычных настроек Chrome.
(Path(profile) / "Default").mkdir()
(Path(profile) / "Default/Preferences").write_text(json.dumps({"webrtc": {"ip_handling_policy": "default"}, "profile": {"cookie_controls_mode": 0}}))
proc = None
try:
    proc, new_tab, worker = launch(sys.argv[1], profile, f"MAP *.test 127.0.0.1:{PORT}", "ru")
    background = worker()
    background.js("ask = async () => ({ ok: true, ms: 84 })")
    time.sleep(1)
    page, popup, sample = new_tab(), new_tab(), new_tab()
    popup.go(POPUP)

    def guard(**v):
        return popup.js(f"chrome.runtime.sendMessage({{cmd: 'setGuard', values: {json.dumps(v)}}}).then(r => r.error ? JSON.stringify(r.error) : 'ok')")
    allow = lambda site, on: popup.js(f"chrome.runtime.sendMessage({{cmd: 'allowSite', site: '{site}', allow: {str(on).lower()}}})")

    # --- WebRTC ---
    CLOSED = "proxy_only" if FIREFOX else "disable_non_proxied_udp"
    policy = "chrome.privacy.network.webRTCIPHandlingPolicy.get({}).then(x => x.value)"
    ICE = """new Promise(r => { const p = new RTCPeerConnection(), c = []; p.createDataChannel('x'); p.onicecandidate = e => e.candidate ? e.candidate.candidate && c.push(e.candidate.candidate) : r(c.length); p.createOffer().then(o => p.setLocalDescription(o)); setTimeout(() => r(c.length), 3000) })"""
    page.go("http://news.test/")
    before = page.js(ICE)
    answer = guard(webrtc=True)
    page.go("http://news.test/")
    after = page.js(ICE)
    check("WebRTC закрывается", answer == "ok" and popup.js(policy) == CLOSED and before > 0 and after == 0, [answer, before, after])
    background.js("disconnect()")
    check("выключение VPN не открывает WebRTC", popup.js(policy) == CLOSED)
    guard(webrtc=False)
    popup.js("chrome.storage.local.set({enabled: true})"); background.js("applyWebRtc()")
    with_vpn = popup.js(policy); background.js("disconnect()")
    check("с VPN закрыт и без переключателя, после VPN открыт", [with_vpn, popup.js(policy)] == [CLOSED, "default"], with_vpn)
    check("WebRTC возвращается", popup.js(policy) == "default")

    # --- Ссылки ---
    def opened(url):
        page.go("about:blank", 0.2); seen.clear(); page.go(url, 0.5)
        return page.js("location.href"), [p for _, p, _ in seen if "favicon" not in p]
    dirty = "http://news.test/a?utm_source=x&id=5&fbclid=y&q=%D0%B0+b#part"
    check("без защиты метки остаются", "utm_source" in opened(dirty)[0])
    answer = guard(links=True)
    url, asked = opened(dirty)
    check("метки убраны до запроса", answer == "ok" and url == "http://news.test/a?id=5&q=%D0%B0+b#part" and asked == ["/a?id=5&q=%D0%B0+b"], [answer, url, asked])
    check("обычные ссылки не тронуты", opened("http://news.test/b?a=1&utm=2")[1] == ["/b?a=1&utm=2"] and opened("http://news.test/?gclid=1")[1] == ["/"], seen)
    allow("news.test", True)
    check("исключение действует на ссылки", "utm_source" in opened(dirty)[0])
    allow("news.test", False); guard(links=False)

    # --- Сторонние cookie. *.localhost: там браузер принимает Secure без https. ---
    def third_party(top="a.localhost"):
        page.go(f"http://{top}:{PORT}/", 0.4)
        page.js(f"new Promise(r => {{ const f = document.createElement('iframe'); f.onload = r; f.src = 'http://b.localhost:{PORT}/set'; document.body.append(f) }})")
        seen.clear()
        page.js(f"fetch('http://b.localhost:{PORT}/read', {{credentials: 'include', mode: 'no-cors'}}).then(() => 1)")
        return seen[-1][2]
    check("без защиты сторонние cookie ходят", third_party() == "k=1")
    answer = guard(cookies=True)
    check("сторонние cookie закрыты", answer == "ok" and third_party() == "", [answer, seen])
    if FIREFOX: page.go(f"http://b.localhost:{PORT}/set", 0.4)  # cookie из чужой страницы он и так хранит отдельно
    seen.clear(); page.go(f"http://b.localhost:{PORT}/own", 0.4)
    check("свои cookie сайта работают", seen[0][2] == "k=1", seen)
    if not FIREFOX:  # у него эта настройка одна на все сайты
        allow("a.localhost", True)
        check("исключение действует на cookie", third_party() == "k=1" and third_party("c.localhost") == "", seen)
        allow("a.localhost", False)
        check("исключение для cookie снято", third_party() == "")
    guard(cookies=False)
    check("сторонние cookie возвращаются", third_party() == "k=1")

    # --- Часовой пояс ---
    zones = background.js("vlessZones")
    wrong = background.js("Object.entries(vlessZones).filter(([c, z]) => { try { new Intl.DateTimeFormat('en', {timeZone: z}); return !new Intl.DisplayNames('en', {type: 'region'}).of(c) } catch { return true } }).map(String)")
    check("все пояса знакомы браузеру", not wrong and len(zones) < 256, wrong or len(zones))
    page.call("Emulation.setTimezoneOverride", timezoneId="America/New_York")  # «настоящий» пояс пользователя
    def server(country, **more):
        values = {"servers": [{"id": "1", "link": "vless://x", "country": country, "checked": 1}], "selected": "1", "enabled": True, "mode": "all", "sites": "", **more}
        popup.js(f"chrome.storage.local.set({json.dumps(values)})"); time.sleep(0.3)
    server("NL")
    page.go("http://news.test/", 0.4)
    check("пояс не меняется без переключателя", page.js(DATES)["zone"] == "America/New_York")
    check("защита пояса включается", (answer := guard(timezone=True)) == "ok", answer)
    allow("plain.test", True)  # эталонная вкладка без подмены
    for country in ("NL", "IN", "AU", "BR", "US"):
        server(country)
        page.go("http://news.test/", 0.4); got = page.js(DATES)
        sample.call("Emulation.setTimezoneOverride", timezoneId=zones[country])
        sample.go("about:blank", 0.2); sample.go("http://plain.test/", 0.4)
        want = sample.js(DATES)
        # Для 1938 года название пояса у браузера своё, сравниваем без него.
        plain = lambda k, v: re.sub(r" \(.*\)", "", v) if k.startswith("-1000000000000") else v
        diff = {k: (got[k], want[k]) for k in want if k != "modified" and plain(k, got[k]) != plain(k, want[k])}
        check(f"{zones[country]}: как в настоящем поясе", not diff and len(want) > 400, list(diff.items())[:6] or f"сверено {len(want)}")
    # Дату изменения страницы браузер берёт из системы, эмуляция пояса её не меняет: проверяем в настоящем поясе.
    server("IN"); page.call("Emulation.setTimezoneOverride", timezoneId=""); page.go("http://news.test/", 0.4)
    check("дата изменения страницы тоже в новом поясе", page.js("Math.abs(new Date(document.lastModified) - Date.now()) < 60000 && document.lastModified.slice(11, 16) === new Date(Date.parse(document.lastModified)).toLocaleTimeString('en-GB', {timeZone: 'Asia/Kolkata'}).slice(0, 5)"))
    page.call("Emulation.setTimezoneOverride", timezoneId="America/New_York")
    allow("plain.test", False)
    server("NL", mode="list", sites="listed.test")
    zone = lambda host: (page.go(f"http://{host}/", 0.4), page.js("Intl.DateTimeFormat().resolvedOptions().timeZone + new Date(0).getHours()"))[1]
    check("«Только эти сайты»: пояс меняется только на них", [zone("listed.test"), zone("news.test")] == ["Europe/Amsterdam1", "America/New_York19"])
    inside = "new Promise(r => { const w = new Worker(URL.createObjectURL(new Blob(['postMessage(Intl.DateTimeFormat().resolvedOptions().timeZone + new Date(0).getHours() + new Date(0).getTimezoneOffset())']))); w.onmessage = e => r(e.data); w.onerror = e => r(e.message) })"
    page.go("http://listed.test/", 0.4)
    check("пояс меняется и в фоновых потоках", (got := page.js(inside)) == "Europe/Amsterdam1-60", got)
    server("NL", mode="except", direct="news.test 192.0.2.7 [2001:db8::1]")
    check("«Все, кроме этих»: на исключениях пояс настоящий", [zone("sub.news.test"), zone("other.test")] == ["America/New_York19", "Europe/Amsterdam1"])
    server("NL"); allow("news.test", True)
    check("исключение действует на пояс", zone("news.test").startswith("America") and zone("other.test").startswith("Europe"))
    server("NL", enabled=False)
    check("без VPN пояс настоящий", zone("other.test").startswith("America"))
    server(None)
    check("страна неизвестна: пояс настоящий", zone("other.test").startswith("America"))
finally:
    if proc:
        proc.kill(); proc.wait()
    time.sleep(0.5)
    shutil.rmtree(profile, ignore_errors=True)
sys.exit(bool(failed))
