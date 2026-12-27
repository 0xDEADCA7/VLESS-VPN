"""AppImage: python3 tests/linux_check.py dist/VLESS-VPN-x86_64.AppImage

Ставит, проверяет и удаляет всё по-настоящему, но во временную домашнюю папку.
"""
import json, os, re, struct, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
image, failed = str(Path(sys.argv[1]).resolve()), []


def check(name, ok, seen=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": {seen}"), flush=True)
    if not ok:
        failed.append(name)


def mounted():
    return [line for line in Path("/proc/mounts").read_text().splitlines() if "/.mount_" in line]


with tempfile.TemporaryDirectory(prefix="vless тест ") as home:
    # Свой PATH: в нём нет настоящих браузеров, а вместо Chrome программа, которая записывает адрес страницы.
    tools = Path(home) / "bin"
    tools.mkdir()
    for folder in ("/usr/bin", "/bin"):
        for tool in Path(folder).iterdir():
            # tool.exists(): среди системных программ бывают ссылки в никуда.
            if tool.exists() and not re.search("chrom|edge|brave|firefox|xdg", tool.name) and not (tools / tool.name).exists():
                (tools / tool.name).symlink_to(tool)
    env = {"HOME": home, "PATH": str(tools), "LANG": "C.UTF-8"}
    run = lambda *a, **e: subprocess.run([image, *a], env={**env, **e}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=100)
    target = Path(home) / ".local/share/vless-ext"

    r = run()
    check("первый запуск: установлено", r.returncode == 0 and "установлена" in r.stdout and str(target / "extension") in r.stdout, r.stdout)
    check("без браузера есть предупреждение", "Не найден подходящий браузер" in r.stdout, r.stdout)
    manifests = list(Path(home, ".config").rglob("com.vless_ext.host.json"))
    data = [json.loads(m.read_text("utf-8")) for m in manifests]
    own = (ROOT / "extension_id.txt").read_text().strip()
    check("браузеры найдут приложение", len(data) == 4 and all(d["path"] == str(target / "vless-vpn") and d["allowed_origins"] == [f"chrome-extension://{own}/"] for d in data), data)
    firefox = json.loads(Path(home, ".mozilla/native-messaging-hosts/com.vless_ext.host.json").read_text("utf-8"))
    check("Firefox найдёт приложение", firefox["path"] == str(target / "vless-vpn") and firefox["allowed_extensions"] == [(ROOT / "firefox_id.txt").read_text().strip()], firefox)
    files = lambda folder: {f.relative_to(folder).as_posix(): f.read_bytes() for f in folder.rglob("*") if f.is_file()}
    check("расширение на месте целиком", {n: d for n, d in files(target / "extension").items() if not n.startswith("firefox/")} == files(ROOT / "extension")
          and "browser_specific_settings" in (target / "extension/firefox/manifest.json").read_text("utf-8"))

    body = json.dumps({"cmd": "start", "link": "bypass://tls"}).encode()
    p = subprocess.Popen([str(target / "vless-vpn"), "chrome-extension://x/"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    p.stdin.write(struct.pack("=I", len(body)) + body)
    p.stdin.flush()
    size = struct.unpack("=I", p.stdout.read(4))[0]
    reply = json.loads(p.stdout.read(size))
    check("приложение запускает Xray", reply["type"] == "started", reply)
    (target / "version.txt").write_text("0.12.0")
    r = run()
    check("обновление при включённом VPN", r.returncode == 0 and "Обновлено" in r.stdout and (target / "version.txt").read_text() != "0.12.0" and p.poll() is None, r.stdout)
    p.kill()  # браузер упал: Xray не должен остаться
    p.wait(10)
    time.sleep(1)
    left = subprocess.run(["pgrep", "-f", str(target / "xray")], stdout=subprocess.PIPE, text=True).stdout.split()
    check("Xray не остался без приложения", not left, left)

    r = run()
    check("повторный запуск", r.returncode == 0 and "уже установлена" in r.stdout, r.stdout)
    (target / "version.txt").write_text("99.0.0")
    r = run()
    check("старый AppImage не трогает новую версию", "новее" in r.stdout and (target / "version.txt").read_text() == "99.0.0", r.stdout)
    (target / "xray").write_bytes(b"")
    r = run(APPIMAGE_EXTRACT_AND_RUN="1")
    check("повреждённая установка чинится, даже без FUSE", r.returncode == 0 and "установлена заново" in r.stdout and (target / "xray").stat().st_size > 1_000_000, r.stdout)

    # Страница с последним шагом. Браузер остаётся открытым, а AppImage должен отключиться.
    chrome = tools / "google-chrome"
    chrome.write_text(f'#!/bin/sh\necho $$ > "{home}/pid"\necho "$1" > "{home}/address"\nexec sleep 30\n')
    chrome.chmod(0o755)
    p = subprocess.Popen([image], env={**env, "DISPLAY": ":0"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    address = Path(home) / "address"
    for _ in range(100):
        if address.exists() and address.read_text().strip():
            break
        time.sleep(0.1)
    page = urllib.request.urlopen(address.read_text().strip(), timeout=5).read().decode()
    out = p.communicate(timeout=20)[0]
    check("страница открывается в Chrome", str(target / "extension") in page and "{{" not in page and "Не найден" not in page and p.returncode == 0
          and str(target / "extension/firefox/manifest.json") in page and ' chrome">' in page, out)
    time.sleep(1)
    check("AppImage отключился, хотя браузер открыт", not mounted(), mounted())
    os.kill(int((Path(home) / "pid").read_text()), 9)

    # Есть только Firefox: открывается он, и сразу с его шагами.
    chrome.rename(tools / "firefox")
    address.unlink()
    p = subprocess.Popen([image], env={**env, "DISPLAY": ":0"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(100):
        if address.exists() and address.read_text().strip():
            break
        time.sleep(0.1)
    page = urllib.request.urlopen(address.read_text().strip(), timeout=5).read().decode()
    out = p.communicate(timeout=20)[0]
    check("в Firefox показаны его шаги", ' firefox">' in page and "about:debugging" in page and "Не найден" not in page, out)
    os.kill(int((Path(home) / "pid").read_text()), 9)

    r = run("--uninstall")
    check("удалено без остатка", r.returncode == 0 and not target.exists() and not any(m.exists() for m in manifests)
          and not Path(home, ".mozilla/native-messaging-hosts/com.vless_ext.host.json").exists(), r.stdout)
sys.exit(bool(failed))
