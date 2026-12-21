"""Checks farming strategies: the share code, damaged and hostile codes, and the tab together with the farm log."""
import base64
import json
import pathlib
import sys
import tempfile
import tkinter as tk
import types
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from farm import FarmLog  # noqa: E402
from main_window import MainWindow  # noqa: E402
from settings import Settings  # noqa: E402
from theme import cyrillic_shortcut  # noqa: E402
from strategies import PREFIX, Strategies, decode, encode, safe_link  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def refused(text, game="poe2"):
    try:
        decode(text, game)
    except ValueError as error:
        return str(error)
    return None


def pack(data):
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    return PREFIX + base64.urlsafe_b64encode(zlib.compress(raw)).decode()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        store = Strategies(folder / "s.json", "poe2")
        full = {"title": "Улей", "mechanic": "Розлом", "author": "Я", "link": "mobalytics.gg/poe-2", "nodes": "1. Перший\n2. Другий",
                "setup": "3 tablets", "tips": "x", "league": "L"}
        item = store.put(full)
        check("saved and read back", Strategies(folder / "s.json", "poe2").items == store.items and item["own"])
        result = {"sessions": 3, "seconds": 7200, "hour": 4.5}
        code = encode(item, result)
        got = decode(f"look at this: {code} nice", "poe2")
        check(f"code survives a message ({len(code)} chars)", got["nodes"] == full["nodes"] and got["result"] == result
              and got["link"] == "https://mobalytics.gg/poe-2")
        check("the code has no private fields", set(json.loads(zlib.decompress(base64.urlsafe_b64decode(
            code[len(PREFIX):] + "=" * (-len(code[len(PREFIX):]) % 4))))) <= {"game", "title", "mechanic", "league", "author", "date",
                                                                             "link", "nodes", "setup", "tips", "result"})
        check("another game is named", refused(code, "poe1") == "another game")
        check("no code", refused("hello") == "no code" and refused("") == "no code")
        check("cut code", refused(code[:-12]) == "damaged code" and refused(PREFIX + "abc") == "damaged code")
        check("zip bomb", refused(pack(b" " * 5_000_000)) == "damaged code")
        base = {"game": "poe2", "title": "x"}
        check("wrong types", all(refused(pack(data)) for data in ([], 5, {"game": "poe2"}, {**base, "title": 5}, {**base, "nodes": ["a"]})))
        check("deep nesting", refused(pack(b"[" * 50_000)) == "damaged code")
        odd = decode(pack({**base, "title": "a\u202eb\x07\nc" + "z" * 500, "nodes": "a\nb" + "z" * 9000}), "poe2")
        check("control characters and long texts are cut", odd["title"].startswith("abcz") and len(odd["title"]) == 60
              and odd["nodes"].startswith("a\nb") and len(odd["nodes"]) == 6000)
        links = ("javascript:alert(1)", "file:///c:/x", "http://a.com", "https://user@evil.com", "https://a b.com", "\\\\host\\x", "x")
        check("only https links", not any(safe_link(link) for link in links) and safe_link("https://maxroll.gg/a?b=1"))
        bad = ({"sessions": 1, "seconds": 1}, {"sessions": True, "seconds": 1, "hour": 1}, {"sessions": 0, "seconds": 1, "hour": 1},
               {"sessions": 1, "seconds": 1, "hour": 10 ** 400}, {"sessions": 1, "seconds": 1, "hour": "9"}, 7)
        check("made-up results are dropped", all(decode(pack({**base, "result": r}), "poe2")["result"] is None for r in bad)
              and decode(pack(b'{"game":"poe2","title":"x","result":{"sessions":1,"seconds":1,"hour":NaN}}'), "poe2")["result"] is None)
        twin = store.receive(code)
        check("a received one gets its own title", twin["title"] == "Улей (2)" and not twin["own"])
        store.remove(twin["id"])

        root = tk.Tk()
        root.withdraw()
        now, urls = [1000.0], []
        log = FarmLog(folder / "farm.json", lambda: now[0])
        window = MainWindow(root, "x", Settings(folder / "ui.json"), lambda c: None, game="poe2", farm=log,
                            strategies_path=folder / "s.json")
        panel, farm = window.strategies, window.farm
        panel.open_url = urls.append
        window.set_book(types.SimpleNamespace(divine=2.0, chaos=1.0, exalted=0.1, league="L", format=lambda v: f"{v:g}"))
        mine = panel.store.items[0]
        check("no sessions, no income", panel.result(mine) is None)
        panel.farm(mine)
        check("farm button picks the strategy", window.current == "farm" and farm.current_name() == "Улей" and "Улей" in farm.chooser["values"])
        farm.toggle()
        log.add("Divine", 1, 20, "Улей")
        now[0] += 7200
        check("loot under one name is not moved to another", not farm.choose("Інша") and log.active["name"] == "Улей")
        farm.finish()
        check("income in divines per hour", panel.result(mine) == {"sessions": 1, "seconds": 7200, "hour": 5.0})

        panel.start_form(mine)
        panel.form["title"].set("Улей 2")
        panel.form["link"].set("file:///c:/windows")
        panel.store_form()
        check("bad link keeps the form open", panel.form is not None)
        panel.set_book(panel.book)
        check("new prices do not wipe the form", panel.form["title"].get() == "Улей 2")
        panel.form["link"].set("https://maxroll.gg")
        panel.store_form()
        mine = panel.store.items[0]
        check("renamed with its sessions", mine["title"] == "Улей 2" and panel.result(mine)["sessions"] == 1 and len(panel.store.items) == 1)
        panel.start_form()
        panel.store_form()
        check("a title is required", panel.form is not None)
        panel.close_form()

        text = encode(mine, panel.result(mine))
        panel.clipboard_get = lambda: text
        panel.receive()
        theirs = panel.store.items[0]
        check("pasted code", len(panel.store.items) == 2 and theirs["result"]["hour"] == 5.0 and theirs["id"] in panel.opened)
        panel.start_form(theirs)
        panel.store_form()
        copy = panel.store.items[0]
        check("own copy has no foreign author or numbers", len(panel.store.items) == 3 and copy["own"] and copy["result"] is None
              and copy["author"] == "")
        panel.clipboard_get = lambda: "nothing"
        panel.receive()
        check("nothing to paste", len(panel.store.items) == 3)
        panel.remove(copy["id"])
        check("the first press only asks", len(panel.store.items) == 3)
        panel.remove(copy["id"])
        check("the second one deletes", len(panel.store.items) == 2)
        sent = []
        entry = types.SimpleNamespace(event_generate=sent.append)
        for keysym in ("Cyrillic_em", "v"):
            cyrillic_shortcut(types.SimpleNamespace(keycode=86, keysym=keysym, widget=entry))
        check("Ctrl+V works once on every layout", sent == ["<<Paste>>"])
        root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
