"""The "Оцінка" tab: what a copied item is worth, or a ready search for similar ones on the trade site."""
import tkinter as tk
import webbrowser

from theme import (BG, FG, GOLD, INK, LINE, MUTED, PANEL, RAISED, RARITY, WARN, Button, Check, ScrollArea, label,
                   split_name)
from trade import default_matches, search_url

KINDS = {"implicit": "власна", "enchant": "зачарування", "rune": "руна", "crafted": "ремесло",
         "fractured": "розкол", "desecrated": "осквернення"}


class TradePanel(tk.Frame):
    def __init__(self, parent, fonts, open_url=webbrowser.open):
        super().__init__(parent, bg=BG)
        self.fonts, self.open_url = fonts, open_url
        self.item = self.league = None
        self.key = "F6"
        px = fonts.px

        self.foot = tk.Frame(self, bg=BG, padx=px(20), pady=px(12))
        self.find = Button(self.foot, fonts, "Знайти на торговому сайті", self.search, "main")
        self.find.pack(side="left")
        label(self.foot, fonts, "Відкриє офіційний сайт GGG у твоєму браузері з уже заповненим пошуком",
              MUTED, 12, wrap=380).pack(side="left", padx=(px(14), 0))
        self.area = ScrollArea(self, fonts)
        self.area.pack(fill="both", expand=True, padx=(px(20), px(6)))
        self.body = self.area.body
        self.render()

    def label(self, parent, text, color=FG, size=13, **options):
        return label(parent, self.fonts, text, color, size, **options)

    def set_key(self, key):
        self.key = key
        if not self.item:
            self.render()

    def show_item(self, item, league, price, note):
        """`price` is poe.ninja's price text for items it knows, else None."""
        self.item, self.league, self.price, self.note = item, league, price, note
        self.matches = default_matches(item["rows"])
        self.same_base = False
        self.render()
        self.area.to_top()

    def render(self):
        px = self.fonts.px
        for child in self.body.winfo_children():
            child.destroy()
        if not self.item:
            self.foot.pack_forget()
            self.label(self.body, "Скільки коштує річ?", size=20, name=True).pack(anchor="w", pady=(px(14), px(6)))
            self.label(self.body, f"Наведи курсор на предмет у грі й натисни {self.key}.", size=14).pack(anchor="w")
            self.label(self.body, "Унікальні речі отримають ціну одразу. Для рідкісних програма складе пошук "
                                  "схожих за властивостями.", MUTED, 13, wrap=640).pack(anchor="w", pady=(px(6), 0))
            return
        self.foot.pack(side="bottom", fill="x", before=self.area)
        item = self.item
        name, base = split_name(item["title"])
        self.label(self.body, name, RARITY.get(item["rarity"].upper(), FG), 20, name=True, wrap=680).pack(
            anchor="w", pady=(px(12), 0))
        if base:
            self.label(self.body, base, MUTED, 14, name=True).pack(anchor="w")
        if self.price:
            box = tk.Frame(self.body, bg=PANEL, padx=px(14), pady=px(10))
            box.pack(fill="x", pady=(px(10), 0), padx=(0, px(8)))
            self.label(box, self.price, GOLD, 22, bold=True).pack(side="left")
            self.label(box, self.note, MUTED, 12, wrap=480).pack(side="left", padx=(px(14), 0))
        if not self.league:
            self.label(self.body, "Ліга ще невідома: ціни не завантажено. Спробуй за хвилину.", WARN).pack(
                anchor="w", pady=(px(10), 0))
        self.find.enable(bool(self.league))
        if item["rows"]:
            self.render_rows()
        if item["missed"]:
            self.label(self.body, f"Не розпізнано: {'; '.join(item['missed'][:4])}", WARN, 12, wrap=680).pack(
                anchor="w", pady=(px(10), 0))
        if not item["name"] and item["category"]:
            line = tk.Frame(self.body, bg=BG)
            line.pack(anchor="w", pady=(px(14), px(14)))
            Check(line, self.fonts, self.same_base, self.set_base).pack(side="left")
            self.label(line, f"Лише база «{item['base']}»").pack(side="left", padx=(px(10), 0))

    def render_rows(self):
        px = self.fonts.px
        self.label(self.body, "Шукати з такими властивостями", GOLD, 14, bold=True).pack(
            anchor="w", pady=(px(16), px(4)))
        grid = tk.Frame(self.body, bg=BG)
        grid.pack(fill="x", padx=(0, px(8)))
        grid.columnconfigure(1, weight=1)
        for index, row in enumerate(self.item["rows"]):
            Check(grid, self.fonts, row["on"], lambda on, row=row: self.toggle(row, on)).grid(
                row=index, column=0, pady=px(4))
            text = row["text"] + (f"  ({KINDS[row['kind']]})" if row["kind"] in KINDS else "")
            self.label(grid, text, FG if row["on"] else MUTED, wrap=500).grid(
                row=index, column=1, sticky="w", padx=px(10))
            if row["limit"] and row["limit"][0] != "option":
                self.label(grid, "від" if row["limit"][0] == "min" else "до", MUTED, 12).grid(row=index, column=2)
                self.number(grid, row).grid(row=index, column=3, padx=(px(8), 0))
        count = sum(row["on"] for row in self.item["rows"] if "prop" not in row)
        if count > 1:
            self.matches = max(1, min(self.matches, count))
            line = tk.Frame(self.body, bg=BG)
            line.pack(anchor="w", pady=(px(12), 0))
            self.label(line, "Має збігтися щонайменше").pack(side="left", padx=(0, px(10)))
            for text, step in (("−", -1), (None, 0), ("+", 1)):
                if text:
                    button = Button(line, self.fonts, text, lambda step=step: self.step(step), padx=px(10), pady=px(2))
                    button.enable(1 <= self.matches + step <= count)
                    button.pack(side="left")
                else:
                    self.label(line, f"{self.matches} з {count}", bold=True).pack(side="left", padx=px(10))

    def number(self, parent, row):
        value = tk.StringVar(self, value=f"{row['limit'][1]:g}")
        entry = tk.Entry(parent, textvariable=value, width=7, justify="right", bg=RAISED, fg=FG, relief="flat", bd=0,
                         insertbackground=FG, selectbackground=GOLD, selectforeground=INK, font=self.fonts.get(13),
                         highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD)
        entry.variable = value

        def changed(*_):
            try:
                row["limit"] = (row["limit"][0], float(value.get().replace(",", ".")))
                if row["limit"][1] == int(row["limit"][1]):
                    row["limit"] = (row["limit"][0], int(row["limit"][1]))
                entry.configure(highlightbackground=LINE)
            except (ValueError, OverflowError):
                entry.configure(highlightbackground=WARN)  # Keeps the last good number.

        value.trace_add("write", changed)
        entry.bind("<Return>", lambda _: self.search())
        return entry

    def toggle(self, row, on):
        row["on"] = on
        self.matches = default_matches(self.item["rows"])
        self.render()

    def step(self, step):
        self.matches += step
        self.render()

    def set_base(self, on):
        self.same_base = on

    def search(self):
        if self.item and self.league:
            self.open_url(search_url(self.item, self.league, self.matches, self.same_base))
