"""Собирает английские страницы проверки из русских: check.ru.html -> check.html, check-simple.ru.html -> check-simple.html.

Перевод лежит в check.en.json: русская строка (без кавычек, как в коде) и английская.
Запуск: python docs/translate.py. С ключом --check ничего не пишет, только сверяет.
Если для какой-то строки нет перевода, скрипт называет её и останавливается.
"""
import json
import re
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent
PAGES = ("check", "check-simple")
RUSSIAN = re.compile("[а-яё]", re.I)
MARKUP = re.compile(r'>([^<>]+)<|="([^"<>]*)"')
STYLE = re.compile(r'content: "([^"]*)"')


def string_end(code, start):
    """Конец строки в кавычках, вместе с вложенными ${...}."""
    quote, i = code[start], start + 1
    while code[i] != quote:
        if code[i] == "\\":
            i += 2
        elif quote == "`" and code.startswith("${", i):
            depth, i = 1, i + 2
            while depth:
                if code[i] in "\"'`":
                    i = string_end(code, i)
                else:
                    depth += {"{": 1, "}": -1}.get(code[i], 0)
                    i += 1
        else:
            i += 1
    return i + 1


def regex_end(code, i):
    inside = False
    i += 1
    while inside or code[i] != "/":
        if code[i] == "\\":
            i += 1
        else:
            inside = code[i] == "[" or inside and code[i] != "]"
        i += 1
    return i + 1


def script_strings(code):
    """Где в скрипте лежат строки. Комментарии и регулярные выражения пропускаются."""
    i, before = 0, ""
    while i < len(code):
        if code.startswith("//", i):
            i = code.find("\n", i) % (len(code) + 1)
        elif code.startswith("/*", i):
            i = code.index("*/", i) + 2
        elif code[i] == "/" and before in "(,=:[!&|?{};":
            i, before = regex_end(code, i), "/"
        elif code[i] in "\"'`":
            end = string_end(code, i)
            yield i + 1, end - 1
            i, before = end, '"'
        else:
            before = before if code[i].isspace() else code[i]
            i += 1


def texts(page):
    """Начало и конец каждой русской строки, которую может увидеть человек."""
    at = 0
    for part in re.split(r"(<script>.*?</script>|<style>.*?</style>|<!--.*?-->)", page, flags=re.S):
        if part.startswith("<script>"):
            found = script_strings(part)
        elif part.startswith("<style>"):
            found = (m.span(1) for m in STYLE.finditer(part))
        elif part.startswith("<!--"):
            found = ()
        else:
            found = (m.span(1 if m[1] is not None else 2) for m in MARKUP.finditer(part))
        yield from ((at + a, at + b) for a, b in found if RUSSIAN.search(part, a, b))
        at += len(part)


def translate(page, words, used, missing):
    result, at = [], 0
    for start, end in texts(page):
        text = page[start:end]
        used.add(text)
        if text not in words:
            missing.append(text)
        result += page[at:start], words.get(text, text)
        at = end
    page = "".join(result) + page[at:]
    page = page.replace('<html lang="ru">', '<html lang="en">').replace('"ru"', '"en"')
    page = re.sub(r'href="(check[\w-]*)\.ru\.html"', r'href="\1.html"', page)
    return re.sub(r'href="(check[\w-]*)\.html" hreflang="en" lang="en">English<', r'href="\1.ru.html" hreflang="ru" lang="ru">Русский<', page)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    words = json.loads((DOCS / "check.en.json").read_text("utf-8"))
    used, missing, stale = set(), [], []
    note = "<!doctype html>\n<!-- Собрано из {}.ru.html скриптом translate.py, правьте не здесь. -->\n"
    pages = {name: translate((DOCS / f"{name}.ru.html").read_text("utf-8"), words, used, missing).replace("<!doctype html>\n", note.format(name), 1) for name in PAGES}
    for text in missing:
        print("Нет перевода:", text)
    for text in words.keys() - used:
        print("Больше не нужно:", text)
    if missing:
        return 1
    for name, page in pages.items():
        path = DOCS / f"{name}.html"
        if "--check" not in sys.argv:
            path.write_text(page, "utf-8", newline="\n")
        elif not path.exists() or path.read_text("utf-8") != page:
            stale.append(path.name)
    if stale:
        print("Устарели:", ", ".join(stale), "- выполните python docs/translate.py")
    return 1 if stale or words.keys() - used else 0


if __name__ == "__main__":
    sys.exit(main())
