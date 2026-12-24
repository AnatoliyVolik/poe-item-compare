"""Market prices from poe.ninja, and finding priced item names in text read from the screen.

The app never calls poe.ninja itself. It downloads a small file that tools/fetch_prices.py refreshes
for all users, because https://poe.ninja/docs/api asks desktop apps to share a cache.
"""
import difflib
import json
import os
import pathlib
import re
import time
import urllib.error
import urllib.request

from i18n import t

ROOT = pathlib.Path(__file__).resolve().parent.parent
I18N = ROOT / "vendor" / "i18n"
PRICE_URL = "https://raw.githubusercontent.com/AnatoliyVolik/poe-item-compare/prices/{game}.json"
REFRESH_SECONDS = 20 * 60
STALE_SECONDS = 6 * 3600
MIN_RATIO = 0.86
MIN_WORD_RATIO = 0.75
# Names that differ only a little from the runner-up are shown as unsure.
CLEAR_LEAD = 0.03

CATEGORIES = {
    "Currency": "Валюта", "Fragment": "Фрагменти", "Fragments": "Фрагменти", "Runegraft": "Рунграфти",
    "AllflameEmber": "Жарини Allflame", "Tattoo": "Татуювання", "Omen": "Омени", "Ritual": "Ритуал: омени",
    "DjinnCoin": "Монети джинів", "Ducat": "Дукати", "EnshroudingCrystal": "Кристали",
    "DivinationCard": "Гадальні карти", "Artifact": "Експедиція: артефакти", "Oil": "Олії",
    "DeliriumOrb": "Деліріум", "Delirium": "Деліріум", "Scarab": "Скарабеї", "Astrolabe": "Астролябії",
    "Thread": "Нитки", "Fossil": "Делв: скам'янілості", "Resonator": "Делв: резонатори", "Essence": "Есенції",
    "Essences": "Есенції", "Abyss": "Безодня", "UncutGems": "Неогранені камені",
    "LineageSupportGems": "Камені роду", "SoulCores": "Ядра душі", "Idols": "Ідоли", "Runes": "Руни",
    "Expedition": "Експедиція", "Breach": "Розлом: каталізатори", "Verisium": "Експедиція: веризій і сплави",
    "Forgemarks": "Клейма", "Incubator": "Інкубатори", "Invitation": "Запрошення",
    "UniqueTablets": "Унікальні таблички", "Gems": "Рунні камені", "PrecursorTablets": "Таблички",
}

# Windows OCR mixes look-alike letters of the two alphabets, so both sides are folded the same way.
LOOKALIKE = str.maketrans("abcehkmoptxy", "авсенкмортху")
FOLD = str.maketrans({"ё": "е", "й": "и", "0": "о"})
LEVEL = re.compile(r"\s*\((?:level|уровень)\s*(\d+)\)\s*$", re.I)
LEVEL_WORD = re.compile(r"\W*(?:level|уровень|ур)\b", re.I)
LEVEL_IN_TEXT = re.compile(r"(?:level|уровень|ур\.?)\W{0,3}(\d{1,2})", re.I)
# "Skill: Skyfall" and "Skill Level 20: Skyfall" in the list of runeshape combinations.
GEM_PREFIX = r"(?:умение|умения|поддержка|поддержки|skill|support)"
COUNT = re.compile(r"^(?:(\d{1,4})\s*[xхX×Х]|[xхX×Х]\s*(\d{1,4})|(\d{1,4}))$")


def fold(text):
    text = re.sub(t(r"[^0-9a-zа-я]+"), " ", text.lower().replace("ё", t("е")))
    return " ".join(text.translate(LOOKALIKE).translate(FOLD).split())


GEM_PREFIXES = set(map(fold, GEM_PREFIX[3:-1].split("|")))
LEVEL_WORDS = set(map(fold, r"(?:level|уровень)"[3:-1].split("|")))


def _reads_as(word, wanted):
    """Whether a word is one of the wanted ones; the OCR may misread or lose a letter."""
    return bool(difflib.get_close_matches(fold(word), wanted, 1, 0.8))


def category_label(category):
    name = CATEGORIES.get(category)
    return t(name) if name else t("Унікальні") if category.startswith("Unique") else category


def trend_of(item):
    """(change in percent, prices of the last days up to now), or None without enough data."""
    points = [point for point in item.get("trend") or [] if isinstance(point, (int, float)) and point > -100]
    if len(points) < 3:
        return None
    if points[0]:
        points.insert(0, 0)  # poe.ninja counts from the day before its first point.
    scale = item["value"] / (1 + points[-1] / 100)
    return points[-1], [scale * (1 + point / 100) for point in points]


def _short(number):
    return f"{number:.0f}" if number >= 100 else f"{number:.3g}"


def _count(token):
    match = COUNT.match(token.strip(".,:;()"))
    return int(next(group for group in match.groups() if group)) if match else None


class PriceBook:
    def __init__(self, game, data):
        self.game, self.league, self.updated = game, data["league"], data["updated"]
        self.primary = data["primary"]
        rates = {self.primary: 1.0, **{key: 1 / value for key, value in data["rates"].items() if value}}
        self.divine, self.chaos, self.exalted = rates.get("divine"), rates.get("chaos"), rates.get("exalted")
        russian, runeforged = {}, []
        path = I18N / game / "items.ndjson"
        if path.is_file():
            with path.open(encoding="utf-8") as lines:
                for line in lines:
                    if line.strip():
                        record = json.loads(line)
                        if record.get("name") and record.get("refName"):
                            russian.setdefault(record["refName"], record["name"])
                            if record.get("namespace") == "GEM" and "runeforged" in (record.get("tags") or []):
                                runeforged.append(record["refName"])
        self.items = []
        self.names = {}  # folded name -> list of item indexes (levels of one gem share a name)
        for index, raw in enumerate(data["items"]):
            level = LEVEL.search(raw["name"])
            item = {**raw, "ru": russian.get(raw["name"]), "level": int(level.group(1)) if level else None}
            # Rarely traded items have unreliable prices.
            if "volume" in raw:
                item["thin"] = raw["volume"] < self.divine
            else:
                item["thin"] = raw.get("listings", 0) < 5
            self.items.append(item)
            for name in (item["name"], item["ru"]):
                if name:
                    known = self.names.setdefault(fold(LEVEL.sub("", name)), [])
                    if index not in known:
                        known.append(index)
        # Runeforged gems are rewards too, but poe.ninja does not follow most of them. Some have a price
        # that a person looked up on the trade site, with its date ("seen"); the others have none.
        manual = {raw["name"]: raw for raw in data.get("manual") or []}
        gems = [{"name": english, "ru": russian[english], "level": None, "value": 0, "thin": False, "category": "Gems",
                 "gem": True, **manual.get(english, {"unpriced": True})} for english in dict.fromkeys(runeforged)
                if fold(english) not in self.names and fold(russian[english]) not in self.names]
        self.items += [gem for gem in gems if "seen" in gem]
        self.known = self.items + [gem for gem in gems if "unpriced" in gem]
        for index, gem in enumerate(self.known):
            if gem.get("gem"):
                for name in (gem["name"], gem["ru"]):
                    self.names[fold(name)] = [index]
        self.trigrams = {}
        for name in self.names:
            for part in {name[i:i + 3] for i in range(len(name) - 2)}:
                self.trigrams.setdefault(part, set()).add(name)
        self.vocabulary = {word for name in self.names for word in name.split() if len(word) > 5}

    def format(self, value):
        """A value in the league's primary currency as the player would say it."""
        if self.divine and value >= 0.5 * self.divine:
            return f"{_short(value / self.divine)} div"
        if self.chaos and (value >= self.chaos or not self.exalted):
            chaos = value / self.chaos
            return f"{_short(chaos)} chaos" if chaos >= 0.1 else "<0.1 chaos"
        exalted = value / self.exalted if self.exalted else 0
        return f"{exalted:.2g} ex" if exalted >= 0.1 else "<0.1 ex"

    def age(self, now=None):
        return max(0, (now or time.time()) - self.updated)

    def _entry(self, name, level=None, count=1, unsure=False, russian=True):
        """One find. A gem name without a readable level covers the whole price range."""
        items = [self.known[i] for i in self.names[name]]
        exact = [item for item in items if level is not None and item["level"] == level]
        chosen = exact or items
        low = min(chosen, key=lambda item: item["value"])
        high = max(item.get("max", item["value"]) for item in chosen)
        title = (low["ru"] if russian else None) or low["name"]
        if len(chosen) > 1:
            title = LEVEL.sub("", title)
        return {"title": title, "name": low["name"], "category": low["category"], "count": count,
                "value": low["value"], "max": high, "total": low["value"] * count,
                "thin": low["thin"], "unsure": unsure, "trend": trend_of(low), "unpriced": low.get("unpriced", False),
                "seen": low.get("seen")}

    def price_label(self, entry):
        if entry.get("unpriced"):
            return t("без ціни")
        text = self.format(entry["total"])
        if entry.get("seen"):
            return f"{text} · {entry['seen'][8:]}.{entry['seen'][5:7]}"
        if entry["max"] > entry["value"] * 1.05:
            text = t("від {price}", price=text)
        elif entry["thin"] or entry["unsure"]:
            text = f"≈{text}"
        return text

    def for_item_text(self, text, unpriced=False):
        """The entry for an item copied from the game with Ctrl+C, or None."""
        sections = [s.strip().splitlines() for s in (text or "").replace("\r\n", "\n").split("--------")]
        head = [line.strip() for section in sections[:2] for line in section if line.strip()]
        russian = bool(re.search(r"[А-Яа-яЁё]", head[0])) if head else False
        stack = re.search(t(r"(?:Stack Size|Размер стопки):\s*([\d\s.,\u00a0]+)/"), text or "")
        count = int(re.sub(r"\D", "", stack.group(1)) or 1) if stack else 1
        level = re.search(t(r"^(?:Level|Уровень):\s*(\d+)"), text or "", re.M)
        for line in head[:6]:
            in_name = LEVEL.search(line)
            name = fold(LEVEL.sub("", line))
            if name in self.names and (unpriced or not self.known[self.names[name][0]].get("unpriced")):
                found = in_name or level
                return self._entry(name, int(found.group(1)) if found else None, count, russian=russian)
        return None

    def by_name(self, name, count, russian=False):
        """The entry for an exact English name from poe.ninja, or None."""
        item = next((item for item in self.items if item["name"] == name), None)
        return self._entry(fold(LEVEL.sub("", name)), item["level"], count, russian=russian) if item else None

    def _best_name(self, text):
        """(name, start, end, unsure) of the best priced name inside one folded line."""
        votes = {}
        for part in {text[i:i + 3] for i in range(len(text) - 2)}:
            for name in self.trigrams.get(part, ()):
                votes[name] = votes.get(name, 0) + 1
        ranked = sorted((n for n, v in votes.items() if v >= 0.45 * (len(n) - 2)),
                        key=lambda n: -votes[n] / (len(n) - 2) - len(n) / 200)[:25]
        words, starts, position = text.split(), [], 0
        for word in words:
            starts.append(position)
            position += len(word) + 1
        found = []
        for name in ranked:
            size = name.count(" ") + 1
            for length in {size, size + 1, max(1, size - 1)}:
                for first in range(len(words) - length + 1):
                    piece = " ".join(words[first:first + length])
                    ratio = _similar(name, piece)
                    if ratio:
                        found.append((ratio, len(name), name, first, first + length))
        if not found:
            return None
        # A longer name wins over a shorter one it contains ("Greater Chaos Orb" over "Chaos Orb").
        best = max(found, key=lambda f: (f[0] * f[1], f[0]))
        rivals = [f[0] for f in found if f[2] != best[2] and f[3] < best[4] and f[4] > best[3]
                  and f[1] >= 0.8 * best[1]]
        unsure = best[0] < 1 and bool(rivals) and best[0] - max(rivals) < CLEAR_LEAD
        return best[2], best[3], best[4], unsure, best[0]

    def find(self, lines):
        """Priced items in OCR output: entries with "box" (left, top, width, height) and a screen order."""
        rows = []
        for line in lines:
            words = [(text, x, y, w, h) for text, x, y, w, h in line["words"] if fold(text) or _count(text)]
            if words:
                rows.append({"words": words, "box": _bounds(words), "lang": line.get("lang", "")})
        for row in rows:
            if row["lang"].startswith("ru"):
                self._recover(row, rows)
            row["words"] = [part for word in row["words"] for part in self._split_joined(word)]
        found = []
        for row in rows:
            found += self._find_in(row["words"], row, rows)
        # Long names wrap onto a second line.
        for upper in rows:
            for lower in rows:
                if upper is lower or upper["lang"] != lower["lang"] or not _wraps(upper["box"], lower["box"]):
                    continue
                split = len(upper["words"])
                for entry in self._find_in(upper["words"] + lower["words"], upper, rows):
                    first, last = entry["span"]
                    if first < split < last:
                        found.append(entry)
        kept = []
        for entry in sorted(found, key=lambda e: (-e["score"], e["unsure"])):
            if not any(_overlap(entry["box"], other["box"]) for other in kept):
                kept.append(entry)
        # Everything that was read, so that price tags do not cover it.
        readable = [row for row in rows if row["lang"].startswith("ru")] or rows
        texts = [word[1:] for row in readable for word in row["words"]]
        for entry in kept:
            entry["texts"] = texts
        return sorted(kept, key=lambda e: -e["total"])

    def _recover(self, row, rows):
        """The Russian OCR drops a word that touches an icon; the English one still sees it as look-alike letters."""
        for other in rows:
            if other["lang"] == row["lang"]:
                continue
            for text, x, y, w, h in other["words"]:
                middle = y + h / 2
                if not row["box"][1] < middle < row["box"][1] + row["box"][3] or any(
                        x < right + width and right < x + w for _, right, _, width, _ in row["words"]):
                    continue
                word = self._known_word(text)
                if word:
                    near = min(row["words"], key=lambda known: abs(known[1] - x))
                    row["words"].append((word, x, near[2], w, near[4]))
        row["words"].sort(key=lambda word: word[1])
        row["box"] = _bounds(row["words"])

    def _known_word(self, text):
        """The word of some name that a misread one stands for, or None. An icon may read as its first letter."""
        read = re.sub(r"[\W_]+", "", text.lower()).translate(LOOKALIKE).translate(FOLD)
        if len(read) < 6:
            return None
        ranked = sorted(((max(difflib.SequenceMatcher(None, word, piece, autojunk=False).ratio()
                              for piece in (read, read[1:])), word)
                         for word in self.vocabulary if abs(len(word) - len(read)) < 4), reverse=True)[:2]
        clear = ranked and ranked[0][0] >= 0.7 and (len(ranked) < 2 or ranked[0][0] - ranked[1][0] > CLEAR_LEAD)
        return ranked[0][1] if clear else None

    def _split_joined(self, word):
        """"Greater/Perfect" (an icon between them may hide the slash) as two words; the first one ends with "/"."""
        text, x, y, w, h = word
        whole = fold(text).replace(" ", "")
        if len(whole) < 12 or whole in self.vocabulary:
            return [word]
        first = max((known for known in self.vocabulary if whole.startswith(known)), key=len, default="")
        last = max((known for known in self.vocabulary if whole.endswith(known)), key=len, default="")
        if not first or not last or not 0 <= len(whole) - len(first) - len(last) <= 2:
            return [word]
        cut, start = w * len(first) / len(whole), w * (len(whole) - len(last)) / len(whole)
        return [(first + "/", x, y, cut, h), (last, x + start, y, w - start, h)]

    def _find_in(self, words, row, rows):
        text, owners = [], []
        for index, word in enumerate(words):
            for part in fold(word[0]).split():
                text.append(part)
                owners.append(index)
        spans, matches = [(0, len(text))], []
        while spans:  # One line may offer several items: "Greater Essence of Battle and Perfect Essence of Battle".
            low, high = spans.pop()
            best = self._best_name(" ".join(text[low:high])) if low < high else None
            if not best:
                continue
            name, first, last, unsure, ratio = best
            first, last = first + low, last + low
            matches.append((name, owners[first], owners[last - 1] + 1, unsure, ratio))
            spans += [(low, first), (last, high)]
            # "Greater/Perfect Essence of Haste" names two items that share the end.
            ending = name.partition(" ")[2]
            if first > low and words[owners[first - 1]][0].endswith("/") and f"{text[first - 1]} {ending}" in self.names:
                matches.append((f"{text[first - 1]} {ending}", owners[first - 1], owners[first - 1] + 1, unsure, ratio))
                spans[-2] = (low, first - 1)
        claimed = {index for match in matches for index in range(match[1], match[2])}
        entries = [self._found(match, words, row, rows, claimed) for match in matches]
        return [entry for entry in entries if entry]

    def _found(self, match, words, row, rows, claimed):
        """The entry for one name in a line, or None when it is only a part of other text."""
        name, start, end, unsure, ratio = match
        items = [self.known[i] for i in self.names[name]]
        before, after = [w[0] for w in words[:start]], [w[0] for w in words[end:]]
        # Uniques and one-word names are common words too: take them only when they are the whole line.
        extra = [w for w in before + after if _count(w) is None and len(fold(w)) > 2]
        single = " " not in name
        prefix = [w for w in before if _count(w) is None and not _reads_as(w, LEVEL_WORDS)]
        if len(prefix) == 1 and _reads_as(prefix[0], GEM_PREFIXES):
            extra = [w for w in extra if w != prefix[0]]
        elif single and items[0].get("gem"):
            return None  # "Repulsion" alone is an ordinary word.
        if items[0].get("gem"):
            if [w for w in extra if not LEVEL_WORD.match(w) and not _reads_as(w, LEVEL_WORDS)]:
                return None  # Gem names also occur inside descriptions.
            extra = []
        if extra and (single or items[0]["category"].startswith("Unique")):
            return None
        if single and (ratio < 0.93 or len(name) < 4):
            return None
        # Counts and levels are looked for between this name and its neighbours in the line.
        low = max((index + 1 for index in claimed if index < start), default=0)
        high = min((index for index in claimed if index >= end), default=len(words))
        before, after = [w[0] for w in words[low:start]], [w[0] for w in words[end:high]]
        level = None
        if items[0]["level"] is not None:
            near = " ".join(before + after + [w[0] for other in rows if _wraps(row["box"], other["box"])
                                              for w in other["words"]])
            match = LEVEL_IN_TEXT.search(near)
            level = int(match.group(1)) if match else None
            extra = []
        count = next((n for n in (_count(w) for w in before[-1:] + after[:1]) if n), None)
        if level is not None and count == level or items[0].get("gem") and any(
                LEVEL_WORD.match(w) or _reads_as(w, LEVEL_WORDS) for w in before + after):
            count = None  # The number is the level of the gem.
        count = count or self._count_beside(_bounds(words[start:end]), rows) or 1
        # A leftover word beside the name may be a misread part of a longer name.
        beside = any(len(fold(w)) > 3 and w in extra for w in before[-1:] + after[:1])
        # A hole before "Essence of Battle" may be an unread "Perfect".
        hole = start > 0 and words[start][1] - words[start - 1][1] - words[start - 1][3] > 3.5 * words[start][4]
        if hole and any(known.endswith(f" {name}") for known in self.names):
            unsure = True
        entry = self._entry(name, level, count, unsure or beside, row["lang"].startswith("ru"))
        entry.update(box=_bounds(words[start:end]), span=(start, end), score=ratio * len(name))
        return entry

    @staticmethod
    def _count_beside(box, rows):
        """"3x" that the OCR returned as a separate line just left or right of the name."""
        x, y, w, h = box
        for row in rows:
            if len(row["words"]) != 1 or not re.search(t(r"[xхX×Х]"), row["words"][0][0]):
                continue
            cx, cy, cw, ch = row["box"]
            if abs((cy + ch / 2) - (y + h / 2)) < h * 0.6 and -3 * h < max(x - cx - cw, cx - x - w) < 3 * h:
                return _count(row["words"][0][0])
        return None


def _similar(name, piece):
    """How well a piece of a line reads as the name, or 0. Every word has to match by itself:
    names of one family share all words but one ("Essence of Fear", "Essence of Dread")."""
    if name == piece:
        return 1.0
    if abs(len(piece) - len(name)) > 0.15 * len(name) + 1:
        return 0
    wanted, seen = name.split(), piece.split()
    if len(wanted) != len(seen):
        # OCR joined or split a word.
        ratio = difflib.SequenceMatcher(None, name.replace(" ", ""), piece.replace(" ", ""), autojunk=False).ratio()
        return ratio * 0.99 if ratio >= 0.95 else 0
    for a, b in zip(wanted, seen):
        if a != b and (len(a) < 4 or difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() < MIN_WORD_RATIO):
            return 0
    ratio = difflib.SequenceMatcher(None, name, piece, autojunk=False).ratio()
    return ratio if ratio >= MIN_RATIO else 0


def _bounds(words):
    left, top = min(w[1] for w in words), min(w[2] for w in words)
    return (left, top, max(w[1] + w[3] for w in words) - left, max(w[2] + w[4] for w in words) - top)


def _wraps(upper, lower):
    gap = lower[1] - upper[1] - upper[3]
    height = max(upper[3], lower[3])
    centres = abs((upper[0] + upper[2] / 2) - (lower[0] + lower[2] / 2))
    return -0.3 * height < gap < 0.9 * height and (centres < 1.5 * height or abs(upper[0] - lower[0]) < height)


def _overlap(a, b):
    width = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    height = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return width > 0 and height > 0 and width * height > 0.3 * min(a[2] * a[3], b[2] * b[3])


class PriceStore:
    """Keeps the price file of one game fresh and usable offline."""

    def __init__(self, game, folder, url=PRICE_URL):
        self.game, self.url = game, url.format(game=game)
        self.path = pathlib.Path(folder) / f"prices-{game}.json"
        self.book, self.error, self.etag, self.checked = None, None, None, 0
        try:
            self.book = PriceBook(game, json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError):
            pass

    def refresh(self, force=False):
        """Downloads the file when it changed. Returns True when new prices were loaded."""
        if not force and time.monotonic() - self.checked < REFRESH_SECONDS and self.checked:
            return False
        self.checked = time.monotonic()
        headers = {"User-Agent": "PoE-Item-Compare", "Accept-Encoding": "identity"}
        if self.etag and self.book:
            headers["If-None-Match"] = self.etag
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url, headers=headers), timeout=15) as response:
                raw, etag = response.read(), response.headers.get("ETag")
            book = PriceBook(self.game, json.loads(raw.decode("utf-8")))
        except urllib.error.HTTPError as error:
            self.error = None if error.code == 304 else f"HTTP {error.code}"
            return False
        except (OSError, ValueError, KeyError) as error:
            self.error = str(error)
            return False
        self.book, self.etag, self.error = book, etag, None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_bytes(raw)
            os.replace(temporary, self.path)
        except OSError:
            pass
        return True
