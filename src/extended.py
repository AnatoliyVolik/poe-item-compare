"""Builds the detailed stat breakdown shown by the extended overlay card."""

from i18n import t

# (output key, label, format, lower is better)
GROUPS = [
    ("Шкода", [
        ("TotalDPS", "Hit DPS", "num", False), ("TotalDot", "DoT DPS", "num", False),
        ("IgniteDPS", "Ignite DPS", "num", False), ("PoisonDPS", "Poison DPS", "num", False),
        ("BleedDPS", "Bleed DPS", "num", False), ("ImpaleDPS", "Impale DPS", "num", False),
        ("AverageHit", "Середній удар", "num", False),
    ]),
    ("Швидкість і крит", [
        ("EffectiveMovementSpeedMod", "Швидкість руху", "move", False),
        ("Speed", "Атак/кастів за с", "dec", False),
        ("PreEffectiveCritChance", "Шанс крита", "pct2", False),
        ("CritMultiplier", "Множник крита", "mult", False),
        ("HitChance", "Шанс влучити", "pct", False),
    ]),
    ("Навик", [
        ("AreaOfEffectRadiusMetres", "Радіус AoE, м", "dec", False),
        ("ManaCost", "Ціна в мані", "num", True), ("LifeCost", "Ціна в житті", "num", True),
    ]),
    ("Запаси", [
        ("Life", "Життя", "num", False), ("EnergyShield", "Energy Shield", "num", False),
        ("Ward", "Ward", "num", False), ("Mana", "Мана", "num", False),
        ("ManaUnreserved", "Вільна мана", "num", False),
    ]),
    ("Захист", [
        ("Armour", "Броня", "num", False), ("PhysicalDamageReduction", "Зниження фіз. шкоди", "pct", False),
        ("Evasion", "Ухилення", "num", False), ("MeleeEvadeChance", "Шанс ухилення", "pct", False),
        ("EffectiveBlockChance", "Блок атак", "pct", False), ("EffectiveSpellBlockChance", "Блок заклять", "pct", False),
        ("EffectiveSpellSuppressionChance", "Придушення заклять", "pct", False),
        ("AttackDodgeChance", "Dodge атак", "pct", False), ("SpellDodgeChance", "Dodge заклять", "pct", False),
    ]),
    ("Макс. удар", [
        ("PhysicalMaximumHitTaken", "Фізичний", "num", False), ("FireMaximumHitTaken", "Вогонь", "num", False),
        ("ColdMaximumHitTaken", "Холод", "num", False), ("LightningMaximumHitTaken", "Блискавка", "num", False),
        ("ChaosMaximumHitTaken", "Хаос", "num", False),
    ]),
    ("Резисти", [
        ("FireResist", "Вогонь", "pct", False), ("ColdResist", "Холод", "pct", False),
        ("LightningResist", "Блискавка", "pct", False), ("ChaosResist", "Хаос", "pct", False),
    ]),
    ("Відновлення за с", [
        ("LifeRegenRecovery", "Реген життя", "dec", False), ("ManaRegenRecovery", "Реген мани", "dec", False),
        ("EnergyShieldRegenRecovery", "Реген ES", "dec", False),
        ("LifeLeechGainRate", "Лич життя", "dec", False), ("ManaLeechGainRate", "Лич мани", "dec", False),
    ]),
    ("Атрибути і заряди", [
        ("Str", "Сила", "num", False), ("Dex", "Спритність", "num", False), ("Int", "Інтелект", "num", False),
        ("PowerChargesMax", "Макс. Power", "num", False), ("FrenzyChargesMax", "Макс. Frenzy", "num", False),
        ("EnduranceChargesMax", "Макс. Endurance", "num", False),
    ]),
]


def format_value(value, kind):
    if kind == "move":
        return f"{(value - 1) * 100:+.0f}%"
    if kind == "mult":
        return f"{value * 100:.0f}%"
    if kind == "pct":
        return f"{value:.0f}%"
    if kind == "pct2":
        return f"{value:.2f}%"
    if kind == "dec":
        return f"{value:,.2f}"
    return f"{value:,.0f}"


def stat_groups(before, after):
    groups = []
    for title, stats in GROUPS:
        rows = []
        for key, label, kind, lower_is_better in stats:
            old, new = before.get(key, 0), after.get(key, 0)
            old_text, new_text = format_value(old, kind), format_value(new, kind)
            if old_text == new_text:
                continue
            improved = (new < old) if lower_is_better else (new > old)
            rows.append({"label": t(label), "old": old_text, "new": new_text, "improved": improved})
        if rows:
            groups.append({"title": t(title), "rows": rows})
    return groups
