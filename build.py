"""Собирает установщики в одном файле, результат в папке dist:

    python build.py --xray путь/к/Xray-windows-64.zip

  VLESS-VPN-Setup.exe   Windows, с окном. Собирается только в Windows, её встроенным компилятором.
  vless-vpn-linux.sh    Linux, меню в терминале.
Без --xray установщик для Windows скачает Xray сам.
"""
import argparse, hashlib, io, os, subprocess, sys, tarfile, tempfile, zipfile
from pathlib import Path

import install

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
COMMON = ["install.py", "host", "extension"]
STUB = """#!/bin/sh
# VLESS VPN, установщик в одном файле: sh vless-vpn-linux.sh
# Дальше строки __FILES__ идёт архив, он распаковывается во временную папку.
dir=$(mktemp -d) || exit 1
trap 'rm -rf "$dir"' EXIT
trap 'exit 1' INT TERM HUP
line=$(awk '/^__FILES__$/ { print NR + 1; exit }' "$0")
tail -n "+$line" "$0" | tar -xzf - -C "$dir" || { echo "Файл повреждён, скачайте его ещё раз." >&2; exit 1; }
sh "$dir/install-linux.sh" "$@"
exit $?
__FILES__
"""


def files(names):
    for name in names:
        path = ROOT / name
        for f in [path] if path.is_file() else sorted(path.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                yield f, f.relative_to(ROOT).as_posix()


def build_linux():
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for path, name in files(COMMON + ["install-linux.sh"]):
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = path.stat().st_size, 0o755 if name.endswith(".sh") else 0o644, int(path.stat().st_mtime)
            with open(path, "rb") as f:
                tar.addfile(info, f)
    out = DIST / "vless-vpn-linux.sh"
    out.write_bytes(STUB.encode() + data.getvalue())
    out.chmod(0o755)
    return out


def build_windows(xray):
    net = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
    out = DIST / "VLESS-VPN-Setup.exe"
    with tempfile.TemporaryDirectory() as tmp:
        payload = Path(tmp) / "payload.zip"
        with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as z:
            for path, name in files(COMMON):
                z.write(path, name)
            if xray:
                if hashlib.sha256(Path(xray).read_bytes()).hexdigest() != install.SHA256["Xray-windows-64.zip"]:
                    sys.exit(f"{xray}: это не Xray-windows-64.zip версии {install.VERSION}.")
                z.write(xray, "xray.zip", zipfile.ZIP_STORED)
        source = ROOT / "installer"
        libraries = ["PresentationFramework", "PresentationCore", "WindowsBase"]
        subprocess.run([
            str(net / "csc.exe"), "/nologo", "/target:winexe", "/optimize", "/codepage:65001", "/warnaserror",
            f"/out:{out}", f"/win32manifest:{source / 'app.manifest'}", f"/win32icon:{source / 'icon.ico'}",
            f"/resource:{payload},payload", f"/resource:{source / 'window.xaml'},window",
            *[f"/reference:{net / 'WPF' / (n + '.dll')}" for n in libraries],
            "/reference:System.Xaml.dll", "/reference:System.IO.Compression.dll", "/reference:System.IO.Compression.FileSystem.dll",
            str(source / "Setup.cs")], check=True)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--xray")
    args = p.parse_args()
    DIST.mkdir(exist_ok=True)
    built = [build_linux()] + ([build_windows(args.xray)] if os.name == "nt" else [])
    for path in built:
        print(f"{path}  {path.stat().st_size / 1e6:.1f} МБ")
