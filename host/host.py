"""Программа-посредник Native Messaging: запускает и останавливает Xray."""
import ctypes
import json
import os
import secrets
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from functools import partial
from pathlib import Path

from links import AppError, build_config, parse_link

HERE = Path(__file__).resolve().parent
WINDOWS = os.name == "nt"
CHECK_URL = "https://www.gstatic.com/generate_204"
COUNTRY_URL = "https://www.cloudflare.com/cdn-cgi/trace"

write_lock = threading.Lock()
job_lock = threading.Lock()
probes = threading.Semaphore(4)  # столько серверов проверяется одновременно
core = None  # запущенный процесс Xray
job = None   # объект Job в Windows, общий для всех Xray


def send(msg):
    data = json.dumps(msg).encode()
    with write_lock:
        sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
        sys.stdout.buffer.flush()


def receive():
    head = sys.stdin.buffer.read(4)
    if len(head) < 4:
        return None
    size = struct.unpack("=I", head)[0]
    if size > 1_000_000:
        return None
    body = sys.stdin.buffer.read(size)
    return json.loads(body) if len(body) == size else None


def core_command():
    override = os.environ.get("VLESS_EXT_CORE")  # только для тестов
    if override:
        return json.loads(override)
    exe = HERE / ("xray.exe" if WINDOWS else "xray")
    if not exe.exists():
        raise AppError("core_missing")
    return [str(exe), "run", "-config", "stdin:"]


def bind_to_parent(proc):
    """Windows: Xray завершится вместе с посредником, даже если того убьют."""
    global job
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("c", ctypes.c_size_t),
                    ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                    ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6),
                    ("mem", ctypes.c_size_t * 4)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                            ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    with job_lock:
        if job is None:
            handle = k32.CreateJobObjectW(None, None)
            info = Extended()
            info.basic.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
            k32.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info))
            job = handle
    k32.AssignProcessToJobObject(job, int(proc._handle))


def die_with_parent():
    """Linux: то же самое через PR_SET_PDEATHSIG."""
    ctypes.CDLL(None).prctl(1, 15)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def log_tail(log):
    log.seek(0)
    return log.read().decode("utf-8", "replace")[-600:].strip()


def terminate(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(3)
        except subprocess.TimeoutExpired:
            proc.kill()


def launch(link, log):
    """Запускает Xray для ссылки и ждёт, пока откроется локальный порт."""
    server = parse_link(link)
    port, user, password = free_port(), secrets.token_hex(8), secrets.token_hex(16)
    config = build_config(server, port, user, password)

    # Конфигурация с ключом передаётся через stdin и не пишется на диск.
    proc = subprocess.Popen(
        core_command(), stdin=subprocess.PIPE, stdout=log, stderr=log,
        creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0,
        preexec_fn=None if WINDOWS else die_with_parent,
    )
    if WINDOWS:
        bind_to_parent(proc)
    try:
        proc.stdin.write(json.dumps(config).encode())
        proc.stdin.close()
    except OSError:
        pass  # процесс уже умер, это покажет проверка ниже

    deadline = time.time() + 10
    while time.time() < deadline and proc.poll() is None:
        try:
            socket.create_connection(("127.0.0.1", port), 0.5).close()
            return proc, server, (port, user, password)
        except OSError:
            time.sleep(0.1)
    terminate(proc)
    raise AppError("core_failed", log_tail(log))


def stop():
    global core
    proc, core = core, None
    if proc:
        terminate(proc)


def watch(proc, log):
    proc.wait()
    if core is proc:  # остановили не мы
        send({"type": "exited", "detail": log_tail(log)})


def start(link):
    global core
    stop()
    log = open(HERE / "xray.log", "w+b")
    proc, server, creds = launch(link, log)
    core = proc
    threading.Thread(target=watch, args=(proc, log), daemon=True).start()
    port, user, password = creds
    return {"type": "started", "port": port, "user": user, "password": password,
            "insecure": server["open"], "bypass": server["bypass"]}, (creds, server)


def fetch(creds, url):
    port, user, password = creds
    proxy = f"http://{user}:{password}@127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"https": proxy}))
    with opener.open(url, timeout=10) as r:
        return r.read(4096).decode("utf-8", "replace")


def check(creds, server):
    """Открывает проверочную страницу через прокси: отвечает ли сервер."""
    begin = time.time()
    try:
        fetch(creds, CHECK_URL)
    except Exception as e:
        code = "no_cert" if server["unverified"] else "no_answer"
        return {"type": "check", "ok": False, "code": code, "error": str(e)}
    return {"type": "check", "ok": True, "ms": int((time.time() - begin) * 1000)}


def find_country(creds):
    """Страна, из которой сервер выходит в интернет. Запрос идёт через сам сервер."""
    try:
        lines = fetch(creds, COUNTRY_URL).splitlines()
    except Exception:
        return ""
    code = next((l[4:] for l in lines if l.startswith("loc=")), "")
    return code if len(code) == 2 and code.isalpha() and code != "XX" else ""


def probe(link):
    """Проверяет сервер отдельным Xray, не трогая основное соединение."""
    with probes, tempfile.TemporaryFile() as log:
        proc, server, creds = launch(link, log)
        try:
            first = check(creds, server)
            if not first["ok"]:
                return {**first, "type": "probe"}
            # Без сервера страна была бы вашей, показывать её как страну сервера нельзя.
            country = "" if server["bypass"] else find_country(creds)
            second = check(creds, server)  # первый запрос медленнее из-за установки соединения
            ms = min(first["ms"], second.get("ms", first["ms"]))
            return {"type": "probe", "ok": True, "ms": ms, "country": country}
        finally:
            terminate(proc)


def answer(msg, action):
    try:
        reply = action()
    except AppError as e:
        reply = {"type": "error", "code": e.code, "detail": e.detail}
    except Exception as e:
        reply = {"type": "error", "code": "raw", "detail": str(e)}
    send({**reply, "seq": msg.get("seq")})


def main():
    if WINDOWS:
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    target = None  # (данные входа в Xray, сервер)

    def run(msg):
        nonlocal target
        cmd = msg.get("cmd")
        if cmd == "start":
            reply, target = start(msg.get("link", ""))
            return reply
        if cmd == "stop":
            stop()
            return {"type": "stopped"}
        raise AppError("raw", "bad command")

    try:
        while (msg := receive()) is not None:
            # Проверки идут в фоне, чтобы не задерживать включение VPN и смену сервера.
            slow = None
            if msg.get("cmd") == "probe":
                slow = partial(probe, msg.get("link", ""))
            elif msg.get("cmd") == "check" and target:
                slow = partial(check, *target)
            if slow:
                threading.Thread(target=answer, daemon=True, args=(msg, slow)).start()
            else:
                answer(msg, lambda: run(msg))
    finally:
        stop()


if __name__ == "__main__":
    main()
