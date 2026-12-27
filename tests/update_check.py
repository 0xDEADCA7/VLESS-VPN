"""Файлы обновили, а расширение не перезагрузили: python tests/update_check.py путь/к/chromium

Окно браузер читает с диска уже новое, а фоновый процесс остаётся прежним.
"""
import json, shutil, sys, tempfile, time
from pathlib import Path

from chromium import POPUP, ROOT, check, failed, launch

LINK = "vless://11111111-2222-3333-4444-555555555555@nl.example.com:443?security=reality#Test"
PASTE = f"""(() => {{ const f = document.getElementById('link'); f.value = '{LINK}';
    f.dispatchEvent(new Event('input')); document.getElementById('save-link').click(); }})()"""
ROWS = "document.querySelectorAll('#servers li').length"

work = Path(tempfile.mkdtemp())
ext = work / "extension"
shutil.copytree(ROOT / "extension", ext)
manifest = json.loads((ext / "manifest.json").read_text("utf-8"))
(ext / "manifest.json").write_text(json.dumps({**manifest, "version": "0.0.1",
    # В прежних версиях этого разрешения не было.
    "permissions": [p for p in manifest["permissions"] if p not in ("declarativeNetRequestFeedback", "scripting", "contentSettings", "notifications")]}), "utf-8")
(ext / "background.js").write_text("chrome.runtime.onMessage.addListener(() => {});", "utf-8")
proc = None
try:
    proc, new_tab, worker = launch(sys.argv[1], work / "profile", "MAP * 127.0.0.1:9", "ru", ext)
    worker()
    # Как у пользователя: без режима разработчика Chromium отключит расширение при перезагрузке.
    settings = new_tab()
    settings.go("chrome://extensions")
    settings.js("chrome.developerPrivate.updateProfileConfiguration({inDeveloperMode: true})")
    shutil.copytree(ROOT / "extension", ext, dirs_exist_ok=True)  # «обновление»
    popup = new_tab()
    popup.go(POPUP)
    popup.js(PASTE)
    time.sleep(0.7)
    check("ссылка не пропала", popup.js("document.getElementById('link').value") == LINK)
    check("ошибка показана", not popup.js("document.getElementById('link-error').hidden"),
          popup.js("document.getElementById('link-error').textContent"))
    if not failed:
        check("предложено применить обновление", not popup.js("document.getElementById('update').hidden"))
        try: popup.js("document.getElementById('apply-update').click()")
        except Exception: pass  # вкладка закрывается вместе с расширением
        time.sleep(2)
        worker().js("ask = async () => ({ ok: true, ms: 84, country: 'NL' })")
        popup = new_tab()
        popup.go(POPUP)
        check("после применения предложения нет", popup.js("document.getElementById('update').hidden"))
        popup.js(PASTE)
        time.sleep(0.7)
        check("сервер добавлен", popup.js(ROWS) == 1 and popup.js("document.getElementById('link').value") == "")
finally:
    if proc:
        proc.kill(); proc.wait()
    time.sleep(0.5)
    shutil.rmtree(work, ignore_errors=True)
sys.exit(bool(failed))
