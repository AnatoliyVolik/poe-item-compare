"""Checks that copied items become the right trade site searches. Nothing is sent anywhere."""
import json
import pathlib
import sys
import time
from urllib.parse import unquote

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from trade import book_for, default_matches, parse_item, query, search_url  # noqa: E402
from translate import Translator  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def item(language, kind, rarity, *lines):
    first = ("Item Class: ", "Rarity: ") if language == "en" else ("Класс предмета: ", "Редкость: ")
    return "\n".join([first[0] + kind, first[1] + rarity, *lines])


def stats_of(search):
    group = search["query"]["stats"][0]
    return {entry["id"].split(".", 1)[1]: entry.get("value") for entry in group["filters"]}, group


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for game in ("poe1", "poe2"):
        started = time.perf_counter()
        book_for(game)
        check(f"{game}: dictionary loads in {time.perf_counter() - started:.2f} s", time.perf_counter() - started < 3)
        base = next(name for name, ref in Translator(game).bases.items() if ref == "Sapphire Ring")
        english = parse_item(item("en", "Rings", "Rare", "Doom Loop", "Sapphire Ring", "--------", "Item Level: 80",
                                  "--------", "+25% to Cold Resistance (implicit)", "--------", "+70 to maximum Life",
                                  "+30% to Lightning Resistance", "+20% to Fire Resistance", "+17% to Chaos Resistance",
                                  "+40 to maximum Mana"), game)
        russian = parse_item(item("ru", "Кольца", "Редкий", "Кольцо Гибели", base, "--------", "Уровень предмета: 80",
                                  "--------", "+25% к сопротивлению холоду (implicit)", "--------",
                                  "+70 к максимуму здоровья", "+30% к сопротивлению молнии", "+20% к сопротивлению огню",
                                  "+17% к сопротивлению хаосу", "+40 к максимуму маны"), game)
        found, group = stats_of(query(english, 9))
        check(f"{game}: life and resistances are added up", found["pseudo_total_life"] == {"min": 63}
              and found["pseudo_total_elemental_resistance"] == {"min": 67}
              and found["pseudo_total_chaos_resistance"] == {"min": 15} and len(found) == 4 and group["type"] == "and")
        check(f"{game}: Russian copy gives the same search", query(russian, 9) == query(english, 9))
        check(f"{game}: rare ring is searched by category", query(english, 9)["query"]["filters"]["type_filters"]["filters"]
              ["category"]["option"] == "accessory.ring" and "type" not in query(english, 9)["query"])
        check(f"{game}: own base on request", query(russian, 9, True)["query"]["type"] == base)
        check(f"{game}: similar items may miss one line", default_matches(english["rows"]) == 3
              and stats_of(query(english, 3))[1]["value"] == {"min": 3})
        url, form = search_url(russian, "Covens", 3), query(russian, 3)
        for group in (*form["query"].get("filters", {}).values(), *form["query"]["stats"]):
            group["disabled"] = False  # Otherwise the site opens the filters switched off.
        check(f"{game}: address opens the site with the form ({len(url)} chars)",
              url.startswith("https://ru.pathofexile.com/trade" + ("2/search/poe2/" if game == "poe2" else "/search/") + "Covens?q=")
              and json.loads(unquote(url.split("?q=")[1])) == form and len(url) < 2000)
        check(f"{game}: not an item", parse_item("hello", game) is None and parse_item("", game) is None
              and parse_item(None, game) is None)

    unique = parse_item(item("en", "Belts", "Unique", "Mageblood", "Heavy Belt", "--------", "+30 to Strength (implicit)",
                             "--------", "+40 to Dexterity"), "poe1")
    search = query(unique, 0)["query"]
    check("unique is searched by name", search["name"] == "Mageblood" and search["type"] == "Heavy Belt" and "stats" not in search)

    sword = parse_item(item("en", "One Hand Swords", "Rare", "Doom Edge", "Corsair Sword", "--------", "One Handed Sword",
                            "Physical Damage: 100-200 (augmented)", "Attacks per Second: 2.00 (augmented)", "--------",
                            "Item Level: 80", "--------", "150% increased Physical Damage", "20% increased Attack Speed",
                            "+30% to Global Critical Strike Multiplier"), "poe1")
    search = query(sword, 9)["query"]
    check("weapon is searched by its DPS", search["filters"]["weapon_filters"]["filters"] == {"pdps": {"min": 270}})
    check("lines inside the DPS are off", [row["on"] for row in sword["rows"]] == [True, False, False, True])
    helmet = parse_item(item("en", "Helmets", "Rare", "Doom Crown", "Rusted Greathelm", "--------", "Armour: 500 (augmented)",
                             "--------", "Item Level: 80", "--------", "+100 to Armour", "+50 to maximum Life"), "poe2")
    check("PoE 2 armour uses its own filter group",
          query(helmet, 9)["query"]["filters"]["equipment_filters"]["filters"] == {"ar": {"min": 450}})

    # "Inverted" lines: less is better, and the site counts in the other direction.
    book = book_for("poe2")
    less, more = book.match("10% reduced Charm Charges used")[0], book.match("10% increased Charm Charges used")[0]
    check("inverted line, English", less[1] == -10 and more[1] == 10)
    ru = book.match("10% уменьшение количества используемых зарядов оберегов")[0]
    check("inverted line, Russian", ru[1] == -10 and ru[0]["ids"] == less[0]["ids"])
    check("translator keeps the direction", Translator("poe2").stat("10% уменьшение количества используемых зарядов оберегов")
          == "10% reduced Charm Charges used")
    check("translator keeps the direction, PoE 1", Translator("poe1").stat("На 15% меньше шанса критического удара")
          == "15% less Critical Strike Chance")
    check("fixed numbers in a line", Translator("poe2").stat("От 12 до 15 урона от огня шипами за каждые 100 максимума здоровья")
          == "12 to 15 Fire Thorns damage per 100 maximum Life"
          and Translator("poe2").stat("От 12 до 15 урона от огня шипами за каждые 50 максимума здоровья") is None)
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
