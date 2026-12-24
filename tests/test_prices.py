"""Checks price lookup by copied text and by text read from the screen (no network)."""
import pathlib
import subprocess
import sys
import tempfile
import json
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
from fetch_prices import manual_items  # noqa: E402
from i18n import t  # noqa: E402
from overlay import price_card  # noqa: E402
from price_panel import has_best, sentence_end, tag_place  # noqa: E402
from prices import PriceBook, PriceStore, fold  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def item(name, value, category="Currency", volume=100, **more):
    return {"name": name, "value": value, "category": category, "volume": volume, **more}


DATA = {"league": "Test", "updated": int(time.time()), "primary": "divine", "rates": {"exalted": 300, "chaos": 20},
        "items": [
            item("Divine Orb", 1), item("Chaos Orb", 0.05), item("Greater Chaos Orb", 0.2), item("Exalted Orb", 1 / 300),
            item("Perfect Flux", 14.4, "Expedition"), item("Void Flux", 0.13, "Expedition"),
            item("Blazing Flux", 0.076, "Expedition"), item("Iron Rune", 0.001, "Runes", 0.1),
            item("Verisium", 0.0001, "Verisium"), item("The Runefather's Alloy", 0.14, "Verisium"),
            item("Uncut Skill Gem (Level 19)", 0.08, "UncutGems"), item("Uncut Skill Gem (Level 20)", 2.95, "UncutGems"),
        ]}


def line(text, x=100, y=100, lang="ru", height=20):
    words, left = [], x
    for word in text.split():
        words.append([word, left, y, len(word) * 10, height])
        left += len(word) * 10 + 8
    return {"lang": lang, "words": words}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    book = PriceBook("poe2", DATA)
    ru = {entry["name"]: entry["ru"] for entry in book.items}
    check("currency names have Russian names", all(ru.values()))
    check("formats", (book.format(14.4), book.format(0.13), book.format(1 / 300)) == ("14.4 div", "2.6 chaos", "1 ex"))

    check("large prices in full", (book.format(1330), book.format(99.96)) == ("1330 div", "100 div"))

    copied = f"Класс предмета: Валюта\nРедкость: Валюта\n{ru['Chaos Orb']}\n--------\nРазмер стопки: 7/20\n--------\nтекст"
    entry = book.for_item_text(copied)
    check("copied stack", entry["name"] == "Chaos Orb" and entry["count"] == 7 and abs(entry["total"] - 0.35) < 1e-9)
    check("copied English item", book.for_item_text("Item Class: X\nRarity: Currency\nDivine Orb\n--------\n")["name"] == "Divine Orb")
    check("copied rare item has no price", book.for_item_text("Item Class: Rings\nRarity: Rare\nX Y\nIron Ring\n") is None)

    found = book.find([line("3x " + ru["Void Flux"], y=100), line(ru["Perfect Flux"], y=200),
                       line(ru["Blazing Flux"] + " x12", y=300), line("Инвентарь", y=400), line("Выберите награду", y=20)])
    check("rewards ranked by total", [e["name"] for e in found] == ["Perfect Flux", "Blazing Flux", "Void Flux"])
    check("counts", [e["count"] for e in found] == [1, 12, 3])

    found = book.find([line(ru["Greater Chaos Orb"]), line(ru["Chaos Orb"], y=300)])
    check("longer name wins", [e["name"] for e in found] == ["Greater Chaos Orb", "Chaos Orb"])
    wrong = ru["Perfect Flux"].replace("о", "o").replace("е", "e", 1).replace("ш", "щ")
    check("OCR slips tolerated", [e["name"] for e in book.find([line(wrong)])] == ["Perfect Flux"])
    father = ru["The Runefather's Alloy"].split()
    wrapped = [line(" ".join(father[:2]), y=100), line(" ".join(father[2:]), y=124)]
    check("wrapped name", [e["name"] for e in book.find(wrapped)] == ["The Runefather's Alloy"])
    check("count in its own box", book.find([line("5x", x=60), line(ru["Void Flux"], x=100)])[0]["count"] == 5)
    both = [line(ru["Void Flux"]), line("Void Flux", lang="en-US")]
    check("two OCR languages give one find", len(book.find(both)) == 1)
    check("English client", [e["title"] for e in book.find([line("2x Divine Orb", lang="en-US")])] == ["Divine Orb"])
    check("one-word name inside a sentence ignored", not book.find([line("добудьте " + ru["Verisium"] + " для кузнеца")]))
    check("plain text ignored", not book.find([line("Требуется: Уровень 17, 19 Ловк, 19 Инт"), line("Быстрое перемещение")]))

    gem = ru["Uncut Skill Gem (Level 19)"]
    name = gem.split(" (")[0]
    check("gem level from the line", book.find([line(gem)])[0]["value"] == 0.08)
    check("gem level 20", book.find([line(f"{name} (уровень 20)")])[0]["value"] == 2.95)
    unknown = book.find([line(name)])[0]
    check("gem without level shows a range", unknown["max"] == 2.95 and book.price_label(unknown).startswith("від"))

    combos = ("Поддержка: Исцеляющие руны", "Умение: Падение небес", "Умение: Каскад Трискелиона",
              "Умение: Рунное отведение", "Умение: Силовые линии", "Умение: Обмен анимой")
    found = book.find([line(text, y=100 + 60 * i) for i, text in enumerate(combos)])
    check("runeshape gems are recognised without a price", len(found) == 6 and all(e["unpriced"] for e in found)
          and {book.price_label(e) for e in found} == {t("без ціни")} and not has_best(found))
    found = book.find([line("Умение: Падение небес"), line("Сфера хаоса", y=200)])
    check("priced reward stays above an unpriced gem", [e["name"] for e in found] == ["Chaos Orb", "Skyfall"] and has_best(found))
    check("gem level next to the name", len(book.find([line("Умение: Падение небес (уровень 20)")])) == 1)
    levels = [text.replace("Умение:", "Уровень умения 20:") for text in combos[1:]] + ["Уровень умения 20: Отталкивание"]
    found = book.find([line(text, y=100 + 60 * i) for i, text in enumerate(levels)])
    check("gem reward of level 20: one gem, not twenty", len(found) == 6 and {e["count"] for e in found} == {1})
    check("English gem reward of level 20", [(e["name"], e["count"]) for e in
          book.find([line("Skill Level 20: Skyfall", lang="en-US")])] == [("Skyfall", 1)])
    check("misread words before a gem", [(e["name"], e["count"]) for e in
          book.find([line("ровень умения 20: Рунное отведение")])] == [("Runic Reprieve", 1)])
    check("one-word gem needs its prefix", len(book.find([line("Skill: Skyfall", lang="en-US")])) == 1
          and not book.find([line("Отталкивание")]))
    check("gem name inside a description ignored", not book.find([line("вызывает дождь клинков вокруг героя")]))
    copied = "Класс предмета: Камни умений\nРедкость: Камень\nПадение небес\n--------\nУровень: 16"
    check("copied gem: known to the price key only", book.for_item_text(copied, unpriced=True)["unpriced"]
          and book.for_item_text(copied) is None)
    dated = PriceBook("poe2", {**DATA, "manual": [{"name": "Skyfall", "value": 0.0025, "seen": "2026-12-22"}]})
    found = dated.find([line(text, y=100 + 60 * i) for i, text in enumerate(combos)])
    check("hand-checked price comes first and shows its date", found[0]["name"] == "Skyfall"
          and dated.price_label(found[0]) == "0.75 ex · 22.12" and has_best(found))
    check("other gems stay without a price", [dated.price_label(e) for e in found[1:]] == [t("без ціни")] * 5)
    check("dated gem is in the price list", [e["name"] for e in dated.items if e.get("seen")] == ["Skyfall"])
    check("dated gem inside a description ignored", not dated.find([line("вызывает падение небес вокруг героя")]))
    table = {"league": "Test", "prices": {"Skyfall": [2, "Exalted Orb", "2026-12-22"], "Divine Orb": [1, "Exalted Orb", "2026-12-22"]}}
    check("fetcher: today's rate, poe.ninja's own price wins", manual_items(table, "Test", DATA["items"])
          == [{"name": "Skyfall", "value": 2 / 300, "seen": "2026-12-22"}])
    check("fetcher: prices of another league are dropped", manual_items(table, "Next", DATA["items"]) == [])
    card = price_card(book, book.find([line("Умение: Обмен анимой"), line("Умение: Обмен анимой", y=300)]))
    check("a gem seen twice takes one row in the card", len(card["prices"]) == 1 and not card["best"])
    check("gems without a price stay out of the price list", not any(e.get("unpriced") for e in book.items))

    with tempfile.TemporaryDirectory() as folder:
        source = pathlib.Path(folder) / "poe2-src.json"
        source.write_text(json.dumps(DATA), encoding="utf-8")
        store = PriceStore("poe2", pathlib.Path(folder) / "cache", source.as_uri())
        check("store downloads", store.refresh() and store.book.league == "Test")
        check("no second download right away", not store.refresh())
        offline = PriceStore("poe2", pathlib.Path(folder) / "cache", "file:///missing.json")
        check("offline keeps old prices", not offline.refresh() and offline.book and offline.error)
    area, size, name = (1000, 500), (100, 30), (700, 100, 180, 20)
    check("tag right of the name", tag_place(name, size, area, [name]) == (889, 95))
    check("tag below when the right is taken", tag_place(name, size, area, [name, (890, 90, 50, 50)])[1] == 127)
    edge = (850, 100, 140, 20)
    check("tag stays inside the window", tag_place(edge, size, area, [edge])[0] + 100 <= 1000)
    queue = tag_place(name, size, area, [name, (890, 90, 50, 50)], 940)
    check("tag of a line that ends at the edge stays inside", queue[0] + size[0] <= area[0])
    wide = (2000, 1000)
    queue = tag_place(name, size, wide, [name, (890, 90, 50, 50)], 940)
    check("tag after the line text", queue[0] == 949)
    first = (*queue, *size)
    check("second tag queues behind", tag_place(name, size, wide, [name, (890, 90, 50, 50), first], 940, [first])[0]
          == 949 + size[0] + 4)
    check("the line ends before a far column", sentence_end((100, 100, 200, 20), [
        (310, 100, 10, 20), (330, 100, 150, 20), (700, 100, 100, 20), (100, 140, 900, 20)]) == 480)

    # "Greater Essence of Battle and Perfect Essence of Battle" in one line, with icons between the names.
    essences = PriceBook("poe2", {**DATA, "items": [item(f"{kind}Essence of {what}", value, "Essences")
                         for value, kind in ((0.1, "Greater "), (0.2, "Perfect "), (0.3, "")) for what in ("Battle", "Haste")]})
    names = {entry["name"]: entry["ru"] for entry in essences.items}
    greater, perfect = names["Greater Essence of Battle"], names["Perfect Essence of Battle"]

    def found(*lines):
        return sorted((entry["name"], entry["unsure"]) for entry in essences.find(list(lines)))

    both = [("Greater Essence of Battle", False), ("Perfect Essence of Battle", False)]
    check("two names in one line", found(line(f"{greater} и {perfect}")) == both)
    whole = line(f"{greater} и {perfect}")
    torn = {"lang": "ru", "words": whole["words"][:4] + whole["words"][5:]}
    look = whole["words"][4]
    foreign = {"lang": "en-US", "words": [["NCOBeP11JeHHag", *look[1:]]]}
    check("a word lost beside an icon comes from the other language", found(torn, foreign) == both)
    check("a hole in a line makes the name unsure", ("Essence of Battle", True) in found(torn))
    haste = names["Perfect Essence of Haste"].split()
    short = [("Greater Essence of Haste", False), ("Perfect Essence of Haste", False)]
    for joint in ("/", "А", "*", "/ "):
        text = " ".join([f"{greater.split()[0]}{joint}{haste[0]}", *haste[1:]])
        check(f"shared ending after {joint!r}", found(line(text)) == short)

    check("fold joins alphabets", fold("Сфера xaoca") == fold("сфера хаоса"))

    for game in ("poe1", "poe2"):
        live = ROOT / "build" / "prices" / f"{game}.json"
        if not live.is_file():
            continue
        book = PriceBook(game, json.loads(live.read_text(encoding="utf-8")))
        wrong = [e["ru"] for e in book.items if e["ru"] and " " in e["ru"] and not e["category"].startswith("Unique")
                 and (book.find([line(e["ru"])]) or [{"name": None}])[0]["name"] != e["name"]]
        check(f"every live {game} currency name finds itself ({len(wrong)} wrong: {wrong[:5]})", not wrong)
        start = time.perf_counter()
        book.find([line(f"Случайный текст строки номер {i} в игре", y=i * 30) for i in range(120)])
        took = time.perf_counter() - start
        check(f"120 lines searched quickly ({took:.2f}s)", took < 1.5)
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
