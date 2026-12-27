"""Установщик для Linux: python3 tests/linux_check.py dist/vless-vpn-linux-x64.sh

Ставит, проверяет и удаляет всё по-настоящему, но во временную домашнюю папку.
"""
import json, os, struct, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
setup, failed = str(Path(sys.argv[1]).resolve()), []


def check(name, ok, seen=""):
    print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": {seen}"))
    if not ok:
        failed.append(name)


with tempfile.TemporaryDirectory(prefix="vless тест ") as home:
    # Без менеджера пакетов установщик не предложит ставить браузер.
    tools = Path(home) / "bin"
    tools.mkdir()
    for folder in ("/usr/bin", "/bin"):
        for tool in Path(folder).iterdir():
            if tool.name not in ("apt-get", "dnf", "pacman", "zypper") and not (tools / tool.name).exists():
                (tools / tool.name).symlink_to(tool)
    env = {"HOME": home, "PATH": str(tools), "LANG": "C.UTF-8"}
    run = lambda *a: subprocess.run(["sh", setup, *a], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
    target = Path(home) / ".local/share/vless-ext"

    r = run("--list")
    check("чистый компьютер: ничего не установлено", r.returncode == 0 and r.stdout.count("[x]") == 2 and not target.exists(), r.stdout)
    r = run("--auto")
    check("установлено", r.returncode == 0 and "Готово" in r.stdout, r.stdout)
    manifests = list(Path(home, ".config").rglob("com.vless_ext.host.json"))
    data = [json.loads(m.read_text("utf-8")) for m in manifests]
    own = (ROOT / "extension_id.txt").read_text().strip()
    check("браузеры найдут приложение", len(data) == 4 and all(d["path"] == str(target / "vless-vpn") and d["allowed_origins"] == [f"chrome-extension://{own}/"] for d in data), data)
    check("расширение на месте", (target / "extension/manifest.json").read_bytes() == (ROOT / "extension/manifest.json").read_bytes())

    body = json.dumps({"cmd": "start", "link": "bypass://tls"}).encode()
    p = subprocess.Popen([data[0]["path"], "chrome-extension://x/"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    p.stdin.write(struct.pack("=I", len(body)) + body)
    p.stdin.flush()
    size = struct.unpack("=I", p.stdout.read(4))[0]
    reply = json.loads(p.stdout.read(size))
    check("приложение запускает Xray", reply["type"] == "started", reply)
    r = run("--auto")
    check("повторный запуск: всё уже установлено", "Всё уже установлено" in r.stdout, r.stdout)
    (target / "version.txt").write_text("0.12.0")
    r = run("--auto")
    check("обновление при включённом VPN", r.returncode == 0 and (target / "version.txt").read_text() != "0.12.0", r.stdout)
    p.stdin.close()
    p.wait(10)

    r = run("--uninstall")
    check("удалено без остатка", r.returncode == 0 and not target.exists() and not any(m.exists() for m in manifests), r.stdout)
sys.exit(bool(failed))
