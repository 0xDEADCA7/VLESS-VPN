"""Файлы обновили, а расширение не перезагрузили: python tests/update_check.py путь/к/chromium

Окно браузер читает с диска уже новое, а фоновый процесс остаётся прежним.
"""
import json, shutil, sys, tempfile, time
from pathlib import Path

from chromium import FIREFOX, POPUP, ROOT, check, failed, launch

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
    proc, new_tab, worker = launch(sys.argv[1], work / "profile", "MAP * 127.0.0.1:9", "ru", None if FIREFOX else ext)
    worker()
    if FIREFOX:  # он ставит расширение одним файлом, «новое окно со старым фоном» невозможно
        worker().js("ask = async () => ({ ok: true, ms: 84, country: 'NL' })")
        popup = new_tab()
        popup.go(POPUP)
    else:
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
    if not failed:
        popup.js(PASTE)
        time.sleep(0.7)
        # Новая версия на GitHub: приложение её скачало, пользователь ставит одной кнопкой.
        bar = "[document.getElementById('update').hidden, document.getElementById('update-text').textContent, document.getElementById('apply-update').textContent]"
        fake = """(() => { globalThis.asked = []; globalThis.fetch = async () => ({ ok: true, status: 200, json: async () => ({ tag_name: TAG }) });
            ask = async (m) => { asked.push(m); return REPLY; }; chrome.notifications.create = async (...a) => { asked.push(['notice', a[1].message]); }; })()"""
        def release(tag, reply):
            worker().js(fake.replace("TAG", json.dumps(tag)).replace("REPLY", json.dumps(reply)))
            popup.js("document.getElementById('check-updates').click()")
            time.sleep(0.8)
            return popup.js(bar), worker().js("asked"), popup.js("document.getElementById('toast-text').textContent")
        own = manifest["version"]
        seen = release("v" + own, {})
        check("версия та же: предложения нет", seen[0][0] and seen[1] == [] and seen[2] == "У вас последняя версия", seen)
        seen = release("v99.0.0", {"type": "error", "code": "raw", "detail": "bad command"})
        check("старое приложение: ссылка на загрузку", seen[0] == [False, "Вышла версия 99.0.0", "Скачать"] and seen[1][1][0] == "notice" and "99.0.0" in seen[1][1][1], seen)
        seen = release("v99.0.0", {"type": "downloaded"})
        check("новая версия скачана, второй раз не сообщаем", seen[0] == [False, "Версия 99.0.0 скачана", "Обновить"] and seen[1] == [{"cmd": "download", "version": "99.0.0"}], seen)
        if len(sys.argv) > 2:
            popup.shot(sys.argv[2], "update.png")
        worker().js("ask = async () => ({ type: 'error', code: 'update_failed', detail: 'x' })")
        popup.js("document.getElementById('apply-update').click()")
        time.sleep(0.5)
        check("не вышло: ошибка и кнопка снова доступна", popup.js("document.getElementById('toast-text').textContent") == "Не удалось обновить: x" and not popup.js("document.getElementById('apply-update').disabled"))
        worker().js("ask = async (m) => { asked.push(m); return { type: 'applied' }; }; globalThis.realReload = chrome.runtime.reload; chrome.runtime.reload = () => asked.push('reload')")
        popup.js("document.getElementById('apply-update').click()")
        time.sleep(0.8)
        check("обновление ставится и расширение перезапускается", worker().js("asked.slice(-2)") == [{"cmd": "apply", "version": "99.0.0"}, "reload"], worker().js("asked"))
        if FIREFOX:  # подписанное расширение лежит не в папке приложения, перезапуск его не обновит
            worker().js("chrome.management.getSelf = async () => ({ installType: 'normal' }); chrome.tabs.create = async (t) => asked.push(t.url); chrome.storage.local.set({release: {version: '99.0.0', ready: true}})")
            popup.go(POPUP, 0.8)
            popup.js("document.getElementById('apply-update').click()")
            time.sleep(0.8)
            check("подписанное расширение: страница загрузки", worker().js("asked.slice(-2)") == [{"cmd": "apply", "version": "99.0.0"}, "https://github.com/0xDEADCA7/VLESS-VPN/releases/latest"], worker().js("asked"))

        # --- Без нажатия ---
        def alone(want, **state):
            """Попытка поставить скачанную версию самому. want: что должно было произойти."""
            saved = {"release": {"version": "99.0.0", "ready": True}, "autoInstall": True, "enabled": False, "installed": "", **state}
            worker().js(f"""(async () => {{ asked = []; chrome.management.getSelf = async () => ({{ installType: 'development' }});
                ask = async (m) => {{ asked.push(m.cmd); return {{ type: 'applied' }}; }}; await chrome.storage.local.set({json.dumps(saved)}); await installSelf(); }})()""")
            seen = worker().js("asked")
            return seen == want or print("     ", seen)
        both = ["apply", "reload"]
        check("само: ставится, когда VPN выключен", alone(both))
        check("само: по умолчанию выключено", alone([], autoInstall=False) and worker().js("chrome.storage.local.remove('autoInstall').then(() => installSelf())") is False)
        check("само: не при включённом VPN", alone([], enabled=True))
        check("само: одна версия один раз", alone([], installed="99.0.0"))
        check("само: пока не скачано, ждём", alone([], release={"version": "99.0.0", "ready": False}))
        worker().js("chrome.storage.local.set({enabled: false, installed: '', autoInstall: true, release: {version: '99.0.0', ready: true}}).then(() => { asked = []; ask = async (m) => { asked.push(m.cmd); await chrome.storage.local.set({enabled: true}); return { type: 'applied' }; }; return installSelf(); })")
        check("само: VPN включили во время установки, перезапуска нет", worker().js("asked") == ["apply"])
        worker().js("chrome.storage.local.set({enabled: false, installed: ''}).then(() => { asked = []; ask = async (m) => { asked.push(m.cmd); return m.cmd === 'download' ? { type: 'downloaded' } : { type: 'applied' }; }; return findUpdate(); })")
        check("само: сразу после скачивания, без лишнего уведомления", worker().js("asked") == ["download", *both], worker().js("asked"))
        background = worker()  # каждое подключение заново подменяет уведомления, они попадают в shown
        background.js(f"shown.splice(0); chrome.storage.local.set({{installed: '{own}'}}).then(sayInstalled)")
        time.sleep(0.3)
        shown = background.js("shown.map(x => x[1]).concat(asked.filter(x => x[0] === 'notice').map(x => x[1]))")
        check("после установки одно сообщение", shown == [f"Установлена версия {own}."], shown)
        background.js("chrome.storage.local.remove(['autoInstall', 'installed', 'release'])")
        popup.go(POPUP, 0.8)
        popup.js("document.getElementById('auto-install').click()")
        time.sleep(0.2)
        check("переключатель в настройках", popup.js("chrome.storage.local.get('autoInstall').then(s => s.autoInstall)") is True)
        check("сервер добавлен", popup.js(ROWS) == 1 and popup.js("document.getElementById('link').value") == "")
        if not FIREFOX:
            # По-настоящему: в папке новые файлы, расширение перезапускает себя само.
            (ext / "manifest.json").write_text(json.dumps({**manifest, "version": "99.0.0"}), "utf-8")
            old = worker()
            old.js("chrome.runtime.reload = realReload; chrome.storage.local.set({release: {version: '99.0.0', ready: true}, notices: {update: false}})")
            old.js("ask = async () => ({ type: 'applied' }); setTimeout(installSelf, 100); 1")
            time.sleep(2.5)
            fresh = worker().js("chrome.runtime.getManifest().version")
            check("само: после перезапуска работает новая версия, серверы целы", fresh == "99.0.0" and worker().js("chrome.storage.local.get('servers').then(s => s.servers.length)") == 1, fresh)
finally:
    if proc:
        proc.kill(); proc.wait()
    time.sleep(0.5)
    shutil.rmtree(work, ignore_errors=True)
sys.exit(bool(failed))
