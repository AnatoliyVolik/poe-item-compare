"""Draws the program logo and writes src/icons/app.ico (all sizes) and src/icons/logo.png (256 px).

The logo is a gem cut in two: the dull half sinks, the golden one rises. Coordinates are 0-100.
Run again after changing the shapes: python tools/logo.py
"""
import pathlib
import struct
import zlib

ICONS = pathlib.Path(__file__).resolve().parent.parent / "src" / "icons"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SAMPLES = 8  # per pixel side
BACK, RIM = "#17130f", "#6d5833"


def tile(margin, radius, color):
    """A square with cut corners, like the plates of the game."""
    a, b = margin, 100 - margin
    return color, [(a + radius, a), (b - radius, a), (b, a + radius), (b, b - radius), (b - radius, b), (a + radius, b), (a, b - radius), (a, a + radius)]


def split_gem(small):
    gap, drop = (4.5, 7) if small else (2.6, 6)
    top, waist, bottom, wide = 14, 39, 86, 33

    def half(side, dy, colors):
        def at(x, y):
            return 50 + side * (gap + x), y + dy
        bright, mid, dark, deep = colors
        shapes = [(mid, [at(0, top), at(wide, waist), at(0, bottom)])]
        if small:
            return shapes + [(bright, [at(0, top), at(wide, waist), at(0, waist)])]
        inner = wide * 0.46
        return [
            (bright, [at(0, top), at(inner, waist), at(0, waist)]),
            (mid, [at(0, top), at(wide, waist), at(inner, waist)]),
            (dark, [at(0, waist), at(inner, waist), at(0, bottom)]),
            (deep, [at(inner, waist), at(wide, waist), at(0, bottom)]),
        ]

    return (half(-1, drop / 2 + 1, ("#8d8577", "#6f675b", "#5a5349", "#443e36"))
            + half(1, -drop / 2 - 1, ("#fbe3a4", "#e6c06a", "#d0a04a", "#a87a30")))


def shapes(small):
    rim = 0 if small else 1.5
    plate = [tile(rim, 14, RIM), tile(rim + (6 if small else 2.5), 12.5, BACK)]
    return plate + split_gem(small)


def draw(size, items):
    """RGBA rows, top to bottom, with smooth edges."""
    side = size * SAMPLES
    colors = [(0, 0, 0)] + [tuple(bytes.fromhex(color[1:])) for color, _ in items]
    rows = []
    for y in range(size):
        lines = []
        for sub in range(SAMPLES):
            level = (y * SAMPLES + sub + 0.5) / side * 100
            line = bytearray(side)
            for index, (_, points) in enumerate(items, 1):
                hits = []
                for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
                    if (y1 <= level) != (y2 <= level):
                        hits.append(x1 + (level - y1) * (x2 - x1) / (y2 - y1))
                if hits:
                    start, end = (max(0, min(side, round(value * side / 100))) for value in (min(hits), max(hits)))
                    line[start:end] = bytes([index]) * (end - start)
            lines.append(line)
        row = []
        for x in range(size):
            cell = b"".join(line[x * SAMPLES:(x + 1) * SAMPLES] for line in lines)
            counts = [(index, cell.count(index)) for index in set(cell) if index]
            covered = sum(count for _, count in counts)
            color = [round(sum(colors[index][part] * count for index, count in counts) / covered) if covered else 0 for part in range(3)]
            row.append((*color, round(255 * covered / SAMPLES ** 2)))
        rows.append(row)
    return rows


def png(rows):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    size = len(rows)
    raw = b"".join(b"\0" + b"".join(bytes(pixel) for pixel in row) for row in rows)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def bitmap(rows):
    size = len(rows)
    mask = bytes(((size + 31) // 32) * 4 * size)
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, size * size * 4 + len(mask), 0, 0, 0, 0)
    return header + b"".join(bytes((b, g, r, a)) for row in reversed(rows) for r, g, b, a in row) + mask


def icon(images):
    offset, table = 6 + 16 * len(images), struct.pack("<HHH", 0, 1, len(images))
    for size, data in images:
        table += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return table + b"".join(data for _, data in images)


def main():
    drawn = {size: draw(size, shapes(size <= 24)) for size in SIZES}
    # Old readers understand PNG only for the 256 px picture.
    (ICONS / "app.ico").write_bytes(icon([(size, png(rows) if size == 256 else bitmap(rows)) for size, rows in drawn.items()]))
    (ICONS / "logo.png").write_bytes(png(drawn[256]))


if __name__ == "__main__":
    main()
