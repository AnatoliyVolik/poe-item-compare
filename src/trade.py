"""Turns a copied item into a ready search on the official trade site, opened in the player's own browser.

GGG does not let programs call the trade site's internal API, so this module only builds the page address.
"""
import json
import re
from urllib.parse import quote

from i18n import t
from translate import (ADVANCED_INFO, I18N, MARKER, NUMBER, OPPOSITES, ROLL_RANGE, SEPARATOR, UNSCALABLE, UNUSABLE,
                       _records, line_key, looks_russian, rolled)

KEEP = 0.9  # Similar items may roll a little lower than this one.
CATEGORIES = {
    "Amulet": "accessory.amulet", "Belt": "accessory.belt", "Ring": "accessory.ring", "Trinket": "accessory.trinket",
    "Body Armour": "armour.chest", "Boots": "armour.boots", "Gloves": "armour.gloves", "Helmet": "armour.helmet",
    "Quiver": "armour.quiver", "Shield": "armour.shield", "Buckler": "armour.buckler", "Focus": "armour.focus",
    "Bow": "weapon.bow", "Crossbow": "weapon.crossbow", "Claw": "weapon.claw", "Dagger": "weapon.dagger",
    "Rune Dagger": "weapon.runedagger", "Sceptre": "weapon.sceptre", "Staff": "weapon.staff", "Wand": "weapon.wand",
    "Warstaff": "weapon.warstaff", "Spear": "weapon.spear", "Flail": "weapon.flail", "Talisman": "weapon.talisman",
    "One-Handed Axe": "weapon.oneaxe", "One-Handed Mace": "weapon.onemace", "One-Handed Sword": "weapon.onesword",
    "Two-Handed Axe": "weapon.twoaxe", "Two-Handed Mace": "weapon.twomace", "Two-Handed Sword": "weapon.twosword",
    "One Hand Axe": "weapon.oneaxe", "One Hand Mace": "weapon.onemace", "One Hand Sword": "weapon.onesword",
    "Two Hand Axe": "weapon.twoaxe", "Two Hand Mace": "weapon.twomace", "Two Hand Sword": "weapon.twosword",
    "Flask": "flask", "Jewel": "jewel", "Abyss Jewel": "jewel.abyss", "Cluster Jewel": "jewel.cluster",
}
RARITIES = {"Обычный": "Normal", "Волшебный": "Magic", "Редкий": "Rare", "Уникальный": "Unique"}
ELEMENTS = {"Fire", "Cold", "Lightning"}
RESISTANCE = re.compile(r"^#% to (.+?) Resistances?$")
PROPERTY = re.compile(r"^([^:]+):\s*(.+)$")
DAMAGE = {"Physical Damage": "pdps", "Физический урон": "pdps"}
DAMAGE.update(dict.fromkeys(("Elemental Damage", "Fire Damage", "Cold Damage", "Lightning Damage", "Урон от стихий",
                             "Урон от огня", "Урон от холода", "Урон от молнии"), "edps"))
DAMAGE.update(dict.fromkeys(("Chaos Damage", "Урон от хаоса", "Урон хаосом"), "chaos"))
SPEED = ("Attacks per Second", "Атак в секунду")
DEFENCES = {"Armour": "ar", "Броня": "ar", "Evasion Rating": "ev", "Уклонение": "ev", "Energy Shield": "es",
            "Энерг. щит": "es", "Энергетический щит": "es"}
PROPERTY_NAMES = {"dps": "Загальний DPS зброї", "pdps": "Фізичний DPS зброї", "ar": "Броня", "ev": "Ухилення",
                  "es": "Енергетичний щит"}
# Already counted in the weapon's DPS or the armour's defences.
LOCAL_DAMAGE = re.compile(r"^(Adds # to # (Physical|Fire|Cold|Lightning|Chaos) Damage|#% increased (Physical Damage|"
                          r"Elemental Damage|Attack Speed))$")
LOCAL_DEFENCE = re.compile(r"^#(%| to) (increased |maximum )?(Armour|Evasion|Energy Shield)\b")


def _opposite(ref):
    for word, other in OPPOSITES + tuple((other, word) for word, other in OPPOSITES):
        if re.search(rf"\b{word}\b", ref):
            return re.sub(rf"\b{word}\b", other, ref, count=1)
    return None


class TradeBook:
    """Modifier lines -> trade site ids, and base types -> trade categories, for one game."""

    def __init__(self, game):
        self.game = game
        self.lines, self.fixed, self.pseudo, self.bases = {}, {}, {}, {}
        self.russian = {}  # Trade id -> the line as the Russian client writes it.
        for entry in _records(I18N / game / "stats.ndjson"):
            for record in entry.get("stats") or [entry]:
                self._add(record)
        for record in _records(I18N / game / "items.ndjson"):
            if record.get("namespace") == "ITEM" and record.get("name") and record.get("refName"):
                category = CATEGORIES.get((record.get("craftable") or {}).get("category"))
                for name in (record["name"], record["refName"]):
                    self.bases.setdefault(name, category)
        self.base_names = sorted(self.bases, key=len, reverse=True)

    def _add(self, record):
        trade = record.get("trade") or {}
        ids = trade.get("ids") or {}
        ref = record.get("ref", "").replace("+#", "#")  # The sign is read as part of the number.
        if not ids or "#(" in ref:
            return
        for found in ids.get("pseudo", []):
            self.pseudo.setdefault(ref.replace("#%", "#"), found)
        if not set(ids) - {"pseudo"}:
            return
        stat = {"ref": ref, "ids": ids, "better": record.get("better", 1), "inverted": bool(trade.get("inverted")),
                "option": bool(trade.get("option"))}
        # The English line of an "inverted" record means the opposite of its Russian one.
        keys = {(ref, stat["inverted"])}
        if _opposite(ref):
            keys.add((_opposite(ref), not stat["inverted"]))
        for matcher in record.get("matchers", []):
            text = matcher["string"].strip()
            if "value" in matcher:
                if "#" not in text:
                    self.fixed.setdefault(text, []).append((stat, matcher["value"]))
                continue
            keys.add((text.replace("+#", "#"), bool(matcher.get("negate"))))
            if not matcher.get("negate"):
                for found in ids.get("explicit", []):
                    self.russian.setdefault(found, text)
        for text, negate in keys:
            self.lines.setdefault(line_key(text), []).append((text, stat, negate))

    def match(self, line):
        """[(stat, value or None)] for one modifier line; lines with a local and a global version give both."""
        if line in self.fixed:
            return self.fixed[line]
        numbers = [value.replace(",", ".") for value in NUMBER.findall(line)]
        found = []
        for template, stat, negate in self.lines.get(line_key(line), []):
            kept = rolled(template, numbers)
            if kept is not None:
                value = sum(map(float, kept)) / len(kept) if kept else None
                found.append((stat, -value if negate and value is not None else value))
        return found

    def base_in(self, line):
        if line in self.bases:
            return line
        return next((name for name in self.base_names if name in line), None)


_books = {}


def book_for(game):
    if game not in _books:
        _books[game] = TradeBook(game)
    return _books[game]


def bounds(value, better, inverted):
    """(limit kind, number) that keeps items about as good as this one or better."""
    limit = value - abs(value) * (1 - KEEP) * (1 if better >= 0 else -1)
    limit = round(limit, 2) if abs(value) < 10 and value != int(value) else int(limit + (0.999 if better < 0 else 0))
    kind = "max" if better < 0 else "min"
    return ({"min": "max", "max": "min"}[kind], -limit) if inverted else (kind, limit)


def number(text):
    found = re.search(r"\d+(?:[.,]\d+)?", text.replace("\u00a0", "").replace(" ", ""))
    return float(found.group(0).replace(",", ".")) if found else 0


def damage(text):
    return sum((float(low) + float(high)) / 2 for low, high in re.findall(r"(\d+)[-–](\d+)", text))


def parse_item(text, game):
    """What to search for, or None when the text is not an item with a known base."""
    book, russian = book_for(game), looks_russian(text)
    lines = [ROLL_RANGE.sub(r"\1", line.strip()) for line in (text or "").replace("\r\n", "\n").split("\n")]
    lines = [line for line in lines if line and not ADVANCED_INFO.match(line) and not line.startswith(UNUSABLE)]
    if not lines or not lines[0].startswith(("Item Class:", "Класс предмета:")):
        return None
    rarity, names, body = "", [], []
    for index, line in enumerate(lines[1:], start=1):
        if line.startswith(("Rarity:", "Редкость:")):
            rarity = line.split(":", 1)[1].strip()
            rarity = RARITIES.get(rarity, rarity)
        elif line == SEPARATOR:
            if names:
                body = lines[index + 1:]
                break
        else:
            names.append(line)
    base = book.base_in(names[-1]) if names else None
    if not base:
        return None
    item = {"title": ", ".join(names[:2]), "rarity": rarity, "base": base, "category": book.bases[base],
            "name": names[0] if rarity == "Unique" and len(names) > 1 else None, "russian": russian, "game": game}
    item["rows"], item["missed"] = read_rows(book, body, item)
    return item


def read_rows(book, lines, item):
    weapon = (item["category"] or "").startswith("weapon.")
    damages, speed, defences = {}, 0, {}
    stats, missed, section, recognised = [], [], [], False
    resist = {"elemental": 0, "chaos": 0}
    life, merged = 0, []
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if line == SEPARATOR:
            missed += section if recognised else []
            section, recognised = [], False
            continue
        prop = PROPERTY.match(line)
        if prop and prop[1] in DAMAGE:
            damages[DAMAGE[prop[1]]] = damages.get(DAMAGE[prop[1]], 0) + damage(prop[2])
            continue
        if prop and prop[1] in SPEED:
            speed = number(prop[2])
            continue
        if prop and prop[1] in DEFENCES:
            defences[DEFENCES[prop[1]]] = number(prop[2])
            continue
        marker = MARKER.search(line)
        kind = marker.group(1) if marker else "explicit"
        plain = MARKER.sub("", line).replace(UNSCALABLE, "").strip()
        found = book.match(plain)
        if not found and index < len(lines) and lines[index] != SEPARATOR:
            pair = plain + "\n" + MARKER.sub("", lines[index]).strip()
            found = book.match(pair)
            if found:
                second = MARKER.search(lines[index])
                kind, plain, index = second.group(1) if second else kind, pair, index + 1
        if not found:
            section.append(line)
            continue
        recognised = True
        ref, value = found[0][0]["ref"], found[0][1]
        resists = RESISTANCE.match(ref)
        elements = re.split(r" and |, ", resists[1]) if resists else []
        if elements == ["all Elemental"]:
            elements = sorted(ELEMENTS)
        if resists and value is not None and set(elements) <= ELEMENTS | {"Chaos"}:
            resist["elemental"] += value * sum(element in ELEMENTS for element in elements)
            resist["chaos"] += value * ("Chaos" in elements)
            continue
        if ref == "# to maximum Life" and value is not None:
            life += value
            merged.append(plain)
            continue
        # One entry per id: the same line can be a local or a global modifier on the site.
        choices = []
        for stat, amount in found:
            chosen = stat["ids"].get("explicit") if kind in ("crafted", "fractured", "desecrated") else None
            for number_id in chosen or stat["ids"].get(kind) or stat["ids"].get("explicit") or []:
                if amount is None:
                    limit = None
                elif stat["option"]:
                    limit = ("option", amount)
                else:
                    limit = bounds(amount, stat["better"], stat["inverted"])
                if number_id not in [choice[0] for choice in choices]:
                    choices.append((number_id, limit))
        if choices:
            covered = LOCAL_DAMAGE.match(ref) if weapon else LOCAL_DEFENCE.match(ref) if defences else None
            stats.append({"text": plain.replace("\n", " "), "choices": choices, "kind": kind, "covered": bool(covered),
                          "on": kind in ("explicit", "crafted", "fractured", "desecrated") and not covered})
    missed += section if recognised else []

    totals = []
    for value, ref, text in ((life, "# total maximum Life", t("Усього здоров'я")),
                             (resist["elemental"], "# total Elemental Resistance", t("Сума стихійних резистів, %")),
                             (resist["chaos"], "# total to Chaos Resistance", t("Резист до хаосу, %"))):
        pseudo = book.pseudo.get(ref)
        if value > 0 and pseudo:
            totals.append({"text": text, "choices": [(pseudo, bounds(value, 1, False))], "kind": "total",
                           "covered": False, "on": True})
    props = []
    if weapon and speed and any(damages.values()):
        local = any(row["covered"] for row in stats)
        total = sum(damages.values()) * speed
        physical = damages.get("pdps", 0) * speed
        key, value = ("pdps", physical) if physical >= total * 0.9 else ("dps", total)
        props.append((key, value, local))
    else:
        props += [(key, value, True) for key, value in defences.items() if value]
    rows = [{"text": t(PROPERTY_NAMES[key]), "prop": key, "limit": ("min", int(value * KEEP)), "kind": "prop", "on": on}
            for key, value, on in props]
    rows += [{"text": row["text"], "limit": row["choices"][0][1], **row} for row in totals + stats]
    if item["rarity"] == "Unique":
        for row in rows:
            row["on"] = False  # The name alone finds a unique item.
    return rows, missed


def default_matches(rows):
    """How many modifiers a similar item must share: all of a few, all but one of many."""
    count = sum(row["on"] for row in rows if "prop" not in row)
    return count - 1 if count >= 4 else count


def query(item, matches, same_base=False):
    """The trade site's search form as data."""
    search = {"status": {"option": "securable"}}
    filters = {}
    if item["name"]:
        search["name"] = item["name"]
    if item["name"] or same_base or not item["category"]:
        search["type"] = item["base"]
    else:
        filters["type_filters"] = {"filters": {"category": {"option": item["category"]},
                                               "rarity": {"option": "nonunique"}}}
    stats = []
    for row in item["rows"]:
        if not row["on"]:
            continue
        if "prop" in row:
            armour = row["prop"] in DEFENCES.values()
            group = "equipment_filters" if item["game"] == "poe2" else "armour_filters" if armour else "weapon_filters"
            filters.setdefault(group, {"filters": {}})["filters"][row["prop"]] = dict([row["limit"]])
            continue
        for index, (stat_id, limit) in enumerate(row["choices"]):
            limit = row["limit"] if index == 0 else limit
            stats.append({"id": stat_id, **({"value": dict([limit])} if limit else {})})
    if stats:
        wanted = sum(row["on"] for row in item["rows"] if "prop" not in row)
        if matches >= wanted == len(stats):
            search["stats"] = [{"type": "and", "filters": stats}]
        else:
            search["stats"] = [{"type": "count", "value": {"min": max(1, min(matches, wanted))}, "filters": stats}]
    if filters:
        search["filters"] = filters
    return {"query": search, "sort": {"price": "asc"}}


def search_url(item, league, matches, same_base=False):
    return site_url(query(item, matches, same_base), item["game"], league, item["russian"])


def site_url(form, game, league, russian):
    host = "ru.pathofexile.com" if russian else "www.pathofexile.com"
    path = "trade2/search/poe2" if game == "poe2" else "trade/search"
    # The page loads a group without "disabled" as switched off.
    for group in (*form["query"].get("filters", {}).values(), *form["query"].get("stats", [])):
        group["disabled"] = False
    data = json.dumps(form, ensure_ascii=False, separators=(",", ":"))
    return f"https://{host}/{path}/{quote(league)}?q={quote(data, safe=':,')}"
