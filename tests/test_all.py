import base64, json, os, socket, struct, subprocess, sys, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from links import AppError, build_config, parse_link

UUID = "11111111-2222-3333-4444-555555555555"
REALITY = (f"vless://{UUID}@example.com:443?type=tcp&security=reality&pbk=KEY&sid=ab"
           "&sni=www.example.org&fp=chrome&flow=xtls-rprx-vision#%D0%A2%D0%B5%D1%81%D1%82")


class Links(unittest.TestCase):
    def test_reality(self):
        s = parse_link(REALITY)
        out = build_config(s, 1234, "u", "p")["outbounds"][0]
        self.assertEqual(s["name"], "Тест")
        self.assertEqual(out["settings"]["flow"], "xtls-rprx-vision")
        self.assertEqual(out["streamSettings"]["realitySettings"]["publicKey"], "KEY")

    def test_ws_tls_ipv6(self):
        s = parse_link(f"vless://{UUID}@[2001:db8::1]:8443?type=ws&security=tls&path=%2Fa&host=h.example")
        st = build_config(s, 1, "u", "p")["outbounds"][0]["streamSettings"]
        self.assertEqual(s["outbound"]["settings"]["address"], "2001:db8::1")
        self.assertEqual(st["wsSettings"], {"path": "/a", "host": "h.example"})
        self.assertEqual(st["tlsSettings"]["serverName"], "h.example")

    def test_local_inbound_is_protected(self):
        inbound = build_config(parse_link(REALITY), 1, "u", "p")["inbounds"][0]
        self.assertEqual(inbound["listen"], "127.0.0.1")
        self.assertEqual(inbound["settings"]["accounts"], [{"user": "u", "pass": "p"}])

    def test_bad_links(self):
        for link in ["https://x", f"vless://{UUID}@host", f"vless://{UUID}@h:99999",
                     f"vless://{UUID}@h:1?security=reality", f"vless://{UUID}@h:1?type=kcp"]:
            with self.subTest(link), self.assertRaises(ValueError):
                parse_link(link)

    def out(self, link):
        s = parse_link(link)
        o = s["outbound"]
        return o["protocol"], o["settings"], o["streamSettings"], s

    def test_trojan(self):
        protocol, settings, stream, s = self.out("trojan://p%40ss@h.example:443?type=ws&path=/a@b&sni=s.example#@канал")
        self.assertEqual((protocol, settings), ("trojan", {"address": "h.example", "port": 443, "password": "p@ss"}))
        self.assertEqual((stream["security"], stream["tlsSettings"]["serverName"], stream["wsSettings"]["path"]), ("tls", "s.example", "/a@b"))
        self.assertEqual((s["name"], s["open"]), ("@канал", False))

    def test_shadowsocks(self):
        b64 = lambda t: base64.urlsafe_b64encode(t.encode()).decode().rstrip("=")
        want = {"address": "1.2.3.4", "port": 8388, "method": "aes-256-gcm", "password": "a:b/?ю"}
        for link in [f"ss://{b64('aes-256-gcm:a:b/?ю')}@1.2.3.4:8388/?plugin=#x", "ss://aes-256-gcm:a%3Ab%2F%3F%D1%8E@1.2.3.4:8388",
                     f"ss://{b64('aes-256-gcm:a:b/?ю@1.2.3.4:8388')}#x"]:
            with self.subTest(link):
                self.assertEqual(self.out(link)[1], want)
                self.assertFalse(parse_link(link)["open"])

    def test_hysteria(self):
        pin = ":".join(["AB"] * 32)
        _, settings, stream, s = self.out(f"hy2://user:p%3A@h.example:443,20000-30000/?insecure=1&obfs=salamander&obfs-password=o&pinSHA256={pin}")
        self.assertEqual((settings["port"], stream["hysteriaSettings"]["auth"]), (443, "user:p:"))
        self.assertEqual(stream["finalmask"]["udp"][0]["settings"], {"password": "o"})
        self.assertEqual((stream["tlsSettings"]["pinnedPeerCertSha256"], s["unverified"]), ("ab" * 32, False))
        self.assertTrue(parse_link("hysteria2://p@h.example?insecure=1")["unverified"])

    def test_proxies(self):
        self.assertEqual(self.out("socks5://u:p%3A%40@h:1")[1], {"address": "h", "port": 1, "user": "u", "pass": "p:@"})
        self.assertEqual(self.out("socks://dTpw@h")[1], {"address": "h", "port": 1080, "user": "u", "pass": "p"})
        self.assertEqual(self.out("http://h:8080")[1], {"address": "h", "port": 8080})
        self.assertEqual(self.out("https://u:p@h:443/")[2]["tlsSettings"], {"serverName": "h", "alpn": ["http/1.1"]})
        self.assertEqual([parse_link(l)["open"] for l in ("socks5://h", "http://h:1", "https://h:1")], [True, True, False])

    def test_reasons(self):
        for link, code in [("https://sub.example/abc", "link_page"), ("http://h", "link_page"), ("https://h:443/sub", "link_page"),
                           ("ss://rc4-md5:p@h:1", "link_method"), ("ss://aes-256-gcm:p@h:1?plugin=v2ray-plugin%3Btls", "link_plugin"),
                           ("hy2://p@h?obfs=x", "link_obfs"), ("hy2://p@h?pinSHA256=zz", "link_pin"), ("trojan://h:1", "link_incomplete"),
                           ("socks4://h:1", "link_scheme"), ("trojan://p@h:0", "link_port"), ("ss://!!!", "link_incomplete")]:
            with self.subTest(link), self.assertRaises(AppError) as e:
                parse_link(link)
            self.assertEqual(e.exception.code, code)


class Host(unittest.TestCase):
    def setUp(self):
        env = dict(os.environ, VLESS_EXT_CORE=json.dumps(
            [sys.executable, str(ROOT / "tests/fake_core.py")]))
        self.p = subprocess.Popen([sys.executable, "-u", str(ROOT / "host/host.py")],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)

    def tearDown(self):
        self.p.kill()
        self.p.wait()
        self.p.stdin.close()
        self.p.stdout.close()
        (ROOT / "host/xray.log").unlink(missing_ok=True)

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

    def test_bad_link(self):
        r = self.ask(cmd="start", link="nonsense", seq=5)
        self.assertEqual((r["type"], r["code"], r["seq"]), ("error", "link_scheme", 5))


if __name__ == "__main__":
    unittest.main()
