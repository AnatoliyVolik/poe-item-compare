"""Russian item text must give the same PoB result as the same item in English."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from compare import Comparator  # noqa: E402
from translate import Translator, looks_russian  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def russian(translator, english_base):
    return next(name for name, ref in translator.bases.items() if ref == english_base)


def russian_unique(translator, english_name):
    return next(name for name, ref in translator.uniques.items() if ref == english_name)


def same_result(comparator, english, russian_text, translator):
    text, missed = translator.translate(russian_text)
    if text is None:
        print("   untranslatable header")
        return False, missed
    a, b = comparator.compare(english), comparator.compare(text)
    if "error" in a or "error" in b:
        print("   error:", a.get("error"), b.get("error"))
        return False, missed
    pairs = {(o["slot"], round(o["dps_pct"], 3), round(o["ehp_pct"], 3)) for o in a["options"]}
    other = {(o["slot"], round(o["dps_pct"], 3), round(o["ehp_pct"], 3)) for o in b["options"]}
    if pairs != other:
        print("   EN:", sorted(pairs), "\n   RU:", sorted(other), "\n   text:", text.replace("\n", " | "))
    return pairs == other and bool(pairs), missed


def poe1():
    t = Translator("poe1")
    comparator = Comparator("poe1")
    builds = sorted((ROOT / "vendor" / "pob" / "Builds").rglob("*.xml"), key=lambda p: p.stat().st_mtime)
    comparator.load_xml(builds[-1].read_text(encoding="utf-8"))

    english = "\n".join(["Item Class: Rings", "Rarity: Rare", "Doom Loop", "Coral Ring", "--------",
                         "Requirements:", "Level: 30", "--------", "Item Level: 80", "--------",
                         "+25 to maximum Life (implicit)", "--------", "+70 to maximum Life",
                         "+30% to Lightning Resistance", "12% increased Physical Damage"])
    ring = russian(t, "Coral Ring")
    text = "\n".join(["Класс предмета: Кольца", "Редкость: Редкий", "Кольцо Гибели", ring, "--------",
                      "Требования:", "Уровень: 30", "--------", "Уровень предмета: 80", "--------",
                      "+25 к максимуму здоровья (implicit)", "--------", "+70 к максимуму здоровья",
                      "+30% к сопротивлению молнии", "12% увеличение физического урона"])
    check("Russian text detected", looks_russian(text) and not looks_russian(english))
    ok, missed = same_result(comparator, english, text, t)
    check("PoE 1 rare ring: same result", ok)
    check("PoE 1 rare ring: all lines translated", not missed)

    english = "\n".join(["Item Class: Rings", "Rarity: Rare", "Slow Loop", "Coral Ring", "--------",
                         "Item Level: 80", "--------", "+25 to maximum Life (implicit)", "--------",
                         "10% reduced Physical Damage"])
    text = "\n".join(["Класс предмета: Кольца", "Редкость: Редкий", "Кольцо", ring, "--------",
                      "Уровень предмета: 80", "--------", "+25 к максимуму здоровья (implicit)", "--------",
                      "10% уменьшение физического урона"])
    ok, _ = same_result(comparator, english, text, t)
    check("PoE 1 negated stat (reduced)", ok)

    belt = russian(t, "Leather Belt")
    english = "\n".join(["Item Class: Belts", "Rarity: Magic", "Leather Belt of the Whale", "--------",
                         "Item Level: 70", "--------", "+30 to maximum Life (implicit)", "--------",
                         "+40 to maximum Life"])
    text = "\n".join(["Класс предмета: Пояса", "Редкость: Волшебный", f"{belt} кита", "--------",
                      "Уровень предмета: 70", "--------", "+30 к максимуму здоровья (implicit)", "--------",
                      "+40 к максимуму здоровья"])
    ok, _ = same_result(comparator, english, text, t)
    check("PoE 1 magic belt: base found inside the name", ok)

    unique = russian_unique(t, "Tabula Rasa")
    robe = russian(t, "Simple Robe")
    english = "\n".join(["Item Class: Body Armours", "Rarity: Unique", "Tabula Rasa", "Simple Robe", "--------",
                         "Item Level: 80"])
    text = "\n".join(["Класс предмета: Нательные доспехи", "Редкость: Уникальный", unique, robe, "--------",
                      "Уровень предмета: 80", "--------", "Какой-то художественный текст."])
    ok, missed = same_result(comparator, english, text, t)
    check("PoE 1 unique: name translated", ok)
    check("flavour text not reported", not missed)

    unknown = "\n".join(["Класс предмета: Кольца", "Редкость: Редкий", "X", ring, "--------",
                         "+70 к максимуму здоровья", "Совершенно неизвестное свойство 5"])
    _, missed = t.translate(unknown)
    check("unknown mod line reported", missed == ["Совершенно неизвестное свойство 5"])
    rare = f"Класс предмета: Кольца\nРедкость: Редкий\nКольцо Гибели\n{ring}\n--------\n+70 к максимуму здоровья"
    check("rare name reaches PoB in Latin", "Koltso Gibeli" in t.translate(rare)[0])
    check("Russian name shown on the card", comparator.compare(t.translate(rare)[0])["item"].startswith("Koltso Gibeli"))
    check("Russian title kept for display", t.title(text) == f"{unique}, {robe}")
    check("unknown base rejected", t.translate("Класс предмета: Кольца\nРедкость: Редкий\nX\nНетакой базы")[0] is None)


def poe2():
    t = Translator("poe2")
    comparator = Comparator("poe2")
    comparator.new_build()
    ring = russian(t, "Iron Ring")
    english = "\n".join(["Item Class: Rings", "Rarity: Rare", "Life Loop", "Iron Ring", "--------",
                         "Requires: Level 30", "--------", "Item Level: 80", "--------",
                         "Adds 1 to 4 Physical Damage to Attacks (implicit)", "--------",
                         "+80 to maximum Life", "+30% to Fire Resistance"])
    implicit = next(text for text, (ref, _) in t.templates.items() if ref == "Adds # to # Physical Damage to Attacks")
    life = next(text for text, (ref, _) in t.templates.items() if ref == "# to maximum Life")
    fire = next(text for text, (ref, _) in t.templates.items() if ref == "#% to Fire Resistance")
    text = "\n".join(["Класс предмета: Кольца", "Редкость: Редкий", "Кольцо", ring, "--------",
                      "Требуется: Уровень 30", "--------", "Уровень предмета: 80", "--------",
                      implicit.replace("#", "1", 1).replace("#", "4", 1) + " (implicit)", "--------",
                      life.replace("#", "+80"), fire.replace("#", "+30")])
    ok, missed = same_result(comparator, english, text, t)
    check("PoE 2 rare ring: same result", ok)
    check("PoE 2 rare ring: all lines translated", not missed)
    trap = "\n".join(["Класс предмета: Ловушки", "Редкость: Редкий", "Духовный снаряд", "Ловушка в кувшине",
                       "--------", "Дарует умение: Ловушка со шрапнелью (implicit)",
                       "Дарует умение: Высвобождение токсинов 7 уровня (implicit)"])
    english, missed = t.translate(trap)
    check("trap base and its plain granted skill",
          "Urn Trap" in english and "Grants Skill: Shrapnel Trap (implicit)" in english and not missed)
    check("levelled granted skill", "Grants Skill: Level 7 Release Toxins (implicit)" in english)
    advanced = "\n".join([
        "Класс предмета: Ловушки", "Редкость: Редкий",
        "Вы не можете использовать этот предмет, его параметры не будут учтены", "--------",
        "Духовный снаряд", "Ловушка в кувшине", "--------",
        "Урон от огня: 15-19 (fire)", "--------",
        "Дарует умение: Ловушка со шрапнелью", "--------",
        '{ Префикс "Ранящий" (Уровень: 7) — Урон, Физический, Атака }',
        "Добавляет от 11(7-11) до 20(14-21) физического урона",
        '{ Суффикс "иссушенного" (Уровень: 4) — Мана, Физический, Атака }',
        "5.89(5-5.9)% физического урона от атак похищается в виде маны"])
    english, missed = t.translate(advanced)
    check("advanced copy of an unusable item", english is not None and not missed
          and "Urn Trap" in english and "Adds 11 to 20 Physical Damage" in english
          and "Leech 5.89% of Physical Attack Damage as Mana" in english and "{" not in english)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    poe1()
    poe2()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
