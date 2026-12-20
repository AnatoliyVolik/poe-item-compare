"""What to add to the item under the cursor: the modifiers that help this build most, by free prefix and suffix."""
import re

from i18n import t
from trade import book_for
from translate import MARKER, NUMBER, looks_russian
from upgrades import RANGE, ranked_mods, score

SHOWN = 4
LOCKED = re.compile(r"^(Corrupted|Mirrored|Осквернено|Дважды осквернено|Отражено)$", re.M)


def skeleton(line):
    return NUMBER.sub("#", RANGE.sub("1", line)).replace("+#", "#")


def limits(item_type):
    return 1 if "Flask" in item_type else 2 if "Jewel" in item_type else 3


def original_lines(text, translator):
    """English skeleton -> the line as the player sees it."""
    found = {}
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        plain = MARKER.sub("", line.strip())
        english = translator.stat(plain) if plain else None
        if english:
            found[skeleton(english)] = plain
    return found


def craft_advice(comparator, english, slot, profile, russian, shown_lines=None):
    """{"Prefix"/"Suffix": {"free", "mods"}, "weak": [...]}, or None when the item cannot be judged."""
    raw = comparator.slot_mods(slot, 0, english)
    if "error" in raw:
        return None
    present = [line for line in raw["lines"] or []]
    taken = {skeleton(line["line"]) for line in present}
    raw["mods"] = [mod for mod in raw["mods"] or [] if not taken & {skeleton(line) for line in mod["lines"]}]
    mods = ranked_mods(raw, book_for(comparator.game.key), profile, russian, raw["now"])
    room = limits(raw["type"])
    advice = {side: {"free": max(0, room - sum(line.get("side") == side for line in present)),
                     "mods": [mod for mod in mods if mod["type"] == side][:SHOWN]} for side in ("Prefix", "Suffix")}
    weak = []
    for line in present:
        total, dps, ehp = score((line["dps"], line["ehp"]), raw["now"], profile)
        weak.append({"text": (shown_lines or {}).get(skeleton(line["line"]), line["line"]), "gain": total, "dps": dps,
                     "ehp": ehp, "side": line.get("side")})
    advice["weak"] = sorted(weak, key=lambda line: line["gain"])[:2]
    return advice


def craft_card(title, rarity, advice, text, slot_name):
    locked = bool(LOCKED.search(text))
    free = {side: advice[side]["free"] for side in ("Prefix", "Suffix")}
    if locked:
        verdict, tone = t("Цю річ уже не можна змінити"), "worse"
    elif sum(free.values()):
        verdict, tone = t("Є вільне місце"), "better"
    else:
        verdict, tone = t("Вільного місця немає"), "mixed"
    note = t("Порівняно для слота «{slot}». Числа для середнього ролу найкращого тиру, можливого на цьому рівні предмета. "
             "Вільне місце пораховано приблизно.", slot=slot_name)
    return {"title": title, "rarity": rarity, "tone": tone, "verdict": verdict, "craft": {**advice, "free": free}, "note": note}
