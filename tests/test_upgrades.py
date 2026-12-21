"""Checks upgrade advice on the saved PoE 1 build (an empty character when there is none) and its trade search."""
import json
import pathlib
import sys
import tempfile
import tkinter as tk
from urllib.parse import unquote

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import overlay as O  # noqa: E402
from main_window import MainWindow  # noqa: E402
from settings import Settings  # noqa: E402
from upgrades import middle, tidy, upgrade_query, weights  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


class Book:
    def match(self, line):
        inverted = line.endswith("reduced cost")
        return [({"ids": {"explicit": ["explicit.stat_1" if inverted else "explicit.stat_2"]}, "inverted": inverted},
                 -10 if inverted else 20)]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    check("ranges", middle("+(8-12) to Strength") == "+10 to Strength" and tidy("(1.5-2)%") == "1.5-2%")
    mods = [{"gain": 5, "stats": [{"id": "1", "line": "10% reduced cost"}]},
            {"gain": 4, "stats": [{"id": "2", "line": "+20 to Strength"}]},
            {"gain": 9, "stats": [{"id": "2", "line": "a"}, {"id": "3", "line": "b"}]}]
    found = dict(weights({"mods": mods}, Book()))
    check("weight per point, two-line modifiers are skipped", found == {"explicit.stat_1": 0.5, "explicit.stat_2": 0.2})

    if not O.newest_build("poe1"):
        print("no saved build, the rest is skipped")
        return 1 if False in checks else 0
    with tempfile.TemporaryDirectory() as folder:
        engine = O.Engine("balanced", pathlib.Path(folder) / "gear.json")
        engine.refresh()
        before = engine.comparator.stats()
        slots, level, russian = engine.upgrades()
        check(f"slots found ({len(slots)}), biggest gap first", len(slots) > 5
              and [s["gap"] for s in slots] == sorted((s["gap"] for s in slots), reverse=True))
        check("the build is not changed", engine.comparator.stats() == before)
        check("no flasks and no second weapon set", not any(s["slot"].startswith("Flask") or "Swap" in s["slot"] for s in slots))
        top = slots[0]
        check("modifiers are useful and sorted", top["mods"] and all(m["gain"] > 0 for m in top["mods"])
              and top["mods"][0]["gain"] >= top["mods"][-1]["gain"])
        form = upgrade_query(top, "poe1", level, 5)["query"]
        check("search has the level, the budget and weights", form["filters"]["req_filters"]["filters"]["lvl"]["max"] == level
              and form["filters"]["trade_filters"]["filters"]["price"] == {"max": 5, "option": "divine"}
              and form["stats"][0]["type"] == "weight" and len(form["stats"][0]["filters"]) >= 3)
        sums = [upgrade_query(top, "poe1", level, share=share)["query"]["stats"][0]["value"]["min"] for share in (0, 0.2, 0.55)]
        check(f"a bigger improvement needs a bigger sum {sums}", 1 <= sums[0] < sums[1] < sums[2])
        check("the best weight is 100", max(abs(f["value"]["weight"]) for f in form["stats"][0]["filters"]) == 100)

        root = tk.Tk()
        root.withdraw()
        sent, urls = [], []
        window = MainWindow(root, "x", Settings(pathlib.Path(folder) / "ui.json"), sent.append)
        panel = window.upgrades
        panel.open_url = urls.append
        panel.set_ready(True)
        check("nothing is calculated while the tab is closed", sent == [])
        window.select("upgrades")
        check("opening the tab starts the calculation once", sent == [("upgrades",)])
        panel.set_league("Covens")
        panel.show(slots, level, russian)
        panel.budget.set("2,5")
        panel.search(top)
        sent_form = json.loads(unquote(urls[0].split("?q=")[1]))["query"]
        check("search opens with the typed budget", sent_form["filters"]["trade_filters"]["filters"]["price"]["max"] == 2.5)
        check("every filter group is switched on", all(group["disabled"] is False for group in
                                                       (*sent_form["filters"].values(), *sent_form["stats"])))
        root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
