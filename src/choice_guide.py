"""Frames the option of the guide in the "Select One" window of the passive tree of PoE 2.

The game's Build Planner cannot mark an option. One key press takes one look at the game window; the text of the options
is compared with the tree, and a frame goes around the option the player's guide takes. Nothing is clicked.
"""
import re
import tkinter as tk
from difflib import SequenceMatcher

from build_files import BuildFiles
from theme import GOLD, INK

KEY = "#010203"  # Transparent.
SECONDS = 10


def letters(text):
    return re.sub(r"[^a-z]", "", text.lower())


def likeness(line, option):
    """(how much of the line is in the option, the same with one long piece worth more than many short ones)."""
    sizes = [block.size for block in SequenceMatcher(None, line, option, False).get_matching_blocks() if block.size > 3]
    return sum(sizes) / len(line), sum(size * size for size in sizes) ** 0.5 / len(line)


def seen_options(lines, options):
    """{number: box} of the options of one node among the OCR lines."""
    texts, found = [letters(option) for option in options] + [""], {}  # The empty one: a node may have a single known text.
    for line in lines:
        text = letters("".join(word[0] for word in line["words"]))
        if len(text) < 8:
            continue
        best, second = sorted(((*likeness(text, option), number) for number, option in enumerate(texts, start=1)),
                              key=lambda item: item[1], reverse=True)[:2]
        if best[0] < 0.85 or best[1] - second[1] < 0.02:
            continue
        boxes = [word[1:] for word in line["words"]] + ([found[best[2]]] if best[2] in found else [])
        left, top = min(box[0] for box in boxes), min(box[1] for box in boxes)
        found[best[2]] = (left, top, max(box[0] + box[2] for box in boxes) - left, max(box[1] + box[3] for box in boxes) - top)
    return found


def framed_option(lines, options, number, heading="", name=""):
    """The box of one option when its node is known already; None when the window is not open or does not show it.

    `heading` is the node's own text: it stands above the options and may look like one of them.
    Without known words the number of the line helps, but only in the window that has the `name` of the node.
    """
    box = seen_options(lines, [*options, *heading.split("\n")]).get(number)
    return box or (numbered_line(lines, number, len(options)) if titled(lines, letters(name)) else None)


def titled(lines, name):
    texts = [letters("".join(word[0] for word in line["words"])) for line in lines]
    return any(0.7 * len(name) <= len(text) <= 1.3 * len(name) and likeness(text, name)[0] >= 0.85 for text in texts if text and name)


def numbered_line(lines, number, count):
    """The box of a line by the number before it, for options whose words are not known: 1, 2, 3 one under another."""
    starts = {}
    for line in lines:
        text, *box = line["words"][0]
        digit = text.strip(".:")
        if digit.isdecimal() and len(digit) == 1 and 1 <= int(digit) <= count:
            starts.setdefault(int(digit), []).append(box)
    for left, top, width, height in starts.get(number, []):
        under = [other for other in starts if other != number and any(
            abs(box[0] - left) < height and (box[1] - top) * (other - number) > 0 for box in starts[other])]
        if len(under) < min(2, count - 1):
            continue
        # Windows may cut one line into several.
        words = [word[1:] for line in lines for word in line["words"] if abs(word[2] + word[4] / 2 - top - height / 2) < height * 0.7 and word[1] >= left]
        end = left + width
        for x, _, w, _ in sorted(words):
            if x - end < 3 * height:
                end = max(end, x + w)
        return left, top, end - left, height
    return None


class ChoiceGuide:
    """Which options the build files of the player take."""

    def __init__(self, files=None):
        self.files = files or BuildFiles()

    def wanted(self):
        """{node with options: numbers to take} for every node of the player's guides."""
        wanted = {}
        for item in self.files.list():
            for node in item["climb"]:
                if node in self.files.tree.options:
                    wanted.setdefault(node, set()).update([item["picks"][node]] if node in item["picks"] else [])
        return wanted

    def look(self, read):
        """None when no such window is open, else (name of the node, boxes to frame, was an option chosen).

        `read` gives the OCR lines of the game window (ScreenReader.read); it is not called when no guide has such nodes.
        """
        wanted = self.wanted()
        if not wanted:
            return None
        lines = read()
        best = None
        for node, numbers in wanted.items():
            found = seen_options(lines, self.files.tree.options[node])
            if len(found) > 1 and (best is None or len(found) > len(best[1])):  # One line alone may be a tooltip.
                best = node, found, numbers
        if not best:
            return None
        node, found, numbers = best
        return self.files.tree.about[node][0], [found[number] for number in sorted(numbers) if number in found], bool(numbers)


class ChoiceMark:
    """A click-through window with the frame."""

    def __init__(self, root, make_click_through, scale=1):
        self.root, self.make_click_through, self.scale, self.timer = root, make_click_through, scale, None
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)
        self.win.attributes("-topmost", True, "-transparentcolor", KEY)
        self.canvas = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)

    def show(self, area, boxes):
        self.hide()
        left, top, width, height = area
        self.canvas.delete("all")
        gap, line = round(8 * self.scale), max(3, round(3 * self.scale))
        for x, y, w, h in boxes:
            for color, thick in ((INK, line + 2), (GOLD, line)):
                self.canvas.create_rectangle(x - gap, y - gap, x + w + gap, y + h + gap, outline=color, width=thick)
        self.win.geometry(f"{width}x{height}+{left}+{top}")
        self.win.deiconify()
        self.win.update_idletasks()
        self.make_click_through(self.win)
        self.timer = self.root.after(SECONDS * 1000, self.hide)

    def hide(self):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.win.withdraw()
