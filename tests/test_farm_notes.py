"""Checks the farm log, the notes and the price trend."""
import json
import pathlib
import sys
import tempfile
import tkinter as tk

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
from farm import FarmLog, clock_text, per_hour, total  # noqa: E402
from farm_panel import FarmPanel  # noqa: E402
from fetch_prices import exchange_items, stash_items  # noqa: E402
from notes import Notes, NotesPanel, NoteWindow  # noqa: E402
from prices import PriceBook, trend_of  # noqa: E402
from theme import Fonts, install_styles  # noqa: E402
from trend_chart import trend_text  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    folder = tempfile.TemporaryDirectory()
    path, now = pathlib.Path(folder.name), [1000.0]
    log = FarmLog(path / "farm.json", lambda: now[0])
    log.add("Orb", 3, 6, "Ritual")
    now[0] += 1800
    log.add("Orb", 1, 2, "Ritual")
    log.add("Orb", 1, -1, "Ritual")
    check("same items are joined, expenses stay apart", [(i["count"], i["value"]) for i in log.active["items"]] == [(4, 8), (1, -1)])
    check("time and income", log.seconds() == 1800 and per_hour(total(log.active), log.seconds()) == 14)
    log.save()
    again = FarmLog(path / "farm.json", lambda: now[0] + 9999)
    check("a closed app pauses the session", not again.running and again.seconds() == 1800 and total(again.active) == 7)
    log.pause()
    now[0] += 500
    check("pause stops the clock", log.seconds() == 1800)
    log.finish()
    log.start("Maps")
    now[0] += 3600
    log.add("Div", 1, 100, "Maps")
    log.finish()
    log.start("Empty")
    log.finish()
    check("finished sessions, empty ones are dropped", [s["name"] for s in log.past] == ["Maps", "Ritual"])
    check("best strategy first", [row[0] for row in log.summary()] == ["Maps", "Ritual"])
    log.forget(log.past[0]["id"])
    check("session can be deleted", [s["name"] for s in FarmLog(path / "farm.json").past] == ["Ritual"])
    for broken in ("", "[]", '{"active": {"name": 1}, "past": 5}', '{"past": [{"name": "a"}]}'):
        (path / "bad.json").write_text(broken, encoding="utf-8")
        bad = FarmLog(path / "bad.json")
        check(f"broken farm file: {broken[:20]!r}", bad.active is None and bad.past == [] and Notes(path / "bad.json").snippets == [])
    check("clock", clock_text(3725.9) == "1:02:05" and per_hour(1, 1) == 6)

    item = {"name": "Orb", "value": 120, "trend": [0, None, 10, 20]}
    change, points = trend_of(item)
    check("trend ends at today's price", change == 20 and [round(p) for p in points] == [100, 110, 120])
    check("the starting day is added", [round(p) for p in trend_of({"value": 120, "trend": [10, 15, 20]})[1]] == [100, 110, 115, 120])
    check("short or missing trend", trend_of({"value": 1}) is None and trend_of({"value": 1, "trend": [0, -100, 5]}) is None)
    check("trend text", trend_text([1, 2, 3]) != trend_text([3, 2, 1]) != trend_text([5, 5, 5]))
    line = {"id": "a", "primaryValue": 2, "volumePrimaryValue": 5, "sparkline": {"data": [0, 1.234]}}
    got = list(exchange_items({"items": [{"id": "a", "name": "A"}], "core": {"items": []}, "lines": [line]}, "Currency"))
    check("collector keeps currency trends", got[0]["trend"] == [0, 1.2])
    lines = [{"name": "U", "primaryValue": 9, "sparkLine": {"data": [0, 9]}}, {"name": "U", "primaryValue": 4, "sparkLine": {"data": [0, 4]}}]
    got = list(stash_items("poe2", {"lines": lines}, "UniqueBelts", 1))
    check("collector keeps the trend of the cheapest unique", got[0]["trend"] == [0, 4] and got[0]["max"] == 9)

    root = tk.Tk()
    root.withdraw()
    fonts = Fonts(root, 1)
    install_styles(root, fonts)
    book = PriceBook("poe2", {"league": "X", "updated": 0, "primary": "divine", "rates": {"exalted": 300, "chaos": 20},
                              "items": [{"name": "Divine Orb", "value": 1, "category": "Currency", "volume": 1e6}]})
    panel = FarmPanel(root, fonts, FarmLog(path / "panel.json"), "poe2")
    panel.set_book(book)
    text = panel.add({"title": "Divine Orb", "count": 2, "total": 2})
    check("F4 starts the session and reports it", panel.log.running and "2 div" in text and "12 div" in text)
    panel.set_unit("exalted")
    panel.amount.set("150")
    panel.manual(-1)
    check("manual expense in another currency", abs(total(panel.log.active) - 1.5) < 1e-9)
    panel.amount.set("abc")
    panel.manual(1)
    check("bad amount is refused", len(panel.log.active["items"]) == 2)
    panel.finish()
    panel.forget(panel.log.past[0]["id"])
    check("deleting asks first", len(panel.log.past) == 1)
    panel.forget(panel.log.past[0]["id"])
    check("the second press deletes", panel.log.past == [])

    notes = Notes(path / "notes.json")
    view = NotesPanel(root, fonts, notes)
    view.text.insert("1.0", "купити руни")
    view.store()
    view.name.set("регекс")
    view.value.set('"-[1-9]0% макс"')
    view.add()
    view.pick_corner("ne")
    saved = json.loads((path / "notes.json").read_text(encoding="utf-8"))
    check("notes are saved", saved == {"text": "купити руни", "corner": "ne", "snippets": [{"name": "регекс", "text": '"-[1-9]0% макс"'}]})
    view.remove(0)
    check("snippet can be deleted", Notes(path / "notes.json").snippets == [])
    window = NoteWindow(root, lambda win: None)
    window.toggle(notes, (-5000, -5000, 1000, 800))
    root.update()
    check("note is shown in its corner", window.win.state() == "normal" and window.win.winfo_x() > -4600 and window.win.winfo_y() == -4984)
    window.suspend()
    window.refresh(notes)
    check("note returns after the game comes back", window.win.state() == "normal")
    window.toggle(notes, None)
    check("second press hides it", window.win.state() == "withdrawn")
    root.destroy()
    folder.cleanup()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
