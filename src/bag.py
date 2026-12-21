"""Recognises stacks in a picture of the open inventory by the colours of their icons.

ScreenText.exe finds the cells; here they are compared with the prints of known icons.
"""
import base64
import functools
import json
import math
import pathlib
import re
import zlib

FOLDER = pathlib.Path(__file__).resolve().parent / "icons"
PHOTO, FINE, COARSE = 72, 24, 8
GOOD, SURE = 0.45, 1.25  # Difference against the icon's own contrast; the runner-up must be this much worse.
LEVEL = re.compile(r"\(Level (\d+)\)$")
# Digits of the game's font. The 6 is a 9 turned around.
DIGITS = {
    "0": "....###.../..######../.###..###./.##....###/.##....###/##......##/##......##/##......##/##......##/##......##/###.....##/###....###/.##....##./.###..##../..#####...",
    "1": "..##/####/#.##/..##/..##/..##/..##/..##/..##/..##/..##/..##/..##",
    "2": "...###..../.#######../.##...###./......###./......###./......###./......##../......##../.....##.../....##..../....##..../...##...../..##....../.#########/#########.",
    "3": ".#####../###.###./##...##./.....##./....###./...###../...###../....###./.....###/.....###/.....###/.....##./....###./..####../####....",
    "4": "....##../...###../...###../..####../.#####../.#..##../##..##../#...##../#...##../....##../...###../########/########/....##../....##../....##../....##..",
    "5": ".#######/.#######/##....../.#....../##....../##....../######../...####./.....###/.....###/.....###/.....###/.....###/.....###/....###./...###../####....",
    "6": "...######/..###...#/..##...../.##....../.##....../###....../###.####./####.####/###....##/###....##/###....##/###....##/###....##/###....##/.###...##/..######./...###...",
    "7": ".##......./##########/..########/.......###/.......##./.......##./......##../......##../.....##.../.....##.../....###.../....##..../...###..../...##...../...##.....",
    "8": "....###.../..#######./.##....##./.##.....##/.##.....#./.###...##./.####.##../..#####.../...#####../..#######./.##...####/.#.....###/##......##/##......##/###.....##/.###...##./..######..",
    "9": "...###.../.######../##...###./##....###/##....###/##....###/##....###/##....###/##....###/####.####/.####.###/......###/......##./......##./.....##../#...###../######...",
}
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


def shifted(photo, x, y):
    """The 72 x 72 picture of a cell averaged to 24 x 24, moved by a few points."""
    rows = [[min(PHOTO - 1, max(0, b * 3 + i + y)) * PHOTO * 3 for i in range(3)] for b in range(FINE)]
    columns = [[min(PHOTO - 1, max(0, a * 3 + i + x)) * 3 for i in range(3)] for a in range(FINE)]
    result = []
    for one, two, three in rows:
        for a, b, c in columns:
            for i in range(3):
                result.append((photo[one + a + i] + photo[one + b + i] + photo[one + c + i] + photo[two + a + i] + photo[two + b + i]
                               + photo[two + c + i] + photo[three + a + i] + photo[three + b + i] + photo[three + c + i]) / 9)
    return result


def covered(side, count, tier):
    """Blocks that a number may hide."""
    blocks = set()
    if count:
        blocks |= {b * side + a for b in range(math.ceil(side * 0.36)) for a in range(math.ceil(side * (0.12 + 0.17 * min(count, 3))))}
    if tier:
        blocks |= {b * side + a for b in range(int(side * 0.6), side) for a in range(int(side * 0.4), side)}
    return blocks


def difference(cell, icon, side, hidden):
    """How far the cell is from the icon laid over the cell's own background; about 1 for a cell without it."""
    clear = [k for k in range(side * side) if icon[k * 4 + 3] < 20 and k not in hidden]
    ground = [sum(cell[k * 3 + i] for k in clear) / len(clear) for i in range(3)] if len(clear) >= side * side // 40 else (4, 4, 40)
    pairs = [(icon[k * 4 + i], cell[k * 3 + i], ground[i], 1 - icon[k * 4 + 3] / 255)
             for k in range(side * side) if k not in hidden for i in range(3)]
    # The game lights up the thing under the cursor, so the icon may be brighter than its sample.
    size = sum(own * own for own, _, _, _ in pairs)
    light = min(1.4, max(1, sum(own * (seen - see * under) for own, seen, under, see in pairs) / size)) if size else 1
    error = contrast = 0
    for own, seen, under, see in pairs:
        wanted = own * light + see * under
        error += (wanted - seen) ** 2
        contrast += (wanted - under) ** 2
    return math.sqrt(error / contrast) if contrast else 9


class Icons:
    def __init__(self, data):
        looks, size = zlib.decompress(base64.b85decode(data["looks"])), FINE * FINE * 4
        self.names = data["names"]
        self.fine = [looks[i * size:(i + 1) * size] for i in range(len(self.names))]
        self.coarse = [shrink(look, 4) for look in self.fine]

    def find(self, photo, count=0, tier=False):
        """(index, sure) of the icon in a cell, or (None, False)."""
        look = shifted(photo, 0, 0)
        small, hidden = shrink(look, 3), covered(COARSE, count, tier)
        near = sorted((difference(small, icon, COARSE, hidden), i) for i, icon in enumerate(self.coarse))[:24]
        if near[0][0] > GOOD:
            return None, False
        hidden = covered(FINE, count, tier)
        best = sorted((difference(look, self.fine[i], FINE, hidden), i) for _, i in near if _ < near[0][0] * 2.5 + 0.1)
        if best[0][0] > GOOD:
            return None, False
        alike = [i for score, i in best if score <= best[0][0] * SURE + 0.03]
        return (alike[0], True) if len(alike) == 1 else self.closest(photo, alike, hidden)

    def closest(self, photo, alike, hidden):
        """Runes differ only by a thin sign, so only what sets the candidates apart is compared."""
        blocks = [k for k in range(FINE * FINE) if k not in hidden]
        spots = [(k * 3 + i, k * 4 + i) for k in blocks for i in range(3)]
        icons = [[self.fine[index][at] for _, at in spots] for index in alike]
        usual = [sum(values) / len(alike) for values in zip(*icons)]
        looks = [shifted(photo, x, y) for y in range(-3, 4) for x in range(-3, 4)]
        look = min(looks, key=lambda look: sum((look[at] - mean) ** 2 for (at, _), mean in zip(spots, usual)))
        cell = [look[at] - mean for (at, _), mean in zip(spots, usual)]
        middle = sum(cell) / len(cell)
        cell = [value - middle for value in cell]
        scores = []
        for index, icon in zip(alike, icons):
            sign = [value - mean for value, mean in zip(icon, usual)]
            size = math.sqrt(sum(a * a for a in sign) * sum(a * a for a in cell)) or 1
            scores.append((sum(a * b for a, b in zip(sign, cell)) / size, index))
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
    marks = {(x, y, tier): dots for x, y, tier, dots in answer.get("marks", [])}
    found, unknown = {}, 0
    for cell in answer["cells"]:
        x, y, look = cell["x"], cell["y"], base64.b64decode(cell["look"])
        count, count_sure = read_mark(marks[x, y, 0], DIGITS) if (x, y, 0) in marks else ("", True)
        index, sure = icons.find(look, len(count), (x, y, 1) in marks)
        if index is None:
            unknown += 1
            continue
        tier, tier_sure = read_mark(marks[x, y, 1], ROMAN) if (x, y, 1) in marks else ("", True)
        name, name_sure = pick_name(icons.names[index], roman(tier) if tier else 0)
        if len(icons.names[index]) > 1:
            name_sure = name_sure and tier_sure
        count_sure = count_sure and bool(count or name.startswith("Uncut"))  # Only gems have no number in the corner.
        entry = found.setdefault(name, [0, True])
        entry[0] += max(1, int(count or 1))
        entry[1] = entry[1] and sure and count_sure and name_sure
    return found, unknown
