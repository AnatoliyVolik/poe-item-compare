"""Draws the atlas tree: a small picture for a card and a page to look around or to pick nodes."""
import tkinter as tk

from atlas import BRANCHES
from i18n import t
from theme import BG, FG, GOLD, INK, MUTED, PANEL, WARN, Button, field, label

SIZES = {"small": (26, 2), "big": (44, 3), "choice": (56, 4), "start": (34, 3)}
EMPTY, LINK, HINT = "#575045", "#3d3830", "#f3e2b5"
MARGIN, MAX_SCALE, ROW = 170, 0.5, 1600


class TreeCanvas(tk.Canvas):
    """`taken` is the list of nodes in the order they were picked."""

    def __init__(self, parent, fonts, atlas, taken, height, live=True, editable=False, hovered=lambda key: None,
                 changed=lambda: None, pressed=None):
        super().__init__(parent, bg=INK, highlightthickness=0, bd=0, height=height, cursor="hand2" if pressed else "")
        self.fonts, self.atlas, self.taken, self.editable = fonts, atlas, list(taken), editable
        self.hovered, self.changed, self.found, self.hover, self.way = hovered, changed, set(), None, []
        self.scale_, self.left, self.top, self.view, self.moved, self.drag = 0.1, 0, 0, list(BRANCHES), False, None
        self.dots = 1
        self.at = {key: (node.x, node.y) for key, node in atlas.nodes.items()}
        self.bind("<Configure>", lambda _: self.draw() if self.moved else self.fit())
        if pressed:
            self.bind("<ButtonRelease-1>", lambda _: pressed())
        if live:
            self.bind("<MouseWheel>", self.wheel)
            self.bind("<Motion>", self.motion)
            self.bind("<Leave>", lambda _: self.point(None))
            self.bind("<ButtonPress-1>", self.press)
            self.bind("<B1-Motion>", self.pull)
            self.bind("<ButtonRelease-1>", self.release)

    def in_row(self, branches):
        """Only these branches, side by side and equally high: the picture on a card."""
        self.view, self.at, self.dots, left = branches, {}, 0.55, 0
        for branch in branches:
            keys = [key for key, node in self.atlas.nodes.items() if node.branch == branch]
            xs, ys = [self.atlas.nodes[key].x for key in keys], [self.atlas.nodes[key].y for key in keys]
            zoom = ROW / (max(ys) - min(ys))
            for key, x, y in zip(keys, xs, ys):
                self.at[key] = (left + (x - min(xs)) * zoom, (y - min(ys)) * zoom)
            left += (max(xs) - min(xs)) * zoom + 2 * MARGIN

    def show(self, branches):
        """Fits the given branches into the canvas."""
        self.view, self.moved = list(branches) or list(BRANCHES), False
        self.fit()

    def fit(self):
        xs, ys = zip(*(spot for key, spot in self.at.items() if self.atlas.nodes[key].branch in self.view))
        x, y = min(xs) - MARGIN, min(ys) - MARGIN
        width, height = max(xs) + MARGIN - x, max(ys) + 2 * MARGIN - y
        self.scale_ = min(self.winfo_width() / width, self.winfo_height() / height)
        self.left = x - (self.winfo_width() / self.scale_ - width) / 2
        self.top = y - (self.winfo_height() / self.scale_ - height) / 2
        self.draw()

    def center(self, key):
        x, y = self.at[key]
        self.scale_, self.moved = max(self.scale_, 0.22), True
        self.left = x - self.winfo_width() / self.scale_ / 2
        self.top = y - self.winfo_height() / self.scale_ / 2
        self.draw()

    def spot(self, key):
        x, y = self.at[key]
        return (x - self.left) * self.scale_, (y - self.top) * self.scale_

    def radius(self, kind):
        size, least = SIZES[kind]
        return max(size * self.scale_ * self.dots, self.fonts.px(least))

    def draw(self):
        self.delete("all")
        have = {*self.taken, *self.atlas.starts.values()}
        ahead = {*self.way}
        spots = {key: self.spot(key) for key in self.at}
        thick = max(2, self.fonts.px(2))
        for a, b in self.atlas.edges:
            if a not in spots or b not in spots:
                continue
            on = a in have and b in have
            soon = not on and (a in ahead or b in ahead) and {a, b} <= have | ahead
            self.create_line(*spots[a], *spots[b], fill=GOLD if on else HINT if soon else LINK, width=thick if on or soon else 1)
        order = self.atlas.numbers(self.taken)
        bottom = {}
        for key, (x, y) in spots.items():
            node = self.atlas.nodes[key]
            r = self.radius(node.kind)
            bottom[node.branch] = max(y, bottom.get(node.branch, y))
            if not (-50 < x < self.winfo_width() + 50 and -50 < y < self.winfo_height() + 50):
                continue
            fill = GOLD if key in have else HINT if key in ahead else EMPTY
            if key in self.found:
                ring = r + self.fonts.px(4)
                self.create_oval(x - ring, y - ring, x + ring, y + ring, outline=WARN, width=thick)
            line = {"fill": fill, "outline": FG if key == self.hover else INK, "width": thick if key == self.hover else 1}
            if node.kind == "choice":
                self.create_polygon(x, y - r, x + r, y, x, y + r, x - r, y, **line)
            else:
                self.create_oval(x - r, y - r, x + r, y + r, **line)
            if key in order and r >= self.fonts.px(9):
                self.create_text(x, y, text=order[key], fill=INK, font=self.fonts.get(11, bold=True))
        for branch, key in self.atlas.starts.items():
            if key not in spots:
                continue
            self.create_text(spots[key][0], bottom[branch] + self.radius("start") + self.fonts.px(4), text=t(BRANCHES[branch]), anchor="n",
                             fill=MUTED, font=self.fonts.get(12))

    def nearest(self, event):
        best = min(self.atlas.nodes, key=lambda key: self.away(key, event))
        reach = max(self.radius(self.atlas.nodes[best].kind), self.fonts.px(9))
        return best if self.away(best, event) <= reach ** 2 else None

    def away(self, key, event):
        x, y = self.spot(key)
        return (x - event.x) ** 2 + (y - event.y) ** 2

    def point(self, key):
        if key != self.hover:
            self.hover = key
            self.way = self.atlas.way(self.taken, key) if self.editable and key is not None else []
            self.configure(cursor="hand2" if self.editable and key is not None else "")
            self.draw()
            self.hovered(key)

    def motion(self, event):
        self.point(self.nearest(event))

    def wheel(self, event):
        """Zooms around the mouse; the page behind must not scroll."""
        x, y = self.left + event.x / self.scale_, self.top + event.y / self.scale_
        self.scale_ = min(MAX_SCALE, max(0.04, self.scale_ * 1.2 ** (event.delta / 120)))
        self.left, self.top, self.moved = x - event.x / self.scale_, y - event.y / self.scale_, True
        self.draw()
        return "break"

    def press(self, event):
        self.drag = (event.x, event.y, self.left, self.top, False)

    def pull(self, event):
        if not self.drag:
            return
        x, y, left, top, pulled = self.drag
        if pulled or abs(event.x - x) + abs(event.y - y) > self.fonts.px(5):
            self.drag, self.moved = (x, y, left, top, True), True
            self.left, self.top = left - (event.x - x) / self.scale_, top - (event.y - y) / self.scale_
            self.draw()

    def release(self, event):
        pulled, self.drag = self.drag and self.drag[4], None
        key = self.nearest(event)
        if self.editable and not pulled and key is not None and self.atlas.nodes[key].kind != "start":
            self.set(self.atlas.toggle(self.taken, key))
            self.changed()

    def set(self, taken):
        self.taken, self.way = list(taken), []
        self.draw()


class TreePage(tk.Frame):
    """The whole tab for one tree. `done` gets the picked nodes; without it the tree is only shown."""

    def __init__(self, parent, fonts, atlas, taken, title, close, done=None, text=""):
        super().__init__(parent, bg=BG)
        self.fonts, self.atlas, self.steps, self.match = fonts, atlas, [], -1
        self.bonuses = {name: bonus for rows in atlas.bonuses(taken, text)[0].values() for _, name, bonus in rows}
        px = fonts.px
        head = tk.Frame(self, bg=BG, padx=px(20), pady=px(12))
        head.pack(fill="x")
        if done:
            Button(head, fonts, t("Готово"), lambda: done(self.canvas.taken), "main").pack(side="right", padx=(px(8), 0))
            Button(head, fonts, t("Скасувати"), close, "quiet").pack(side="right", padx=(px(8), 0))
            self.back = Button(head, fonts, t("Крок назад"), self.undo)
            self.back.pack(side="right")
            self.back.enable(False)
        else:
            Button(head, fonts, t("Назад до стратегій"), close, "main").pack(side="right")
        label(head, fonts, title, size=18, name=True, wrap=380).pack(anchor="w")
        self.count = label(head, fonts, "", MUTED, 12)
        self.count.pack(anchor="w")

        tools = tk.Frame(self, bg=PANEL, padx=px(20), pady=px(6))
        tools.pack(fill="x")
        self.branches = {}
        for branch in (None, *BRANCHES):
            button = Button(tools, fonts, "", lambda branch=branch: self.show(branch), "quiet", padx=px(8))
            button.pack(side="left")
            self.branches[branch] = button

        self.info = tk.Frame(self, bg=PANEL, padx=px(20), pady=px(8), height=px(104))
        self.info.pack(side="bottom", fill="x")
        self.info.pack_propagate(False)
        self.name = label(self.info, fonts, "", GOLD, 14, bold=True)
        self.name.pack(anchor="w")
        self.text = label(self.info, fonts, "", FG, 12, wrap=800)
        self.text.pack(anchor="w")

        find = tk.Frame(self, bg=BG, padx=px(20), pady=px(8))
        find.pack(side="bottom", fill="x")
        label(find, fonts, t("Знайти вузол"), MUTED, 12).pack(side="left", padx=(0, px(8)))
        self.query = tk.StringVar(self)
        self.entry = field(find, fonts, self.query, 26)
        self.entry.pack(side="left", ipady=px(3))
        self.entry.bind("<Return>", lambda _: self.next())
        self.found = label(find, fonts, "", MUTED, 12)
        self.found.pack(side="left", padx=px(10))
        middle = tk.Frame(self, bg=BG)
        middle.pack(fill="both", expand=True, padx=px(20), pady=(px(8), 0))
        self.order = tk.Listbox(middle, bg=INK, fg=FG, font=fonts.get(12), width=34, bd=0, highlightthickness=0, activestyle="none",
                                selectbackground=GOLD, selectforeground=INK, exportselection=False)
        self.order.bind("<<ListboxSelect>>", lambda _: self.pick())
        self.keys, self.shown = [], None
        self.canvas = TreeCanvas(middle, fonts, atlas, taken, 10, editable=bool(done), hovered=self.tell, changed=self.picked)
        self.canvas.pack(side="right", fill="both", expand=True)
        self.before = self.canvas.taken
        self.query.trace_add("write", lambda *_: self.look())
        self.editable = bool(done)
        self.refresh()
        self.show(None)
        self.tell(None)

    def show(self, branch):
        for key, button in self.branches.items():
            button.ink = GOLD if key == branch else MUTED
            button.configure(fg=button.ink)
        self.shown = branch
        self.list_order()
        self.update_idletasks()
        self.canvas.show([branch] if branch else [])

    def list_order(self):
        """What to take one after another in the shown branch."""
        numbers = self.atlas.numbers(self.canvas.taken)
        self.keys = [key for key in self.canvas.taken if self.atlas.nodes[key].branch == self.shown]
        self.order.delete(0, "end")
        for key in self.keys:
            name = self.atlas.nodes[key].name
            bonus = self.bonuses.get(name) if self.atlas.nodes[key].kind == "choice" else None
            self.order.insert("end", f" {numbers[key]}. {name}" + (f": {bonus}" if bonus else ""))
        if self.keys:
            self.order.pack(side="left", fill="y", padx=(0, self.fonts.px(8)), before=self.canvas)
        else:
            self.order.pack_forget()

    def pick(self):
        """Shows the chosen line of the list on the tree."""
        if self.order.curselection():
            key = self.keys[self.order.curselection()[0]]
            self.canvas.center(key)
            self.canvas.hover = key
            self.canvas.draw()
            self.tell(key)

    def refresh(self):
        spent = self.atlas.points(self.canvas.taken)
        self.count.configure(text=t("Очок: {count} · дані гри {version}", count=len(self.canvas.taken), version=self.atlas.version))
        self.list_order()
        for branch, button in self.branches.items():
            name, count = (t(BRANCHES[branch]), spent[branch]) if branch else (t("Усе дерево"), 0)
            button.configure(text=f"{name} {count}" if count else name)

    def picked(self):
        self.steps.append(self.before)
        self.before = self.canvas.taken
        self.back.enable(True)
        self.refresh()
        self.tell(self.canvas.hover)

    def undo(self):
        if self.steps:
            self.before = self.steps.pop()
            self.canvas.set(self.before)
            self.back.enable(self.steps)
            self.refresh()

    def tell(self, key):
        """Describes the node under the mouse."""
        if key is None:
            self.name.configure(text="")
            self.text.configure(fg=MUTED, text=(
                t("Клікни вузол: програма візьме його разом зі шляхом. Повторний клік знімає.") + "\n" if self.editable else "")
                + t("Число: котрим по черзі брати вузол у своїй гілці. Ромб: у грі там обирають бонус.") + "\n"
                + t("Коліщатко змінює масштаб, мишкою дерево можна тягнути."))
            return
        node, taken = self.atlas.nodes[key], self.canvas.taken
        way = len(self.atlas.way(taken, key))
        note = f"№{self.atlas.numbers(taken)[key]}" if key in taken else t("очок до нього: {count}", count=way) if way and self.editable else ""
        name = node.name or t(BRANCHES[node.branch])
        self.name.configure(text=f"{name} · {note}" if note else name)
        bonus = self.bonuses.get(node.name) if key in taken else None
        self.text.configure(fg=FG, text=(t("Вибрано: {bonus}", bonus=bonus) + "\n" if bonus else "") + node.text)

    def look(self):
        found = self.atlas.search(self.query.get())
        self.canvas.found, self.match = set(found), -1
        self.found.configure(text=t("знайдено: {count} · Enter: наступний", count=len(found)) if found
                             else t("нічого не знайдено") if self.query.get().strip() else "")
        self.canvas.draw()

    def next(self):
        found = self.atlas.search(self.query.get())
        if found:
            self.match = (self.match + 1) % len(found)
            self.canvas.center(found[self.match])
            self.canvas.hover = found[self.match]
            self.canvas.draw()
            self.tell(found[self.match])
