"""Checks reading of the inventory: drawn pictures with known icons, numbers and tiers, then the list and the farm log."""
import json
import pathlib
import random
import struct
import subprocess
import sys
import tempfile
import tkinter as tk
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import bag  # noqa: E402
from farm import FarmLog, total  # noqa: E402
from game_log import AreaLog  # noqa: E402
from main_window import MainWindow  # noqa: E402
from prices import PriceBook  # noqa: E402
from settings import Settings  # noqa: E402

READER = ROOT / "build" / "ScreenText.exe"
checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def write_png(path, width, height, pixels):
    rows = b"".join(b"\0" + bytes(pixels[y * width * 3:(y + 1) * width * 3]) for y in range(height))
    parts = ((b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)), (b"IDAT", zlib.compress(rows, 1)), (b"IEND", b""))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"".join(
        struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data)) for kind, data in parts))


def draw(path, icons, cells, tall):
    """An inventory at (20, 20) of a small picture. cells: {(column, row): (icon index, count, tier)}."""
    step, width, height = 70.2 * tall / 1440, int(900 * tall / 1440), int(400 * tall / 1440)
    pixels, noise = bytearray(width * height * 3), random.Random(1)

    def put(x, y, colour):
        at = (y * width + x) * 3
        pixels[at:at + 3] = bytes(max(0, min(255, int(value) + noise.randint(-4, 4))) for value in colour)

    def write(text, letters, right, top):
        size = tall / 1440 * 0.78  # Numbers in cells are smaller than the samples and have a dark edge.
        ink, edge = {}, range(-round(tall / 1440), round(tall / 1440) + 1)
        for letter in reversed(text):
            rows = letters[letter].split("/")
            wide, high = round(len(rows[0]) * size), round(len(rows) * size)
            across, down = len(rows[0]) / wide, len(rows) / high
            for y in range(high):
                for x in range(wide):
                    near = [rows[min(len(rows) - 1, int((y + b / 4) * down))][min(len(rows[0]) - 1, int((x + a / 4) * across))]
                            for b in range(4) for a in range(4)]
                    ink[right - wide + x, top + y] = near.count("#") / 16
            right -= wide + 1
        for x, y in {(x + dx, y + dy) for (x, y), part in ink.items() if part > 0.3 for dx in edge for dy in edge}:
            put(x, y, [10 + 240 * ink.get((x, y), 0)] * 3)

    def number(text, x0, y0):
        """Figures of the game with their dark edge over the icon."""
        start, scale, ink = 7, step / 72, {}
        for figure in text:
            points, wide = bag.digits()[figure]
            for (x, y), level in points.items():
                ink[start + x, y] = max(level, ink.get((start + x, y), 0))
            start += wide + 2
        for y in range(int(30 * scale)):
            for x in range(int(start * scale) + 3):
                level = ink.get((round(x / scale), round(y / scale)))
                if level is not None:
                    put(round(x0) + x, round(y0) + y, [15 + 235 * level] * 3)

    for (column, row), (index, count, tier) in cells.items():
        x0, y0, look = 20 + column * step, 20 + row * step, icons.fine[index]
        for y in range(round(y0), round(y0 + step)):
            for x in range(round(x0), round(x0 + step)):
                a, b = min(23, max(0, int((x - x0) / step * 24))), min(23, max(0, int((y - y0) / step * 24)))
                red, green, blue, alpha = look[(b * 24 + a) * 4:(b * 24 + a) * 4 + 4]
                put(x, y, (red, green, blue + 28 * (1 - alpha / 255)))
        if count:
            number(str(count), x0, y0)
        if tier:
            write(tier, bag.ROMAN, int(x0 + step * 0.92), int(y0 + step * 0.68))
    for k in range(13):
        for y in range(20, int(20 + 5 * step)):
            put(round(20 + k * step), y, (50, 42, 45))
    for k in range(6):
        for x in range(20, int(20 + 12 * step)):
            put(x, round(20 + k * step), (50, 42, 45))
    write_png(path, width, height, pixels)


def look_at(path, tall):
    output = subprocess.run([str(READER), "--bag", str(path), str(tall), "20", "20"], capture_output=True, text=True, timeout=60)
    return json.loads(output.stdout)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    icons = bag.load("poe2")
    where = {name: i for i, names in enumerate(icons.names) for name in names}
    check("no icons for PoE 1", bag.load("poe1") is None)
    check("roman numbers", [bag.roman(text) for text in ("I", "III", "IV", "VI", "IX", "XIX", "XX")] == [1, 3, 4, 6, 9, 19, 20])
    check("orb grades", bag.pick_name(["Exalted Orb", "Greater Exalted Orb", "Perfect Exalted Orb"], 3) == ("Perfect Exalted Orb", True)
          and bag.pick_name(["Perfect Exalted Orb", "Exalted Orb"], 0) == ("Exalted Orb", True)
          and bag.pick_name(["Perfect Regal Orb", "Regal Orb"], 2) == ("Regal Orb", False))
    check("gem levels", bag.pick_name(["Uncut Skill Gem (Level 6)", "Uncut Skill Gem (Level 7)"], 7) == ("Uncut Skill Gem (Level 7)", True)
          and not bag.pick_name(["Uncut Skill Gem (Level 6)", "Uncut Skill Gem (Level 7)"], 0)[1])
    known = [bag.read_mark(dots, letters) for letters in (bag.ROMAN,) for dots in letters.values()]
    check("every sample is itself", "".join(text for text, _ in known) == "".join(bag.ROMAN))
    cell = {"x": 0, "y": 0, "look": bag.base64.b64encode(bytes(
        value for y in range(72) for x in range(72) for value in icons.fine[where["Divine Orb"]][(y // 3 * 24 + x // 3) * 4:][:3])).decode()}
    check("a number that was not read asks for a look", bag.recognise({"cells": [cell], "marks": []}, icons) == ({"Divine Orb": [1, False]}, 0))
    lit = []
    for y in range(72):
        for x in range(72):
            *colour, alpha = icons.fine[where["Artificer's Shard"]][(y // 3 * 24 + x // 3) * 4:][:4]
            lit += [min(255, int(part * 1.27 + (1 - alpha / 255) * under)) for part, under in zip(colour, (5, 35, 3))]
    index, sure = icons.find(bytes(lit), 0)
    check("a thing lit up under the cursor", index == where["Artificer's Shard"] and sure)
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        if READER.is_file():
            wanted = {"Exalted Orb": 7, "Divine Orb": 2, "Lesser Body Rune": 13, "Lesser Mind Rune": 5, "Gemcutter's Prism": 1,
                      "Artificer's Orb": 4680, "Orb of Augmentation": 29}
            cells = {(i % 12, i // 12 + 1): (where[name], count, "") for i, (name, count) in enumerate(wanted.items())}
            cells[9, 3] = (where["Perfect Exalted Orb"], 3, "III")
            cells[11, 4] = (where["Uncut Skill Gem (Level 19)"], 0, "XIX")
            for tall in (1440, 1080, 2160):
                draw(folder / "a.png", icons, cells, tall)
                answer = look_at(folder / "a.png", tall)
                found, unknown = bag.recognise(answer, icons)
                right = {**wanted, "Perfect Exalted Orb": 3, "Uncut Skill Gem (Level 19)": 1}
                check(f"picture of height {tall}: grid and cells", len(answer["cells"]) == len(cells) and unknown == 0)
                check(f"picture of height {tall}: names and numbers", found.keys() == right.keys() and all(
                    count == right[name] or tall < 1440 and not sure for name, (count, sure) in found.items()))
                if {name: count for name, (count, _) in found.items()} != right:
                    print("   ", found)
            glow, numbers = where["Greater Stone Rune"], [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 14, 17, 22, 40, 47, 71, 74, 226, 999]
            for tall in (1440, 1080):
                draw(folder / "d.png", icons, {(i % 12, i // 12): (glow, count, "") for i, count in enumerate(numbers)}, tall)
                read = [bag.read_count(bag.base64.b64decode(cell["look"]))[0] for cell in look_at(folder / "d.png", tall)["cells"]]
                check(f"numbers over a glowing rune, height {tall}", read == [str(count) for count in numbers])
                if read != [str(count) for count in numbers]:
                    print("   ", read)
            full = {(i % 12, i // 12): (i * 9, 1, "") for i in range(60)}
            draw(folder / "b.png", icons, full, 1440)
            found, unknown = bag.recognise(look_at(folder / "b.png", 1440), icons)
            good = sum(any(name in found for name in icons.names[i * 9]) for i in range(60))
            check(f"full inventory: {good} of 60", good >= 56)
            write_png(folder / "c.png", 900, 400, bytearray(random.Random(2).randbytes(900 * 400 * 3)))
            check("no inventory", not look_at(folder / "c.png", 1440)["cells"])
        else:
            print("build/ScreenText.exe is missing: pictures were not checked")

        path = folder / "Client.txt"
        line = '2026/12/21 08:59:14 1 2 [DEBUG Client 3] Generating level 65 area "{}" with seed {}\n'
        path.write_text("[SCENE] Set Source [Крипта]\n" + line.format("HideoutShoreline", 1), encoding="utf-8")
        areas = AreaLog(path)
        check("current area first", areas.poll() == [("HideoutShoreline", "1")] and areas.russian)
        with path.open("a", encoding="utf-8") as file:
            file.write(line.format("MapCrypt", 7) + '2026/12/21 Generating level 65 area "MapHal')
        check("only whole new lines", areas.poll() == [("MapCrypt", "7")] and areas.poll() == [])

        now = [1000.0]
        log = FarmLog(folder / "farm.json", lambda: now[0])
        log.enter("HideoutShoreline", 1)
        log.start("X")
        for area, seed, wait in (("MapCrypt", 7, 300), ("HideoutShoreline", 1, 60), ("MapCrypt", 7, 100), ("G6_town", 2, 40),
                                 ("Map_HildaCampsite", 3, 40), ("MapSuburb", 8, 200)):
            log.enter(area, seed)
            now[0] += wait
        check("maps and time outside", log.active["maps"] == 2 and log.away() == 600 and log.seconds() == 740)
        log.pause()
        now[0] += 500
        log.enter("MapForge", 9)
        check("nothing is counted on pause", log.active["maps"] == 2 and log.away() == 600)
        log.save()
        again = FarmLog(folder / "farm.json", lambda: now[0])
        check("kept after restart", again.active["maps"] == 2 and again.away() == 600)
        log.start("X")
        check("map entered on pause counts after it", log.active["maps"] == 3)
        log.finish()
        check("maps of a strategy", log.maps("x") == (3, 600) and FarmLog(folder / "farm.json").past[0]["maps"] == 3)
        old = folder / "old.json"
        old.write_text(json.dumps({"active": None, "past": [{"id": "a", "name": "Y", "started": 1, "seconds": 5, "items": []}]}))
        check("sessions of older versions", FarmLog(old).maps("Y") == (0, 0) and len(FarmLog(old).past) == 1)

        root = tk.Tk()
        root.withdraw()
        log = FarmLog(folder / "farm2.json", lambda: now[0])
        window = MainWindow(root, "x", Settings(folder / "ui.json"), lambda c: None, game="poe2", farm=log,
                            strategies_path=folder / "s.json")
        farm = window.farm
        items = [{"name": name, "value": value, "category": "Currency", "volume": 9999}
                 for name, value in (("Divine Orb", 100.0), ("Exalted Orb", 1.0), ("Scroll of Wisdom", 0.01))]
        window.set_book(PriceBook("poe2", {"league": "L", "updated": 1, "primary": "exalted", "rates": {"divine": 0.01}, "items": items}))
        farm.show_bag({"Exalted Orb": [5, True], "Scroll of Wisdom": [40, True]}, 0)
        farm.remember_bag()
        farm.show_bag({"Exalted Orb": [12, True], "Scroll of Wisdom": [40, True], "Divine Orb": [2, False]}, 3)
        check("only what is new, dearest first", [(row["name"], row["count"].get()) for row in farm.bag["rows"]] ==
              [("Divine Orb", "2"), ("Exalted Orb", "7")])
        farm.bag["rows"][0]["count"].set("x")
        check("a bad number stops adding", not farm.bag["take"].enabled)
        farm.bag["rows"][0]["count"].set("1")
        farm.render()
        check("other events keep the list", farm.bag and farm.bag["rows"][0]["count"].get() == "1")
        farm.set_stash(False)
        farm.take_bag()
        check("added to the session", total(log.active) == 107 and log.running and farm.bag is None)
        farm.show_bag({"Exalted Orb": [13, True], "Divine Orb": [2, True]}, 0)
        check("not counted twice without the stash", [(row["name"], row["count"].get()) for row in farm.bag["rows"]] == [("Exalted Orb", "1")])
        farm.skip("Exalted Orb")
        check("skipped things", farm.bag["rows"] == [] and not farm.bag["take"].enabled)
        farm.unskip()
        farm.set_stash(True)
        farm.take_bag()
        farm.show_bag({"Exalted Orb": [4, True]}, 0)
        check("after the stash everything is new", farm.bag["rows"][0]["count"].get() == "4")
        farm.close_bag()
        log.finish()
        farm.entered("MapCrypt", 5)
        check("no start without the tick", not log.running)
        farm.set_auto(True)
        farm.entered("HideoutShoreline", 1)
        check("the hideout starts nothing", not log.running)
        farm.entered("MapCrypt", 6)
        check("a map starts the timer", log.running and log.active["maps"] == 1)
        root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
