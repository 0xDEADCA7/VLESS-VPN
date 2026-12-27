"""Собранное приложение, которое запускают проверки. Другой файл можно указать в VLESS_APP."""
import json, os, shutil, subprocess, sys
from pathlib import Path

NAME = "vless-vpn.exe" if os.name == "nt" else "vless-vpn"
APP = Path(os.environ.get("VLESS_APP") or Path(__file__).resolve().parents[1] / "build" / NAME)


def helper(work):
    """Своя копия в папке work: у параллельных проверок не пересекаются журналы."""
    if not APP.exists():
        sys.exit(f"Нет {APP}: сначала выполните python build.py")
    copy = Path(work) / NAME
    if not copy.exists():
        shutil.copy2(APP, copy)
    return [str(copy)]


def show(link):
    """Как приложение понимает ссылку: словарь с config или с error."""
    return json.loads(subprocess.run([str(APP), "show", link], stdout=subprocess.PIPE, check=True).stdout)
