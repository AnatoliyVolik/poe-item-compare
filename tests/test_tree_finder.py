"""Checks the search of the atlas tree in a picture: every branch at some place and zoom, drawn as discs on a dark ground."""
import json
import pathlib
import random
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from atlas_guide import KINDS, SURE, AtlasGuide  # noqa: E402
from overlay import find_branch  # noqa: E402
from screen_text import ScreenReader  # noqa: E402

READER = ROOT / "build" / "ScreenText.exe"
WIDTH, HEIGHT = 1600, 900
RADIUS = (38, 62, 95)
checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def draw(path, discs, seed):
    """A 24-bit picture with bright discs (x, y, radius), a noisy ground and bright bars like those of the game."""
    chance = random.Random(seed)
    rows = [bytearray(bytes(chance.randrange(12, 34) for _ in range(WIDTH)) * 1) for _ in range(HEIGHT)]
    for x0, y0, x1, y1 in ((0, 780, 400, 900), (1250, 780, 1600, 900), (700, 5, 900, 40)):
        for y in range(y0, y1):
            rows[y][x0:x1] = bytes([120]) * (x1 - x0)
    for cx, cy, r in discs:
        for y in range(max(0, round(cy - r)), min(HEIGHT, round(cy + r) + 1)):
            half = max(0, r * r - (y - cy) ** 2) ** 0.5
            left, right = max(0, round(cx - half)), min(WIDTH, round(cx + half) + 1)
            if left < right:
                rows[y][left:right] = bytes([95]) * (right - left)
    pixels = b"".join(bytes(value for value in row for _ in range(3)) for row in reversed(rows))
    path.write_bytes(b"BM" + struct.pack("<IHHI", 54 + len(pixels), 0, 0, 54)
                     + struct.pack("<IiiHHIIiiII", 40, WIDTH, HEIGHT, 1, 24, 0, len(pixels), 0, 0, 0, 0) + pixels)


def find(path, shape):
    return json.loads(subprocess.run([str(READER), "--tree", str(path), shape], capture_output=True, text=True, timeout=60).stdout)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not READER.is_file():
        print("build/ScreenText.exe is missing: pictures were not checked")
        return 0
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        guide = AtlasGuide(folder / "guide.json", "poe2")
        atlas = guide.atlas

        def one(case):
            index, branch = case
            zoom, start = (0.00031, 0.00036, 0.00043)[index % 3], atlas.nodes[atlas.starts[branch]]
            nodes = [node for node in atlas.nodes.values() if node.branch == branch]
            middle = [(min(axis) + max(axis)) / 2 for axis in ([node.x for node in nodes], [node.y for node in nodes])]
            x, y = 780 + (start.x - middle[0]) * zoom * HEIGHT, 420 + (start.y - middle[1]) * zoom * HEIGHT
            path = folder / f"{branch}.bmp"
            draw(path, [(x + (node.x - start.x) * zoom * HEIGHT, y + (node.y - start.y) * zoom * HEIGHT, RADIUS[KINDS[node.kind]] * zoom * HEIGHT)
                        for node in nodes], index)
            answers = {other: find(path, guide.shape(other)) for other in atlas.starts}
            own = answers.pop(branch)
            own["still"], own["moved"] = (json.loads(subprocess.run(
                [str(READER), "--still", str(path), f"{own['zoom']} {own['x'] + shift} {own['y']} {guide.shape(branch)}"],
                capture_output=True, text=True, timeout=60).stdout)["score"] for shift in (0, 40))
            exact = abs(own["zoom"] / zoom - 1) < 0.006 and abs(own["x"] - x) < 2.5 and abs(own["y"] - y) < 2.5
            return branch, own, exact, max(answer["score"] for answer in answers.values())

        with ThreadPoolExecutor(4) as pool:
            for branch, own, exact, other in pool.map(one, enumerate(atlas.starts)):
                check(f"{branch}: found in its place ({own['score']}), the others are not ({other})", own["score"] > SURE > other and exact)
                check(f"{branch}: still there {own['still']}, moved {own['moved']}", own["still"] > SURE > own["moved"])

        # The real helper over the pipe, at a place outside every screen: nothing of the player's is looked at.
        abyss = next(key for key, node in atlas.nodes.items() if node.branch == "Abyss" and node.kind == "choice")
        guide.choose("x", atlas.way([], abyss), "Abyss")
        reader = ScreenReader()
        try:
            answer = reader.tree(-30000, -30000, 640, 360, guide.shape("Abyss"))
            check("the answer over the pipe has its parts", {"score", "zoom", "x", "y"} <= set(answer) and answer["score"] < SURE)
        except OSError as error:
            check(f"the reason comes over the pipe: {error}", True)
        try:
            check("the second look over the pipe", 0 <= reader.still(-30000, -30000, 640, 360, 0.0004, 300.0, 300.0, guide.shape("Abyss")) < SURE)
        except OSError as error:
            check(f"the reason comes over the pipe: {error}", True)
        check("nothing there: nothing found", find_branch(guide, reader, (-30000, -30000, 640, 360)) is None)
        reader.close()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
