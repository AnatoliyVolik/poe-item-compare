"""The "Апгрейди" tab: which slots hold the build back and what to look for there."""
import tkinter as tk
import webbrowser

from games import slot_label
from i18n import t
from theme import (BG, FG, GOLD, LINE, MUTED, PANEL, RARITY, WARN, Button, Choice, ScrollArea, change_color, field,
                   label, split_name)
from trade import site_url
from upgrades import STEPS, upgrade_query

SHOWN_MODS = 5
CURRENCIES = {"poe1": (("divine", "div"), ("chaos", "chaos")), "poe2": (("divine", "div"), ("exalted", "ex"))}


class UpgradePanel(tk.Frame):
    def __init__(self, parent, fonts, send, game="poe1", open_url=webbrowser.open):
        super().__init__(parent, bg=BG)
        self.fonts, self.send, self.game, self.open_url = fonts, send, game, open_url
        self.found, self.league, self.opened, self.currency = None, None, set(), "divine"
        self.share = STEPS[1]
        self.stale, self.busy, self.ready = True, False, False
        px = fonts.px
        head = tk.Frame(self, bg=BG, padx=px(20), pady=px(14))
        head.pack(fill="x")
        self.again = Button(head, fonts, t("Порахувати знову"), self.start)
        self.again.pack(side="right", anchor="n")
        label(head, fonts, t("Що покращити спершу"), size=20, name=True).pack(anchor="w")
        self.note = label(head, fonts, "", MUTED, 12, wrap=560)
        self.note.pack(anchor="w", pady=(px(2), 0))

        money = tk.Frame(self, bg=BG, padx=px(20))
        money.pack(fill="x", pady=(0, px(6)))
        label(money, fonts, t("Бюджет на одну річ")).pack(side="left")
        self.budget = tk.StringVar(self)
        field(money, fonts, self.budget, 7, justify="right").pack(side="left", padx=px(10), ipady=px(4))
        Choice(money, fonts, CURRENCIES[game], "divine", self.pick_currency).pack(side="left")
        label(money, fonts, t("порожньо: без обмеження"), MUTED, 12).pack(side="left", padx=px(10))

        self.area = ScrollArea(self, fonts)
        self.area.pack(fill="both", expand=True, padx=(px(20), px(6)))
        self.body = self.area.body
        self.render()

    def pick_currency(self, value):
        self.currency = value

    def pick_share(self, value):
        self.share = value

    def set_ready(self, ready):
        """Gear or build changed: old advice is out of date."""
        self.ready, self.stale = ready, True
        if self.winfo_ismapped():
            self.start()
        else:
            self.render()

    def opened_tab(self):
        if self.stale:
            self.start()

    def start(self):
        if self.ready and not self.busy:
            self.busy, self.stale = True, False
            self.render()
            self.send(("upgrades",))

    def show(self, found, level, russian):
        self.found, self.level, self.russian, self.busy = found, level, russian, False
        self.opened = {found[0]["slot"]} if found else set()
        self.render()
        self.area.to_top()
        if self.stale and self.winfo_ismapped():
            self.start()

    def render(self):
        for child in self.body.winfo_children():
            child.destroy()
        self.again.enable(self.ready and not self.busy)
        if not self.ready:
            text = t("Спершу імпортуй персонажа у Path of Building")
        elif self.busy:
            text = t("Рахую кожну можливу властивість для кожного слота...")
        elif not self.found:
            text = t("Немає речей, які можна порівняти")
        else:
            text = t("Відсоток показує майже ідеальну рідкісну річ на тій самій базі, реальні дають менше. Унікальні ефекти, камені в гніздах "
                     "і плани на майбутнє програма не бачить.")
        self.note.configure(text=text)
        if self.busy or not self.ready:
            return
        widest = max([slot["gap"] for slot in self.found or []] + [1])
        for slot in self.found or []:
            self.render_slot(slot, widest)

    def toggle(self, name):
        self.opened ^= {name}
        self.render()

    def render_slot(self, slot, widest):
        px, opened = self.fonts.px, slot["slot"] in self.opened
        box = tk.Frame(self.body, bg=PANEL if opened else BG, padx=px(12), pady=px(8))
        box.pack(fill="x", pady=(0, px(4)), padx=(0, px(8)))
        top = tk.Frame(box, bg=box["bg"])
        top.pack(fill="x")
        Button(top, self.fonts, t("Сховати") if opened else t("Що шукати"), lambda: self.toggle(slot["slot"]),
               "quiet").pack(side="right")
        gain = tk.Frame(top, bg=box["bg"])
        gain.pack(side="right", padx=px(14))
        label(gain, self.fonts, t("ще до +{gain}%", gain=f"{slot['gap']:.0f}"), GOLD if slot["gap"] >= 5 else MUTED,
              15, bold=True).pack(anchor="e")
        bar = tk.Canvas(gain, width=px(120), height=px(5), bg=LINE, highlightthickness=0, bd=0)
        bar.create_rectangle(0, 0, px(120) * slot["gap"] / widest, px(5), fill=GOLD, outline="")
        bar.pack(anchor="e", pady=(px(3), 0))
        name, base = split_name(slot["item"])
        label(top, self.fonts, name, RARITY.get(slot["rarity"], FG), 15, name=True, wrap=380).pack(anchor="w")
        caption = slot_label(slot["slot"])
        label(top, self.fonts, f"{caption} · {base}" if base else caption, MUTED, 12).pack(anchor="w")
        if not opened:
            return
        grid = tk.Frame(box, bg=box["bg"])
        grid.pack(fill="x", pady=(px(8), 0))
        grid.columnconfigure(0, weight=1)
        for row, mod in enumerate(slot["mods"][:SHOWN_MODS]):
            label(grid, self.fonts, mod["text"], wrap=520).grid(row=row, column=0, sticky="w", pady=px(2))
            for column, (title, value) in enumerate((("DPS", mod["dps"]), ("EHP", mod["ehp"])), start=1):
                if abs(value) >= 0.1:
                    label(grid, self.fonts, f"{title} {value:+.1f}%", change_color(value), 13, bold=True).grid(
                        row=row, column=column, sticky="e", padx=(px(12), 0))
        steps = tk.Frame(box, bg=box["bg"])
        steps.pack(fill="x", pady=(px(10), 0))
        label(steps, self.fonts, t("Шукати кращі щонайменше на")).pack(side="left", padx=(0, px(10)))
        Choice(steps, self.fonts, [(step, f"+{max(1, slot['gap'] * step):.0f}%") for step in STEPS], self.share,
               self.pick_share).pack(side="left")
        foot = tk.Frame(box, bg=box["bg"])
        foot.pack(fill="x", pady=(px(10), 0))
        find = Button(foot, self.fonts, t("Знайти на торговому сайті"), lambda: self.search(slot), "main")
        find.enable(bool(self.league and slot["mods"]))
        find.pack(side="left")
        text = (t("Спершу найдешевші з достатньо добрих. Якщо нічого не знайшлося, вибери менший відсоток") if self.league
                else t("Ліга ще невідома: ціни не завантажено"))
        label(foot, self.fonts, text, MUTED if self.league else WARN, 12, wrap=360).pack(side="left", padx=px(14))

    def set_league(self, league):
        if league != self.league:
            self.league = league
            self.render()

    def search(self, slot):
        try:
            budget = float(self.budget.get().replace(",", ".")) or None
            budget = int(budget) if budget and budget == int(budget) else budget
        except (ValueError, OverflowError):
            budget = None
        form = upgrade_query(slot, self.game, self.level, budget if budget and budget > 0 else None,
                             self.currency, self.share)
        if form:
            self.open_url(site_url(form, self.game, self.league, self.russian))
