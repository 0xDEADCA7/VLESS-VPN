"""Firefox вместе с установленным приложением: python tests/firefox_linux.py VLESS-VPN.AppImage путь/к/firefox

Ставит AppImage во временную домашнюю папку и включает обход без сервера кнопкой в окне. Ничего не подменяется:
Firefox сам находит и запускает приложение. Только для Linux.
"""
import os, subprocess, sys, tempfile, time
from pathlib import Path

from chromium import check, failed
from firefox import POPUP, launch

image, firefox = str(Path(sys.argv[1]).resolve()), sys.argv[2]
home = tempfile.mkdtemp()
env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_") and k not in ("DISPLAY", "WAYLAND_DISPLAY")} | {"HOME": home}
subprocess.run([image], env=env, check=True, stdout=subprocess.DEVNULL, timeout=100)
IDLE = 30000  # столько же, сколько обычно: потом Firefox усыпляет фоновую страницу
proc = None


def wait(tab, code, seconds=40):
    end = time.time() + seconds
    while time.time() < end and not (seen := tab.js(code)):
        time.sleep(0.2)
    return seen


try:
    proc, new_tab, _ = launch(firefox, Path(home) / "profile", "", "ru", env=env,
                              prefs={"extensions.background.idle.timeout": IDLE, "network.dns.forceResolve": ""})
    page, popup = new_tab(), new_tab()
    popup.go(POPUP)
    popup.js("document.getElementById('add').click(); document.getElementById('bypass-add').click()")
    wait(popup, "document.querySelectorAll('#servers li').length === 1 && !document.getElementById('check').disabled")
    popup.js("document.querySelector('#servers input').click()")
    time.sleep(0.5)
    popup.js("document.getElementById('toggle').click()")
    check("приложение найдено, VPN включился", wait(popup, "document.body.classList.contains('on')"), popup.js("document.getElementById('detail').textContent"))
    cores = lambda: subprocess.run(["pgrep", "-f", home + "/.*xray"], stdout=subprocess.PIPE, text=True).stdout.split()
    first = cores()
    page.go("https://example.com/", 3)
    check("сайт открывается", wait(page, "document.title === 'Example Domain'", 15), page.js("document.title"))
    popup.go("about:blank")
    time.sleep(IDLE / 1000 + 15)
    check("без окна VPN не засыпает", first and cores() == first, [first, cores()])
    page.go("https://example.org/", 3)
    check("сайты открываются и потом", wait(page, "document.title === 'Example Domain'", 15), page.js("document.title"))
    popup.go(POPUP)
    popup.js("document.getElementById('toggle').click()")
    wait(popup, "document.body.classList.contains('off')")
    time.sleep(2)
    check("после выключения Xray закрыт", not cores(), cores())
finally:
    if proc: proc.kill()
sys.exit(bool(failed))
