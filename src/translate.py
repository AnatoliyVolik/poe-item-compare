"""Turns item text copied from a Russian game client into the English text Path of Building reads.

Dictionaries come from the MIT-licensed Awakened PoE Trade (PoE 1) and Exiled Exchange 2 (PoE 2)
projects: vendor/i18n/<game>/items.ndjson and stats.ndjson.
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
I18N = ROOT / "vendor" / "i18n"
SEPARATOR = "--------"
NUMBER = re.compile(r"[+-]?\d+(?:[.,]\d+)?")
CYRILLIC = re.compile(r"[А-Яа-яЁё]")
# The client writes these markers in English in every language.
MARKER = re.compile(r"\s*\((implicit|enchant|crafted|fractured|rune|desecrated|scourge|crucible|augmented|unmet|mutated)\)$")
UNSCALABLE = " — Неизменяемое значение"
# Advanced copies (Ctrl+Alt+C) add "{ Префикс ... }" lines and roll ranges such as 11(7-11).
ADVANCED_INFO = re.compile(r"^\{.*\}$")
ROLL_RANGE = re.compile(r"(\d+(?:[.,]\d+)?)\((?:[-+]?\d+(?:[.,]\d+)?)(?:-[-+]?\d+(?:[.,]\d+)?)?\)")
UNUSABLE = "Вы не можете использовать этот предмет"
GRANTED = re.compile(r"^Дарует умение: (?!.*\d+ уровня$)(.+)$")
POB_DIRS = {"poe1": ROOT / "vendor" / "pob", "poe2": ROOT / "vendor" / "pob2"}

RARITIES = {"Обычный": "Normal", "Волшебный": "Magic", "Редкий": "Rare", "Уникальный": "Unique", "Камень": "Gem"}
EXACT_LINES = {
    "Требования:": "Requirements:", "Осквернено": "Corrupted", "Дважды осквернено": "Corrupted",
    "Отражено": "Mirrored", "Разделено": "Split", "Неопознано": "Unidentified",
    "Расколотый предмет": "Fractured Item", "Синтезированный предмет": "Synthesised Item",
    "Предмет Создателя": "Shaper Item", "Древний предмет": "Elder Item", "Предмет Крестоносца": "Crusader Item",
    "Предмет Охотника": "Hunter Item", "Предмет Избавительницы": "Redeemer Item", "Предмет Вождя": "Warlord Item",
    "Предмет Пожирателя миров": "Eater of Worlds Item", "Предмет Пламенного экзарха": "Searing Exarch Item",
}
PROPERTIES = {
    "Уровень предмета": "Item Level", "Качество": "Quality", "Уровень": "Level",
    "Сила": "Str", "Ловкость": "Dex", "Интеллект": "Int",
}
# Shown by the game but recalculated by PoB from the base and mods, so they are left out.
SKIPPED_PROPERTIES = (
    "Класс предмета", "Гнезда", "Броня", "Уклонение", "Энерг. щит", "Энергетический щит", "Барьер",
    "Рунический барьер", "Шанс заблокировать удар", "Шанс блока", "Физический урон", "Урон от стихий",
    "Урон от молнии", "Урон от холода", "Урон от огня", "Урон от хаоса", "Шанс критического удара",
    "Шанс крит. попадания", "Атак в секунду", "Дальность оружия", "Время перезарядки", "Дух",
    "Ячейки оберегов", "Радиус", "Размер стопки", "Примечание",
)
REQUIRES = re.compile(r"^Требуется:\s*(?:Уровень\D*(?P<level>\d+))?\D*(?:(?P<str>\d+)\s*Сил\w*)?\D*"
                      r"(?:(?P<dex>\d+)\s*Ловк\w*)?\D*(?:(?P<int>\d+)\s*Инт\w*)?\s*$")
# PoB turns every non-ASCII byte of an item name into "?", so rare names are given to it in Latin letters.
LATIN = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
                 ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s",
                  "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya"]))
OPPOSITES = (("increased", "reduced"), ("more", "less"), ("faster", "slower"))


def looks_russian(text):
    first = (text or "").strip().splitlines()[:1]
    return bool(first) and first[0].startswith("Класс предмета:")


def transliterate(text):
    out = []
    for char in text:
        latin = LATIN.get(char.lower())
        if latin is None:
            out.append(char if ord(char) < 128 else "")
        else:
            out.append(latin.capitalize() if char.isupper() else latin)
    return "".join(out).strip() or "Item"


def _records(path):
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def _fill(template, values):
    parts = template.split("#")
    if len(parts) - 1 != len(values):
        return None
    text = parts[0]
    for value, part in zip(values, parts[1:]):
        text += value + part
    return text.replace("++", "+").replace("+-", "-")


def line_key(template):
    """Dictionary key of a line: every number becomes "#", also fixed ones as in "per 100 maximum Mana"."""
    return NUMBER.sub("#", template.replace("+#", "#"))


def rolled(template, values):
    """The values at the template's "#" places, or None if its fixed numbers differ."""
    places = re.findall(r"#|" + NUMBER.pattern, template.replace("+#", "#"))
    if len(places) != len(values):
        return None
    if any(place != "#" and float(place.replace(",", ".")) != float(value) for place, value in zip(places, values)):
        return None
    return [value for place, value in zip(places, values) if place == "#"]


def _negated(ref, values):
    for word, opposite in OPPOSITES:
        if re.search(rf"\b{word}\b", ref):
            return re.sub(rf"\b{word}\b", opposite, ref, count=1), values
        if re.search(rf"\b{opposite}\b", ref):
            return re.sub(rf"\b{opposite}\b", word, ref, count=1), values
    if values:
        first = values[0].lstrip("+-")
        return ref, [first if values[0].startswith("-") else "-" + first] + values[1:]
    return ref, values


def _base_skills(pob_dir):
    """Base type -> skills its implicit grants without a level, read from PoB's base data."""
    result = {}
    folder = pob_dir / "Data" / "Bases" if pob_dir else None
    if not folder or not folder.is_dir():
        return result
    for path in folder.glob("*.lua"):
        for block in path.read_text(encoding="utf-8", errors="replace").split("itemBases[")[1:]:
            name = re.search(r'\bname = "([^"]+)"', block)
            implicit = re.search(r'\bimplicit = "([^"]*)"', block)
            if name and implicit:
                skills = re.findall(r"Grants Skill: (?!Level)([^\\]+?)(?:\\n|$)", implicit.group(1))
                if skills:
                    result[name.group(1)] = skills
    return result


class Translator:
    def __init__(self, game):
        folder = I18N / game
        self.bases, self.uniques = {}, {}
        for record in _records(folder / "items.ndjson"):
            if not record.get("name") or not record.get("refName"):
                continue
            if record.get("namespace") == "ITEM":
                self.bases.setdefault(record["name"], record["refName"])
            elif record.get("namespace") == "UNIQUE":
                self.uniques.setdefault(record["name"], record["refName"])
        self.base_names = sorted(self.bases, key=len, reverse=True)
        self.templates, self.fixed, self.mixed = {}, {}, {}
        for entry in _records(folder / "stats.ndjson"):
            # Local and global versions of one stat share a line and list both under "stats".
            for record in entry.get("stats") or [entry]:
                self._add_stat(record)
        # Skill names, learnt from "Grants Skill: Level # <skill>" lines.
        self.skills = {}
        for text, (ref, _) in self.templates.items():
            ru = re.fullmatch(r"Дарует умение: (.+) # уровня", text)
            en = re.fullmatch(r"Grants Skill: Level # (.+)", ref)
            if ru and en:
                self.skills.setdefault(ru.group(1), en.group(1))
        self.base_skills = _base_skills(POB_DIRS.get(game))
        self._granted = []

    def _add_stat(self, record):
        # "Inverted" records pair a Russian line with the opposite English one: "увеличение" with "reduced".
        inverted = bool((record.get("trade") or {}).get("inverted"))
        if "ref" in record:
            for matcher in record.get("matchers", []):
                text = matcher["string"].strip()
                if "value" in matcher:
                    if "#" not in text:
                        value = -matcher["value"] if inverted else matcher["value"]
                        self.fixed.setdefault(text, (record["ref"], str(value)))
                else:
                    if NUMBER.search(text):
                        self.mixed.setdefault(line_key(text), []).append(
                            (text, record["ref"], bool(matcher.get("negate")) != inverted))
                    self.templates.setdefault(text, (record["ref"], bool(matcher.get("negate")) != inverted))

    def base_in(self, line):
        """The English base type for a Russian base name, or one found inside a magic item name."""
        if line in self.bases:
            return self.bases[line]
        for name in self.base_names:
            if name in line:
                return self.bases[name]
        return None

    def stat(self, line):
        """English text for one Russian modifier line (may hold a newline), or None."""
        if line in self.fixed:
            ref, value = self.fixed[line]
            negative = value.startswith("-")
            ref, values = _negated(ref, [value.lstrip("-")]) if negative else (ref, [value])
            return _fill(ref, values)
        values = [value.replace(",", ".") for value in NUMBER.findall(line)]
        skeleton = NUMBER.sub("#", line)
        found = self.templates.get(skeleton)
        if not found:
            for template, ref, negate in self.mixed.get(skeleton, []):
                kept = rolled(template, values)
                if kept is not None:
                    found, values = (ref, negate), kept
                    break
            else:
                return None
        ref, negate = found
        if negate:
            ref, values = _negated(ref, [value.lstrip("+") for value in values])
        return _fill(ref, values)

    def header(self, lines):
        """Translates the first section: class, rarity, name and base type."""
        out, rarity, names = [], None, []
        for line in lines:
            if line.startswith("Класс предмета:"):
                continue
            if line.startswith("Редкость:"):
                rarity = RARITIES.get(line.split(":", 1)[1].strip())
                out.append(f"Rarity: {rarity or 'Rare'}")
            else:
                names.append(line)
        if not names:
            return None
        if rarity in ("Rare", "Unique") and len(names) >= 2:
            title = self.uniques.get(names[0]) or transliterate(names[0])
            base = self.base_in(names[1])
            return out + [title, base] if base else None
        base = self.base_in(names[-1])
        return out + [base] if base else None

    def title(self, text):
        """The item's own Russian name, as the game shows it, for cards and the gear panel."""
        header = text.replace("\r\n", "\n").split(SEPARATOR)[0].split("\n")
        names = [line.strip() for line in header if line.strip()
                 and not line.startswith(("Класс предмета:", "Редкость:"))]
        return ", ".join(names[:2])

    def line(self, line):
        """Returns (English line or None, recognised). Recognised lines may still be dropped."""
        if line in EXACT_LINES:
            return EXACT_LINES[line], True
        match = re.match(r"^(.+?):\s*(.+)$", line)
        if match and match.group(1) in PROPERTIES:
            return f"{PROPERTIES[match.group(1)]}: {match.group(2)}", True
        if match and match.group(1) in SKIPPED_PROPERTIES:
            return None, True
        granted = GRANTED.match(MARKER.sub("", line))
        if granted:
            # Plain skills a base grants (a trap's own trap skill) have no dictionary line;
            # the base's PoB implicit names them.
            skill = self.skills.get(granted.group(1)) or (self._granted.pop(0) if self._granted else None)
            if skill:
                return f"Grants Skill: {skill}" + (MARKER.search(line).group(0) if MARKER.search(line) else ""), True
        requires = REQUIRES.match(line)
        if requires and any(requires.groupdict().values()):
            parts = [f"Level {requires['level']}"] if requires["level"] else []
            parts += [f"{requires[key]} {name}" for key, name in (("str", "Str"), ("dex", "Dex"), ("int", "Int"))
                      if requires[key]]
            return "Requires: " + ", ".join(parts), True
        marker = MARKER.search(line)
        body = line[:marker.start()] if marker else line
        body = body.replace(UNSCALABLE, "").strip()
        english = self.stat(body)
        if english is not None:
            return english + (marker.group(0) if marker else ""), True
        if not CYRILLIC.search(body):
            return line, True
        return None, False

    def translate(self, text):
        """Returns (English text or None if the base type is unknown, untranslated Russian lines)."""
        sections, current = [], []
        for raw in text.replace("\r\n", "\n").split("\n"):
            raw = ROLL_RANGE.sub(r"\1", raw.strip())
            if ADVANCED_INFO.match(raw) or raw.startswith(UNUSABLE):
                continue
            if raw == SEPARATOR:
                sections.append(current)
                current = []
            elif raw:
                current.append(raw)
        sections.append(current)
        sections = [section for section in sections if section]
        # Items the character cannot use put their name and base in a section of their own.
        if len(sections) > 1 and all(line.startswith(("Класс предмета:", "Редкость:")) for line in sections[0]):
            sections[:2] = [sections[0] + sections[1]]
        header = self.header(sections[0])
        if header is None:
            return None, []
        self._granted = list(self.base_skills.get(header[-1], []))
        out, missed = [["Item Class: Unknown"] + header], []
        for section in sections[1:]:
            lines, unknown, index, translated_stat = [], [], 0, False
            while index < len(section):
                pair = section[index] + "\n" + section[index + 1] if index + 1 < len(section) else None
                joined = self.stat(MARKER.sub("", pair)) if pair else None
                if joined is not None:
                    lines.extend(joined.split("\n"))
                    translated_stat = True
                    index += 2
                    continue
                english, known = self.line(section[index])
                if english is not None:
                    lines.append(english)
                    translated_stat = translated_stat or (known and english != section[index])
                elif not known:
                    unknown.append(section[index])
                index += 1
            # Sections with no recognised line are flavour or help text; their lines are not reported.
            if translated_stat:
                missed.extend(unknown)
            if lines:
                out.append(lines)
        return f"\n{SEPARATOR}\n".join("\n".join(section) for section in out), missed


_cache = {}


def translator_for(game):
    if game not in _cache:
        _cache[game] = Translator(game)
    return _cache[game]
