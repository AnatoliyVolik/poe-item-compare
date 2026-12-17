"""Checks item comparison through Path of Building for PoE 2 on a fresh character."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from compare import Comparator  # noqa: E402
from games import game_for_window  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def item(item_class, name, base, *mods):
    lines = [f"Item Class: {item_class}", "Rarity: Rare", name, base, "--------",
             "Requirements:", "Level: 1", "--------", "Item Level: 80", "--------"]
    return "\n".join(lines + list(mods))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    check("PoE 2 window detected", game_for_window("PathOfExileSteam.exe", "Path of Exile 2") == "poe2")
    check("PoE 1 window detected", game_for_window("PathOfExile_x64.exe", "Path of Exile") == "poe1")
    check("other window ignored", game_for_window("notepad.exe", "Path of Exile 2") is None)

    comparator = Comparator("poe2")
    comparator.new_build()
    check("PoB 2 version", comparator.host.eval("return launch.versionNumber").startswith("0."))

    life_ring = item("Rings", "Life Loop", "Iron Ring", "+80 to maximum Life", "+30% to Fire Resistance")
    result = comparator.compare(life_ring)
    slots = {option["slot"] for option in result.get("options", [])}
    check("ring fits ring slots", {"Ring 1", "Ring 2"} <= slots)
    best = result["options"][0]
    print(f"   ring: {best['slot']} EHP {best['ehp_pct']:+.1f}% DPS {best['dps_pct']:+.1f}%")
    check("life ring raises EHP", best["ehp_pct"] > 0)

    check("equip ring", comparator.equip(life_ring, "Ring 1"))
    check("gear shows ring", any(e["slot"] == "Ring 1" and e["item"].startswith("Life Loop") for e in comparator.gear()))
    same = comparator.compare(life_ring)
    ring1 = next(o for o in same["options"] if o["slot"] == "Ring 1")
    check("same ring in same slot changes nothing", abs(ring1["ehp_pct"]) < 0.01 and abs(ring1["dps_pct"]) < 0.01)

    mace = item("One Hand Maces", "Test Club", "Wooden Club", "Adds 20 to 40 Physical Damage")
    result = comparator.compare(mace)
    weapon = [o for o in result["options"] if o["slot"].startswith("Weapon")]
    check("mace fits a weapon slot", weapon)
    if weapon:
        print(f"   mace: {weapon[0]['slot']} DPS {weapon[0]['dps_pct']:+.1f}% (before {weapon[0]['before']['DPS']:.1f})")
        check("mace raises DPS", weapon[0]["dps_pct"] > 0)

    charm = "\n".join(["Item Class: Charms", "Rarity: Magic", "Ruby Charm", "--------", "Requirements:",
                       "Level: 1", "--------", "Item Level: 80"])
    result = comparator.compare(charm)
    check("charm is recognised", "error" not in result)
    print("   charm:", result.get("type"), [o["slot"] for o in result.get("options", [])])

    check("unknown text rejected", "error" in comparator.compare("Item Class: Rings\nRarity: Rare\nX\nNo Such Base"))
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
