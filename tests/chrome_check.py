"""Блокировка в настоящем Chromium: python tests/chrome_check.py путь/к/chrome [папка для снимков]

Временный профиль, все сайты подменены локальным сервером; в интернет идёт
только загрузка списков с raw.githubusercontent.com. Нужен именно Chromium:
Google Chrome не загружает расширения из командной строки.
"""
import http.server, json, shutil, sys, tempfile, threading, time, urllib.request
from pathlib import Path

from chromium import FIREFOX, POPUP, check, failed, launch

SHOTS = Path(sys.argv[2]) if len(sys.argv) > 2 else None
seen = []


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        host = self.headers["Host"].split(":")[0]
        seen.append(host + self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain" if self.path == "/list" else "text/html")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.path == "/list":
            self.wfile.write(b"# test\n0.0.0.0 own-list.test\n||adguard.test^\nlocalhost\n<bad>\n")
        elif self.path.startswith("/page"):
            port = "".join(self.headers["Host"].partition(":")[1:])  # Chromium его прячет, в Firefox он виден
            self.wfile.write("".join(f"<img src='http://{h}{port}/i'>" for h in
                             ("ok.test", "sub." + AD, "own-list.test")).encode())

    def log_message(self, *a): pass


def fetch_domain(name):
    text = urllib.request.urlopen("https://raw.githubusercontent.com/hagezi/dns-blocklists/main/wildcard/"
                                  + name, timeout=40).read().decode()
    return [l for l in text.splitlines() if l and l[0] != "#"]


ads, danger = set(fetch_domain("multi-onlydomains.txt")), fetch_domain("tif.mini-onlydomains.txt")
AD = "doubleclick.net" if "doubleclick.net" in ads else sorted(ads)[1000]
BAD = next(d for d in danger[5000:] if d not in ads and d.isascii() and d.count(".") == 1)
web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=web.serve_forever, daemon=True).start()
profile = tempfile.mkdtemp()
RULES_DNS = ", ".join(f"MAP {h} 127.0.0.1:{web.server_port}" for h in ("*.test", AD, "*." + AD, BAD))


def loaded(tab):
    seen.clear()
    tab.go("http://news.test/page")
    return [h in "".join(seen) for h in ("ok.test/i", AD + "/i", "own-list.test/i")]


RULES = "chrome.declarativeNetRequest.getDynamicRules().then(r => r.reduce((n, x) => n + (x.action.type === 'block' ? x.condition.requestDomains.length : 0), 0))"
if FIREFOX: RULES = "chrome.storage.local.get().then(s => Object.keys(s).filter(k => k.startsWith('domains_')).reduce((n, k) => n + s[k].split('\\n').length, 0))"
IDLE = "new Promise(r => { const t = setInterval(() => { if (!document.getElementById('ads').disabled) { clearInterval(t); r() } }, 50) })"
proc = None
try:
    proc, new_tab, worker = launch(sys.argv[1], profile, RULES_DNS, "ru")
    # Установленное в системе приложение в этой проверке не нужно.
    background = worker()
    background.js("ask = async () => ({ ok: true, ms: 84, country: 'NL' })")
    time.sleep(1)
    page, popup = new_tab(), new_tab()
    popup.call("Page.enable")
    popup.call("Page.addScriptToEvaluateOnNewDocument",
               source="if (chrome.tabs) { chrome.tabs.query = async () => [{ id: 1, url: 'http://www.news.test/' }]; chrome.tabs.reload = () => {} }")
    popup.go(POPUP)
    shown = "['vpn', 'block', 'settings'].filter(n => document.getElementById('panel-' + n).offsetHeight > 0).join()"
    check("сначала открыта вкладка VPN", popup.js(shown) == "vpn")
    check("язык как у браузера", popup.js("lang") == "ru" and popup.js("document.getElementById('title').textContent") == "Выключено")
    check("в обоих языках одни и те же тексты", popup.js(
        "JSON.stringify(Object.keys(MESSAGES.ru)) === JSON.stringify(Object.keys(MESSAGES.en))"))
    check("настройки: только значок", popup.js("document.getElementById('tab-settings').textContent.trim() + '|' + document.getElementById('tab-settings').getAttribute('aria-label')") == "|Настройки")
    click = lambda i: popup.js(f"document.getElementById('{i}').click()")
    text = lambda i: popup.js(f"document.getElementById('{i}').textContent")
    click("tab-block")
    check("открылась вкладка «Блокировка»", popup.js(shown) == "block")
    popup.go(POPUP)
    check("вкладка запомнилась", popup.js(shown) == "block")
    check("без блокировки всё грузится", loaded(page) == [True] * 3)

    for name, size in (("ads", len(ads)), ("danger", len(danger))):
        begin = time.time()
        popup.js(f"document.getElementById('{name}').click(); {IDLE}")
        check(f"переключатель {name} включён", popup.js(f"document.getElementById('{name}').checked"))
        info = popup.js(f"chrome.storage.local.get('blocker').then(s => s.blocker.info.{name})")
        check(f"список {name}", not info.get("error") and info.get("count", 0) > size * 0.98,
              f"{info}, было {size}, {time.time() - begin:.1f} с")
    TODAY = "new Promise(r => setTimeout(r, 1800)).then(() => chrome.storage.local.get('stats')).then(s => Object.values(s.stats ?? {}).at(-1) ?? {})"
    popup.js("chrome.runtime.sendMessage({cmd: 'setStats', stats: {}})")
    check("реклама заблокирована, остальное нет", loaded(page) == [True, False, True])
    stat = popup.js(TODAY)
    check("блокировка посчитана один раз", stat == {"ads": 1, "hosts": {".".join(AD.split(".")[-2:]): 1}}, stat)
    check("переход на рекламный домен разрешён", page.go(f"http://{AD}/x") == "")
    check("переход на опасный сайт закрыт", "BLOCKED" in page.go(f"http://{BAD}/x"), BAD)
    stat = popup.js(TODAY)
    check("опасный сайт посчитан отдельно", stat.get("danger", 0) >= 1 and stat["hosts"].get(BAD) == stat["danger"], stat)
    check("число в окне совпадает", text("stat-number") == str(stat["ads"] + stat["danger"]), text("stat-number"))
    click("reset-stats"); time.sleep(0.3)
    gone = popup.js("chrome.storage.local.get('stats').then(s => Object.keys(s.stats).length)")
    click("undo"); time.sleep(0.3)
    check("сброс и отмена", gone == 0 and popup.js(TODAY) == stat, gone)
    time.sleep(0.8); popup.shot(SHOTS, "block-on.png")

    check("исключение для открытого сайта предложено", text("allow-site") == "news.test")
    popup.js("document.getElementById('allow').click(); " + IDLE)
    before = popup.js(TODAY)
    check("исключение для сайта", loaded(page) == [True] * 3)
    check("разрешённое не считается", popup.js(TODAY) == before)
    popup.js("document.getElementById('allow').click(); " + IDLE)
    check("исключение снято", loaded(page)[1] is False)

    send = "chrome.runtime.sendMessage({cmd: 'setList', name: 'custom', value: '%s'})"
    popup.js(send % "http://lists.test/list")
    count = popup.js("chrome.storage.local.get('blocker').then(s => s.blocker.info.custom.count)")
    check("свой список", count == 2 and loaded(page) == [True, False, False], f"доменов {count}")
    popup.js("const c = document.getElementById('custom'); c.value = 'http://x'; c.dispatchEvent(new Event('input')); document.getElementById('custom-save').click()")
    check("ссылка без https отклонена", "https" in text("custom-info"))
    popup.js(send % "https://raw.githubusercontent.com/hagezi/dns-blocklists/main/no-such-file")
    check("ошибка списка видна", "404" in text("custom-info"))
    popup.shot(SHOTS, "block-error.png")
    popup.js(send % "")

    before = popup.js(RULES)
    try: popup.call("Browser.close")
    except Exception: pass
    proc.wait(15)
    proc, new_tab, worker = launch(sys.argv[1], profile, RULES_DNS, "en-US")
    # Установленное в системе приложение в этой проверке не нужно.
    background = worker()
    background.js("ask = async () => ({ ok: true, ms: 84, country: 'NL' })")
    time.sleep(1)
    page, popup = new_tab(), new_tab()
    popup.go(POPUP)
    check("английский браузер: окно на английском", popup.js("lang") == "en" and popup.js("document.getElementById('title').textContent") == "Off")
    check("правила пережили перезапуск", popup.js(RULES) == before and loaded(page)[1] is False, f"{before} доменов")
    popup.js(f"document.getElementById('ads').click(); {IDLE}")
    popup.js(f"document.getElementById('danger').click(); {IDLE}")
    check("выключение убирает правила", popup.js(RULES) == 0 and loaded(page) == [True] * 3)
finally:
    if proc:
        proc.kill(); proc.wait()
    time.sleep(0.5)
    shutil.rmtree(profile, ignore_errors=True)
sys.exit(bool(failed))
