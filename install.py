"""Установка для текущего пользователя, без прав администратора (Windows и Linux).

Обычно запускается через install-windows.cmd или install-linux.sh.
  --dry-run     показать, что будет сделано, ничего не меняя
  --only ЧАСТЬ  поставить только xray или host (посредник и расширение)
  --uninstall   удалить всё, что поставил этот скрипт
  --zip ФАЙЛ    взять Xray из уже скачанного архива
  --no-open     не открывать папку расширения после установки
"""
import argparse
import hashlib
import io
import json
import os
import platform
import shlex
import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

NAME = "com.vless_ext.host"
ROOT = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"

# Версия и суммы закреплены: формат конфигурации Xray меняется между выпусками.
# Перед обновлением прогоните tests/real_core.py с новой версией.
VERSION = "v26.12.22"
RELEASE = f"https://github.com/XTLS/Xray-core/releases/download/{VERSION}/"
SHA256 = {
    "Xray-windows-64.zip": "911102b2e68f91e38c44a54081657c25c586a1f4119a809b68e24c2e382a369d",
    "Xray-windows-arm64-v8a.zip": "7617ed02a0cbe8c1257d042b3adc0ce480df148fbd60dce72259341e606811db",
    "Xray-linux-64.zip": "70d9c5eaee8950b117c1a00ee118ae1e65d3bfd4217c7447a4b37b0cb9d7d34e",
    "Xray-linux-arm64-v8a.zip": "8285bb6947cd549abdee391ec022860bdf1230a410b4fc57bd2ecbedbe9c4bd6",
}

REGISTRY = [  # Brave в Windows читает раздел Chrome
    r"Software\Google\Chrome\NativeMessagingHosts",
    r"Software\Microsoft\Edge\NativeMessagingHosts",
    r"Software\Chromium\NativeMessagingHosts",
]
LINUX_CONFIGS = ["google-chrome", "chromium", "microsoft-edge", "BraveSoftware/Brave-Browser"]
LINUX_COMMANDS = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                  "microsoft-edge", "microsoft-edge-stable", "brave-browser"]


def target_dir():
    if WINDOWS:
        return Path(os.environ["LOCALAPPDATA"]) / "vless-ext"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "vless-ext"


def linux_manifests():
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return [config / b / "NativeMessagingHosts" / f"{NAME}.json" for b in LINUX_CONFIGS]


def asset_name():
    arch = platform.machine().lower()
    bits = {"amd64": "64", "x86_64": "64", "arm64": "arm64-v8a", "aarch64": "arm64-v8a"}.get(arch)
    if not bits:
        sys.exit(f"Архитектура {arch} не поддерживается.")
    return f"Xray-{'windows' if WINDOWS else 'linux'}-{bits}.zip"


def get_xray(local_zip=None):
    """Возвращает содержимое исполняемого файла Xray после проверки суммы."""
    name = asset_name()
    if local_zip:
        data = Path(local_zip).read_bytes()
    else:
        print(f"Скачиваю Xray {VERSION}…")
        try:
            with urllib.request.urlopen(RELEASE + name, timeout=60) as r:
                data = r.read()
        except OSError as e:
            sys.exit(f"Не удалось скачать {RELEASE + name}\n{e}\n"
                     "Скачайте этот файл другим способом и укажите: --zip путь/к/файлу")
    if hashlib.sha256(data).hexdigest() != SHA256[name]:
        sys.exit(f"Контрольная сумма {name} не совпала, установка прервана.")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read("xray.exe" if WINDOWS else "xray")


def install_xray(exe, xray):
    dest = exe.parent
    dest.mkdir(parents=True, exist_ok=True)
    fresh = dest / "xray.new"
    fresh.write_bytes(xray)
    fresh.chmod(0o755)
    try:
        os.replace(fresh, exe)
    except PermissionError:
        fresh.unlink()
        sys.exit("Xray сейчас работает. Выключите VPN в расширении и запустите установку снова.")


def install_host(dest):
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("host.py", "links.py"):
        shutil.copy2(ROOT / "host" / name, dest / name)
    shutil.copytree(ROOT / "extension", dest / "extension", dirs_exist_ok=True)
    register(dest)
    # По этому файлу меню узнаёт, какая версия установлена.
    version = json.loads((ROOT / "extension/manifest.json").read_text("utf-8"))["version"]
    (dest / "version.txt").write_text(version)


def register(dest):
    extension_id = (ROOT / "host/extension_id.txt").read_text().strip()
    if WINDOWS:
        launcher = dest / "host.bat"
        launcher.write_bytes(f'@echo off\r\n"{sys.executable}" -u "%~dp0host.py" %*\r\n'.encode("oem"))
    else:
        launcher = dest / "host.sh"
        launcher.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -u '
                            f'{shlex.quote(str(dest / "host.py"))} "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)

    manifest = json.dumps({
        "name": NAME, "description": "VLESS VPN", "path": str(launcher), "type": "stdio",
        "allowed_origins": [f"chrome-extension://{extension_id}/"],
    }, indent=2)
    if WINDOWS:
        import winreg
        path = dest / f"{NAME}.json"
        path.write_text(manifest, encoding="utf-8")
        for key in REGISTRY:
            winreg.SetValue(winreg.HKEY_CURRENT_USER, f"{key}\\{NAME}", winreg.REG_SZ, str(path))
    else:
        for path in linux_manifests():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(manifest, encoding="utf-8")


def self_check(exe, dest):
    """Запускает Xray и посредника так же, как это сделает браузер."""
    try:
        subprocess.run([str(exe), "version"], check=True, capture_output=True, timeout=30)
        body = b'{"cmd": "stop"}'
        out = subprocess.run([str(dest / ("host.bat" if WINDOWS else "host.sh"))], input=struct.pack("=I", len(body)) + body,
                             capture_output=True, timeout=30).stdout
        if json.loads(out[4:])["type"] != "stopped":
            raise ValueError("неожиданный ответ посредника")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        sys.exit(f"Файлы установлены, но проверка не прошла: {e}\n"
                 "Возможно, Xray заблокировал антивирус.")


def browser_note():
    if WINDOWS:
        return ""  # Edge есть в Windows изначально
    found = [os.path.realpath(p) for p in map(shutil.which, LINUX_COMMANDS) if p]
    if any("/snap" not in p and "flatpak" not in p for p in found):
        return ""
    if found:
        return "Внимание: браузер найден только в snap или flatpak, там посредник обычно не запускается."
    return "Внимание: не найден Chrome, Chromium, Edge или Brave. Установите один из них."


def show_folder(folder):
    try:
        if WINDOWS:
            subprocess.Popen(["explorer", "/select,", str(folder)])
        elif shutil.which("xdg-open") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            subprocess.Popen(["xdg-open", str(folder.parent)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass  # путь всё равно напечатан


def uninstall():
    if WINDOWS:
        import winreg
        for key in REGISTRY:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, f"{key}\\{NAME}")
            except FileNotFoundError:
                pass
    else:
        for path in linux_manifests():
            path.unlink(missing_ok=True)
    dest = target_dir()
    shutil.rmtree(dest, ignore_errors=True)
    if dest.exists():
        sys.exit(f"Часть файлов занята. Закройте браузер и удалите папку вручную: {dest}")
    print("Удалено. Само расширение уберите на странице chrome://extensions, Python остался.")


def main(argv=None):
    if sys.version_info < (3, 8):
        sys.exit("Нужен Python 3.8 или новее.")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ("--dry-run", "--uninstall", "--no-open"):
        p.add_argument(flag, action="store_true")
    p.add_argument("--zip")
    p.add_argument("--only", choices=["xray", "host"])
    args = p.parse_args(argv)
    if not WINDOWS and os.geteuid() == 0:
        sys.exit("Запустите без sudo: установка идёт в вашу домашнюю папку.")

    dest = target_dir()
    if args.dry_run:
        print("Python:    ", sys.executable)
        print("Xray:      ", RELEASE + asset_name())
        print("Папка:     ", dest)
        print("Посредник: ", *([f"HKCU\\{k}\\{NAME}" for k in REGISTRY] if WINDOWS
                               else linux_manifests()), sep="\n  ")
        print(browser_note())
        print("Это пробный запуск, ничего не изменено.")
        return
    if args.uninstall:
        return uninstall()

    exe = dest / ("xray.exe" if WINDOWS else "xray")
    if args.only != "host":
        install_xray(exe, get_xray(args.zip))
    if args.only != "xray":
        install_host(dest)
    if not exe.exists() or not (dest / "host.py").exists():
        print("Установлено. Для работы нужны и Xray, и посредник: второй части пока нет.")
        return
    self_check(exe, dest)
    print("\nГотово, Xray и посредник установлены и запускаются.")
    if browser_note():
        print(browser_note())
    folder = dest / "extension"
    print(f"""
Остался один шаг, браузер разрешает его только вручную:
  1. Откройте chrome://extensions (в Edge edge://extensions).
  2. Включите «Режим разработчика».
  3. Нажмите «Загрузить распакованное расширение» и выберите папку:
     {folder}""")
    if not args.no_open:
        show_folder(folder)


if __name__ == "__main__":
    main()
