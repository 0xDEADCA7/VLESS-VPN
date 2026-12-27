"""Собирает проект одной командой: python build.py

Результат в папке dist. В Windows:
  VLESS-VPN-Setup.exe             установщик с окном
  update-windows-x64.tar.gz       пакет, который скачивает расширение, когда обновляется
В Linux (x64 или arm64, смотря где запущено):
  vless-vpn-linux-x64.sh          установщик с меню в терминале
  update-linux-x64.tar.gz         пакет для обновления
В обеих системах:
  vless-vpn-extension-X.Y.Z.zip   только расширение
  SHA256SUMS.txt                  контрольные суммы

Нужны Python и Rust, сторонних пакетов Python нет. Xray скачивается с официального GitHub и сверяется по сумме.
  --xray ФАЙЛ   взять уже скачанный архив Xray
"""
import argparse, gzip, hashlib, io, json, os, platform, re, subprocess, sys, tarfile, urllib.request, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST, WORK = ROOT / "dist", ROOT / "build"
WINDOWS = os.name == "nt"
ARM = platform.machine().lower() in ("arm64", "aarch64") and not WINDOWS
SYSTEM = f"{'windows' if WINDOWS else 'linux'}-{'arm64' if ARM else 'x64'}"
EXE = ".exe" if WINDOWS else ""
VERSION = json.loads((ROOT / "extension/manifest.json").read_text("utf-8"))["version"]

# Версия и суммы закреплены: формат конфигурации Xray меняется между выпусками.
# Перед обновлением прогоните tests/real_core.py с новой версией.
XRAY = "26.12.22"
XRAY_FILES = {
    "windows-x64": ("Xray-windows-64.zip", "911102b2e68f91e38c44a54081657c25c586a1f4119a809b68e24c2e382a369d"),
    "linux-x64": ("Xray-linux-64.zip", "70d9c5eaee8950b117c1a00ee118ae1e65d3bfd4217c7447a4b37b0cb9d7d34e"),
    "linux-arm64": ("Xray-linux-arm64-v8a.zip", "8285bb6947cd549abdee391ec022860bdf1230a410b4fc57bd2ecbedbe9c4bd6"),
}


def get_xray(path):
    """Архив Xray: указанный, скачанный раньше или с GitHub. Сумма сверяется всегда."""
    name, digest = XRAY_FILES[SYSTEM]
    file = Path(path) if path else WORK / f"{XRAY}-{name}"
    if not file.exists():
        url = f"https://github.com/XTLS/Xray-core/releases/download/v{XRAY}/{name}"
        if path:
            sys.exit(f"Нет файла {path}.")
        print(f"Скачиваю {url}")
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                file.write_bytes(r.read())
        except OSError as e:
            sys.exit(f"Не удалось: {e}\nСкачайте этот файл сами и укажите: --xray путь/к/файлу")
    if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        sys.exit(f"{file}: это не {name} версии {XRAY}. Удалите его и запустите сборку снова.")
    with zipfile.ZipFile(file) as z:
        return z.read("xray" + EXE)


def build_app():
    if re.search(r'^version = "(.+)"', (ROOT / "app/Cargo.toml").read_text("utf-8"), re.M).group(1) != VERSION:
        sys.exit("Версии в app/Cargo.toml и extension/manifest.json должны совпадать.")
    # Иначе в программу попадут пути к папкам на этом компьютере, а в них имя пользователя.
    flags = [f"--remap-path-prefix={Path.home()}=home", f"--remap-path-prefix={ROOT}=vless-vpn"]
    command, inside = ["cargo", "build", "--release", "--locked"], "release"
    if not WINDOWS:
        # С musl программа не зависит от версии системы.
        target = f"{'aarch64' if ARM else 'x86_64'}-unknown-linux-musl"
        command, inside = command + ["--target", target], f"{target}/release"
    env = {**os.environ, "CARGO_ENCODED_RUSTFLAGS": "\x1f".join(flags)}
    try:
        subprocess.run(command, cwd=ROOT / "app", env=env, check=True)
    except FileNotFoundError:
        sys.exit("Нужен Rust: https://rustup.rs")
    except subprocess.CalledProcessError:
        sys.exit("Приложение не собралось." if WINDOWS else f"Если не хватает musl: rustup target add {target} и пакет musl-tools (Debian, Ubuntu) или musl.")
    data = (Path(os.environ.get("CARGO_TARGET_DIR") or ROOT / "app/target") / inside / f"vless-vpn{EXE}").read_bytes()
    (WORK / f"vless-vpn{EXE}").write_bytes(data)
    (WORK / f"vless-vpn{EXE}").chmod(0o755)
    return data


def extension():
    return {f.relative_to(ROOT).as_posix(): f.read_bytes() for f in sorted((ROOT / "extension").rglob("*")) if f.is_file()}


# Даты и владельцы в архивах постоянные, чтобы из одинаковых исходников получались одинаковые файлы.
def pack_zip(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        for name, content in files.items():
            info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            z.writestr(info, content)
    return data.getvalue()


def pack_tar(files):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(content), 0o644 if "/" in name else 0o755
            tar.addfile(info, io.BytesIO(content))
    return gzip.compress(data.getvalue(), mtime=0)


def build_setup(files):
    """Окно установщика собирает компилятор, который есть в самой Windows."""
    net, source = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319", ROOT / "installer/windows"
    (WORK / "payload.zip").write_bytes(pack_zip(files))
    (WORK / "version.cs").write_text("using System.Reflection;\n" + "".join(
        f'[assembly: Assembly{kind}Version("{VERSION}{tail}")]\n' for kind, tail in [("", ".0"), ("File", ".0"), ("Informational", "")]), "utf-8")
    subprocess.run([
        str(net / "csc.exe"), "/nologo", "/target:winexe", "/optimize", "/codepage:65001", "/warnaserror",
        f"/out:{DIST / 'VLESS-VPN-Setup.exe'}", f"/win32manifest:{source / 'app.manifest'}", f"/win32icon:{source / 'icon.ico'}",
        f"/resource:{WORK / 'payload.zip'},payload", f"/resource:{source / 'window.xaml'},window",
        *[f"/reference:{net / 'WPF' / n}.dll" for n in ("PresentationFramework", "PresentationCore", "WindowsBase")],
        "/reference:System.Xaml.dll", "/reference:System.IO.Compression.dll", "/reference:System.IO.Compression.FileSystem.dll",
        str(source / "Setup.cs"), str(WORK / "version.cs")], check=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--xray", metavar="ФАЙЛ")
    args = p.parse_args()
    for folder in (DIST, WORK):
        folder.mkdir(exist_ok=True)

    built = [DIST / f"vless-vpn-extension-{VERSION}.zip", DIST / f"update-{SYSTEM}.tar.gz"]
    built[0].write_bytes(pack_zip({name.replace("extension", "vless-vpn-extension", 1): data for name, data in extension().items()}))
    # version.txt последним: по нему видно, что все остальные файлы на месте.
    package = {f"vless-vpn{EXE}": build_app(), f"xray{EXE}": get_xray(args.xray), **extension(), "version.txt": VERSION.encode()}
    built[1].write_bytes(pack_tar(package))
    setup = {**package, "xray-version.txt": XRAY.encode(), "extension_id.txt": (ROOT / "extension_id.txt").read_bytes()}
    if WINDOWS:
        build_setup(setup)
        built.append(DIST / "VLESS-VPN-Setup.exe")
    else:
        script = ROOT / "installer/linux"
        built.append(DIST / f"vless-vpn-{SYSTEM}.sh")
        built[-1].write_bytes((script / "unpack.sh").read_bytes() + pack_tar({**setup, "install.sh": (script / "install.sh").read_bytes()}))
        built[-1].chmod(0o755)

    (DIST / "SHA256SUMS.txt").write_text("".join(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in built), "utf-8", newline="\n")
    print(f"Версия {VERSION}")
    for f in built:
        print(f"  dist/{f.name}  {f.stat().st_size / 1e6:.1f} МБ")


if __name__ == "__main__":
    main()
