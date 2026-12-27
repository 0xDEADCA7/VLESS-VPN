"""Встраивает фоновую часть расширения в browser_check.html (без установки в браузер)."""
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def build(target):
    scripts = ""
    for name in ("link.js", "servers.js", "proxy.js", "background.js"):
        code = (root / "extension" / name).read_text("utf-8").replace("</script", "<\\/script")
        scripts += "<script>\n" + code + "\n</script>\n"
    page = (root / "tests/browser_check.html").read_text("utf-8")
    Path(target).write_text(page.replace("<!--BACKGROUND-->", scripts), "utf-8")


if __name__ == "__main__":
    build(root / "tests/browser_check.built.html")
