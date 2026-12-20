"""Which modifiers of a map are dangerous for this build.

Every rule knows how its modifier looks in English and, when Path of Building can calculate it, what it changes.
The level of a rule is automatic (from the numbers of the build) unless the player chose one.
"""
import json
import os
import pathlib
import re

from compare import percent
from i18n import t
from translate import (ADVANCED_INFO, I18N, MARKER, NUMBER, ROLL_RANGE, SEPARATOR, UNSCALABLE, UNUSABLE, _records,
                       looks_russian, translator_for)

LEVELS = ("danger", "watch", "ok")
DANGER_LOSS, WATCH_LOSS = 20, 7  # Percent of DPS or EHP lost to one modifier.
ELEMENTS = ("Fire", "Cold", "Lightning")
LESS = re.compile(r"\b(less|reduced|minus)\b", re.I)
LESS_RU = re.compile(r"меньш|уменьш|сниж|сокращ|ослаб", re.I)
MORE_RU = re.compile(r"больш|увелич|повыш|быстрее|усил", re.I)


def player(stat, kind, value):
    return {"who": "player", "stat": stat, "type": kind, "value": value}


def enemy(stat, kind, value):
    return {"who": "enemy", "stat": stat, "type": kind, "value": value}


def extra_damage(value, line):
    kind = next((name for name in (*ELEMENTS, "Chaos") if name in line), "Fire")
    return [enemy(f"{source}GainAs{kind}", "BASE", value) for source in ("PhysicalDamage",)] if "Physical" in line \
        else [enemy(f"DamageGainAs{kind}", "BASE", value)]


def penetration(value, line):
    kind = next((name for name in ELEMENTS if name in line), "Elemental")
    return [enemy(f"{kind}Penetration", "BASE", value)]


def speed(value, line):
    return [] if "Movement Speed" in line and "Attack" not in line else [enemy("Speed", "INC", value)]


def defences(value, line):
    return [player(stat, "MORE", value) for stat in ("Armour", "Evasion", "EnergyShield") if stat in line.replace(" ", "")]


# (id, group, title, pattern, level without numbers, effects(value, English line))
RULES = [
    ("reflect_phys", "death", "Відбивають фізичну шкоду", r"reflect.*Physical Damage|Physical Thorns", "auto", None),
    ("reflect_elem", "death", "Відбивають стихійну шкоду", r"reflect.*Elemental Damage|Elemental Thorns", "auto", None),
    ("no_damage", "death", "Періодично ти не завдаєш шкоди", r"deal no damage for", "danger", None),
    ("max_res", "death", "Менший максимум резистів", r"maximum (Player )?Resistances", "watch",
     lambda v, _: [player(f"{kind}ResistMax", "BASE", v) for kind in (*ELEMENTS, "Chaos")]),
    ("crit", "death", "Критичні удари монстрів", r"Monsters? have .*Critical (Strike|Hit) Chance|Monster Critical Strike "
     r"Multiplier|Monsters have .*Critical Damage Bonus", "watch",
     lambda v, line: [enemy("CritChance", "INC", v) if "Chance" in line else enemy("CritMultiplier", "BASE", v)]),
    ("damage", "death", "Більша шкода монстрів", r"^\d+% increased Monster Damage|Rare Monsters deal|Unique Boss deals",
     "ok", lambda v, _: [enemy("Damage", "INC", v)]),
    ("extra", "death", "Додаткова шкода стихіями чи хаосом", r"Monsters (deal|gain) .*(Physical Damage|of Damage) as",
     "ok", extra_damage),
    ("penetration", "death", "Пробивають резисти", r"Monster Damage penetrates", "watch", penetration),
    ("speed", "death", "Швидші монстри", r"Monster (Attack|Cast|Movement) Speed|Attack, Cast and Movement Speed|Attack "
     r"and Cast Speed|Monsters have Onslaught", "ok", speed),
    ("projectiles", "death", "Більше снарядів або ланцюг", r"additional Projectiles|Chain .*additional", "watch", None),
    ("ailments", "death", "Підпалюють, заморожують, шокують", r"Ignite|Freeze and Shock|Freeze Buildup|Shock Chance|"
     r"Ailment Application|Flammability", "ok", None),
    ("poison", "death", "Отруюють або викликають кровотечу", r"Poison on Hit|can Poison|Bleeding on Hit|Poison Duration|"
     r"Impale on Hit|inflict Withered", "ok", None),
    ("delirious", "death", "Деліріум", r"Delirious", "watch", None),
    ("volatile", "death", "Вибухові ядра, пили, сфери", r"Volatile|Sawblades|Drowning Orbs|Marked Ground|Runes of the "
     r"Searing", "watch", None),
    ("void", "death", "Смерть викидає в Порожнечу", r"sent to the Void|Marked for Death", "watch", None),
    ("no_regen", "recovery", "Немає регенерації", r"cannot Regenerate", "auto", None),
    ("no_leech", "recovery", "Не можна викрадати життя і ману", r"cannot be Leeched", "auto", None),
    ("recovery", "recovery", "Менше відновлення життя і щита", r"Recovery Rate of Life", "auto", None),
    ("flasks", "recovery", "Менше зарядів флаконів", r"Flask Charges", "watch", None),
    ("steal", "recovery", "Крадуть заряди", r"steal Power", "watch", None),
    ("curse_vuln", "recovery", "Прокляття: вразливість", r"Cursed with Vulnerability", "watch", None),
    ("curse_weak", "recovery", "Прокляття: слабкість до стихій", r"Cursed with Elemental Weakness", "watch", None),
    ("curse_enf", "recovery", "Прокляття: ослаблення", r"Cursed with Enfeeble", "watch", None),
    ("curse_time", "recovery", "Прокляття: сповільнення", r"Cursed with Temporal Chains", "watch", None),
    ("defences", "recovery", "Менша броня чи інший захист", r"Players have .*(Armour|Defences)", "ok", defences),
    ("block", "recovery", "Менший шанс блоку", r"Players have .*Chance to Block", "ok",
     lambda v, _: [player("BlockChance", "INC", v), player("SpellBlockChance", "INC", v)]),
    ("suppress", "recovery", "Слабше придушення заклять", r"Players Prevent", "ok",
     lambda v, _: [player("SpellSuppressionEffect", "BASE", -abs(v))]),
    ("auras", "recovery", "Слабші аури", r"Non-Curse Auras", "ok", lambda v, _: [player("AuraEffect", "INC", v)]),
    ("buffs", "recovery", "Бафи спадають швидше", r"Buffs on Players expire", "ok", None),
    ("cooldown", "recovery", "Довша перезарядка", r"Cooldown Recovery", "ok",
     lambda v, _: [player("CooldownRecovery", "MORE", v)]),
    ("monster_res", "damage", "Резисти монстрів", r"Monster (Elemental|Chaos) Resistance", "ok",
     lambda v, line: [enemy("ChaosResist" if "Chaos" in line else "ElementalResist", "BASE", v)]),
    ("monster_phys", "damage", "Монстри в броні", r"Monster Physical Damage Reduction|Monsters are Armoured", "ok",
     lambda v, _: [enemy("PhysicalDamageReduction", "BASE", v)] if v else []),
    ("monster_life", "damage", "Більше життя монстрів", r"more Monster Life|Monsters have .*more Life|Unique Boss has .*Life|"
     r"as Extra Maximum Energy Shield", "ok", None),
    ("monster_avoid", "damage", "Ухиляються, блокують, придушують", r"Monsters are Evasive|Chance to Block Attack|chance to "
     r"Suppress|increased Armour, Evasion", "ok", None),
    ("no_ailments", "damage", "Монстри уникають станів", r"Avoid Elemental Ailments|avoid Poison|Ailment Threshold", "auto",
     None),
    ("no_curses", "damage", "Прокляття на монстрів слабші", r"Hexproof|effect of Curses on Monsters", "ok",
     lambda v, _: [enemy("CurseEffectOnSelf", "MORE", -abs(v))] if v else [enemy("Hexproof", "FLAG", True)]),
    ("anti_crit", "damage", "Твої крити слабші", r"reduced Extra Damage from Critical", "ok",
     lambda v, _: [enemy("SelfCritMultiplier", "INC", -abs(v))]),
    ("accuracy", "damage", "Гірша меткість", r"Players have .*Accuracy", "ok", lambda v, _: [player("Accuracy", "MORE", v)]),
    ("area", "damage", "Менша область дії", r"Players have .*Area of Effect", "ok", None),
    ("exposure", "damage", "Не можна накласти вразливість до стихій", r"cannot inflict Exposure", "ok", None),
    ("stun", "damage", "Монстрів важко спинити", r"cannot be (Stunned|Taunted)|Stun Threshold|Action Speed cannot", "ok", None),
    ("ground_shock", "ground", "Шокова земля", r"patches of Shocked", "watch", None),
    ("ground_fire", "ground", "Палаюча земля", r"patches of (Burning|Ignited)", "ok", None),
    ("ground_ice", "ground", "Крижана земля", r"patches of Chilled", "ok", None),
    ("ground_chaos", "ground", "Осквернена земля", r"patches of desecrated", "ok", None),
    ("ground_mana", "ground", "Земля, що висмоктує ману", r"Mana Siphoning", "watch", None),
    ("slow", "ground", "Чіпкі лози, сповільнення, осліплення", r"Grasping Vine|Hinder|Maim|Blind on Hit", "ok", None),
    ("boss", "ground", "Два боси або одержимий бос", r"two Unique Bosses|Bosses are Possessed", "ok", None),
]
GROUPS = (("death", "Що може вбити"), ("recovery", "Твоє відновлення і захист"), ("damage", "Твоя шкода"),
          ("ground", "Земля і арена"))
# Modifiers on players that also exist as bonuses: a positive number is good.
HELPFUL = ("max_res", "recovery", "flasks", "defences", "block", "auras", "cooldown", "accuracy")
COMPILED = [(rule, re.compile(rule[3], re.I)) for rule in RULES]


class MapRules:
    """The player's own levels: {rule id: level}. Rules that are not listed stay automatic."""

    def __init__(self, path):
        self.path = pathlib.Path(path)
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        known = {rule[0] for rule in RULES}
        self.levels = {key: value for key, value in (saved if isinstance(saved, dict) else {}).items()
                       if key in known and value in LEVELS}

    def set(self, rule_id, level):
        self.levels.pop(rule_id, None)
        if level in LEVELS:
            self.levels[rule_id] = level
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.levels), encoding="utf-8")
        os.replace(temporary, self.path)


_names = {}


def map_names(game):
    if game not in _names:
        found = set()
        for record in _records(I18N / game / "items.ndjson"):
            if (record.get("craftable") or {}).get("category") == "Map":
                found |= {record["name"], record["refName"]}
        _names[game] = sorted(found, key=len, reverse=True)
    return _names[game]


def rule_for(english):
    return next((rule for rule, pattern in COMPILED if pattern.search(english)), None)


def signed(line, english):
    """The modifier's number; "less" and "reduced" make it negative. The player's own line decides the direction."""
    found = NUMBER.search(english)
    if not found:
        return 0
    value = float(found.group(0).replace(",", "."))
    if looks_like_russian(line):
        less = bool(LESS_RU.search(line))
        known = less or MORE_RU.search(line)
        return (-abs(value) if less else abs(value)) if known else value
    return -abs(value) if LESS.search(english) else value


def looks_like_russian(line):
    return bool(re.search("[а-яё]", line, re.I))


def parse_map(text, game):
    """{"title", "mods": [{"text", "english", "rule", "value"}], "unidentified"} for a copied map, else None."""
    lines = [ROLL_RANGE.sub(r"\1", line.strip()) for line in (text or "").replace("\r\n", "\n").split("\n")]
    lines = [line for line in lines if line and not ADVANCED_INFO.match(line) and not line.startswith(UNUSABLE)]
    if not lines or not lines[0].startswith(("Item Class:", "Класс предмета:")):
        return None
    head, body = [], []
    for index, line in enumerate(lines[1:], start=1):
        if line == SEPARATOR:
            if head:
                body = lines[index + 1:]
                break
        elif not line.startswith(("Rarity:", "Редкость:")):
            head.append(line)
        else:
            rarity = line
    names = map_names(game)
    if not head or not any(name in head[-1] or name in lines[0] for name in names):
        return None
    # "Map" is a common word in other names, so the item class has to agree.
    if not re.search(r"\bMaps?\b|Waystones?|Карт[аы]\b|Путев", lines[0]) or re.search("Divination|Гадальн", lines[0]):
        return None
    translate = translator_for(game).stat if looks_russian(text) else lambda line: line
    mods, unknown = [], []
    index = 0
    while index < len(body):
        plain = MARKER.sub("", body[index]).replace(UNSCALABLE, "").strip()
        pair = plain + "\n" + body[index + 1] if index + 1 < len(body) and body[index + 1] != SEPARATOR else None
        english = translate(plain)
        if pair and looks_russian(text) and not english and translate(pair):
            english, plain, index = translate(pair), pair, index + 1
        rule = rule_for(english) if english else None
        if rule:
            mods.append({"text": plain.replace("\n", " "), "english": english, "rule": rule, "value": signed(plain, english)})
        elif not english and re.match(r"Монстр|Игрок|Облас|Редкие монстр", plain):
            unknown.append(plain)
        index += 1
    found = re.search(r"(?:Unique|Уникальный|Rare|Редкий|Magic|Волшебный|Normal|Обычный)$", rarity) if rarity else None
    code = {"Уникальный": "UNIQUE", "Редкий": "RARE", "Волшебный": "MAGIC", "Обычный": "NORMAL"}
    return {"title": ", ".join(head[:2]), "mods": mods, "unknown": unknown,
            "rarity": code.get(found.group(0), found.group(0).upper()) if found else "NORMAL",
            "unidentified": any(line in ("Unidentified", "Неопознано") for line in body)}


def special_level(rule_id, mod, traits):
    """(level, why) for rules that depend on how the build works and not on one number in Path of Building."""
    hit = sum(traits[kind] for kind in ("Physical", *ELEMENTS, "Chaos"))
    damage = max(traits["TotalDPS"] + traits["TotalDot"], 1)
    if rule_id in ("reflect_phys", "reflect_elem"):
        share = (traits["Physical"] if rule_id == "reflect_phys" else sum(traits[kind] for kind in ELEMENTS)) / hit if hit else 0
        if traits["TotalDPS"] < damage * 0.2:
            return "ok", t("твоя шкода майже вся періодична")
        level = "danger" if share >= 0.3 else "watch" if share >= 0.1 else "ok"
        return level, t("така шкода: {share}% твого удару", share=f"{share * 100:.0f}")
    if rule_id == "no_regen":
        pool = max(traits["Life"] + traits["EnergyShield"], 1)
        regen = (traits["LifeRegenRecovery"] + traits["EnergyShieldRegenRecovery"]) / pool * 100
        if traits["ManaCost"] > 0 and traits["ManaLeechGainRate"] <= 0:
            return "danger", t("ману немає чим відновлювати, крім флакона")
        return ("danger" if regen >= 4 else "watch" if regen >= 1.5 else "ok"), t(
            "реген {regen}% запасу за с", regen=f"{regen:.1f}")
    if rule_id == "no_leech":
        if traits["LifeLeechGainRate"] <= 0 and traits["ManaLeechGainRate"] <= 0:
            return "ok", t("ти не викрадаєш життя чи ману")
        return "danger" if traits["LifeLeechGainRate"] > traits["LifeRegenRecovery"] else "watch", t("ти викрадаєш життя чи ману")
    if rule_id == "recovery":
        return "danger" if abs(mod["value"]) >= 50 else "watch", ""
    if rule_id == "no_ailments":
        share = (traits["IgniteDPS"] + traits["PoisonDPS"] + traits["BleedDPS"]) / damage
        return "danger" if share >= 0.4 else "watch" if share >= 0.1 else "ok", (
            t("стани дають {share}% твоєї шкоди", share=f"{share * 100:.0f}") if share >= 0.1 else "")
    return "ok", ""


def judge_map(found, comparator, levels):
    """Adds a level and a reason to every modifier. Returns (mods, DPS change, EHP change) in percent."""
    groups = [mod["rule"][5](mod["value"], mod["english"]) if mod["rule"][5] else [] for mod in found["mods"]]
    raw, traits = comparator.map_effects(groups), comparator.traits()
    base = raw["base"]
    mods = []
    for mod, group, after in zip(found["mods"], groups, raw["each"] or []):
        rule_id, default = mod["rule"][0], mod["rule"][4]
        dps, ehp = percent(base[0], after[0]), percent(base[1], after[1])
        why = " · ".join(f"{name} {value:+.0f}%" for name, value in (("DPS", dps), ("EHP", ehp)) if abs(value) >= 1)
        if rule_id in HELPFUL and mod["value"] > 0:
            level = "ok"
        elif default == "auto":
            level, why = special_level(rule_id, mod, traits)
        else:
            loss = -min(dps, ehp)
            level = "danger" if loss >= DANGER_LOSS or default == "danger" else "watch" if loss >= WATCH_LOSS else default
        chosen = levels.get(rule_id)
        mods.append({"text": mod["text"], "id": rule_id, "level": chosen or level, "why": why, "own": bool(chosen)})
    mods.sort(key=lambda mod: LEVELS.index(mod["level"]))
    return mods, percent(base[0], raw["all"][0]), percent(base[1], raw["all"][1])


def map_card(found, mods, dps, ehp, note, detailed=False):
    worst = mods[0]["level"] if mods else "ok"
    tone = {"danger": "worse", "watch": "mixed", "ok": "better"}[worst]
    shown = [mod for mod in mods if detailed or mod["level"] != "ok"]
    quiet = len(mods) - len(shown)
    verdict = {"danger": t("Небезпечно для тебе"), "watch": t("Є на що зважати"), "ok": t("Нічого небезпечного")}[worst]
    if found["unidentified"]:
        tone, verdict = "mixed", t("Не опізнано: властивості невідомі")
    elif not mods:
        tone, verdict = "same", t("Відомих небезпек немає")
    lines = [note] if note else []
    if found["unknown"]:
        lines.insert(0, t("Не розпізнано: {lines}.", lines="; ".join(found["unknown"][:3])))
    if quiet and shown:
        lines.insert(0, t("Ще {count} для тебе неважливі.", count=quiet))
    return {"title": found["title"], "rarity": found["rarity"], "tone": tone, "verdict": verdict, "map": shown,
            "dps": dps, "ehp": ehp, "note": " ".join(lines)}
