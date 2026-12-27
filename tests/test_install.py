"""Установщик во временной папке: реестр и настройки браузеров не затрагиваются.

Проверка с настоящим Xray в Windows: XRAY_ZIP=путь python tests/test_install.py
"""
import contextlib, hashlib, io, json, os, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install


class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="vless тест ")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.patch(mock.patch.dict(os.environ, LOCALAPPDATA=str(self.tmp),
                                   XDG_DATA_HOME=str(self.tmp / "data"),
                                   XDG_CONFIG_HOME=str(self.tmp / "cfg")))

    def patch(self, p):
        self.addCleanup(p.stop)
        return p.start()

    def run_main(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            install.main([*args])
        return out.getvalue()

    def fake_zip(self, name):
        path = self.tmp / "x.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(name, b"fake")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.patch(mock.patch.dict(install.SHA256, {install.asset_name(): digest}))
        return str(path)

    def test_linux_layout(self):
        self.patch(mock.patch.object(install, "WINDOWS", False))
        self.patch(mock.patch.object(os, "geteuid", lambda: 1000, create=True))
        self.patch(mock.patch.object(install, "self_check"))
        self.run_main("--zip", self.fake_zip("xray"), "--no-open")
        dest = self.tmp / "data/vless-ext"
        self.assertEqual((dest / "xray").read_bytes(), b"fake")
        self.assertTrue((dest / "extension/manifest.json").exists())
        for path in install.linux_manifests():
            self.assertEqual(json.loads(path.read_text("utf-8"))["path"], str(dest / "host.sh"))
        self.run_main("--uninstall")
        self.assertFalse(dest.exists())
        self.assertFalse(any(p.exists() for p in install.linux_manifests()))

    def test_parts_install_separately(self):
        self.patch(mock.patch.object(install, "WINDOWS", False))
        self.patch(mock.patch.object(os, "geteuid", lambda: 1000, create=True))
        check = self.patch(mock.patch.object(install, "self_check"))
        dest = self.tmp / "data/vless-ext"
        self.run_main("--only", "xray", "--zip", self.fake_zip("xray"))
        self.assertFalse((dest / "host.py").exists())
        check.assert_not_called()
        self.run_main("--only", "host", "--no-open")
        self.assertEqual((dest / "version.txt").read_text(), json.loads(
            (install.ROOT / "extension/manifest.json").read_text("utf-8"))["version"])
        check.assert_called_once()

    def test_linux_refuses_root(self):
        self.patch(mock.patch.object(install, "WINDOWS", False))
        self.patch(mock.patch.object(os, "geteuid", lambda: 0, create=True))
        with self.assertRaises(SystemExit):
            self.run_main()

    def test_bad_checksum_changes_nothing(self):
        bad = self.tmp / "bad.zip"
        bad.write_bytes(b"bad")
        with self.assertRaises(SystemExit):
            self.run_main("--zip", str(bad))
        self.assertFalse(install.target_dir().exists())

    def test_dry_run_changes_nothing(self):
        self.run_main("--dry-run")
        self.assertEqual(list(self.tmp.iterdir()), [])

    @unittest.skipUnless(os.name == "nt" and os.environ.get("XRAY_ZIP"), "нужен XRAY_ZIP")
    def test_windows_real(self):
        import winreg
        keys = {}
        self.patch(mock.patch.object(winreg, "SetValue", lambda r, k, t, v: keys.update({k: v})))
        self.patch(mock.patch.object(winreg, "DeleteKey", lambda r, k: keys.pop(k)))
        out = self.run_main("--zip", os.environ["XRAY_ZIP"], "--no-open")
        self.run_main("--zip", os.environ["XRAY_ZIP"], "--no-open")  # повторная установка
        self.assertIn("Готово", out)
        self.assertEqual(len(keys), 3)
        manifest = json.loads(Path(next(iter(keys.values()))).read_text("utf-8"))
        self.assertTrue(Path(manifest["path"]).exists())
        self.run_main("--uninstall")
        self.assertEqual(keys, {})
        self.assertFalse(install.target_dir().exists())


if __name__ == "__main__":
    unittest.main()
