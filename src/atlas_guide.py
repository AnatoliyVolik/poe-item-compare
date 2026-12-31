"""Lights up the nodes of a farming strategy over the atlas tree of the game.

The game's own Build Planner knows nothing about the atlas. One key press takes one look at the game window and finds the
branch by its shape. When that fails, the player points at two nodes, and the places of all others follow from them.
"""
import math
import time
import tkinter as tk

from atlas import BRANCHES, load
from atlas_view import TreeCanvas
from i18n import t
from storage import read_json, write_json
from theme import BG, FG, GOLD, INK, LINE, MUTED, TEXT_FONT, Fonts, label

KEY = "#010203"  # Transparent.
RINGS = {"small": 30, "big": 48, "choice": 60}
BONUS_LENGTH = 46
CHECK = 0.5  # Seconds between two looks whether the tree is still there.
KINDS = {"start": 0, "small": 0, "big": 1, "choice": 2}  # Sizes of the nodes in TreeFinder.cs.
REST, AGAIN, TRIES = 0.2, 0.8, 5  # Seconds on a node before the rings make room, between two looks; looks in vain.
SURE = 0.75  # The open branch gets about 0.88, other pictures of the game at most 0.65.


class AtlasGuide:
    """What to light up, and how far the game is zoomed out now."""

    def __init__(self, path, game):
        self.path, self.atlas = path, load(game)
        saved = read_json(path)
        tree = saved.get("tree") if isinstance(saved.get("tree"), list) else []
        self.title, self.text = (saved[key] if isinstance(saved.get(key), str) else "" for key in ("title", "text"))
        self.tree = self.atlas.valid([key for key in tree if isinstance(key, int)]) if self.atlas else []
        self.branch = saved.get("branch") if saved.get("branch") in BRANCHES else ""
        self.zoom = None  # Screen heights in one unit of the tree.

    def nodes(self):
        return [key for key in self.tree if self.atlas.nodes[key].branch == self.branch] if self.branch else []

    def choose(self, title, tree, branch, text=""):
        self.title, self.tree, self.branch, self.text = title, list(tree), branch, text
        self.save()

    def anchors(self):
        """Two nodes to point at: the start of the branch and the node farthest from it, taken or not."""
        start, nodes = self.atlas.starts[self.branch], self.atlas.nodes
        branch = [key for key, node in nodes.items() if node.branch == self.branch]
        return start, max(branch, key=lambda key: math.dist(nodes[key][:2], nodes[start][:2]))

    def measure(self, first, second, height):
        """Learns the zoom from the places of both anchors; False when they cannot be these two nodes."""
        a, b = (self.atlas.nodes[key] for key in self.anchors())
        tree, screen = (b.x - a.x, b.y - a.y), (second[0] - first[0], second[1] - first[1])
        long, short = math.hypot(*tree), math.hypot(*screen)
        if short < height * 0.05 or (tree[0] * screen[0] + tree[1] * screen[1]) / (long * short) < 0.985:
            return False
        self.zoom = short / long / height
        return True

    def shape(self, branch):
        """The branch for the search on the screen, counted from its start."""
        nodes, start = self.atlas.nodes, self.atlas.nodes[self.atlas.starts[branch]]
        rest = [node for node in nodes.values() if node.branch == branch and node.kind != "start"]
        return " ".join(f"{node.x - start.x} {node.y - start.y} {KINDS[node.kind]}" for node in [start, *rest])

    def find(self, look, others=False):
        """(branch, zoom, place of its start) in the game window, or None. `look` is ScreenReader.tree without the area.

        Looks for the chosen branch, or for the other ones of the strategy: the player may have opened another.
        """
        if not self.nodes():
            return None
        branches = [branch for branch, count in self.atlas.points(self.tree).items() if count and branch != self.branch] if others else [self.branch]
        found = max(((look(self.shape(branch)), branch) for branch in branches), key=lambda item: item[0]["score"], default=None)
        if not found or found[0]["score"] < SURE:
            return None
        answer, branch = found
        return branch, answer["zoom"], (answer["x"], answer["y"])

    def places(self, first, height):
        """{node: (x, y)} on the screen when the start of the branch is at `first`."""
        start, size = self.atlas.nodes[self.atlas.starts[self.branch]], self.zoom * height
        return {key: (first[0] + (self.atlas.nodes[key].x - start.x) * size, first[1] + (self.atlas.nodes[key].y - start.y) * size)
                for key in self.nodes()}

    def save(self):
        try:
            write_json(self.path, {"title": self.title, "tree": self.tree, "branch": self.branch, "text": self.text})
        except OSError as error:
            print(f"atlas guide not saved: {error}", flush=True)


class AtlasMarks:
    """Two click-through windows: what to point at, and the rings around the nodes."""

    def __init__(self, root, guide, make_click_through, scale=1):
        self.guide, self.scale, self.make_click_through = guide, scale, make_click_through
        self.step, self.area, self.first, self.key = "off", None, None, "F11"
        self.fonts = Fonts(root, scale)
        self.rings = self.window(root, KEY)
        self.rings.attributes("-transparentcolor", KEY)
        self.canvas = tk.Canvas(self.rings, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.card = self.window(root, LINE)
        self.card.attributes("-alpha", 0.95)
        self.body = None
        self.under, self.since, self.aside = None, 0, False  # The node under the cursor; the rings make room for its text.
        self.framed, self.asked, self.next_look, self.vain = None, False, 0, 0
        self.checking, self.next_check = False, 0
        self.by_hand = False  # Shown by the player because the search failed: it cannot tell either whether the tree is there.

    def window(self, root, color):
        win = tk.Toplevel(root)
        win.withdraw()
        win.overrideredirect(True)
        win.configure(bg=color)
        win.attributes("-topmost", True)
        return win

    def px(self, size):
        return round(size * self.scale)

    def press(self, area, x, y, found=None):
        """One press of the key; `found` is what AtlasGuide.find saw. False when there is nothing to light up yet."""
        if not self.guide.atlas or not self.guide.nodes():
            self.off()
            return False
        self.area = area
        spot, height = (x - area[0], y - area[1]), area[3]
        if self.step == "on":
            self.off()
        elif found:
            self.by_hand = False
            self.guide.branch, self.guide.zoom, self.first = found
            self.light()
        elif self.step == "off":
            self.ask("first")
        elif self.step == "first":
            self.first = spot
            self.ask("second")
        elif self.guide.measure(self.first, spot, height):
            self.by_hand = True
            self.light()
        else:
            self.ask("first", t("Не збігається з деревом. Спробуй ще раз."))
        return True

    def off(self):
        self.step = "off"
        self.suspend()

    def suspend(self):
        self.under, self.aside, self.framed, self.asked, self.checking = None, False, None, False, False
        self.rings.withdraw()
        self.card.withdraw()

    def resume(self, area=None):
        """After a visit to another window; a game window of another size has to be pointed at again."""
        if self.step == "off":
            return
        if area and area != self.area:
            self.off()
        else:
            self.present(self.rings if self.step == "on" else self.card)

    def node_at(self, x, y):
        """The node of the strategy under the cursor."""
        spot, size = (x - self.area[0], y - self.area[1]), self.guide.zoom * self.area[3]
        nodes = self.guide.atlas.nodes
        return next((key for key, place in self.places.items() if math.dist(spot, place) < RINGS[nodes[key].kind] * size * 1.2), None)

    def watch(self, x, y, now=None):
        """Follows the cursor over the lit tree: the rings make room for the text of a node.

        Returns the node whose options are worth a look at the screen now, else None. Only a node with an option of the
        strategy gets one: while the cursor rests on it, and while its option is framed.
        """
        if self.step != "on" or not self.aside and self.rings.state() == "withdrawn":
            return None
        now = time.monotonic() if now is None else now
        node = self.node_at(x, y)
        if node != self.under:
            self.under, self.since, self.vain = node, now, 0
        rested = now - self.since >= REST
        if node and rested and not self.aside:
            self.aside = True
            self.rings.withdraw()
            self.next_look = now + 0.1  # The rings must be gone from the screen.
        elif self.by_hand and not node and rested and self.aside and not self.framed and not self.asked:
            self.aside = False
            self.present(self.rings)
        here = node if self.aside and rested and self.vain < TRIES else None
        target = here if here and self.wanted.get(here, (None,))[0] else self.framed
        if self.asked or now < self.next_look or not self.wanted.get(target, (None,))[0]:
            return None
        self.asked = True
        return target

    def check(self, now=None):
        """The place to look at whether the tree is still there, or None. Not while the player reads a node."""
        now = time.monotonic() if now is None else now
        if (self.step != "on" or self.by_hand or self.checking or self.asked or self.framed or self.under or now < self.next_check
                or not self.aside and self.rings.state() == "withdrawn" or now - self.since < REST):
            return None
        self.checking = True
        return self.guide.branch, self.guide.zoom, self.first

    def checked(self, place, now_at):
        """The answer: where the tree is now, or None when it is closed. Rings of an earlier tree are not touched."""
        if not self.checking or place != (self.guide.branch, self.guide.zoom, self.first):
            return
        self.checking, self.next_check = False, time.monotonic() + CHECK
        if not now_at:
            self.off()
        elif now_at != place:
            self.guide.branch, self.guide.zoom, self.first = now_at
            self.light()
        elif self.aside and not self.under:
            self.aside = False
            self.present(self.rings)

    def seen(self, node, box, now=None):
        """The answer to a look: the box of the option, or None. False when it came too late."""
        if not self.asked or self.step != "on":
            return False
        self.asked, self.framed = False, node if box else None
        self.vain = 0 if box else self.vain + 1
        self.next_look = (time.monotonic() if now is None else now) + AGAIN
        return True

    def present(self, win):
        win.deiconify()
        win.update_idletasks()
        self.make_click_through(win)

    def ask(self, step, warning=""):
        self.step = step
        self.suspend()
        if self.body:
            self.body.destroy()
        guide, px = self.guide, self.px
        target = guide.anchors()[step == "second"]
        node = guide.atlas.nodes[target]
        self.body = tk.Frame(self.card, bg=BG, padx=px(14), pady=px(12))
        self.body.pack(padx=1, pady=1)
        label(self.body, self.fonts, f"{guide.title} · {t(BRANCHES[guide.branch])}", MUTED, 12, wrap=330).pack(anchor="w")
        if warning:
            label(self.body, self.fonts, warning, GOLD, 13, wrap=330).pack(anchor="w", pady=(px(4), 0))
        text = (t("Наведи курсор на вузол «{name}» і натисни {key}.", name=node.name, key=self.key) if step == "second" else
                t("Цієї гілки на екрані не видно. Відкрий її в дереві атласу, наведи курсор на її початок і натисни {key}.", key=self.key))
        label(self.body, self.fonts, text, FG, 15, wrap=330).pack(anchor="w", pady=(px(4), px(8)))
        picture = TreeCanvas(self.body, self.fonts, guide.atlas, guide.tree, px(330), live=False)
        picture.configure(width=px(330))
        picture.found = {target}
        picture.view = [guide.branch]
        picture.at = {key: spot for key, spot in picture.at.items() if guide.atlas.nodes[key].branch == guide.branch}
        picture.pack()
        label(self.body, self.fonts, t("На малюнку він обведений."), MUTED, 12).pack(anchor="w", pady=(px(6), 0))
        self.card.update_idletasks()
        left, top, _, height = self.area
        self.card.geometry(f"+{left + px(16)}+{top + max(px(16), (height - self.card.winfo_reqheight()) // 2)}")
        self.present(self.card)

    def light(self):
        self.step = "on"
        self.suspend()
        self.next_check = time.monotonic() + CHECK
        left, top, width, height = self.area
        self.places, self.wanted = self.guide.places(self.first, height), self.guide.atlas.wanted(self.guide.nodes(), self.guide.text)
        self.draw(self.places, height)
        self.rings.geometry(f"{width}x{height}+{left}+{top}")
        self.present(self.rings)

    def draw(self, places, height):
        canvas, guide, px = self.canvas, self.guide, self.px
        canvas.delete("all")
        numbers, line = guide.atlas.numbers(guide.tree), max(2, px(3))
        start = {guide.atlas.starts[guide.branch]: self.first}
        spots = {**places, **start}
        for a, b in guide.atlas.edges:
            if a in spots and b in spots:
                canvas.create_line(*spots[a], *spots[b], fill=GOLD, width=max(1, px(1)))
        for key, (x, y) in places.items():
            node = guide.atlas.nodes[key]
            r = max(RINGS[node.kind] * guide.zoom * height, px(9))
            canvas.create_oval(x - r, y - r, x + r, y + r, outline=INK, width=line + 2)
            canvas.create_oval(x - r, y - r, x + r, y + r, outline=GOLD, width=line)
        for key, (x, y) in places.items():
            node = guide.atlas.nodes[key]
            r = max(RINGS[node.kind] * guide.zoom * height, px(9))
            self.tag(x + r * 0.7, y - r * 0.7, str(numbers[key]), INK, GOLD, "center")
            option, bonus = self.wanted.get(key, (None, ""))
            if bonus:
                bonus = f"{option} · {bonus}" if option else bonus
            elif key in guide.atlas.options:
                bonus = t("вибір не вказано")
            if bonus:
                short = bonus if len(bonus) <= BONUS_LENGTH else bonus[:BONUS_LENGTH - 1].rstrip() + "…"
                self.tag(x + r + px(6), y + r * 0.5, short, FG, BG, "w")

    def tag(self, x, y, text, ink, back, anchor):
        item = self.canvas.create_text(x, y, text=text, fill=ink, anchor=anchor, font=(TEXT_FONT, -max(11, self.px(12)), "bold"))
        box, gap = self.canvas.bbox(item), self.px(3)
        self.canvas.tag_lower(self.canvas.create_rectangle(box[0] - gap, box[1], box[2] + gap, box[3], fill=back, outline=INK), item)
