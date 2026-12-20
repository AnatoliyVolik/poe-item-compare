"""Checks overlay logic on the saved real build and draws one card without touching the game."""
import ctypes as C
import ctypes.wintypes
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import overlay as O  # noqa: E402

SAMPLE = "\n".join([
    "Item Class: Rings", "Rarity: Rare", "Test Loop", "Coral Ring", "--------",
    "Requirements:", "Level: 1", "--------", "Item Level: 80", "--------",
    "+25 to maximum Life (implicit)", "--------",
    "+70 to maximum Life", "+30% to Lightning Resistance", "+20% to Fire Resistance",
])
RUSSIAN = "Класс предмета: Кольца\nРедкость: Редкий\nТест\nКоралловое кольцо"
checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    C.windll.user32.SetProcessDPIAware()
    check("PoE 1 Steam window", O.is_poe1_window("PathOfExileSteam.exe", "Path of Exile"))
    check("PoE 2 window ignored", not O.is_poe1_window("PathOfExileSteam.exe", "Path of Exile 2"))
    check("other app ignored", not O.is_poe1_window("notepad.exe", "Path of Exile"))
    check("English text accepted", O.classify_item_text(SAMPLE) == "ok")
    check("Russian text detected", O.classify_item_text(RUSSIAN) == "language")
    check("empty text detected", O.classify_item_text("") == "empty")

    engine = O.Engine("balanced")
    check("real build loads", engine.refresh())
    check("unchanged build is not reloaded", not engine.refresh())
    started = time.perf_counter()
    card = engine.card_for(SAMPLE)
    elapsed = (time.perf_counter() - started) * 1000
    check(f"card built in {elapsed:.0f} ms", card["rows"] and elapsed < 500)
    check("ring slots offered", {row["slot"] for row in card["rows"]} == {"Кільце 1", "Кільце 2"})
    check("unknown Russian base gives translation card", engine.card_for(RUSSIAN)["title"] == "Не вдалося перекласти")
    real = RUSSIAN.replace("Коралловое кольцо", "Кольцо с кораллом") + "\n--------\n+70 к максимуму здоровья\nНевідомий рядок 3"
    ru_card = engine.card_for(real)
    check("Russian item gives a verdict", ru_card["rows"] and "Не перекладено рядків: 1" in ru_card["note"])
    check("Russian item fits gear panel", engine.candidate_for(real)[0]["untranslated"] == 1)
    check("Russian card title", ru_card["title"] == "Тест, Кольцо с кораллом")
    for row in card["rows"]:
        print(f"   {row['slot']}: {row['label']} DPS {row['dps']:+.1f}% EHP {row['ehp']:+.1f}% {row['warnings']}")

    ui = O.Overlay()
    ui.show(card, 200, 300)
    for _ in range(10):
        ui.root.update()
        time.sleep(0.02)
    style = O.user32.GetWindowLongPtrW(ui.hwnd, O.GWL_EXSTYLE)
    check("card cannot take focus or clicks", style & O.WS_EX_NOACTIVATE and style & O.WS_EX_TRANSPARENT)
    check("card is visible", C.windll.user32.IsWindowVisible(ui.hwnd))
    rect = C.wintypes.RECT()
    C.windll.user32.GetWindowRect(ui.hwnd, C.byref(rect))
    if len(sys.argv) > 1:
        script = (
            "Add-Type -AssemblyName System.Drawing;"
            f"$b=New-Object Drawing.Bitmap {rect.right-rect.left},{rect.bottom-rect.top};"
            "$g=[Drawing.Graphics]::FromImage($b);"
            f"$g.CopyFromScreen({rect.left},{rect.top},0,0,$b.Size);"
            f"$b.Save('{sys.argv[1]}')"
        )
        subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    ui.hide()
    ui.root.update()
    check("card hides", not C.windll.user32.IsWindowVisible(ui.hwnd))
    ui.root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
