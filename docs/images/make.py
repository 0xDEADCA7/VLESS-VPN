"""Обложка, схема и снимки окна для README: python docs/images/make.py путь/к/chromium

Серверы и числа на снимках вымышленные.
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
    "lang": "ru", "enabled": True, "selected": "nl",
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
<div class="text"><img src="ICON"><h1>VLESS VPN</h1><p>VPN, блокировка рекламы и защита от слежки в одном расширении для браузера</p></div>"""

def scheme(dark):
    """Схема «Как это работает»."""
    ink, soft, line, field, paper = ("#f2f3f8", "#a9afc2", "#3a4054", "#171a24", "#0d1117") if dark else ("#14161f", "#5a6072", "#cfd4e2", "#f5f6fa", "#ffffff")
    blue = "#6f8aff" if dark else "#1f45ff"
    def node(x, y, w, title, sub, main=False):
        return (f'<rect x="{x}" y="{y}" width="{w}" height="88" rx="18" fill="{"#1f45ff" if main else paper}" stroke="{"#1f45ff" if main else line}" stroke-width="2"/>'
                f'<text x="{x + w / 2}" y="{y + (40 if sub else 52)}" class="t" fill="{"#fff" if main else ink}">{title}</text><text x="{x + w / 2}" y="{y + 66}" class="s" fill="{"#dfe5ff" if main else soft}">{sub}</text>')
    def arrow(path, color, width=2.5):
        return f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{width}" marker-end="url(#{"b" if color == blue else "g"})"/>'
    def label(x, y, text, anchor="middle"):
        return f'<text x="{x}" y="{y}" class="s" fill="{soft}" style="text-anchor:{anchor}">{text}</text>'
    head = lambda i, c: f'<marker id="{i}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="12" markerHeight="12" markerUnits="userSpaceOnUse" orient="auto"><path d="M1 1l7 4-7 4" fill="none" stroke="{c}" stroke-width="2"/></marker>'
    return (FONT_CSS + f'''* {{ margin: 0; }} body {{ overflow: hidden; background: {paper}; }} svg {{ display: block; }} text {{ font-family: G; text-anchor: middle; }} .t {{ font-size: 25px; font-weight: 600; }} .s {{ font-size: 19px; }}</style>
<svg width="1280" height="372" viewBox="0 0 1280 372"><defs>{head("b", blue)}{head("g", soft)}</defs>
<rect x="2" y="2" width="776" height="368" rx="28" fill="{field}"/>{label(34, 44, "Ваш компьютер", "start")}'''
        + arrow("M256 118H520", blue, 3.5) + label(388, 102, "трафик, вход по паролю") + arrow("M744 118H894", blue, 3.5) + label(838, 102, "шифруется") + arrow("M1080 118H1126", blue, 3.5)
        + arrow("M144 162V296H270", soft) + label(160, 236, "команды", "start") + arrow("M490 296H632V168", soft) + label(616, 236, "запускает", "end")
        + node(32, 74, 224, "Браузер", "с расширением") + node(526, 74, 218, "Xray", "только локально", True) + node(276, 252, 214, "Приложение", "на Rust")
        + node(900, 74, 180, "Ваш сервер", "") + node(1132, 74, 146, "Сайты", "") + "</svg>")


proc, new_tab, worker = launch(sys.argv[1], tempfile.mkdtemp(), "MAP * 127.0.0.1:9", "ru")
try:
    worker().js("ask = async () => ({ ok: true, ms: 38, country: 'NL' })")
    time.sleep(1)
    page = new_tab()
    page.call("Page.enable")

    def save(name, width, height):
        page.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2, mobile=False)
        time.sleep(0.4)
        (HERE / name).write_bytes(base64.b64decode(page.call("Page.captureScreenshot")["data"]))

    script = page.call("Page.addScriptToEvaluateOnNewDocument", source="if (chrome.tabs) chrome.tabs.query = async () => [{ id: 1, url: 'https://example.com/' }]")
    page.go(POPUP)
    page.js(f"chrome.storage.local.set({json.dumps(DATA)})")
    page.js(STATS)
    for theme, suffix in (("light", ""), ("dark", "-dark")):
        page.js(f"localStorage.theme = '{theme}'")
        page.go(POPUP)
        page.js("chrome.storage.session.set({status: {state: 'on', message: {key: 'answered', args: {ms: 38}}}})")
        page.js("document.head.append(Object.assign(document.createElement('style'), {textContent: '* { scrollbar-width: none !important } #incognito { display: none !important }'}))")
        for tab, name in (("vpn", "vpn"), ("block", "blocking"), ("security", "security")):
            page.js(f"document.getElementById('tab-{tab}').click()")
            time.sleep(0.8)  # заливка в шапке раскрывается не сразу
            save(f"{name}{suffix}.png", 420, 600)
    with tempfile.TemporaryDirectory() as folder:
        html = Path(folder) / "page.html"
        for name, source, height in (("banner", BANNER, 560), ("scheme", scheme(False), 372), ("scheme-dark", scheme(True), 372)):
            html.write_text(source.replace("FONTS", (ROOT / "extension/fonts").as_uri()).replace("SHOTS", HERE.as_uri()).replace("ICON", (ROOT / "extension/icon.png").as_uri()), "utf-8")
            page.go(html.as_uri())
            save(name + ".png", 1280, height)
finally:
    proc.kill()
