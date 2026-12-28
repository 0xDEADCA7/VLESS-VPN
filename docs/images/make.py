"""Обложка, схема и снимки окна для README: python docs/images/make.py путь/к/chromium

Английские ложатся рядом с этим файлом, русские в папку ru. Серверы и числа на снимках вымышленные.
"""
import base64, json, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from chromium import POPUP, launch

SERVERS = [("nl", "Amsterdam", 38), ("de", "Frankfurt", 44), ("fi", "Helsinki", 52), ("se", "Stockholm", 57)]
LINKS = {"nl": "vless://11111111-2222-3333-4444-555555555555@nl.example.com:443?security=reality#Amsterdam",
         "de": "trojan://p@de.example.com:443#Frankfurt", "fi": "hy2://p@fi.example.com:443#Helsinki",
         "se": "ss://YWVzLTI1Ni1nY206cA@se.example.com:8388#Stockholm"}
DATA = {
    "enabled": True, "selected": "nl",
    "servers": [{"id": c, "link": LINKS[c], "country": c.upper(), "ms": ms, "checked": 1, "error": None} for c, _, ms in SERVERS],
    "blocker": {"ads": True, "danger": True, "allowed": [], "info": {"ads": {"count": 195851}, "danger": {"count": 130602}}},
    "guard": dict.fromkeys(("ports", "miner", "webrtc", "links", "shorts", "loggers", "cookies", "timezone", "canvas", "gpu", "audio"), True),
}
STATS = """(() => { const stats = {}, n = [640, 912, 388, 1204, 1530, 2210, 1284];
    for (const [i, { date: d }] of weekDays({}).entries())
      stats[[d.getFullYear(), d.getMonth() + 1, d.getDate()].map((x) => String(x).padStart(2, "0")).join("-")] = { ads: n[i] - 9, danger: 9, hosts: {} };
    return chrome.storage.local.set({ stats }) })()"""
FONT_CSS = """<!doctype html><meta charset="utf-8"><style>
@font-face { font-family: G; font-weight: 400 600; src: url(FONTS/golos-latin.woff2); }
@font-face { font-family: G; font-weight: 400 600; src: url(FONTS/golos-cyrillic.woff2); unicode-range: U+0400-045F; }
@font-face { font-family: U; font-weight: 600; src: url(FONTS/unbounded-latin.woff2); }
"""
TEXTS = {
    "en": {"about": "VPN, ad blocking and tracking protection in a single browser extension", "computer": "Your computer", "commands": "commands", "launch": "launch",
           "proxy": "local proxy 127.0.0.1", "protocol": "VLESS, etc.", "extension": "Extension", "relay": "Command relay", "browser": "Browser", "server": "VPN server", "sites": "Sites"},
    "ru": {"about": "VPN, блокировка рекламы и защита от слежки в одном расширении для браузера", "computer": "Ваш компьютер", "commands": "команды", "launch": "запуск",
           "proxy": "локальный прокси 127.0.0.1", "protocol": "VLESS и др.", "extension": "Расширение", "relay": "Ретранслятор команд", "browser": "Браузер", "server": "VPN-сервер", "sites": "Сайты"},
}
BANNER = FONT_CSS + """* { box-sizing: border-box; margin: 0; }
body { position: relative; width: 1280px; height: 560px; overflow: hidden; background: #11141f; color: #f2f3f8; font: 24px/1.45 G; }
.ring { position: absolute; left: 902px; top: 280px; border: 1.5px solid #1f45ff; border-radius: 50%; transform: translate(-50%, -50%); }
.text { position: absolute; left: 64px; top: 50%; width: 480px; transform: translateY(-50%); }
.text img { width: 84px; height: 84px; }
h1 { margin: 26px 0 14px; font: 600 48px/1.1 U; letter-spacing: -.5px; white-space: nowrap; }
p { color: #a9afc2; }
.shot { position: absolute; width: 310px; border-radius: 20px; box-shadow: 0 24px 60px #0009; }
</style>
<div class="ring" style="width:520px;height:520px;opacity:.55"></div><div class="ring" style="width:760px;height:760px;opacity:.32"></div><div class="ring" style="width:1010px;height:1010px;opacity:.16"></div>
<img class="shot" src="SHOTS/security-dark.png" style="left:914px;top:88px"><img class="shot" src="SHOTS/vpn.png" style="left:580px;top:32px">
<div class="text"><img src="ICON"><h1>VLESS VPN</h1><p>ABOUT</p></div>"""

def scheme(dark, words):
    """Схема «Как это работает»: сверху управление, снизу трафик, номера совпадают с шагами в README."""
    ink, soft, line, field, paper = ("#f2f3f8", "#a9afc2", "#3a4054", "#171a24", "#0d1117") if dark else ("#14161f", "#5a6072", "#cfd4e2", "#f5f6fa", "#ffffff")
    blue = "#5b78ff" if dark else "#1f45ff"

    def node(x, y, w, title, sub="", h=92, main=False):
        fill, edge, one, two = ("#1f45ff", "#1f45ff", "#fff", "#dfe5ff") if main else (paper, line, ink, soft)
        middle = y + h / 2
        return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="{fill}" stroke="{edge}" stroke-width="2"/>'
                f'<text x="{x + w / 2}" y="{middle + (-4 if sub else 9)}" class="t" fill="{one}">{title}</text><text x="{x + w / 2}" y="{middle + 26}" class="s" fill="{two}">{sub}</text>')

    def step(n, x1, x2, y, text, color, at=None):
        at = at or (x1 + x2) / 2
        dash = "" if color == blue else 'stroke-dasharray="7 6"'
        tip = f'<path d="M{x2 - 13} {y - 7}l9 7-9 7" fill="none" stroke="{color}" stroke-width="3"/>'
        badge = f'<circle cx="{at}" cy="{y}" r="16" fill="{color}"/><text x="{at}" y="{y + 7}" class="n" fill="{paper if color == soft else "#fff"}">{n}</text>' if n else ""
        return f'<path d="M{x1} {y}H{x2 - 5}" stroke="{color}" stroke-width="3" {dash}/>{tip}{badge}<text x="{at}" y="{y - 28}" class="s" fill="{soft}">{text}</text>'

    return (FONT_CSS + f'''* {{ margin: 0; }} body {{ overflow: hidden; background: {paper}; }} svg {{ display: block; }}
text {{ font-family: G; text-anchor: middle; }} .t {{ font-size: 26px; font-weight: 600; }} .s {{ font-size: 21px; }} .n {{ font-size: 20px; font-weight: 600; }}</style>
<svg width="1384" height="376" viewBox="0 0 1384 376"><rect x="2" y="2" width="904" height="372" rx="28" fill="{field}"/>
<text x="34" y="44" class="s" fill="{soft}" style="text-anchor:start">{words["computer"]}</text>'''
            + step(1, 212, 336, 118, words["commands"], soft) + step(2, 640, 736, 118, words["launch"], soft)
            + step(3, 212, 736, 296, words["proxy"], blue) + step(4, 876, 1036, 296, words["protocol"], blue, 971) + step(0, 1208, 1256, 296, "", blue)
            + node(32, 72, 180, words["extension"]) + node(336, 72, 304, words["relay"]) + node(32, 250, 180, words["browser"])
            + node(736, 72, 140, "Xray", h=270, main=True) + node(1036, 250, 172, words["server"]) + node(1256, 250, 126, words["sites"]) + "</svg>")


proc, new_tab, worker = launch(sys.argv[1], tempfile.mkdtemp(), "MAP * 127.0.0.1:9", "ru")
try:
    worker().js("ask = async () => ({ ok: true, ms: 38, country: 'NL' })")
    time.sleep(1)
    page = new_tab()
    page.call("Page.enable")

    def save(path, width, height):
        page.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2, mobile=False)
        time.sleep(0.4)
        path.write_bytes(base64.b64decode(page.call("Page.captureScreenshot")["data"]))

    page.call("Page.addScriptToEvaluateOnNewDocument", source="if (chrome.tabs) chrome.tabs.query = async () => [{ id: 1, url: 'https://example.com/' }]")
    page.go(POPUP)
    page.js(f"chrome.storage.local.set({json.dumps(DATA)})")
    page.js(STATS)
    for lang, folder in (("en", HERE), ("ru", HERE / "ru")):
        page.go(POPUP)
        page.js(f"chrome.storage.local.set({{lang: '{lang}'}})")
        for theme, suffix in (("light", ""), ("dark", "-dark")):
            page.js(f"localStorage.theme = '{theme}'")
            page.go(POPUP)
            page.js("chrome.storage.session.set({status: {state: 'on', message: {key: 'answered', args: {ms: 38}}}})")
            page.js("document.head.append(Object.assign(document.createElement('style'), {textContent: '* { scrollbar-width: none !important } #incognito { display: none !important }'}))")
            for tab, name in (("vpn", "vpn"), ("block", "blocking"), ("security", "security")):
                page.js(f"document.getElementById('tab-{tab}').click()")
                time.sleep(0.8)  # заливка в шапке раскрывается не сразу
                save(folder / f"{name}{suffix}.png", 420, 600)
        words = TEXTS[lang]
        with tempfile.TemporaryDirectory() as temp:
            html = Path(temp) / "page.html"
            for name, source, width, height in (("banner", BANNER.replace("ABOUT", words["about"]), 1280, 560), ("scheme", scheme(False, words), 1384, 376), ("scheme-dark", scheme(True, words), 1384, 376)):
                html.write_text(source.replace("FONTS", (ROOT / "extension/fonts").as_uri()).replace("SHOTS", folder.as_uri()).replace("ICON", (ROOT / "extension/icon.png").as_uri()), "utf-8")
                page.go(html.as_uri())
                save(folder / (name + ".png"), width, height)
finally:
    proc.kill()
