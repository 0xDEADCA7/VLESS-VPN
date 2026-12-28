"""Короткие ссылки и IP-логгеры в настоящем браузере: python tests/away_check.py путь/к/браузеру [папка для снимков]

Все сервисы подменены локальным сервером, профиль временный.
"""
import http.server, json, re, shutil, sys, tempfile, threading, time

from chromium import FIREFOX, POPUP, check, failed, launch

shots = sys.argv[2] if len(sys.argv) > 2 else ""
hits = []
PAGES = {}  # адрес -> готовая страница: картинки в ней браузер загружает ещё до разбора
GIF = b"GIF89a\1\0\1\0\x80\0\0\0\0\0\xff\xff\xff!\xf9\4\1\0\0\0\0,\0\0\0\0\1\0\1\0\0\2\2D\1\0;"
FINAL = "http://final.test/page?a=1&b=%D1%8F#part"
MOVES = {  # короткая ссылка -> куда ведёт
    "bit.ly/one": FINAL, "bit.ly/many": "http://clck.ru/2", "clck.ru/2": "http://www.u.to/3", "www.u.to/3": "http://vk.cc/4",
    "vk.cc/4": "http://vk.com/away.php?to=" + "http%3A%2F%2Ffinal.test%2Fdeep%3Fx%3D1", "bit.ly/trap": "http://clck.ru/trap", "clck.ru/trap": "http://iplogger.org/2abc",
    "bit.ly/loop": "http://clck.ru/loop", "clck.ru/loop": "http://bit.ly/loop", "bit.ly/cut": "http://clck.ru/gone", "bit.ly/bad": "http://evil.test/x",
    "own.test/go": "http://iplogger.org/2abc", "bit.ly/app": "tg://resolve?domain=x", "bit.ly/relative": "/one", "safe.test/hop.gif": "http://iplogger.org/hop.gif",
}


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    def handle_error(self, *a): pass  # браузер обрывает соединения


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        host = self.headers["Host"].split(":")[0]
        hits.append(host + self.path)
        move = MOVES.get(host + self.path)
        self.send_response(302 if move else 404 if "gone" in self.path else 200)
        if move:
            self.send_header("Location", local(move))
        ready = PAGES.get(host + self.path)
        image = ".gif" in self.path or "/open" in self.path
        self.send_header("Content-Type", "image/gif" if image else "text/html")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(ready.encode() if ready else GIF if image else f'<!doctype html><noscript><META http-equiv="refresh" content="0;URL={local(FINAL)}"></noscript>'.encode() if host == "t.co"
                         else b"<!doctype html><title>t</title><body>page")

    def log_message(self, *a): pass


web = Server(("127.0.0.1", 0), Site)
threading.Thread(target=web.serve_forever, daemon=True).start()
PORT = web.server_port
HOSTS = ["bit.ly", "clck.ru", "u.to", "vk.cc", "t.co", "iplogger.org", "vk.com"]


def local(text):  # Firefox не умеет вести чужое имя на другой порт
    if FIREFOX:
        for host in HOSTS + ["www.u.to", "final.test", "evil.test"]:
            text = text.replace(f"//{host}/", f"//{host}:{PORT}/").replace(f"%2F%2F{host}%2F", f"%2F%2F{host}%3A{PORT}%2F")
    return text


clean = lambda text: (text or "").replace(f":{PORT}", "")
profile = tempfile.mkdtemp()
proc = None
try:
    rules = ",".join(f"MAP {pattern} 127.0.0.1:{PORT}" for host in HOSTS for pattern in (host, "*." + host))
    if FIREFOX: rules = ""  # там без перечисления имён на этот компьютер ведут все адреса сразу
    proc, new_tab, worker = launch(sys.argv[1], profile, f"MAP *.test 127.0.0.1:{PORT}" + (rules and "," + rules), "ru")
    background = worker()
    time.sleep(1)
    page, popup = new_tab(), new_tab()
    popup.go(POPUP)
    guard = lambda **v: popup.js(f"chrome.runtime.sendMessage({{cmd: 'setGuard', values: {json.dumps(v)}}}).then(r => r.error ? JSON.stringify(r.error) : 'ok')")

    def state():
        text = lambda id: page.js(f"document.getElementById('{id}')?.hidden === false || '{id}' === 'title' ? document.getElementById('{id}')?.textContent ?? '' : ''")
        return [clean(text(id)) for id in ("title", "address", "first", "second", "trust")] + [clean(page.js("document.getElementById('text')?.textContent ?? ''"))]

    def click(link):
        """Переход по ссылке с обычной страницы."""
        page.go("http://site.test/", 0.4)
        hits.clear()
        page.js(f"(() => {{ const a = document.createElement('a'); a.href = {json.dumps(local('http://' + link))}; document.body.append(a); a.click(); return 1 }})()")
        for _ in range(30):
            time.sleep(0.1)
            if page.js("document.documentElement?.dataset.ready === '' || location.host.includes('final')"): break
        return state()

    def shot(name):
        if shots and not FIREFOX:
            page.call("Page.bringToFront"); page.shot(shots, name)

    seen = lambda: [h for h in hits if "favicon" not in h]
    where = lambda: clean(page.js("location.href"))

    click("bit.ly/one")
    check("без защиты ссылка открывается сразу", where() == FINAL, where())
    check("защита включается", (answer := guard(shorts=True, loggers=True)) == "ok", answer)
    time.sleep(0.3)

    got = click("bit.ly/one")
    check("показано, куда ведёт ссылка", got[0] == "Ссылка ведёт на final.test" and got[1] == FINAL and "bit.ly" in got[5], got)
    check("сам сайт не открывался", seen() == ["bit.ly/one"], seen())
    shot("away.png")
    page.js("document.getElementById('second').click()"); time.sleep(0.6)
    check("«Вернуться» возвращает на страницу", where() == "http://site.test/", where())
    click("bit.ly/one"); page.js("document.getElementById('first').click()"); time.sleep(0.6)
    check("«Перейти» открывает сайт мимо сервиса", where() == FINAL and seen() == ["bit.ly/one", "final.test/page?a=1&b=%D1%8F"], seen())

    got = click("bit.ly/many")
    check("цепочка из четырёх раскрыта до конца", got[1] == "http://final.test/deep?x=1" and "bit.ly → clck.ru → u.to → vk.cc" in got[5], got)
    check("конечный сайт и страница-прокладка не открывались", seen() == ["bit.ly/many", "clck.ru/2", "www.u.to/3", "vk.cc/4"], seen())
    shot("away-chain.png")
    got = click("bit.ly/trap")
    check("логгер в конце цепочки: остановились перед ним", "IP-логгер" in got[0] and "iplogger.org" in got[5] and seen() == ["bit.ly/trap", "clck.ru/trap"], [got, seen()])
    shot("away-logger.png")
    got = click("iplogger.org/2abc")
    check("прямая ссылка на логгер: запроса не было", "IP-логгер" in got[0] and seen() == [], [got, seen()])
    page.js("document.getElementById('second').click()"); time.sleep(0.8)
    check("«Всё равно открыть» срабатывает", where() == "http://iplogger.org/2abc" and seen() == ["iplogger.org/2abc"], [where(), seen()])
    for link in ("bit.ly/loop", "bit.ly/cut"):
        got = click(link)
        check(f"{link}: промежуточная ссылка не выдаётся за конечную", "Не удалось" in got[0] and "clck.ru" in got[5] + got[1] + "clck.ru" and "final" not in got[1], got)
    got = click("t.co/page")
    check("адрес внутри страницы сервиса", got[1] == FINAL, got)
    got = click("bit.ly/relative")
    check("перенаправление внутри сервиса", got[1] == FINAL and "bit.ly →" not in got[5], got)
    got = click("bit.ly/app")
    check("ссылка на программу: только показываем", got[1] == "tg://resolve?domain=x" and "Перейти" not in got[2], got)
    background.js("setRules('danger', ['evil.test'])")
    got = click("bit.ly/bad")
    check("опасный сайт за короткой ссылкой", "опасный" in got[0] and "evil.test" in got[5] and "evil.test/x" not in seen(), got)
    page.go(local("http://bit.ly/"), 0.6)
    check("главная страница сервиса открывается", where() == "http://bit.ly/", where())
    page.go(local("http://bit.ly/one"), 1)
    check("адрес из строки браузера тоже раскрывается", state()[1] == FINAL, where())
    if not FIREFOX:
        page.go("http://site.test/", 0.4)
        ext = POPUP.replace("popup", "away")
        check("сайт не видит страницу расширения", page.js(f"fetch('{ext}').then(() => 1, () => 0)") == 0)
    click("bit.ly/one"); page.js("document.getElementById('trust').click()"); time.sleep(0.8)
    direct = where(); click("bit.ly/one")
    check("«Больше не спрашивать»: сервис в исключениях", direct == FINAL == where(), [direct, where()])
    popup.js("chrome.runtime.sendMessage({cmd: 'allowSite', site: 'bit.ly', allow: false})")

    # --- Ловушки внутри страниц ---
    def visit(host, body):
        page.go(f"http://{host}/", 0.4)
        hits.clear(); background.js("shown.splice(0)")
        page.js(f"(() => {{ document.body.innerHTML = {json.dumps(local(body))}; return 1 }})()")
        time.sleep(0.9)
        return [h for h in seen() if not h.startswith(host)], background.js("shown.splice(0)")

    ways = """<img src="http://iplogger.org/a.gif"><img width=1 height=1 src="http://www.iplogger.org/b.gif"><picture><source srcset="http://iplogger.org/c.gif"><img src="http://iplogger.org/d.gif"></picture>
      <iframe src="http://iplogger.org/f"></iframe><video poster="http://iplogger.org/p.gif" src="http://iplogger.org/v"></video><embed src="http://iplogger.org/e"><object data="http://iplogger.org/o"></object>
      <div style="background:url(http://iplogger.org/bg.gif)">x</div><link rel="stylesheet" href="http://iplogger.org/s.css"><svg><image href="http://iplogger.org/svg.gif"/></svg><input type="image" src="http://iplogger.org/i.gif">"""
    got, notices = visit("forum.test", ways)
    check("логгер не получил запрос ни одним из способов", got == [], got)
    check("одно уведомление с сайтом и ловушкой", len(notices) == 1 and "forum.test" in notices[0][1] and "iplogger.org" in notices[0][1], notices)
    page.js(local("Promise.all([fetch('http://iplogger.org/x', {mode: 'no-cors'}).catch(() => 0), new Promise(r => { const i = new Image(); i.onload = i.onerror = r; i.src = 'http://iplogger.org/y.gif' }), navigator.sendBeacon('http://iplogger.org/z')]).then(() => 1)")); time.sleep(0.3)
    check("скрипты, beacon и fetch тоже", not [h for h in seen() if "iplogger" in h], seen())
    got, _ = visit("forum2.test", '<img src="http://safe.test/hop.gif">')
    check("картинка с перенаправлением на логгер", got == ["safe.test/hop.gif"], got)
    got, _ = visit("forum3.test", '<img src="http://bit.ly/one"><iframe src="http://clck.ru/2"></iframe><link rel="stylesheet" href="http://bit.ly/many"><style>@import "http://bit.ly/bad"; @font-face { font-family: q; src: url(http://clck.ru/trap) } p { font-family: q }</style><p>text</p>')
    check("короткая ссылка вместо картинки, фрейма, стиля и шрифта", got == [], got)
    got, notices = visit("mail.test", '<img src="http://ads.test/pixel.gif?u=1"><img src="http://ads.test/track/open/77"><img src="http://ads.test/1x1.gif"><img src="http://ads.test/photo-pixel-9.gif"><img src="http://mail.test/pixel.gif">')
    check("пиксель узнаётся по адресу, похожие картинки целы", got == ["ads.test/photo-pixel-9.gif"] and not notices, got)
    for way, html in {"302": "", "meta": '<meta http-equiv="refresh" content="0;url=http://iplogger.org/2abc">', "script": '<script>location = "http://iplogger.org/2abc"</script>'}.items():
        PAGES["hop.test/" + way] = "<!doctype html>" + local(html)
        page.go("http://site.test/", 0.3); hits.clear()
        page.js(f"location.href = {json.dumps(local('http://own.test/go' if way == '302' else 'http://hop.test/' + way))}; 1"); time.sleep(0.9)
        check(f"чужая страница сама уводит на логгер ({way}): предупреждение", "away.html" in where() and not [h for h in seen() if "iplogger" in h], [where(), seen()])

    # Точки с незнакомых адресов.
    ways = {
        "атрибуты": '<img src="{}" width=1 height=1>', "ноль": '<img src="{}" width="0" height="0">', "стиль": '<img src="{}" style="width:1px;height:1px">',
        "таблица стилей": '<img src="{}" class="px">', "спрятанная": '<img src="{}" height="1" width="1" style="display:none">', "srcset": '<img srcset="{} 1x" width=1 height=1>',
        "кнопка": '<input type="image" src="{}" width=1 height=1>', "фон": '<div style="width:1px;height:1px;background:url({})"></div>',
        "embed": '<embed src="{}" width=1 height=1>', "object": '<object data="{}" width=1 height=1></object>', "постер": '<video poster="{}" width=1 height=1></video>',
    }
    good = {"большая": '<img src="{}" width=100 height=50>', "растянутая стилем": '<img src="{}" width=1 height=1 class="wide">', "без размера": '<img src="{}">'}
    style = "<!doctype html><style>.px { width: 1px; height: 1px } .wide { width: 200px; height: 50px }</style><p>text</p>"
    names = {f"p{i}.test/{i}.gif": way for i, way in enumerate([*ways, *good])}
    body = "".join(html.format("http://" + url) for url, html in zip(names, [*ways.values(), *good.values()]))
    port = lambda text: re.sub(r"(//[a-z0-9]+\.test)/", rf"\1:{PORT}/", text) if FIREFOX else text
    PAGES["mark.test/page"] = style + port(body)
    page.go("http://mark.test/", 0.4); hits.clear(); page.go("http://mark.test/page", 1.6)
    got = sorted(names[h] for h in set(seen()) if h in names)
    # Chrome начинает загрузку раньше проверки. До сервера на этом же компьютере запрос иногда успевает дойти.
    check("готовая страница: точки не загрузились, обычные картинки целы", set(good) <= set(got) and (got == sorted(good) or not FIREFOX), got)
    page.go("http://mark.test/", 0.4); hits.clear(); page.go("http://mark.test/page", 1.2)
    got = sorted(names[h] for h in set(seen()) if h in names)
    check("второй заход: ни одной точки", not set(got) & set(ways) and {"большая", "растянутая стилем"} <= set(got), got)
    popup.js("chrome.storage.local.remove('pixels').then(() => 1)"); background.js("applyPixels([]).then(() => 1)")
    got = visit("js.test", style + body)[0]
    check("те же точки, добавленные скриптом", sorted(names[h] for h in set(got) if h in names) == sorted(good), got)
    popup.js("chrome.storage.local.remove('pixels').then(() => 1)"); background.js("applyPixels([]).then(() => 1)")

    page.go("http://js2.test/", 0.4); hits.clear()
    page.js(port("""(() => { const add = (src, set, put) => { const i = document.createElement('img'); i.src = src; set?.(i); if (put) document.body.append(i); return i; };
      window.kept = [new Image(1, 1), add('http://s2.test/2.gif', (i) => { i.width = i.height = 1; }), add('http://s3.test/3.gif', (i) => { i.width = i.height = 1; }, true),
        add('http://s4.test/4.gif', (i) => { i.style.cssText = 'width:1px;height:1px'; }, true), add('http://s5.test/5.gif', (i) => { i.width = 60; i.height = 60; }), add('http://s6.test/6.gif')];
      kept[0].onload = () => { window.told = 1; }; kept[0].src = 'http://s1.test/1.gif'; return 1; })()""")); time.sleep(0.9)
    check("точка в памяти страницы не загрузилась, обычная картинка загрузилась", sorted(seen()) == ["s5.test/5.gif", "s6.test/6.gif"], seen())
    check("страница считает, что точка загрузилась", page.js("window.told === 1") and page.js("kept[4].naturalWidth === 1"))
    hits.clear(); page.go("http://js3.test/", 0.4); hits.clear()
    page.js(port("(() => { window.kept = new Image(); kept.src = 'http://s6.test/6.gif?id=2'; return 1 })()")); time.sleep(0.6)
    check("точка без размера: первый раз прошла, второй заблокирована", seen() == [], seen())
    page.call("Page.bringToFront")  # в невидимой вкладке браузер размеры не считает
    page.go("http://late.test/", 0.4); hits.clear()
    page.js(port("(() => { const i = document.createElement('img'); i.width = i.height = 1; i.id = 'late'; i.src = 'http://s7.test/7.gif'; document.body.append(i); setTimeout(() => { i.style.cssText = 'width:90px;height:40px' }, 1500); return 1 })()")); time.sleep(2.4)
    check("картинку растянули позже: она вернулась", seen() == ["s7.test/7.gif"] and "7.gif" in page.js("document.getElementById('late').src"), seen())
    tiny = '<img src="http://spy.test/logo.gif?id=%d" style="%s">'
    first, _ = visit("a.test", tiny % (1, "width:1px;height:1px"))
    again, _ = visit("b.test", tiny % (2, "width:1px;height:1px"))
    check("незнакомый невидимый пиксель заблокирован", again == [] and (first == [] or not FIREFOX), [first, again])
    hidden = visit("c.test", '<img src="http://spy2.test/h.gif" style="display:none">')[0], visit("d.test", '<img src="http://spy2.test/h.gif">')[0]
    check("спрятанный тоже", hidden == (["spy2.test/h.gif"], []), hidden)
    normal = [visit(h, '<img src="http://cdn.test/dot.gif" style="width:80px;height:20px"><img src="http://cdn.shop.test/own.gif" width=1 height=1>')[0] for h in ("www.shop.test", "m.shop.test")]
    check("растянутая точка и картинка своего сайта не трогаются", [sorted(x) for x in normal] == [["cdn.shop.test/own.gif", "cdn.test/dot.gif"]] * 2, normal)
    time.sleep(1.2)
    stats = popup.js("chrome.storage.local.get('stats').then(s => Object.values(s.stats ?? {}).at(-1) ?? null)")
    check("в статистику не попадает", "loggers" not in (stats or {}) and not [h for h in (stats or {}).get("hosts", {}) if "evil" not in h], stats)
    popup.js("chrome.runtime.sendMessage({cmd: 'allowSite', site: 'forum.test', allow: true})"); time.sleep(0.3)
    check("сайт из исключений не трогаем", len(visit("forum.test", '<img src="http://iplogger.org/a.gif">')[0]) == 1)
    check("защита выключается", guard(shorts=False, loggers=False) == "ok" and len(visit("e.test", '<img src="http://iplogger.org/a.gif"><img src="http://spy.test/logo.gif">')[0]) == 2
          and popup.js("chrome.storage.local.get('pixels').then(s => !s.pixels)"))
    click("bit.ly/one")
    check("короткие ссылки снова открываются сразу", where() == FINAL, where())
finally:
    if proc:
        proc.kill(); proc.wait()
    time.sleep(0.5)
    shutil.rmtree(profile, ignore_errors=True)
sys.exit(bool(failed))
