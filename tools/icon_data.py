"""Turns item icons of github.com/repoe-fork/poe2 into small colour prints for reading the inventory.

Usage: python tools/icon_data.py <folder with index.json and <number>.png>
index.json: {"<number>": {"names": [...], "w": 1, "h": 1}}. Only icons of one cell are used.
"""
import base64
import json
import pathlib
import struct
import sys
import zlib

OUT = pathlib.Path(__file__).resolve().parent.parent / "src" / "icons" / "poe2.json"
SIDE = 24


def read_png(path):
    """(width, height, rows of RGBA bytes) of an 8-bit picture."""
    data, at, packed = path.read_bytes(), 8, b""
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        chunk = data[at + 8:at + 8 + size]
        at += 12 + size
        if kind == b"IHDR":
            width, height, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if (depth, colour, interlace) != (8, 6, 0):
                raise ValueError(f"{path.name}: not a plain RGBA picture")
        elif kind == b"IDAT":
            packed += chunk
    raw, step, above, rows = zlib.decompress(packed), width * 4, bytearray(width * 4), []
    for y in range(height):
        start = y * (step + 1)
        mode, row = raw[start], bytearray(raw[start + 1:start + 1 + step])
        for x in range(step):
            left, up, corner = (row[x - 4] if x > 3 else 0), above[x], (above[x - 4] if x > 3 else 0)
            if mode == 1:
                row[x] = (row[x] + left) & 255
            elif mode == 2:
                row[x] = (row[x] + up) & 255
            elif mode == 3:
                row[x] = (row[x] + (left + up) // 2) & 255
            elif mode == 4:
                guess = left + up - corner
                near = min((abs(guess - left), 0, left), (abs(guess - up), 1, up), (abs(guess - corner), 2, corner))
                row[x] = (row[x] + near[2]) & 255
        rows.append(row)
        above = row
    return width, height, rows


def prints(path):
    """Average colour (multiplied by opacity) and opacity of 24 x 24 blocks."""
    width, height, rows = read_png(path)
    result = bytearray()
    for b in range(SIDE):
        for a in range(SIDE):
            total, seen = [0, 0, 0, 0], 0
            for y in range(round(b * height / SIDE), round((b + 1) * height / SIDE)):
                for x in range(round(a * width / SIDE), round((a + 1) * width / SIDE)):
                    red, green, blue, alpha = rows[y][x * 4:x * 4 + 4]
                    for i, value in enumerate((red * alpha / 255, green * alpha / 255, blue * alpha / 255, alpha)):
                        total[i] += value
                    seen += 1
            result += bytes(round(value / seen) for value in total)
    return bytes(result)


def main(folder):
    folder = pathlib.Path(folder)
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    names, looks = [], b""
    for number, icon in index.items():
        if (icon["w"], icon["h"]) == (1, 1):
            names.append(icon["names"])
            looks += prints(folder / f"{number}.png")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"source": "https://github.com/repoe-fork/poe2", "side": SIDE, "names": names,
                               "looks": base64.b85encode(zlib.compress(looks, 9)).decode()}, ensure_ascii=False),
                   encoding="utf-8", newline="\n")
    print(f"{len(names)} icons, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1])
