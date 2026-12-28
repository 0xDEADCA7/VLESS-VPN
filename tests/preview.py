"""Окно расширения на странице http://127.0.0.1:8765 без установки: python tests/preview.py [варианты.json]

Файлы берутся прямо из extension, страница сама обновляется после правок. Браузерные функции
заменяет preview.js: серверы и числа вымышленные, VPN и защита на самом деле не включаются.
В файле вариантов можно задать несколько текстов на выбор: {"loggers_about": [{"ru": "…", "en": "…"}]}
"""
import json
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TESTS = Path(__file__).resolve().parent
EXTENSION = TESTS.parent / "extension"
VARIANTS = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
PORT = 8765


def variants():
    return VARIANTS.read_text("utf-8") if VARIANTS else "{}"


CHECK = {"/check": "check.html"} | {"/" + name: name for name in ("check.html", "check.ru.html", "check-simple.html", "check-simple.ru.html", "check-worker.js")}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args):
        super().__init__(*args, directory=str(EXTENSION))

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass

    def reply(self, text, kind):
        body = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            self.reply((TESTS / "preview.html").read_text("utf-8"), "text/html")
        elif path in CHECK:  # проверка отпечатков и рекламы, ей нужен обычный адрес, а не файл
            file = TESTS.parent / "docs" / CHECK[path]
            self.reply(file.read_text("utf-8"), "text/javascript" if file.suffix == ".js" else "text/html")
        elif path == "/popup.html":
            self.reply((EXTENSION / "popup.html").read_text("utf-8").replace("<head>", '<head><script src="preview.js"></script>', 1), "text/html")
        elif path == "/preview.js":
            manifest = json.loads((EXTENSION / "manifest.json").read_text("utf-8"))
            self.reply(f"const MANIFEST = {json.dumps(manifest)};\n" + (TESTS / "preview.js").read_text("utf-8"), "text/javascript")
        elif path == "/i18n.js":
            self.reply((EXTENSION / "i18n.js").read_text("utf-8") + f"\nuseVariant(MESSAGES, {variants()});", "text/javascript")
        elif path == "/variants":
            self.reply(variants(), "application/json")
        elif path == "/changed":
            files = [*EXTENSION.rglob("*"), *TESTS.glob("preview.*"), *([VARIANTS] if VARIANTS else [])]
            self.reply(str(max(f.stat().st_mtime for f in files)), "text/plain")
        else:
            super().do_GET()


print(f"http://127.0.0.1:{PORT}", flush=True)
ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
