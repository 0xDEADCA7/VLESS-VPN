"""Приложение: запуск и остановка Xray, проверка серверов, обновление. python tests/app_check.py"""
import functools, gzip, hashlib, http.server, io, json, os, platform, socket, struct, subprocess, sys, tarfile, tempfile, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from helper import NAME, helper

UUID = "11111111-2222-3333-4444-555555555555"
REALITY = (f"vless://{UUID}@example.com:443?type=tcp&security=reality&pbk=KEY&sid=ab"
           "&sni=www.example.org&fp=chrome&flow=xtls-rprx-vision#%D0%A2%D0%B5%D1%81%D1%82")


class App:
    def setUp(self):
        env = dict(os.environ, VLESS_EXT_CORE=json.dumps(
            [sys.executable, str(ROOT / "tests/fake_core.py")]))
        self.work = tempfile.TemporaryDirectory(prefix="vless тест ", ignore_cleanup_errors=True)
        self.p = subprocess.Popen(helper(self.work.name),
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)

    def tearDown(self):
        self.p.kill()
        self.p.wait()
        self.p.stdin.close()
        self.p.stdout.close()
        self.work.cleanup()

    def ask(self, **msg):
        data = json.dumps(msg).encode()
        self.p.stdin.write(struct.pack("=I", len(data)) + data)
        self.p.stdin.flush()
        size = struct.unpack("=I", self.p.stdout.read(4))[0]
        return json.loads(self.p.stdout.read(size))

    def listening(self, port):
        try:
            socket.create_connection(("127.0.0.1", port), 0.5).close()
            return True
        except OSError:
            return False

    def gone(self, port):
        for _ in range(30):
            if not self.listening(port):
                return True
            time.sleep(0.1)
        return False


class Host(App, unittest.TestCase):
    def test_start_stop(self):
        r = self.ask(cmd="start", link=REALITY, seq=1)
        self.assertEqual((r["type"], r["seq"]), ("started", 1))
        self.assertTrue(self.listening(r["port"]))
        self.assertEqual(self.ask(cmd="stop", seq=2)["type"], "stopped")
        self.assertTrue(self.gone(r["port"]))

    def test_closed_input_stops_core(self):
        port = self.ask(cmd="start", link=REALITY)["port"]
        self.p.stdin.close()
        self.p.wait(10)
        self.assertTrue(self.gone(port))

    def test_killed_host_stops_core(self):
        port = self.ask(cmd="start", link=REALITY)["port"]
        self.p.kill()
        self.p.wait(10)
        self.assertTrue(self.gone(port))

    def test_probe_keeps_main_connection(self):
        port = self.ask(cmd="start", link=REALITY)["port"]
        r = self.ask(cmd="probe", link=REALITY, seq=7)  # заглушка не прокси, ответа нет
        self.assertEqual((r["type"], r["ok"], r["seq"]), ("probe", False, 7))
        self.assertTrue(self.listening(port))

    def test_log(self):
        log = Path(self.work.name) / "xray.log"

        def written():
            for _ in range(20):
                if log.exists() and "secret.example" in log.read_text():
                    return True
                time.sleep(0.1)
            return False

        log.write_text("secret.example")
        self.ask(cmd="start", link=REALITY)
        self.assertFalse(log.exists())  # без настройки журнала нет, прежний стёрт
        self.ask(cmd="start", link=REALITY, log=True)
        self.assertTrue(written())
        self.assertEqual(self.ask(cmd="log", keep=False, seq=3), {"type": "log", "seq": 3})
        self.assertFalse(log.exists())  # стёрт при работающем Xray
        self.assertEqual(self.ask(cmd="log", keep=False)["type"], "log")  # стирать уже нечего
        self.assertEqual(self.ask(cmd="start", link=REALITY, log=False)["type"], "started")
        self.assertFalse(written() or log.exists())
        self.ask(cmd="log", keep=True)
        self.assertTrue(log.exists())
        self.ask(cmd="start", link=REALITY, log=True)
        self.assertTrue(written())
        self.ask(cmd="start", link=REALITY, log=False)
        self.assertFalse(log.exists())  # остался от прошлого раза

    def test_bad_link(self):
        r = self.ask(cmd="start", link="nonsense", seq=5)
        self.assertEqual((r["type"], r["code"], r["seq"]), ("error", "link_scheme", 5))


class Update(App, unittest.TestCase):
    """Выпуск раздаёт сервер на 127.0.0.1, приложение обновляет само себя во временной папке."""

    def setUp(self):
        self.site = tempfile.TemporaryDirectory()
        self.addCleanup(self.site.cleanup)
        handler = type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory=self.site.name))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        os.environ["VLESS_EXT_RELEASES"] = f"http://127.0.0.1:{server.server_port}/"
        self.addCleanup(os.environ.pop, "VLESS_EXT_RELEASES")
        super().setUp()
        self.folder = Path(self.work.name)
        self.exe = ".exe" if os.name == "nt" else ""
        for name, text in {f"xray{self.exe}": "old", "version.txt": "0.1.0", "extension/manifest.json": "old", "extension/same.js": "old"}.items():
            (self.folder / name).parent.mkdir(exist_ok=True)
            (self.folder / name).write_text(text)

    def release(self, version="9.0.0", extra=None, digest=None):
        files = {NAME: (self.folder / NAME).read_bytes(), f"xray{self.exe}": b"new", "extension/manifest.json": b"new",
                 "extension/guards/new.js": b"new", **(extra or {}), "version.txt": version.encode()}
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for name, content in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
        data = gzip.compress(data.getvalue())
        arm = platform.machine().lower() in ("arm64", "aarch64") and os.name != "nt"
        name = f"update-{'windows' if os.name == 'nt' else 'linux'}-{'arm64' if arm else 'x64'}.tar.gz"
        place = Path(self.site.name) / f"v{version}"
        place.mkdir()
        (place / name).write_bytes(data)
        (place / "SHA256SUMS.txt").write_text(f"{'0' * 64}  other.zip\n{digest or hashlib.sha256(data).hexdigest()}  {name}\n")

    def read(self, name):
        return (self.folder / name).read_text()

    def test_update(self):
        self.release()
        self.assertEqual(self.ask(cmd="download", version="9.0.0", seq=4), {"type": "downloaded", "version": "9.0.0", "seq": 4})
        self.assertEqual((self.read("version.txt"), self.read("extension/manifest.json")), ("0.1.0", "old"))  # пока ничего не заменено
        port = self.ask(cmd="start", link=REALITY)["port"]
        self.assertEqual(self.ask(cmd="apply", version="9.0.0")["type"], "applied")  # приложение в это время работает
        self.assertEqual([self.read(n) for n in ("version.txt", f"xray{self.exe}", "extension/manifest.json", "extension/guards/new.js", "extension/same.js")],
                         ["9.0.0", "new", "new", "new", "old"])
        self.assertTrue(self.listening(port))
        self.assertFalse((self.folder / "update").exists())
        self.p.stdin.close()
        self.p.wait(10)
        env = {**os.environ, "VLESS_EXT_CORE": ""}
        body = b'{"cmd":"stop"}'
        out = subprocess.run([str(self.folder / NAME)], input=struct.pack("=I", len(body)) + body, stdout=subprocess.PIPE, env=env, timeout=10).stdout
        self.assertEqual(json.loads(out[4:])["type"], "stopped")  # новое приложение запускается и убирает за прежним
        self.assertEqual([p.name for p in self.folder.rglob("*.old")], [])

    def refuse(self, why, version="9.0.0"):
        r = self.ask(cmd="download", version=version)
        self.assertEqual((r["type"], r["code"]), ("error", "update_failed"), r)
        self.assertIn(why, r["detail"])
        self.assertEqual(self.ask(cmd="apply", version=version)["type"], "error")
        self.assertEqual((self.read("version.txt"), self.read("extension/manifest.json")), ("0.1.0", "old"))

    def test_wrong_sum(self):
        self.release(digest="1" * 64)
        self.refuse("SHA-256")

    def test_file_outside(self):
        self.release(extra={"extension/../../evil.txt": b"x"})
        self.refuse("invalid data")
        self.assertFalse((self.folder.parent / "evil.txt").exists())

    def test_unknown_file(self):
        self.release(extra={"autorun.cmd": b"x"})
        self.refuse("invalid data")

    def test_other_versions(self):
        self.release("0.0.1")
        self.refuse("version", "0.0.1")
        self.refuse("404", "9.9.9")  # такого выпуска нет
        self.refuse("version", "../v9.0.0")


if __name__ == "__main__":
    unittest.main()
