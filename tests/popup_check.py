"""Внешний вид окна во всех состояниях: python tests/popup_check.py путь/к/chromium [папка для снимков]

Оба языка и обе темы. Проверяет, что ничего не обрезано, не вылезает и не наезжает.
"""
import json, shutil, sys, tempfile, time
from pathlib import Path

from chromium import POPUP, check, failed, launch
from helper import show

SHOTS = Path(sys.argv[2]) if len(sys.argv) > 2 else None
SERVER = "vless://11111111-2222-3333-4444-555555555555@{0}.example.com:443?security=reality#{1}"
profile = tempfile.mkdtemp()
proc = None
try:
    proc, new_tab, worker = launch(sys.argv[1], profile, "MAP * 127.0.0.1:9", "ru")
    worker().js("ask = async () => ({ ok: true, ms: 84, country: 'NL' })")
    time.sleep(1)
    popup = new_tab()
    popup.call("Page.enable")
    popup.call("Emulation.setFocusEmulationEnabled", enabled=True)
    popup.call("Page.addScriptToEvaluateOnNewDocument",
               source="if (chrome.tabs) chrome.tabs.query = async () => [{ id: 1, url: 'http://www.news.test/' }]")
    popup.go(POPUP)
    # Всё, что не прокручивается, должно целиком помещаться в окно и не наезжать на соседей.
    LAYOUT = """(() => { const bad = [], shown = e => e.offsetHeight && !e.closest('svg') && !e.closest('#toast');
        const own = (e) => { for (let p = e.parentElement; p; p = p.parentElement) if (/auto/.test(getComputedStyle(p).overflowY)) return false; return true };
        for (const e of document.querySelectorAll('body *')) { if (!shown(e) || e.matches('.flood, #rain') || getComputedStyle(e.closest('.heading') ?? e).clipPath !== 'none') continue;
          const r = e.getBoundingClientRect(), name = e.id || e.className || e.tagName;
          if (own(e) && (r.left < 0 || r.top < 0 || r.right > 420.5 || r.bottom > 600.5)) bad.push(name + ' за краем');
          if (e.matches('button, h1, h2, small, .ping') && e.scrollWidth > e.clientWidth + 1 && !e.matches('#found small')) bad.push(name + ' не влезает: ' + e.textContent.trim());
          const kids = [...e.children].filter(k => shown(k) && getComputedStyle(k).position === 'static').map(k => k.getBoundingClientRect());
          if (getComputedStyle(e).display === 'flex') kids.slice(1).forEach((k, i) => { if (k.top < kids[i].bottom - 1 && k.left < kids[i].right - 1) bad.push(name + ': наезжают') }) }
        // Фон при наведении не должен прилипать к буквам: у строк без отступов его быть не может.
        const lit = [...document.styleSheets].flatMap(s => [...s.cssRules]).filter(r => r.selectorText?.includes(':hover') && (r.style.background || r.style.backgroundColor)).map(r => r.selectorText.replaceAll(':hover', ''));
        for (const e of lit.length ? document.querySelectorAll(lit.join()) : []) { if (!shown(e)) continue;
          const words = document.createTreeWalker(e, NodeFilter.SHOW_TEXT), range = document.createRange();
          while (words.nextNode()) { if (!words.currentNode.data.trim()) continue; range.selectNodeContents(words.currentNode); const r = range.getBoundingClientRect();
            if (r.width && r.left - e.getBoundingClientRect().left < 8) { bad.push((e.id || e.className) + ': фон при наведении впритык к тексту'); break } } }
        const s = document.scrollingElement; if (s.scrollHeight > 600 || s.scrollWidth > 420) bad.push('окно прокручивается'); return bad.join('; ') })()"""
    layout = {}
    def snap(name):
        time.sleep(0.25)
        for theme in ("dark", "light"):
            popup.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": theme}, {"name": "prefers-reduced-motion", "value": "reduce"}])
            popup.shot(SHOTS, f"{name}{'-dark' if theme == 'dark' else ''}.png")
        if problem := popup.js(LAYOUT):
            layout[name] = problem
        popup.js("document.documentElement.dataset.theme = 'terminal'")
        popup.shot(SHOTS, f"{name}-terminal.png")
        if problem := popup.js(LAYOUT):
            layout[name + "-terminal"] = problem
        popup.js("document.documentElement.dataset.theme = ''")
    def status(state, message="null", on=True):
        popup.js(f"chrome.storage.local.set({{enabled: {str(on).lower()}}}).then(() => chrome.storage.session.set({{status: {{state: '{state}', message: {message}}}}}))")
    click = lambda i: popup.js(f"document.getElementById('{i}').click()")
    text = lambda i: popup.js(f"document.getElementById('{i}').textContent")

    # Окно и приложение разбирают ссылки отдельно, ответы должны совпадать.
    def host_view(link):
        s = show(link)
        if "error" in s:
            return None
        to = s["config"]["outbounds"][0]["settings"]
        return [s["name"], f"[{to['address']}]:{to['port']}" if ":" in to["address"] else f"{to['address']}:{to['port']}"]
    U = "11111111-2222-3333-4444-555555555555"
    SAMPLES = [f"vless://{U}@H.example:443?type=ws&path=/@x?y#a@b%20c", f"vless://{U}@[2001:db8::1]:1", f"vless://{U}@h", "vless://h:1", f"vless://{U}@h:70000", f"VLESS://{U}@h:1#%zz",
               "trojan://p@h:443", "trojan://a@b@h:443/?x=1#n", "trojan://h:443", "ss://YWVzLTI1Ni1nY206cA@h:1/?a=b", "ss://YWVzLTI1Ni1nY206cEBoOjE=#n", "ss://zzz", "hy2://p@h", "hysteria2://u:p@h:443,2000-3000/?a#n",
               "hysteria2://p@h:x", "socks5://h", "socks://dTpw@h:1", "socks5://u:p@h:1081/", "http://h:80", "http://h", "https://u:p@h:443/", "https://h:443/sub", "https://sub.example/a?b#c", "socks4://h:1", "ерунда", "vless://", "http://:1", "socks5://h:0"]
    window = popup.js(f"{json.dumps(SAMPLES)}.map(parseLink).map(x => x && [x.name, x.address])")
    differ = [(l, w, host_view(l)) for l, w in zip(SAMPLES, window) if w != host_view(l)]
    check("окно и приложение понимают ссылки одинаково", not differ, differ)
    split = popup.js(r"splitLinks('vless://a@b:1#Мой канал https://t.me/x\nhttp://h:1\r\n\n socks5://h trojan://p@h:1#n n')")
    check("несколько ссылок в тексте", split == ["vless://a@b:1#Мой канал https://t.me/x", "http://h:1", "socks5://h", "trojan://p@h:1#n n"], split)

    snap("vpn-empty")
    click("toggle")
    check("без серверов кнопка ведёт к добавлению", popup.js("document.body.dataset.view") == "add")
    popup.js("document.querySelector('#panel-add .back').click()")
    rows = [("NL", "Основной", 84), ("DE", "Frankfurt", 61), ("US", "New York Reality длинное название", 172), ("FI", "Helsinki", None),
            ("SE", "Stockholm", 70), ("PL", "Warsaw", 58), ("FR", "Paris", 66), ("GB", "London", 1079)]
    servers = [{"id": str(i), "link": SERVER.format(c.lower(), n), "country": c, "ms": ms, "checked": 1,
                "error": None if ms else {"key": "no_answer", "args": {"error": "timed out"}}} for i, (c, n, ms) in enumerate(rows)]
    servers[1]["link"] = servers[1]["link"].replace("security=reality", "security=reality&type=grpc")
    for i, link in {3: "https://u:p@fi.example.com:443#Helsinki", 4: "socks5://u:p@se.example.com:1080#Stockholm", 5: "ss://YWVzLTI1Ni1nY206cA@pl.example.com:8388#Warsaw",
                    6: "trojan://p@fr.example.com:443?type=ws#Paris", 7: "hy2://p@gb.example.com#London"}.items():
        servers[i]["link"] = link
    servers.append({"id": "8", "link": "bypass://tls", "ms": 24, "checked": 1})
    popup.js(f"chrome.storage.local.set({{servers: {json.dumps(servers)}, selected: '0'}})")
    STATES = (("off", "null", False), ("busy", "null", True), ("on", "{key: 'answered', args: {ms: 84}}", True),
              ("error", "{key: 'no_answer', args: {error: 'timed out'}}", True))
    for lang in ("ru", "en"):
        popup.js(f"document.querySelector('input[value={lang}]').click()")
        for state, message, on in STATES:
            status(state, message, on)
            snap(f"vpn-{state}-{lang}")
        popup.js("document.querySelector('#list > .scroll').scrollTop = 9999"); snap(f"vpn-types-{lang}")
        popup.js("document.querySelector('#list > .scroll').scrollTop = 0")
        check(f"{lang}: сообщение об ошибке", {"ru": "не отвечает", "en": "isn't responding"}[lang] in text("detail"))
        status("on", "{key: 'answered_insecure', args: {ms: 84}}")
        snap(f"vpn-insecure-{lang}")
        popup.js("chrome.storage.local.set({selected: '8'})"); status("on", "{key: 'answered_bypass', args: {ms: 24}}")
        popup.js("document.querySelector('#list > .scroll').scrollTop = 9999"); snap(f"vpn-bypass-{lang}")
        popup.js("chrome.storage.local.set({selected: '0'}); document.querySelector('#list > .scroll').scrollTop = 0")
        status("error", "{key: 'core_failed', args: {detail: 'x '.repeat(300)}}")
        popup.js("document.getElementById('update').hidden = false")
        snap(f"vpn-worst-{lang}")
        popup.js("document.getElementById('update').hidden = true")
        status("off", "null", False)
        click("edit"); snap(f"vpn-edit-{lang}"); click("edit")
        click("open-sites"); popup.js("document.querySelector('input[value=list]').click()"); snap(f"sites-{lang}")
        popup.js("document.querySelector('input[value=except]').click()"); snap(f"except-empty-{lang}")
        popup.js("document.getElementById('sites').value = 'gosuslugi.ru'; document.getElementById('sites').dispatchEvent(new Event('input')); document.getElementById('add-current').click()")
        time.sleep(0.2)
        added = popup.js("[document.getElementById('sites').value, document.getElementById('add-current').hidden]")
        popup.js("document.querySelector('input[value=list]').click()"); time.sleep(0.2)
        other = popup.js("document.getElementById('sites').value")
        popup.js("document.querySelector('input[value=except]').click()"); time.sleep(0.2)
        check(f"{lang}: открытый сайт добавляется, списки раздельные", added == ["gosuslugi.ru\nnews.test", True] and other == "" and popup.js("document.getElementById('sites').value") == added[0], [added, other])
        snap(f"except-{lang}"); click("save-sites"); time.sleep(0.3); snap(f"vpn-except-{lang}")
        check(f"{lang}: исключения видны в строке", {"ru": "Все, кроме 2 сайтов", "en": "All except 2 sites"}[lang] == text("mode-label"), text("mode-label"))
        popup.js("chrome.storage.local.remove(['mode', 'sites', 'direct'])")
        click("add"); snap(f"add-empty-{lang}")
        check(f"{lang}: обход уже в списке, второй раз не предлагаем", popup.js("document.getElementById('bypass-box').hidden"))
        popup.js("document.querySelector('#panel-add .back').click(); chrome.storage.local.get('servers').then(s => chrome.storage.local.set({servers: s.servers.slice(0, 7)}))")
        time.sleep(0.2); click("add"); snap(f"add-bypass-{lang}")
        popup.js(f"chrome.storage.local.set({{servers: {json.dumps(servers)}}})")
        links = SERVER.format("nl", "Амстердам") + "\\n" + SERVER.format("se", "Stockholm 2") + "\\n" + servers[2]["link"]
        popup.js(f"document.getElementById('link').value = '{links}'; document.getElementById('link').dispatchEvent(new Event('input'))")
        snap(f"add-{lang}")
        check(f"{lang}: распознаны две новые ссылки", "2" in text("save-link") and popup.js("document.querySelectorAll('#found li').length") == 3, text("save-link"))
        mixed = "\\n".join(s["link"].replace(".example.com", ".example.net") for s in servers[3:])
        popup.js(f"document.getElementById('link').value = '{mixed}'; document.getElementById('link').dispatchEvent(new Event('input'))")
        snap(f"add-mixed-{lang}")
        check(f"{lang}: распознаны все протоколы", popup.js("document.querySelectorAll('#found li:not(.known)').length") == 5)
        popup.js("document.getElementById('link').value = 'https://sub.example/abc'; document.getElementById('link').dispatchEvent(new Event('input'))")
        snap(f"add-page-{lang}")
        check(f"{lang}: адрес подписки объяснён", {"ru": "подписки", "en": "subscription"}[lang] in text("link-error"))
        popup.js("document.getElementById('link').value = 'ерунда'; document.getElementById('link').dispatchEvent(new Event('input'))")
        snap(f"add-wrong-{lang}")
        check(f"{lang}: ошибка в ссылке объяснена", "vless://" in text("link-error") and popup.js("document.getElementById('save-link').disabled && document.getElementById('link').value === 'ерунда'"))
        popup.js("document.getElementById('link').value = ''; document.querySelector('#panel-add .back').click()")
        popup.js("toast('x', {undo: () => {}}); document.getElementById('toast-text').textContent = t('removed', {name: 'New York Reality длинное название сервера'})")
        snap(f"toast-{lang}"); popup.js("document.getElementById('toast').hidden = true")
        click("tab-settings"); snap(f"settings-{lang}")
        popup.js("document.querySelector('#panel-settings .scroll').scrollTop = 9999"); snap(f"settings-bottom-{lang}")
        popup.js("document.querySelector('#panel-settings .scroll').scrollTop = 0")
        click("tab-block"); snap(f"block-off-{lang}")
        popup.js("chrome.storage.local.set({blocker: {ads: true, danger: true, custom: 'https://lists.example/a.txt', allowed: [], info: {ads: {count: 195851}, danger: {count: 130602, error: {key: 'http_error', args: {status: 503}}}, custom: {error: {key: 'list_empty'}}}}})")
        snap(f"block-empty-{lang}")
        popup.js("""(() => { const stats = {}, n = [640, 912, 388, 1204, 1530, 2210, 1284];
            for (const [i, d] of weekDays({}).entries()) { const k = `${d.date.getFullYear()}-${String(d.date.getMonth() + 1).padStart(2, '0')}-${String(d.date.getDate()).padStart(2, '0')}`;
              stats[k] = {ads: n[i] - 9, danger: 9, hosts: {'doubleclick.net': n[i] >> 1, 'googlesyndication.com': n[i] >> 2, 'yandex.ru': n[i] >> 3, 'criteo.com': n[i] >> 4, ['a-very-long-tracking-host-name-that-never-ends.example']: 7, 'sixth.example': 1}}; }
            return chrome.storage.local.set({stats}) })()""")
        snap(f"block-stats-{lang}")
        check(f"{lang}: числа статистики", [text("stat-number"), text("stat-week")] == [popup.js("(1284).toLocaleString(lang)"), popup.js("(8168).toLocaleString(lang)")]
              and popup.js("document.querySelectorAll('#top-list li').length") == 5, text("stat-number"))
        popup.js("document.querySelectorAll('#bars button')[5].focus()")
        check(f"{lang}: столбик показывает свой день", text("stat-number") == popup.js("(2210).toLocaleString(lang)"), text("stat-label"))
        popup.js("document.activeElement.blur(); document.querySelector('#panel-block .page').scrollTop = 9999")
        snap(f"block-bottom-{lang}")
        click("tab-security"); snap(f"security-off-{lang}")
        popup.js("chrome.storage.local.get('stats').then(({stats}) => { return chrome.storage.local.set({stats, guard: {ports: true, webrtc: true, links: true, timezone: true, canvas: true, gpu: true}}) })")
        snap(f"security-{lang}")
        before = popup.js("[...document.querySelectorAll('#panel-security input')].map(x => x.checked).join()")
        opened = popup.js("[...document.querySelectorAll('.what')].map(b => { b.click(); const open = [...document.querySelectorAll('.about')].filter(p => !p.hidden); return open.length == 1 && b.closest('.switch').nextElementSibling == open[0] && open[0].textContent.length > 60 && b.offsetTop - b.previousElementSibling.offsetTop < 8 })")
        time.sleep(0.3)
        check(f"{lang}: «Что это?» раскрывает описание и не трогает переключатели", opened == [True] * 11 and before == popup.js("[...document.querySelectorAll('#panel-security input')].map(x => x.checked).join()"), opened)
        opened = popup.js("(() => { const was = chrome.tabs.create; let url; chrome.tabs.create = (tab) => { url = tab.url }; document.getElementById('check-browser').click(); chrome.tabs.create = was; return url })()")
        check(f"{lang}: «Проверить браузер» открывает страницу на своём языке", opened == "https://0xdeadca7.github.io/VLESS-VPN/" + ("check.ru.html" if lang == "ru" else "check.html"))
        check(f"{lang}: нажатие на строку включает защиту", popup.js("[...document.querySelectorAll('#panel-security .switch')].every(row => row.control === row.querySelector('input'))"))
        popup.js("document.querySelectorAll('.what')[2].click()"); snap(f"security-about-{lang}")
        popup.js("document.querySelectorAll('.what')[2].click()")
        popup.js("document.querySelector('#panel-security .scroll').scrollTop = 9999"); snap(f"security-bottom-{lang}")
        check(f"{lang}: «Проверить браузер» закреплена внизу и не прокручивается", popup.js("(() => { const r = document.getElementById('check-browser').getBoundingClientRect(); return document.querySelector('#panel-security .scroll').scrollTop > 0 && r.left == 0 && r.width == innerWidth && Math.abs(r.bottom - innerHeight) < 1 })()"))
        popup.js("document.querySelector('#panel-security .open-allowed').click()"); snap(f"allowed-empty-{lang}")
        popup.js("chrome.storage.local.get('blocker').then(({blocker}) => chrome.storage.local.set({blocker: {...blocker, allowed: ['bank.example', 'shop.example', 'a-very-long-subdomain-name.of-some-company.example.org', 'd.example', 'e.example', 'f.example', 'g.example', 'h.example']}}))")
        popup.js("document.getElementById('allowed-input').value = 'http://'; document.querySelector('#allowed-form button').click()"); snap(f"allowed-{lang}")
        popup.js("document.querySelector('#panel-allowed .back').click()")
        check(f"{lang}: «Назад» ведёт на прежнюю вкладку", popup.js("document.body.dataset.view") == "security")
        popup.js("chrome.storage.local.remove('guard')"); click("tab-block")
        popup.js("document.querySelector('#panel-block .page').scrollTop = 0")
        popup.js("chrome.storage.local.remove(['blocker', 'stats'])")
        if lang == "en":
            left = popup.js("""[...document.querySelectorAll('body *')].flatMap(e => [e.children.length ? '' : e.textContent,
                e.placeholder || '', e.getAttribute('aria-label') || '']).filter(s => /[а-я]/i.test(s) && !/Русский|длинное|Основной/.test(s)).join('|')""")
            check("на английском не осталось русского", left == "", left)
        click("tab-vpn")
    check("ничего не обрезано и не наезжает", not layout, layout)
    check("переключатель и список доступны с клавиатуры", popup.js("[...document.querySelectorAll('button, input, textarea')].every(e => e.labels?.length || e.textContent.trim() || e.getAttribute('aria-label') || e.id === 'custom-save' || e.id === 'undo')"))
finally:
    if proc:
        proc.kill(); proc.wait()
    time.sleep(0.5)
    shutil.rmtree(profile, ignore_errors=True)
sys.exit(bool(failed))
