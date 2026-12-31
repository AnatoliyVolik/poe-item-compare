"""The "Стратегії" tab: how to set up a farm, what it really earned and a code to share it."""
import tkinter as tk
import webbrowser
from tkinter import ttk
from urllib.parse import urlparse

from atlas import BRANCHES, load
from atlas_view import TreeCanvas, TreePage
from farm import MECHANICS, clock_text, mechanic_key, per_hour
from i18n import t
from strategies import encode, safe_link
from theme import (BG, FG, GOLD, INK, LINE, MUTED, PANEL, RAISED, WARN, Button, ScrollArea, field, label)

TEXTS = (("nodes", "Вузли атласу по порядку"), ("setup", "Мапи, таблички й витрати"), ("tips", "Що підбирати і поради"))
TREE_TEXTS = (("nodes", "Вибрані бонуси й нотатки до дерева"), *TEXTS[1:])
PROBLEMS = {"another game": "Ця стратегія для іншої гри. Переключи гру в меню програми.",
            "damaged code": "Код пошкоджений: скопіюй його ще раз повністю."}


class StrategyPanel(tk.Frame):
    def __init__(self, parent, fonts, store, log, farm_it, changed=lambda: None, open_url=webbrowser.open, guide=None):
        super().__init__(parent, bg=BG)
        self.fonts, self.store, self.log, self.farm_it, self.changed = fonts, store, log, farm_it, changed
        self.atlas, self.page, self.branch = load(store.game), None, {}
        self.picked = {}  # {strategy: nodes chosen here}: they stay in sight, to be able to change them.
        self.guide, self.key, self.guide_changed = guide, "F11", lambda: None
        self.open_url, self.book, self.opened, self.asked, self.form = open_url, None, set(), None, None
        px = fonts.px
        self.head = head = tk.Frame(self, bg=BG, padx=px(20), pady=px(14))
        head.pack(fill="x")
        self.new = Button(head, fonts, t("Нова стратегія"), self.start_form, "main")
        self.new.pack(side="right", anchor="n", padx=(px(8), 0))
        self.paste = Button(head, fonts, t("Вставити код"), self.receive)
        self.paste.pack(side="right", anchor="n")
        label(head, fonts, t("Стратегії фарму"), size=20, name=True).pack(anchor="w")
        self.note = label(head, fonts, "", MUTED, 12, wrap=480)
        self.note.pack(anchor="w", pady=(px(2), 0))
        self.area = ScrollArea(self, fonts)
        self.area.pack(fill="both", expand=True, padx=(px(20), px(6)))
        self.body = self.area.body
        self.render()

    def set_key(self, key):
        if key != self.key:
            self.key = key
            self.render()

    def say(self, text="", color=MUTED):
        self.note.configure(fg=color, text=text or t("Запиши, як ти фармиш, і поділися кодом. Прибуток береться з вкладки «Фарм»."))

    def texts(self, item=None):
        """Without a tree the nodes are written down as text; older cards may have only that."""
        return TREE_TEXTS if self.atlas and (item is None or item["tree"]) else TEXTS

    def set_book(self, book):
        self.book = book
        self.render()

    def opened_tab(self):
        self.render()

    def result(self, item):
        """The player's own income from finished sessions, or None."""
        key = mechanic_key(item["title"])
        found = next((row for row in self.log.summary() if row[0].casefold() == key.casefold()), None)
        if not found or not self.book or not self.book.divine or found[2] <= 0:
            return None
        _, sessions, seconds, value = found
        result = {"sessions": sessions, "seconds": int(seconds), "hour": round(per_hour(value, seconds) / self.book.divine, 3)}
        maps = self.log.maps(key)[0]
        return {**result, "maps": maps} if maps else result

    def render(self):
        if self.form:
            return  # Prices arrive at any time and must not wipe what is being typed.
        for child in self.body.winfo_children():
            child.destroy()
        self.new.enable(True)
        self.paste.enable(True)
        if not self.note.cget("text"):
            self.say()
        if not self.store.items:
            label(self.body, self.fonts, t("Тут ще порожньо. Створи свою стратегію або скопіюй чужий код і натисни «Вставити код»."),
                  MUTED, 14, wrap=640).pack(anchor="w", pady=self.fonts.px(10))
        for item in self.store.items:
            self.card(item)

    def money(self, result):
        return t("{amount} div за годину", amount=f"{result['hour']:.2f}".rstrip("0").rstrip("."))

    def details(self, result):
        text = t("сесій: {count} · {time}", count=result["sessions"], time=clock_text(result["seconds"]))
        return text + (" · " + t("мап: {count}", count=result["maps"]) if result.get("maps") else "")

    def card(self, item):
        px, fonts, opened = self.fonts.px, self.fonts, item["id"] in self.opened
        box = tk.Frame(self.body, bg=PANEL if opened else BG, padx=px(12), pady=px(8))
        box.pack(fill="x", pady=(0, px(4)), padx=(0, px(8)))
        back = box["bg"]
        top = tk.Frame(box, bg=back)
        top.pack(fill="x")
        Button(top, fonts, t("Сховати") if opened else t("Докладно"), lambda: self.toggle(item["id"]), "quiet").pack(side="right")
        mine = self.result(item)
        shown = mine or item["result"]
        if shown:
            side = tk.Frame(top, bg=back)
            side.pack(side="right", padx=px(14))
            label(side, fonts, self.money(shown), GOLD if mine else FG, 15, bold=True).pack(anchor="e")
            label(side, fonts, self.details(shown) if mine else t("зі слів автора"), MUTED, 12).pack(anchor="e")
        label(top, fonts, item["title"], FG, 15, name=True, wrap=380).pack(anchor="w")
        about = [t(item["mechanic"]) if item["mechanic"] else "", item["league"], item["date"],
                 t("автор: {name}", name=item["author"]) if item["author"] else ""]
        label(top, fonts, " · ".join(part for part in about if part), MUTED, 12, wrap=380).pack(anchor="w")
        if not opened:
            return
        league = self.book and self.book.league
        if league and item["league"] and item["league"] != league:
            label(box, fonts, t("Стратегія для іншої ліги: зараз усе може бути інакше."), WARN, 12).pack(anchor="w", pady=(px(6), 0))
        if mine and item["result"]:
            label(box, fonts, t("Автор пише: {income} ({details})", income=self.money(item["result"]),
                                details=self.details(item["result"])), MUTED, 12).pack(anchor="w", pady=(px(6), 0))
        taken = self.atlas.valid(item["tree"]) if self.atlas else []
        if taken:
            line = tk.Frame(box, bg=back)
            line.pack(fill="x", pady=(px(10), px(4)))
            label(line, fonts, t("Дерево атласу"), GOLD, 13, bold=True).pack(side="left")
            spent = [f"{t(BRANCHES[branch])} {count}" for branch, count in self.atlas.points(taken).items() if count]
            label(line, fonts, " · ".join(spent), MUTED, 12, wrap=560).pack(side="left", padx=px(10))
            show = lambda: self.open_tree(taken, item["title"], text=item["nodes"])  # noqa: E731
            self.picture(box, taken, 260, show).pack(fill="x")
            if self.guide:
                self.show_guide(box, item, taken)
            self.show_open(box, item, taken)
        for name, title in self.texts(item):
            bonuses, text = self.atlas.bonuses(taken, item[name]) if taken and name == "nodes" else ({}, item[name])
            if bonuses or text:
                label(box, fonts, t(title), GOLD, 13, bold=True).pack(anchor="w", pady=(px(10), px(2)))
            if bonuses:
                self.show_bonuses(box, item, bonuses)
            if text:
                label(box, fonts, text, wrap=740).pack(anchor="w")
        foot = tk.Frame(box, bg=back)
        foot.pack(fill="x", pady=(px(12), 0))
        Button(foot, fonts, t("Фармити"), lambda: self.farm(item), "main").pack(side="left")
        if taken:
            Button(foot, fonts, t("Відкрити дерево"), show).pack(side="left", padx=(px(8), 0))
        share = Button(foot, fonts, t("Скопіювати код"), None)
        share.command = lambda: self.share(item, share)
        share.pack(side="left", padx=px(8))
        if item["link"]:
            host = urlparse(item["link"]).hostname.removeprefix("www.")
            Button(foot, fonts, t("Гайд на {site}", site=host[-40:]), lambda: self.open_url(item["link"])).pack(side="left")
        sure = self.asked == item["id"]
        Button(foot, fonts, t("Точно видалити?") if sure else t("Видалити"), lambda: self.remove(item["id"]),
               "quiet").pack(side="right")
        Button(foot, fonts, t("Змінити") if item["own"] else t("Зробити свою копію"),
               lambda: self.start_form(item), "quiet").pack(side="right")

    def show_guide(self, box, item, taken):
        """Which branch is lit up over the game; pressing the lit one switches it off."""
        fonts, px, guide = self.fonts, self.fonts.px, self.guide
        lit = guide.branch if (guide.title, guide.tree) == (item["title"], taken) else None

        def choose(branch):
            guide.choose(item["title"], taken, "" if branch == lit else branch, item["nodes"])
            self.guide_changed()
            self.render()

        line = tk.Frame(box, bg=box["bg"])
        line.pack(fill="x", pady=(px(8), 0))
        label(line, fonts, t("Підсвітити в грі"), GOLD, 13, bold=True).pack(side="left", padx=(0, px(10)))
        for branch, count in self.atlas.points(taken).items():
            if count:
                Button(line, fonts, t(BRANCHES[branch]), lambda branch=branch: choose(branch),
                       "main" if branch == lit else "plain", padx=px(9)).pack(side="left", padx=(0, px(6)))
        if lit:
            label(box, fonts, t("Відкрий цю гілку в дереві атласу й натисни {key}: програма сама обведе вузли. Кільця рухаються за деревом і зникають, коли закриєш його.",
                                key=self.key), MUTED, 12, wrap=740).pack(anchor="w", pady=(px(4), 0))

    def show_open(self, box, item, taken):
        """Nodes whose option the guide does not tell: the player picks it here."""
        fonts, px = self.fonts, self.fonts.px
        missing, picked = self.atlas.open_choices(taken, item["nodes"]), self.picked.get(item["id"], set())
        rows = [key for key in taken if key in missing or key in picked]
        if not rows:
            return
        chosen, numbers = self.atlas.wanted(taken, item["nodes"]), self.atlas.numbers(taken)
        label(box, fonts, t("Гайд не каже, що вибрати"), GOLD, 13, bold=True).pack(anchor="w", pady=(px(10), px(2)))
        for key in rows:
            node = self.atlas.nodes[key]
            label(box, fonts, f"{t(BRANCHES[node.branch])} {numbers[key]}. {node.name}", MUTED, 12).pack(anchor="w", pady=(px(4), px(2)))
            grid = tk.Frame(box, bg=box["bg"])
            grid.pack(anchor="w")
            now = chosen.get(key, (None,))[0]
            for at, (name, text) in enumerate(self.atlas.options[key]):
                Button(grid, fonts, f"{at + 1} · {name}", lambda key=key, number=at + 1: self.pick(item, taken, key, number),
                       "main" if at + 1 == now else "plain", padx=px(9), pady=px(3)).grid(row=at // 4, column=at % 4, sticky="w", padx=(0, px(6)), pady=px(2))
            if now:
                label(box, fonts, self.atlas.explained(key, str(now)), FG, 12, wrap=740).pack(anchor="w")

    def pick(self, item, taken, key, number):
        lit = self.guide and (self.guide.title, self.guide.tree) == (item["title"], taken)
        self.picked.setdefault(item["id"], set()).add(key)
        item = self.store.put({**item, "nodes": self.atlas.choose(key, number, item["nodes"])}, item["id"], item["own"])
        if lit:
            self.guide.choose(item["title"], taken, self.guide.branch, item["nodes"])
            self.guide_changed()
        self.render()

    def show_bonuses(self, box, item, bonuses):
        """Branches in one line; the bonuses of one of them below, at first of the strategy's own mechanic."""
        fonts, px = self.fonts, self.fonts.px
        own = next((branch for branch in bonuses if BRANCHES[branch] == item["mechanic"]), next(iter(bonuses)))
        shown = self.branch.get(item["id"], own)
        shown = shown if shown in bonuses else own

        def show(branch):
            self.branch[item["id"]] = branch
            self.render()

        tabs = tk.Frame(box, bg=box["bg"])
        tabs.pack(anchor="w")
        for branch, rows in bonuses.items():
            button = Button(tabs, fonts, f"{t(BRANCHES[branch])} {len(rows)}", lambda branch=branch: show(branch), "quiet", padx=0)
            button.ink = GOLD if branch == shown else MUTED
            button.configure(fg=button.ink)
            button.pack(side="left", padx=(0, px(16)))
        grid = tk.Frame(box, bg=box["bg"])
        grid.pack(fill="x")
        rows = bonuses[shown]
        keys = {node.name: key for key, node in self.atlas.nodes.items() if node.kind == "choice"}
        half = max(3, (len(rows) + 1) // 2)
        for column in (0, 1):
            grid.columnconfigure(column, weight=1, uniform="half")
        for at, (number, name, bonus) in enumerate(rows):
            cell = tk.Frame(grid, bg=box["bg"])
            cell.grid(row=at % half, column=at // half, sticky="nw")
            label(cell, fonts, f"{number}.", GOLD, 12).pack(side="left", anchor="n")
            label(cell, fonts, f"{name}: {self.atlas.explained(keys[name], bonus)}", FG, 12, wrap=340).pack(side="left", padx=px(6))

    def toggle(self, item_id):
        self.opened ^= {item_id}
        self.asked = None
        self.render()

    def remove(self, item_id):
        """The first press asks, the second one deletes."""
        if self.asked == item_id:
            self.store.remove(item_id)
            self.asked = None
            self.changed()
        else:
            self.asked = item_id
        self.render()

    def farm(self, item):
        if not self.farm_it(item["title"]):
            self.say(t("Спершу заверши поточну сесію у вкладці «Фарм»."), WARN)

    def share(self, item, button):
        # Somebody else's strategy is passed on with the author's numbers.
        self.clipboard_clear()
        self.clipboard_append(encode(item, self.result(item) if item["own"] else None))
        self.say(t("Код скопійовано. У ньому лише поля цієї картки і прибуток за годину."))
        button.configure(text=t("Скопійовано"))
        self.after(1500, lambda: button.winfo_exists() and button.configure(text=t("Скопіювати код")))

    def receive(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            text = ""
        try:
            item = self.store.receive(text)
        except ValueError as error:
            self.say(t(PROBLEMS.get(str(error), "У буфері обміну немає коду стратегії. Скопіюй його і спробуй ще раз.")), WARN)
            return
        self.opened = {item["id"]}
        self.say(t("Додано: {title}", title=item["title"]))
        self.changed()
        self.render()
        self.area.to_top()

    def picture(self, parent, taken, height, pressed):
        """A small drawing of the branches that have points."""
        canvas = TreeCanvas(parent, self.fonts, self.atlas, taken, self.fonts.px(height), live=False, pressed=pressed)
        canvas.in_row([branch for branch, count in self.atlas.points(taken).items() if count])
        return canvas

    def open_tree(self, taken, title, done=None, text=""):
        """Shows the tree over the whole tab; the list or the form waits below."""
        self.head.pack_forget()
        self.area.pack_forget()
        self.page = TreePage(self, self.fonts, self.atlas, taken, title, self.close_tree, done, text)
        self.page.pack(fill="both", expand=True)

    def close_tree(self):
        self.page.destroy()
        self.page = None
        self.head.pack(fill="x")
        self.area.pack(fill="both", expand=True, padx=(self.fonts.px(20), self.fonts.px(6)))

    def start_form(self, item=None):
        """The editor; a received strategy is edited as the player's own copy."""
        for child in self.body.winfo_children():
            child.destroy()
        px, fonts = self.fonts.px, self.fonts
        self.say(t("Досить назви й дерева, решта за бажанням.") if self.atlas else "")
        self.new.enable(False)
        self.paste.enable(False)
        mine = item if item and item["own"] else None
        old = item or {"title": self.suggested(), "mechanic": "", "author": "", "link": ""}
        self.form = {"item": mine, "old": item, "texts": {}, "tree": self.atlas.valid(old.get("tree", [])) if self.atlas else []}
        label(self.body, fonts, t("Назва"), MUTED).pack(anchor="w", pady=(0, px(3)))
        self.form["title"] = tk.StringVar(self, value=old["title"])
        self.title_field = field(self.body, fonts, self.form["title"], 30)
        self.title_field.pack(fill="x", padx=(0, px(8)), ipady=px(4))
        if self.atlas:
            line = tk.Frame(self.body, bg=BG)
            line.pack(fill="x", padx=(0, px(8)), pady=(px(10), px(4)))
            Button(line, fonts, t("Відкрити дерево"), self.edit_tree, "main").pack(side="right")
            self.tree_note = label(line, fonts, "", MUTED)
            self.tree_note.pack(side="left")
            self.tree_box = tk.Frame(self.body, bg=BG)
            self.tree_box.pack(fill="x", padx=(0, px(8)))
        for name, title in self.texts():
            label(self.body, fonts, t(title), MUTED).pack(anchor="w", pady=(px(8), px(3)))
            box = tk.Text(self.body, height=3 if self.atlas or name != "nodes" else 6, wrap="word", bg=RAISED, fg=FG,
                          insertbackground=FG, relief="flat", bd=0, padx=px(10), pady=px(6), font=fonts.get(13), undo=True,
                          selectbackground=GOLD, selectforeground=INK, highlightthickness=1, highlightbackground=LINE,
                          highlightcolor=GOLD)
            box.insert("1.0", item[name] if item else "")
            box.bind("<Tab>", lambda event: (event.widget.tk_focusNext().focus_set(), "break")[1])
            box.pack(fill="x", padx=(0, px(8)))
            self.form["texts"][name] = box
        self.more = Button(self.body, fonts, t("Механіка, посилання, автор"), self.show_more, "quiet")
        self.more.pack(anchor="w", pady=(px(8), 0))
        self.grid_ = grid = tk.Frame(self.body, bg=BG)
        grid.columnconfigure(1, weight=1)
        for row, (name, title) in enumerate((("mechanic", t("Механіка")), ("link", t("Посилання на гайд або дерево")),
                                             ("author", t("Автор, необов'язково")))):
            label(grid, fonts, title, MUTED).grid(row=row, column=0, sticky="w", padx=(0, px(12)), pady=px(4))
            value = old[name] if name != "author" or mine or not item else ""
            variable = self.form[name] = tk.StringVar(self, value=t(value) if name == "mechanic" and value else value)
            if name == "mechanic":
                entry = ttk.Combobox(grid, textvariable=variable, values=[t(key) for key in MECHANICS], width=24,
                                     style="Dark.TCombobox", font=fonts.get(13))
                entry.grid(row=row, column=1, sticky="w", pady=px(4))
            else:
                entry = field(grid, fonts, variable, 30)
                entry.grid(row=row, column=1, sticky="ew", pady=px(4), ipady=px(4))
            if name == "link":
                self.link_field = entry
        self.foot = tk.Frame(self.body, bg=BG)
        self.foot.pack(fill="x", pady=px(12))
        Button(self.foot, fonts, t("Зберегти"), self.store_form, "main").pack(side="left")
        Button(self.foot, fonts, t("Скасувати"), self.close_form, "quiet").pack(side="left", padx=px(8))
        if not self.atlas or old["link"] or old["author"]:
            self.show_more()
        self.show_tree()
        self.area.to_top()
        self.title_field.focus_set()

    def show_more(self):
        self.more.pack_forget()
        self.grid_.pack(fill="x", padx=(0, self.fonts.px(8)), pady=(self.fonts.px(8), 0), before=self.foot)

    def show_tree(self):
        """The picture in the form, the mechanic it suggests and a line for every bonus to choose."""
        if not self.atlas:
            return
        taken, form = self.form["tree"], self.form
        self.tree_note.configure(text=t("Дерево атласу · очок: {count}", count=len(taken)) if taken else t("Дерево атласу ще порожнє"))
        for child in self.tree_box.winfo_children():
            child.destroy()
        if taken:
            self.picture(self.tree_box, taken, 230, self.edit_tree).pack(fill="x")
        else:
            tk.Frame(self.tree_box, bg=BG, height=1).pack()
        if not form["mechanic"].get().strip() or form.get("guess") == form["mechanic"].get():
            guess = self.atlas.mechanic(taken)
            form["guess"] = t(guess) if guess else ""
            form["mechanic"].set(form["guess"])
        box = form["texts"]["nodes"]
        lines = [line for line in box.get("1.0", "end-1c").split("\n") if not self.prompt(line)]
        while lines and not lines[-1].strip():
            lines.pop()
        known = "\n".join(lines)
        lines += [f"{name}: " for name in self.atlas.choices(taken) if name not in known]
        box.delete("1.0", "end")
        box.insert("1.0", "\n".join(lines))
        box.configure(height=min(10, max(3, len(lines))))

    def prompt(self, line):
        """True for a line the program added and the player left empty."""
        return line.strip().endswith(":") and any(node.name == line.strip()[:-1] and node.kind == "choice"
                                                  for node in self.atlas.nodes.values())

    def edit_tree(self):
        def done(taken):
            self.form["tree"] = taken
            self.close_tree()
            self.show_tree()

        self.open_tree(self.form["tree"], self.form["title"].get().strip() or t("Нова стратегія"), done)

    def suggested(self):
        """A name the player already farms under but has not described yet."""
        for name in [self.log.active["name"]] if self.log.active else [session["name"] for session in self.log.past[:1]]:
            if name not in MECHANICS and not self.store.by_title(name):
                return name
        return ""

    def store_form(self):
        form, old = self.form, self.form["old"]
        title = form["title"].get().strip() or (form["mechanic"].get().strip() if form["tree"] else "")
        link = form["link"].get().strip()
        for entry, bad in ((self.title_field, not title), (self.link_field, bool(link) and not safe_link(link))):
            entry.configure(highlightbackground=WARN if bad else LINE)
            if bad:
                self.show_more()
                self.say(t("Впиши назву.") if not title else t("Посилання має починатися з https://"), WARN)
                entry.focus_set()
                self.area.to_top()
                return
        data = {"title": title, "link": link, "author": form["author"].get(), "mechanic": mechanic_key(form["mechanic"].get().strip()),
                "league": self.book.league if self.book else old["league"] if old else "",
                **{name: box.get("1.0", "end-1c") for name, box in form["texts"].items()},
                "tree": form["tree"] if self.atlas else old["tree"] if old else []}
        if self.atlas:
            data["nodes"] = "\n".join(line for line in data["nodes"].split("\n") if not self.prompt(line))
        mine = form["item"]
        item = self.store.put(data, mine["id"] if mine else None)
        if mine and mine["title"] != item["title"]:
            self.log.rename_all(mechanic_key(mine["title"]), mechanic_key(item["title"]))
        self.opened = {item["id"]}
        self.changed()
        self.close_form()

    def close_form(self):
        self.form = None
        self.say()
        self.render()
        self.area.to_top()
