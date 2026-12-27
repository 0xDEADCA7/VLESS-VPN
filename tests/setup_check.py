"""Установщик с окном для Windows: python tests/setup_check.py dist/VLESS-VPN-Setup.exe [папка для снимков]

Ставит, обновляет и удаляет всё по-настоящему, но во временную папку и во временный
реестр (отдельный файл). Окно открывается за пределами экрана.
"""
import os, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# install.py запускается отдельным процессом, ему подменяем реестр так же, как окну.
PATCH = """
import ctypes, os
hive = ctypes.c_void_p()
api = ctypes.WinDLL("advapi32")
code = api.RegLoadAppKeyW(os.environ["HIVE"], ctypes.byref(hive), 0xF003F, 0, 0) or \\
    api.RegOverridePredefKey(ctypes.c_void_p(0xFFFFFFFF80000001), hive)
if code:
    os._exit(90)
"""

setup = Path(sys.argv[1]).resolve()
tmp = Path(tempfile.mkdtemp(prefix="vless тест "))
try:
    shots = Path(sys.argv[2]) if len(sys.argv) > 2 else tmp
    (tmp / "patch").mkdir()
    (tmp / "patch/sitecustomize.py").write_text(PATCH, "utf-8")
    net = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
    subprocess.run([str(net / "csc.exe"), "/nologo", "/codepage:65001", f"/out:{tmp / 'check.exe'}", f"/reference:{setup}", "/reference:System.Xaml.dll",
                    *[f"/reference:{net / 'WPF' / n}.dll" for n in ("PresentationFramework", "PresentationCore", "WindowsBase")],
                    str(HERE / "setup_check.cs")], check=True)
    # Заглушка рядом с проверкой: Windows ищет программу сначала здесь, и настоящий winget не запустится.
    (tmp / "winget.cs").write_text("class W { static int Main() { return 1; } }")
    subprocess.run([str(net / "csc.exe"), "/nologo", f"/out:{tmp / 'winget.exe'}", str(tmp / "winget.cs")], check=True)
    (tmp / "local").mkdir()
    # Python должен найтись по PATH: временный реестр пустой.
    env = {**os.environ, "LOCALAPPDATA": str(tmp / "local"), "HIVE": str(tmp / "hive.dat"), "PYTHONPATH": str(tmp / "patch"), "SHOTS": str(shots),
           "SETUP": str(setup), "PATH": str(Path(sys.executable).parent) + ";" + os.environ["PATH"]}
    code = subprocess.run([str(tmp / "check.exe")], env=env, timeout=170, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(code.stdout.decode("utf-8", "replace"))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
sys.exit(code.returncode)
