"""Finds the weakest gear slots of a build and what to look for there, using Path of Building's numbers."""
import re

from compare import PROFILES, percent
from trade import book_for

SIDES = 3  # A rare item has up to three prefixes and three suffixes.
MIN_GAIN = 0.3  # Percent; smaller effects are noise.
MAX_FILTERS = 12
STEPS = (0.55, 0.75, 0.9)  # Shares of the gap a search can ask for. Checked on the site: cheap, good, expensive.
RANGE = re.compile(r"\((-?[\d.]+)-(-?[\d.]+)\)")


def middle(line):
    """"+(8-12) to Strength" -> "+10 to Strength"."""
    return RANGE.sub(lambda m: f"{(float(m[1]) + float(m[2])) / 2:g}", line)


def tidy(line):
    """"(8-12)%" -> "8-12%"."""
    return RANGE.sub(r"\1-\2", line)


def score(base, value, profile):
    """(total, DPS change, EHP change) in percent."""
    dps, ehp = percent(base[0], value[0]), percent(base[1], value[1])
    dps_weight, ehp_weight = PROFILES[profile]
    return dps * dps_weight + ehp * ehp_weight, dps, ehp


def local_line(book, stats, lines, russian):
    """The modifier as the player's client writes it."""
    if not russian:
        return ", ".join(tidy(line) for line in lines)
    out = []
    for stat in stats:
        text = book.russian.get(f"explicit.stat_{stat['id']}")
        numbers = re.findall(r"-?[\d.]+-[\d.]+|[\d.]+", tidy(stat["line"]))
        if not text or text.count("#") != len(numbers):
            return ", ".join(tidy(line) for line in lines)
        for number in numbers:
            text = text.replace("#", number, 1)
        out.append(("+" if stat["line"].startswith("+") else "") + text)
    return ", ".join(out) or ", ".join(tidy(line) for line in lines)


def ranked_mods(raw, book, profile, russian, base):
    """Modifiers with a real effect, best first, one per group."""
    best = {}
    for mod in raw["mods"]:
        total, dps, ehp = score(base, (mod["dps"], mod["ehp"]), profile)
        if total < MIN_GAIN:
            continue
        entry = {"text": local_line(book, mod["stats"], mod["lines"], russian), "type": mod["type"], "gain": total,
                 "dps": dps, "ehp": ehp, "stats": mod["stats"], "group": mod["group"], "lines": mod["lines"]}
        key = (mod["type"], mod["group"])
        if key not in best or best[key]["gain"] < total:
            best[key] = entry
    return sorted(best.values(), key=lambda m: -m["gain"])


def analyse_slot(comparator, slot, level, profile, russian):
    """How far the worn item is from a good rare of the same base, or None for slots that cannot be judged."""
    raw = comparator.slot_mods(slot, level)
    if "error" in raw:
        return None
    book = book_for(comparator.game.key)
    mods = ranked_mods(raw, book, profile, russian, raw["blank"])
    now, _, _ = score(raw["blank"], raw["now"], profile)
    ideal = sum(sum(m["gain"] for m in [m for m in mods if m["type"] == side][:SIDES]) for side in ("Prefix", "Suffix"))
    return {"slot": slot, "item": raw["item"], "base": raw["base"], "rarity": raw["rarity"], "now": now,
            "ideal": ideal, "gap": max(0, ideal - now), "mods": mods, "category": book.bases.get(raw["base"])}


def weights(slot, book):
    """[(trade id, weight)]: how much one point of each modifier is worth to this build."""
    found = {}
    for mod in slot["mods"]:
        if len(mod["stats"]) != 1:
            continue  # Hybrid modifiers are covered by their single parts.
        stat = mod["stats"][0]
        wanted = f"explicit.stat_{stat['id']}"
        for record, value in book.match(middle(stat["line"])):
            if wanted in record["ids"].get("explicit", []) and value:
                found.setdefault(wanted, mod["gain"] / (-value if record["inverted"] else value))
    ranked = sorted(found.items(), key=lambda pair: -abs(pair[1]))
    order = {f"explicit.stat_{m['stats'][0]['id']}": i for i, m in enumerate(slot["mods"]) if len(m["stats"]) == 1}
    return sorted(ranked, key=lambda pair: order[pair[0]])[:MAX_FILTERS]


def upgrade_query(slot, game, level=None, budget=None, currency="divine", share=STEPS[1]):
    """Trade search for the cheapest items that beat the worn one by at least `share` of the gap."""
    found = weights(slot, book_for(game))
    if not found:
        return None
    biggest = max(abs(weight) for _, weight in found)
    filters = {"type_filters": {"filters": {"rarity": {"option": "nonunique"}}}}
    if slot["category"]:
        filters["type_filters"]["filters"]["category"] = {"option": slot["category"]}
    if level:
        filters["req_filters"] = {"filters": {"lvl": {"max": level}}}
    if budget:
        filters["trade_filters"] = {"filters": {"price": {"max": budget, "option": currency}}}
    # An item's sum on the site is its gain over the blank base, in units of the biggest weight.
    wanted = (max(0, slot["now"]) + slot["gap"] * share) / biggest * 100
    group = {"type": "weight", "value": {"min": max(1, round(wanted))},
             "filters": [{"id": stat, "value": {"weight": round(weight / biggest * 100, 2)}} for stat, weight in found]}
    return {"query": {"status": {"option": "securable"}, "stats": [group], "filters": filters},
            "sort": {"price": "asc"}}
