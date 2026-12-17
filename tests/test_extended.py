"""Checks the extended card on the saved real build, including Mageblood and flasks."""
import ctypes as C
import ctypes.wintypes as W
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import overlay as O  # noqa: E402

MAGEBLOOD = "\n".join([
    "Item Class: Belts", "Rarity: Unique", "Mageblood", "Heavy Belt", "--------",
    "Requirements:", "Level: 44", "--------", "Item Level: 86", "--------",
    "+30 to Strength (implicit)", "--------",
    "+40 to Dexterity", "+20% to Fire Resistance", "+20% to Cold Resistance",
    "Magic Utility Flasks cannot be Used",
    "Leftmost 4 Magic Utility Flasks constantly apply their Flask Effects to you",
    "Magic Utility Flask Effects cannot be removed",
])
SILVER = "\n".join([
    "Item Class: Utility Flasks", "Rarity: Magic", "Experimenter's Silver Flask of Haste", "--------",
    "Requirements:", "Level: 22", "--------", "Item Level: 80", "--------",
    "25% increased Duration", "25% reduced effect",
])
UNSUPPORTED = "\n".join([
    "Item Class: Rings", "Rarity: Rare", "Odd Loop", "Coral Ring", "--------",
    "Requirements:", "Level: 1", "--------", "Item Level: 80", "--------",
    "+25 to maximum Life (implicit)", "--------",
    "+40 to maximum Life", "Grants the wearer a completely made up power",
])
checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def stat(card, label):
    for group in card["groups"]:
        for row in group["rows"]:
            if row["label"] == label:
                return row
    return None


def capture(ui, path):
    rect = W.RECT()
    C.windll.user32.GetWindowRect(ui.hwnd, C.byref(rect))
    script = (
        "Add-Type -AssemblyName System.Drawing;"
        f"$b=New-Object Drawing.Bitmap {rect.right-rect.left},{rect.bottom-rect.top};"
        "$g=[Drawing.Graphics]::FromImage($b);"
        f"$g.CopyFromScreen({rect.left},{rect.top},0,0,$b.Size);$b.Save('{path}')"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    return rect.right - rect.left, rect.bottom - rect.top


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    C.windll.user32.SetProcessDPIAware()
    engine = O.Engine("balanced")
    engine.refresh()

    card = engine.card_for(MAGEBLOOD, extended=True)
    check("Mageblood gives extended card", "groups" in card)
    speed = stat(card, "Швидкість руху")
    crit = stat(card, "Шанс крита")
    check("Mageblood raises movement speed", speed and speed["improved"])
    check("Mageblood raises crit (Diamond flask)", crit and crit["improved"])
    check("Quicksilver listed as constant", any("Quicksilver" in text for text in card["effects"]))
    check("Diamond listed as constant", any("Diamond" in text for text in card["effects"]))
    check("life and mana flasks are not listed", not any("Life Flask" in t or "Mana Flask" in t for t in card["effects"]))
    print("   effects:", card["effects"], "| speed:", speed, "| crit:", crit, "| unsupported:", card["unsupported"])

    compact = engine.card_for(MAGEBLOOD)
    check("compact card stays compact", "groups" not in compact and compact["rows"])

    flask = engine.card_for(SILVER, extended=True)
    check("flask shows activation effect", flask.get("subtitle") == "Якщо активувати цей предмет" and flask["groups"])
    print("   flask:", flask.get("title"), [row["label"] for g in flask.get("groups", []) for row in g["rows"]][:8])

    odd = engine.card_for(UNSUPPORTED, extended=True)
    check("unsupported line reported", any("made up power" in line for line in odd["unsupported"]))

    ui = O.Overlay()
    ui.show(card, 200, 420)
    for _ in range(10):
        ui.root.update()
        time.sleep(0.02)
    if len(sys.argv) > 1:
        width, height = capture(ui, sys.argv[1])
        print(f"   card size: {width}x{height}")
        check("card fits a 1080p screen", width < 900 and height < 1000)
    ui.hide()
    ui.root.update()
    ui.root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
