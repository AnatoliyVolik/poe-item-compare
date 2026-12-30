"""Checks settings, the main window and card sizes. Every window stays off the screen."""
import ctypes as C
import json
import pathlib
import sys
import tempfile
import time
import tkinter as tk

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from card_view import CardView  # noqa: E402
from games import slot_group, slot_label  # noqa: E402
from i18n import system_language  # noqa: E402
from main_window import MainWindow, sample  # noqa: E402
from settings import Settings  # noqa: E402
from taskbar import taskbar_identity  # noqa: E402
from theme import age_text, dark_title_bar, split_name  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    C.windll.user32.SetProcessDPIAware()
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "ui.json"
        settings = Settings(path)
        check("default keys", settings.codes() == [0x77, 0x78, 0x79, 0x76, 0x75, 0x74, 0x73, 0x72, 0x71, 0x7A])
        settings.set_key("compare", "F7")
        check("used key is swapped", settings.keys["compare"] == "F7" and settings.keys["prices"] == "F8")
        settings.scale = 120
        settings.save()
        check("settings survive restart", Settings(path).keys == settings.keys and Settings(path).scale == 120)
        for broken in ("", "[]", json.dumps({"keys": {"compare": "F8"}, "scale": 5000, "profile": []}),
                       json.dumps({"keys": dict.fromkeys(settings.keys, "F8")})):
            path.write_text(broken, encoding="utf-8")
            loaded = Settings(path)
            check(f"broken file gives defaults: {broken[:24]!r}", loaded.scale == 100 and loaded.keys["compare"] == "F8"
                  and len(set(loaded.keys.values())) == 10)
        path.write_text(json.dumps({"keys": {"compare": "F6", "details": "F9", "equip": "F10", "prices": "F7"}}), encoding="utf-8")
        check("keys of an older version are kept", Settings(path).keys["compare"] == "F6"
              and Settings(path).keys["trade"] not in ("F6", "F9", "F10", "F7"))
        check("older settings stay Ukrainian", Settings(path).language == "uk")
        path.unlink()
        check("a new install follows Windows", Settings(path).language == system_language())

        check("slot names", (slot_label("Weapon 1 Swap"), slot_label("Ring 2"), slot_label("Jewel 28475"), slot_label("Odd"))
              == ("Основна рука · сет 2", "Кільце 2", "Самоцвіт", "Odd"))
        check("slot groups", (slot_group("Weapon 2"), slot_group("Charm 1"), slot_group("Head"))
              == ("Зброя, сет 1", "Флакони", "Інше"))
        check("item name parts", split_name("A, B") == ("A", "B") and split_name("Magic Flask") == ("Magic Flask", ""))
        check("ages", [age_text(s) for s in (5, 600, 3 * 3600, 5 * 86400)]
              == ["щойно", "10 хв тому", "3 год тому", "5 дн. тому"])

        root = tk.Tk()
        root.withdraw()
        view = CardView(tk.Canvas(root), 1)
        small = view.draw(sample())
        view.set_scale(1.4)
        large = view.draw(sample())
        check("card grows with the scale", 1.3 < large[0] / small[0] < 1.5 and large[1] > small[1] * 1.25)

        sent, changes = [], []
        settings = Settings(path)
        window = MainWindow(root, "Test", settings, sent.append, lambda: sent.append("pob"), lambda: changes.append(1))
        window.win.attributes("-topmost", False)
        window.win.geometry("780x800-4000-4000")
        window.placed = True
        dark_title_bar(window.win)
        for name in ("settings", "prices", "trade", "gear"):
            window.present(name)
            root.update()
            shown = [key for key, page in window.pages.items() if page.winfo_ismapped()]
            check(f"only the {name} tab is shown", shown == [name])
        check("no build: undo is off", not window.gear.undo_button.enabled)
        window.options.choosers["compare"].set("F9")
        window.options.pick_key("compare")
        check("new key is applied and shown", changes and settings.keys["compare"] == "F9"
              and window.options.choosers["details"].get() == "F8"
              and "F9" in [child["text"] for child in window.hints.winfo_children()][1])
        window.options.pick("scale", 140)
        check("setting is applied", len(changes) == 2 and settings.scale == 140)
        window.win.destroy()

        # An ordinary window: a button on the taskbar, Escape minimizes, the cross closes the program.
        closed, told = [], []
        window = MainWindow(root, "Test", settings, sent.append, close=lambda: closed.append(1), tell=told.append)
        window.win.geometry("780x800-4000-4000")
        window.placed = True

        def settle():
            for _ in range(20):
                root.update()
                time.sleep(0.01)

        def topmost():
            return bool(window.win.attributes("-topmost"))

        window.minimize()
        settle()
        user32 = C.windll.user32
        frame = user32.GetParent(window.win.winfo_id())
        check("started minimized: on the taskbar", window.win.state() == "iconic" and user32.IsWindowVisible(frame)
              and not user32.GetWindow(frame, 4) and not user32.GetWindowLongW(frame, -20) & 0x80)
        window.present("gear")
        settle()
        check("opened by the player: an ordinary window", window.win.state() == "normal" and not topmost())
        window.present("trade", True)
        settle()
        check("opened in the game: above it", topmost())
        window.close_pressed()
        settle()
        check("the cross then only minimizes", window.win.state() == "iconic" and not closed)
        window.win.deiconify()
        settle()
        check("opened from the taskbar: not above others", window.win.state() == "normal" and not topmost())
        window.close_pressed()
        check("the cross closes the program", closed == [1])
        window.notify("keys", "one")
        window.notify("build", "two")
        settle()
        check("notices are shown together", window.notice["text"] == "one\ntwo" and window.notice.winfo_ismapped())
        window.notify("keys", "")
        window.notify("build", "")
        settle()
        check("no notices: no empty line", not window.notice.winfo_ismapped())
        check("the taskbar knows how to start the program", taskbar_identity(window.win, pathlib.Path("C:/x/PoE Item Compare.exe")))
        root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
