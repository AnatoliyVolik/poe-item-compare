"""Checks crafting advice: free places, modifiers already present, weak lines."""
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import overlay as O  # noqa: E402
from crafting import limits, skeleton  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


HELMET = "\n".join(["Item Class: Helmets", "Rarity: Rare", "Doom Crown", "Iron Circlet", "--------", "Item Level: 70",
                    "--------", "+50 to maximum Life", "+30 to maximum Mana", "+20% to Fire Resistance", "+18% to Cold Resistance"])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    check("same modifier, other numbers", skeleton("+(8-12) to Strength") == skeleton("+10 to Strength") == "# to Strength")
    check("places", (limits("Helmet"), limits("Jewel"), limits("Flask")) == (3, 2, 1))
    if not O.newest_build("poe1"):
        print("no saved build, the rest is skipped")
        return 1 if False in checks else 0
    with tempfile.TemporaryDirectory() as folder:
        engine = O.Engine("balanced", pathlib.Path(folder) / "gear.json")
        engine.refresh()
        before = engine.comparator.stats()
        card = engine.craft_card_for(HELMET)
        advice = card["craft"]
        check("free places", advice["free"] == {"Prefix": 1, "Suffix": 1})
        texts = [mod["text"] for side in ("Prefix", "Suffix") for mod in advice[side]["mods"]]
        check("modifiers on the item are not offered again", texts and not any(
            skeleton(text.replace("-", "")) in ("# to maximum Life", "#% to Fire Resistance") for text in texts))
        check("every offer helps", all(mod["gain"] > 0 for side in ("Prefix", "Suffix") for mod in advice[side]["mods"]))
        check("mana is the weakest line", advice["weak"][0]["text"] == "+30 to maximum Mana")
        check("corrupted items are marked", engine.craft_card_for(HELMET + "\n--------\nCorrupted")["tone"] == "worse")
        low = HELMET.replace("Item Level: 70", "Item Level: 5")
        best = [max([m["gain"] for m in engine.craft_card_for(text)["craft"]["Suffix"]["mods"]] or [0]) for text in (low, HELMET)]
        check("item level limits the tiers", best[0] < best[1])
        check("not an item", engine.craft_card_for("hello")["rows"] == [])
        check("the build is not changed", engine.comparator.stats() == before)
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
