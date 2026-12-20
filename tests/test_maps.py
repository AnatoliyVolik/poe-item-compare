"""Checks the map danger card: recognition, directions, automatic levels and the player's own levels."""
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from maps import RULES, MapRules, judge_map, map_card, parse_map, rule_for, signed, special_level  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def text(item_class, rarity, names, mods):
    return "\n".join([item_class, rarity, *names, "--------", "Item Level: 80", "--------", *mods])


TRAITS = dict.fromkeys(("Physical", "Fire", "Cold", "Lightning", "Chaos", "Life", "EnergyShield", "Mana", "LifeRegenRecovery",
                        "EnergyShieldRegenRecovery", "LifeLeechGainRate", "ManaLeechGainRate", "ManaCost", "TotalDPS",
                        "TotalDot", "IgniteDPS", "PoisonDPS", "BleedDPS", "CombinedDPS"), 0)


class FakeBuild:
    def map_effects(self, groups):
        return {"base": [100, 100], "each": [[100, 70] if g and g[0]["stat"] == "Damage" else [100, 100] for g in groups],
                "all": [100, 70]}

    def traits(self):
        return {**TRAITS, "Fire": 90, "Physical": 10, "TotalDPS": 1000, "Life": 1000}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    english = text("Item Class: Maps", "Rarity: Rare", ["Grim Gyre", "Map (Tier 14)"],
                   ["Monsters reflect 18% of Elemental Damage", "Monsters reflect 18% of Physical Damage",
                    "25% increased Monster Damage", "Area is inhabited by Skeletons", "Monsters cannot be Leeched from"])
    found = parse_map(english, "poe1")
    ids = [mod["rule"][0] for mod in found["mods"]]
    check("English map", ids == ["reflect_elem", "reflect_phys", "damage", "no_leech"] and found["rarity"] == "RARE")
    russian = text("Класс предмета: Путевые камни", "Редкость: Редкий", ["Ужас бездны", "Путевой камень (Ур. 12)"],
                   ["Скорость восстановления здоровья и энергетического щита игроков на 60% меньше",
                    "Урон монстров пробивает 15% сопротивлений стихиям", "Монстры танцуют 5 раз"])
    ru = parse_map(russian, "poe2")
    check("Russian waystone", [mod["rule"][0] for mod in ru["mods"]] == ["recovery", "penetration"])
    check("direction comes from the Russian line", ru["mods"][0]["value"] == -60)
    check("unknown line is reported", ru["unknown"] == ["Монстры танцуют 5 раз"])
    check("other items are not maps", parse_map(text("Item Class: Rings", "Rarity: Rare", ["Map Ring", "Coral Ring"], []), "poe1") is None
          and parse_map("", "poe1") is None and parse_map(None, "poe2") is None)
    check("every rule has an own id", len({rule[0] for rule in RULES}) == len(RULES))
    check("signs", signed("a", "Players have 30% less Armour") == -30 and signed("a", "Players have -9% to all maximum Resistances") == -9)
    check("no rule for neutral lines", rule_for("Area is inhabited by Skeletons") is None)

    mods, dps, ehp = judge_map(found, FakeBuild(), {})
    levels = {mod["id"]: mod["level"] for mod in mods}
    check("levels follow the build", levels == {"reflect_elem": "danger", "reflect_phys": "watch", "damage": "danger", "no_leech": "ok"})
    check("the worst comes first", [mod["level"] for mod in mods] == ["danger", "danger", "watch", "ok"] and round(ehp) == -30)
    card, full = map_card(found, mods, dps, ehp, ""), map_card(found, mods, dps, ehp, "", True)
    check("short card hides unimportant lines", len(card["map"]) == 3 and len(full["map"]) == 4 and card["tone"] == "worse")
    own, _, _ = judge_map(found, FakeBuild(), {"reflect_elem": "ok", "no_leech": "danger"})
    check("the player's level wins", {m["id"]: m["level"] for m in own}["reflect_elem"] == "ok" and own[0]["level"] == "danger")
    check("regeneration matters without mana leech", special_level("no_regen", {}, {**TRAITS, "ManaCost": 5})[0] == "danger")
    check("bonus on players is not a danger", judge_map(
        {"mods": [{"text": "", "english": "", "rule": next(r for r in RULES if r[0] == "flasks"), "value": 30}]}, FakeBuild(), {})[0][0]["level"] == "ok")
    with tempfile.TemporaryDirectory() as folder:
        rules = MapRules(pathlib.Path(folder) / "maps.json")
        rules.set("crit", "danger")
        rules.set("area", "watch")
        rules.set("area", "auto")
        check("levels are saved", MapRules(pathlib.Path(folder) / "maps.json").levels == {"crit": "danger"})
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
