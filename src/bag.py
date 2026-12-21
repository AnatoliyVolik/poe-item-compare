"""Recognises stacks in a picture of the open inventory by the colours of their icons.

ScreenText.exe finds the cells; here they are compared with the prints of known icons.
"""
import base64
import functools
import json
import math
import operator
import pathlib
import re
import zlib

FOLDER = pathlib.Path(__file__).resolve().parent / "icons"
PHOTO, FINE, COARSE = 72, 24, 8
GOOD, SURE = 0.45, 1.25  # Difference against the icon's own contrast; the runner-up must be this much worse.
LEVEL = re.compile(r"\(Level (\d+)\)$")
ROMAN = {
    "I": "##/##/##/##/##/##/##/##/##/##/##/##/##/##",
    "V": ".##........#/###.......##/.###......##/.###......##/..##.....##./..###....##./..###....#../...##...##../...###..##../...###..#.../....##.##.../....####..../.....###..../.....###....",
    "X": "##.....##/.##...##./.##...##./..##.##../...###.../...###.../...###.../...###.../..##.##../..##.##../.##...##./.##...##./##.....##",
}
VALUES = {"I": 1, "V": 5, "X": 10}


def shape(rows):
    """8 x 12 shares of ink and the width against the height."""
    height, width = len(rows), len(rows[0])
    grid = []
    for b in range(12):
        for a in range(8):
            ink = seen = 0
            for y in range(b * height // 12, max(b * height // 12 + 1, (b + 1) * height // 12)):
                for x in range(a * width // 8, max(a * width // 8 + 1, (a + 1) * width // 8)):
                    ink += rows[y][x] == "#"
                    seen += 1
            grid.append(ink / seen)
    return grid, width / height


def split(rows):
    """Separate characters: columns without ink divide them."""
    parts, start = [], None
    for x in range(len(rows[0]) + 1):
        inked = x < len(rows[0]) and any(row[x] == "#" for row in rows)
        if inked and start is None:
            start = x
        elif not inked and start is not None:
            part = [row[start:x] for row in rows]
            inks = [y for y, row in enumerate(part) if "#" in row]
            parts.append(part[inks[0]:inks[-1] + 1])
            start = None
    return parts


def read_mark(dots, letters):
    """(text, sure) of a cut-out number."""
    known = {key: shape(value.split("/")) for key, value in letters.items()}
    text, sure = "", True
    for part in split(dots.split("/")):
        grid, wide = shape(part)
        found = sorted((sum((a - b) ** 2 for a, b in zip(grid, other)) / 96 + 1.2 * (wide - width) ** 2, key)
                       for key, (other, width) in known.items())
        text += found[0][1]
        sure = sure and found[0][0] < 0.2 and found[1][0] > found[0][0] * 1.15
    return text, sure


def roman(text):
    values = [VALUES[letter] for letter in text]
    return sum(-value if value < max(values[i + 1:], default=0) else value for i, value in enumerate(values))


def shrink(look, channels):
    """The 24 x 24 print averaged to 8 x 8."""
    step, result = FINE // COARSE, []
    for b in range(COARSE):
        for a in range(COARSE):
            for channel in range(channels):
                result.append(sum(look[((b * step + y) * FINE + a * step + x) * channels + channel]
                                  for y in range(step) for x in range(step)) / step ** 2)
    return result



@functools.cache
def digits():
    """{digit: ({point of the cell: brightness 0..1}, width)}: the figures and their dark edge, where the game draws the first one."""
    result = {}
    for key, value in json.loads((FOLDER / "digits.json").read_text(encoding="utf-8")).items():
        points = {(value["x"] + x, value["y"] + y): int(level) / 9
                  for y, row in enumerate(value["rows"]) for x, level in enumerate(row) if level != "."}
        result[key] = points, max(x for (x, _), level in points.items() if level > 0.4) + 1
    return result


@functools.cache
def stencil(key, dx, dy, points=None):
    """What to pick from the cell for a figure moved by dx, dy: (function, brightness less its mean, sum of squares)."""
    wanted = {(x + dx, y + dy): level for (x, y), level in digits()[key][0].items()}
    places = [(x, y) for x, y in points or wanted if 0 <= x < PHOTO and 0 <= y < PHOTO]
    if len(places) < 20:
        return None
    levels = [wanted.get(place, 0) for place in places]
    middle = sum(levels) / len(levels)
    levels = [level - middle for level in levels]
    return operator.itemgetter(*(y * PHOTO + x for x, y in places)), levels, dot(levels, levels)


def likeness(light, key, dx, dy, points=None):
    """Correlation of the cell with a figure moved by dx, dy; points: which ones to look at."""
    sample = stencil(key, dx, dy, points)
    if not sample:
        return 0
    seen = sample[0](light)
    size = (dot(seen, seen) - sum(seen) ** 2 / len(seen)) * sample[2]
    return dot(seen, sample[1]) / math.sqrt(size) if size > 0 else 0


def read_count(photo):
    """(text, sure) of the number in the upper left corner. Bright icons run into it, so whole figures are compared."""
    light = [max(0, min(photo[i:i + 3]) - 60) for i in range(0, PHOTO * PHOTO * 3, 3)]
    text, sure, across, down = "", True, range(4, 11), range(-2, 3)
    while len(text) < 4:
        found = sorted(((*max((likeness(light, key, dx, dy), dx, dy) for dx in across for dy in down), key)
                        for key in digits()), reverse=True)
        near = [entry for entry in found if entry[0] > found[0][0] - 0.15][:4]
        if len(near) > 1:  # A 1 is also inside a 4: all points of the candidates must agree.
            area = frozenset((x + dx, y + dy) for _, dx, dy, key in near for x, y in digits()[key][0])
            near = sorted(((likeness(light, key, dx, dy, area), dx, dy, key) for _, dx, dy, key in near), reverse=True)
        score, dx, dy, key = near[0]
        if score < (0.6 if text else 0.45):
            sure = sure and (score < 0.5 or not text)
            break
        sure = sure and score > 0.68 and (len(near) < 2 or score - near[1][0] > 0.05)
        text += key
        end = dx + digits()[key][1]
        across, down = range(end - 1, end + 4), range(dy - 1, dy + 2)
    return text, sure


def dot(one, two):
    return sum(map(operator.mul, one, two))


@functools.cache
def moved(x, y):
    """Nine functions that pick the points of all blocks at once."""
    points = [[(min(PHOTO - 1, max(0, b * 3 + j + y)) * PHOTO + min(PHOTO - 1, max(0, a * 3 + i + x))) * 3 + colour
               for b in range(FINE) for a in range(FINE) for colour in range(3)] for j in range(3) for i in range(3)]
    return [operator.itemgetter(*places) for places in points]


def shifted(photo, x, y):
    """The 72 x 72 picture of a cell averaged to 24 x 24, moved by a few points."""
    return [value / 9 for value in map(sum, zip(*(pick(photo) for pick in moved(x, y))))]


def covered(side, count, tier):
    """Blocks that a number may hide."""
    blocks = set()
    if count:
        blocks |= {b * side + a for b in range(math.ceil(side * 0.36)) for a in range(math.ceil(side * (0.12 + 0.17 * min(count, 3))))}
    if tier:
        blocks |= {b * side + a for b in range(int(side * 0.6), side) for a in range(int(side * 0.4), side)}
    return blocks


def channels(look):
    """Points of a cell as three lists, one for each colour."""
    return look[::3], look[1::3], look[2::3]


class Sample:
    """An icon without the blocks a number may hide, with the sums that do not depend on the cell."""

    def __init__(self, icon, side, hidden):
        self.blocks = [k for k in range(side * side) if k not in hidden]
        self.own = [[icon[k * 4 + i] for k in self.blocks] for i in range(3)]
        self.see = [1 - icon[k * 4 + 3] / 255 for k in self.blocks]
        self.clear = [int(icon[k * 4 + 3] < 20) for k in self.blocks]
        self.bare = sum(self.clear) if sum(self.clear) >= side * side // 40 else 0
        cover = [1 - see for see in self.see]
        self.size = sum(dot(own, own) for own in self.own)
        self.own_see = [dot(own, self.see) for own in self.own]
        self.own_cover = [dot(own, cover) for own in self.own]
        self.see_see, self.cover_cover = dot(self.see, self.see), dot(cover, cover)

    def difference(self, cell, square):
        """How far the cell is from the icon laid over the cell's own background; about 1 for a cell without it."""
        if not self.size:
            return 9
        ground = [dot(colour, self.clear) / self.bare for colour in cell] if self.bare else (4, 4, 40)
        through = dot(ground, self.own_see)
        both = sum(map(dot, self.own, cell))
        # The game lights up the thing under the cursor, so the icon may be brighter than its sample.
        light = min(1.4, max(1, (both - through) / self.size))
        ground2 = dot(ground, ground)
        error = (light * light * self.size + ground2 * self.see_see + square + 2 * light * (through - both)
                 - 2 * sum(under * dot(self.see, colour) for under, colour in zip(ground, cell)))
        contrast = light * light * self.size - 2 * light * dot(ground, self.own_cover) + ground2 * self.cover_cover
        return math.sqrt(max(0, error) / contrast) if contrast > 0 else 9


class Icons:
    def __init__(self, data):
        looks, size = zlib.decompress(base64.b85decode(data["looks"])), FINE * FINE * 4
        self.names = data["names"]
        self.fine = [looks[i * size:(i + 1) * size] for i in range(len(self.names))]
        self.coarse = [shrink(look, 4) for look in self.fine]
        self.samples = {}

    def compare(self, look, side, indexes, count, tier):
        """[(difference, index)], best first."""
        hidden = covered(side, count, tier)
        blocks = [k for k in range(side * side) if k not in hidden]
        cell = [[colour[k] for k in blocks] for colour in channels(look)]
        square = sum(dot(colour, colour) for colour in cell)
        result = []
        for i in indexes:
            key = side, min(count, 3), tier, i
            if key not in self.samples:
                self.samples[key] = Sample((self.fine if side == FINE else self.coarse)[i], side, hidden)
            result.append((self.samples[key].difference(cell, square), i))
        return sorted(result)

    def find(self, photo, count=0, tier=False):
        """(index, sure) of the icon in a cell, or (None, False)."""
        look = shifted(photo, 0, 0)
        near = self.compare(shrink(look, 3), COARSE, range(len(self.names)), count, tier)[:24]
        if near[0][0] > GOOD:
            return None, False
        best = self.compare(look, FINE, [i for score, i in near if score < near[0][0] * 2.5 + 0.1], count, tier)
        if best[0][0] > GOOD:
            return None, False
        alike = [i for score, i in best if score <= best[0][0] * SURE + 0.03]
        return (alike[0], True) if len(alike) == 1 else self.closest(photo, alike, covered(FINE, count, tier))

    def closest(self, photo, alike, hidden):
        """Runes differ only by a thin sign, so only what sets the candidates apart is compared."""
        blocks = [k for k in range(FINE * FINE) if k not in hidden]
        spots = [(k * 3 + i, k * 4 + i) for k in blocks for i in range(3)]
        icons = [[self.fine[index][at] for _, at in spots] for index in alike]
        usual = [sum(values) / len(alike) for values in zip(*icons)]
        pick = operator.itemgetter(*(at for at, _ in spots))
        looks = (list(map(operator.sub, pick(shifted(photo, x, y)), usual)) for y in range(-3, 4) for x in range(-3, 4))
        cell = min(looks, key=lambda gap: dot(gap, gap))
        middle = sum(cell) / len(cell)
        cell = [value - middle for value in cell]
        scores = []
        for index, icon in zip(alike, icons):
            sign = list(map(operator.sub, icon, usual))
            size = math.sqrt(dot(sign, sign) * dot(cell, cell)) or 1
            scores.append((dot(sign, cell) / size, index))
        scores.sort(reverse=True)
        return scores[0][1], scores[0][0] > 0.2 and scores[0][0] - scores[1][0] > 0.12


def pick_name(names, tier):
    """Orbs of three grades and gems of all levels share one picture; the roman number tells them apart. -> (name, sure)"""
    if len(names) == 1:
        return names[0], True
    levels = {int(match[1]): name for name in names if (match := LEVEL.search(name))}
    if levels:
        return (levels[tier], True) if tier in levels else (levels[min(levels)], False)
    base = min(names, key=len)
    grade = {2: "Greater ", 3: "Perfect "}.get(tier, "")
    name = next((name for name in names if name.startswith(grade)), None) if grade else next(
        (name for name in names if not name.startswith(("Greater ", "Perfect "))), None)
    return (name, True) if name else (base, False)


@functools.cache
def load(game):
    try:
        return Icons(json.loads((FOLDER / f"{game}.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError) as error:
        if not isinstance(error, FileNotFoundError):
            print(f"icons not loaded: {error}", flush=True)
        return None


def recognise(answer, icons):
    """({name: [count, sure]}, cells with something unknown) from the answer of ScreenText.exe."""
    marks = {(x, y): dots for x, y, dots in answer.get("marks", [])}
    found, unknown = {}, 0
    for cell in answer["cells"]:
        x, y, look = cell["x"], cell["y"], base64.b64decode(cell["look"])
        count, count_sure = read_count(look)
        index, sure = icons.find(look, len(count), (x, y) in marks)
        if index is None:
            unknown += 1
            continue
        tier, tier_sure = read_mark(marks[x, y], ROMAN) if (x, y) in marks else ("", True)
        name, name_sure = pick_name(icons.names[index], roman(tier) if tier else 0)
        if len(icons.names[index]) > 1:
            name_sure = name_sure and tier_sure
        count_sure = count_sure and bool(count or name.startswith("Uncut"))  # Only gems have no number in the corner.
        entry = found.setdefault(name, [0, True])
        entry[0] += max(1, int(count or 1))
        entry[1] = entry[1] and sure and count_sure and name_sure
    return found, unknown
