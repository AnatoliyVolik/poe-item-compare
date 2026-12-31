"""Checks the frame around the guide's option in the "Select One" window, on text read from a picture of the game."""
import json
import pathlib
import sys
import tempfile
import tkinter as tk

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from build_files import BuildFiles, current_tree  # noqa: E402
from screen_text import ScreenReader  # noqa: E402
from choice_guide import ChoiceGuide, ChoiceMark, seen_options  # noqa: E402
from overlay import read_choice  # noqa: E402

LUCID = "AscendancyMonk3Notable6_Choice"
# What Windows read in the game; the Russian engine sees the same lines with some letters of its own.
SCREEN = [("Lucid Dreaming", 366, 111, 228, 32), ("Remnants you create have 50% increased effect", 165, 198, 536, 27),
          ("select One5EÄ", 419, 275, 156, 30),
          ("1 All Flames of Chayula that уои manifest are Purple", 181, 316, 607, 26),
          ("2 All Flames of Chayula that you manifest are Blue", 179, 367, 585, 26),
          ("3 All Flames of Chayula that you manifest are Red", 180, 418, 577, 26),
          ("very soul... b4t in that struggle liespofer beyond", 116, 578, 431, 36)]
checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def answer(rows):
    """Lines of the screen reader: every word has its own box."""
    return [{"lang": "en-US", "words": [[word, x + i * w / len(text.split()), y, w / len(text.split()), h]
                                        for i, word in enumerate(text.split())]} for text, x, y, w, h in rows]


class Screen(ScreenReader):
    """The real reader with the answer of ScreenText.exe replaced."""

    def __init__(self, reply):
        super().__init__()
        self.reply = reply

    def _ask(self, request, timeout):
        return self.reply


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    tree = current_tree()
    found = seen_options(answer(SCREEN), tree.options[LUCID])
    check("every option is on its line", {number: round(box[1]) for number, box in found.items()} == {1: 316, 2: 367, 3: 418})
    names = [node for node in tree.options if all(
        set(seen_options(answer([(f"{i} {text}", 10, 40 * i, 500, 20) for i, text in enumerate(options, 1)]), options)) == set(range(1, len(options) + 1))
        for options in [tree.options[node]])]
    check("options of every ascendancy can be told apart", sorted(names) == sorted(tree.options))
    long = tree.options["AscendancyRanger1Notable2_Choice"]
    rows = [(part, 10, 20 * i, 300, 18) for i, part in enumerate(
        [long[0][:70], long[0][70:], long[1][:70], long[1][70:]])]
    boxes = seen_options(answer(rows), long)
    check("an option in two lines gets one frame", boxes.get(1, (0, 0, 0, 0))[3] >= 18 and set(boxes) == {1, 2})

    with tempfile.TemporaryDirectory() as folder:
        files = BuildFiles(pathlib.Path(folder) / "planner", tree, lambda path: path.unlink())
        guide, asked = ChoiceGuide(files), []

        def read(rows=SCREEN):
            asked.append(1)
            return answer(rows)

        files.save("Plain", json.dumps({"name": "Plain", "passives": ["melee17"]}).encode())
        check("no such nodes in the guides: the screen is not read", guide.look(read) is None and not asked)
        files.save("Way", json.dumps({"name": "Way", "passives": tree.climb_to([], LUCID), "ascendancy": "Monk3"}).encode())
        check("nothing chosen: said so", guide.look(read) == ("Lucid Dreaming", [], False))
        files.pick("Way", LUCID, 1)
        name, boxes, chosen = guide.look(read)
        check("the chosen line is framed", chosen and len(boxes) == 1 and round(boxes[0][1]) == 316 and round(boxes[0][0]) == 181)
        check("the chosen line is hidden: said so", guide.look(lambda: answer(SCREEN[:3] + SCREEN[4:])) == ("Lucid Dreaming", [], True))
        check("another window of the game is left alone", guide.look(lambda: answer(SCREEN[:3] + SCREEN[-1:])) is None
              and guide.look(lambda: answer(SCREEN[:4])) is None)

        area = (0, 0, 824, 680)
        check("a press of the key reads the window through the real reader",
              read_choice(guide, Screen({"lines": answer(SCREEN)}), area) == (name, boxes, True))
        check("no such window: the key is left to the atlas", read_choice(guide, Screen({"lines": answer(SCREEN[:1])}), area) is None
              and read_choice(guide, Screen({"lines": []}), area) is None)
        check("a broken answer does not stop the overlay", read_choice(guide, Screen({"lines": [None]}), area) is None
              and read_choice(guide, Screen({}), area) is None)

        root = tk.Tk()
        root.withdraw()
        mark = ChoiceMark(root, lambda win: None)
        mark.show((-9000, -9000, 824, 680), boxes)
        check("the frame is around the line", mark.canvas.bbox("all")[1] < 316 < 342 < mark.canvas.bbox("all")[3] < 367 and mark.win.state() == "normal")
        mark.hide()
        check("and goes away", mark.win.state() == "withdrawn" and mark.timer is None)
        root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
