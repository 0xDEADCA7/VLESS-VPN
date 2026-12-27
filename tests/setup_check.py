"""Установщик с окном для Windows: python tests/setup_check.py dist/VLESS-VPN-Setup.exe [папка для снимков]

Ставит, обновляет и удаляет всё по-настоящему, но во временную папку и во временный
реестр (отдельный файл). Окно открывается за пределами экрана.
"""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

setup = Path(sys.argv[1]).resolve()
tmp = Path(tempfile.mkdtemp(prefix="vless тест "))
try:
    shots = Path(sys.argv[2]) if len(sys.argv) > 2 else tmp
    net = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
    subprocess.run([str(net / "csc.exe"), "/nologo", "/codepage:65001", f"/out:{tmp / 'check.exe'}", f"/reference:{setup}", "/reference:System.Xaml.dll",
                    *[f"/reference:{net / 'WPF' / n}.dll" for n in ("PresentationFramework", "PresentationCore", "WindowsBase")],
                    str(HERE / "setup_check.cs")], check=True)
    # Заглушка рядом с проверкой: Windows ищет программу сначала здесь, и настоящий winget не запустится.
    (tmp / "winget.cs").write_text("class W { static int Main() { return 1; } }")
    subprocess.run([str(net / "csc.exe"), "/nologo", f"/out:{tmp / 'winget.exe'}", str(tmp / "winget.cs")], check=True)
    (tmp / "local").mkdir()
    env = {**os.environ, "LOCALAPPDATA": str(tmp / "local"), "HIVE": str(tmp / "hive.dat"), "SHOTS": str(shots),
           "SETUP": str(setup)}
    code = subprocess.run([str(tmp / "check.exe")], env=env, timeout=170, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(code.stdout.decode("utf-8", "replace"))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
sys.exit(code.returncode)
