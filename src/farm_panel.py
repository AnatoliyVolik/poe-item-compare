"""The "Фарм" tab: loot of the current session and which strategy earns more per hour."""
import time
import tkinter as tk
from tkinter import ttk

from farm import MECHANICS, clock_text, mechanic_key, per_hour, total
from i18n import t
from theme import BAD, BG, FG, GOLD, LINE, MUTED, PANEL, WARN, Button, Choice, ScrollArea, field, label

UNITS = {"poe1": (("divine", "div"), ("chaos", "chaos")), "poe2": (("divine", "div"), ("exalted", "ex"))}
SHOWN_SESSIONS = 15


class FarmPanel(tk.Frame):
    def __init__(self, parent, fonts, log, game="poe1"):
        super().__init__(parent, bg=BG)
        self.fonts, self.log, self.book, self.unit = fonts, log, None, "divine"
        self.asked, self.key = None, "F4"
        px = fonts.px
        head = tk.Frame(self, bg=BG, padx=px(20), pady=px(14))
        head.pack(fill="x")
        self.stop = Button(head, fonts, t("Завершити"), self.finish)
        self.stop.pack(side="right", padx=(px(8), 0))
        self.run = Button(head, fonts, "", self.toggle, "main")
        self.run.pack(side="right")
        label(head, fonts, t("Що фармиш")).pack(side="left", padx=(0, px(10)))
        self.name = tk.StringVar(self, value=t(log.active["name"] if log.active else "Мапи"))
        self.chooser = ttk.Combobox(head, textvariable=self.name, values=[t(name) for name in MECHANICS], width=22,
                                    style="Dark.TCombobox", font=fonts.get(13))
        self.chooser.pack(side="left")
        self.chooser.bind("<<ComboboxSelected>>", lambda _: (self.chooser.selection_clear(), self.renamed()))
        self.chooser.bind("<FocusOut>", lambda _: self.renamed())

        numbers = tk.Frame(self, bg=PANEL, padx=px(20), pady=px(10))
        numbers.pack(fill="x")
        self.numbers = {}
        for key, title in (("total", t("Здобич")), ("hour", t("За годину")), ("time", t("Час"))):
            box = tk.Frame(numbers, bg=PANEL)
            box.pack(side="left", padx=(0, px(44)))
            label(box, fonts, title, MUTED, 12).pack(anchor="w")
            self.numbers[key] = label(box, fonts, "", GOLD if key == "hour" else FG, 22, bold=True)
            self.numbers[key].pack(anchor="w")

        entry = tk.Frame(self, bg=BG, padx=px(20), pady=px(10))
        entry.pack(fill="x")
        self.title, self.amount = tk.StringVar(self), tk.StringVar(self)
        label(entry, fonts, t("Вручну")).pack(side="left", padx=(0, px(10)))
        field(entry, fonts, self.title, 24).pack(side="left", ipady=px(4))
        self.amount_field = field(entry, fonts, self.amount, 8, justify="right")
        self.amount_field.pack(side="left", padx=px(8), ipady=px(4))
        Choice(entry, fonts, UNITS[game], "divine", self.set_unit).pack(side="left")
        Button(entry, fonts, t("Додати"), lambda: self.manual(1)).pack(side="left", padx=px(8))
        Button(entry, fonts, t("Витрата"), lambda: self.manual(-1), "quiet").pack(side="left")

        self.area = ScrollArea(self, fonts)
        self.area.pack(fill="both", expand=True, padx=(px(20), px(6)))
        self.body = self.area.body
        self.render()
        self.tick()

    def set_unit(self, unit):
        self.unit = unit

    def set_key(self, key):
        self.key = key
        self.render()

    def set_book(self, book):
        self.book = book
        self.render()

    def money(self, value):
        if not self.book:
            return "—"
        return ("−" if value < 0 else "") + self.book.format(abs(value)) if value else "0"

    def current_name(self):
        return mechanic_key(self.name.get().strip() or t("Мапи"))

    def set_strategies(self, titles):
        self.chooser.configure(values=[t(name) for name in MECHANICS] + [name for name in titles if name not in MECHANICS])
        if self.log.active:
            self.name.set(t(self.log.active["name"]))

    def choose(self, title):
        """Picks what to farm next; False while a session with loot is open under another name."""
        active = self.log.active
        if active and active["items"] and active["name"] != mechanic_key(title):
            return False
        self.name.set(title)
        self.renamed()
        return True

    def renamed(self):
        self.log.rename(self.current_name())

    def toggle(self):
        if self.log.running:
            self.log.pause()
        else:
            self.log.start(self.current_name())
        self.render()

    def finish(self):
        self.log.finish()
        self.render()

    def add(self, entry):
        """An item copied from the game; returns the note for the card."""
        if not self.log.running:
            self.log.start(self.current_name())
        self.log.add(entry["title"], entry["count"], entry["total"], self.current_name())
        self.render()
        value, seconds = total(self.log.active), self.log.seconds()
        return t("{name}: {total} за {time}, {hour} за годину", name=t(self.log.active["name"]), total=self.money(value),
                 time=clock_text(seconds), hour=self.money(per_hour(value, seconds)))

    def manual(self, sign):
        rates = {"divine": self.book.divine, "chaos": self.book.chaos, "exalted": self.book.exalted} if self.book else {}
        try:
            amount = abs(float(self.amount.get().replace(",", ".")))
        except ValueError:
            amount = 0
        good = bool(rates.get(self.unit)) and 0 < amount < 1e7
        self.amount_field.configure(highlightbackground=LINE if good else WARN)
        if not good:
            return
        name = self.title.get().strip() or (t("Витрата") if sign < 0 else t("Інша здобич"))
        self.log.add(name, 1, sign * amount * rates[self.unit], self.current_name())
        self.title.set("")
        self.amount.set("")
        self.render()

    def tick(self):
        self.log.keep()
        if self.log.running and self.winfo_ismapped():
            self.show_numbers()
        self.after(1000, self.tick)

    def show_numbers(self):
        value, seconds = total(self.log.active) if self.log.active else 0, self.log.seconds()
        self.numbers["total"].configure(text=self.money(value))
        self.numbers["hour"].configure(text=self.money(per_hour(value, seconds)) if value else "—")
        self.numbers["time"].configure(text=clock_text(seconds))

    def render(self):
        px, log = self.fonts.px, self.log
        for child in self.body.winfo_children():
            child.destroy()
        self.run.configure(text=t("Пауза") if log.running else t("Продовжити") if log.active else t("Почати"))
        self.stop.enable(bool(log.active))
        self.show_numbers()
        items = sorted(log.active["items"], key=lambda item: -abs(item["value"])) if log.active else []
        if not items:
            label(self.body, self.fonts, t("Наведи курсор на здобич у грі й натисни {key}: річ додасться з ціною, "
                                           "а годинник запуститься сам.", key=self.key), MUTED, 13, wrap=700).pack(
                anchor="w", pady=px(8))
        for item in items:
            self.line(item["title"] + (f" ×{item['count']}" if item["count"] > 1 else ""), self.money(item["value"]),
                      t("Прибрати"), lambda item=item: self.remove(item["id"]), BAD if item["value"] < 0 else FG)
        if log.past:
            self.section(t("Що приносить найбільше"))
            for name, count, seconds, value in log.summary():
                self.line(t(name), t("{hour} за годину", hour=self.money(per_hour(value, seconds))),
                          t("сесій: {count} · {time}", count=count, time=clock_text(seconds)))
            self.section(t("Минулі сесії"))
            for session in log.past[:SHOWN_SESSIONS]:
                when = time.strftime("%d.%m %H:%M", time.localtime(session["started"]))
                sure = self.asked == session["id"]
                self.line(f"{when} · {t(session['name'])} · {clock_text(session['seconds'])}", self.money(total(session)),
                          t("Точно видалити?") if sure else t("Видалити"),
                          lambda session=session: self.forget(session["id"]))
        tk.Frame(self.body, bg=BG, height=px(12)).pack()

    def section(self, title):
        px = self.fonts.px
        label(self.body, self.fonts, title, GOLD, 14, bold=True).pack(anchor="w", pady=(px(14), px(4)))

    def line(self, text, value, caption, command=None, color=FG):
        px = self.fonts.px
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", padx=(0, px(8)))
        if command:
            Button(row, self.fonts, caption, command, "quiet", pady=px(3)).pack(side="right")
        else:
            label(row, self.fonts, caption, MUTED, 12).pack(side="right", padx=px(12), pady=px(5))
        label(row, self.fonts, value, color, 14, bold=True).pack(side="right", padx=px(12))
        label(row, self.fonts, text, wrap=460).pack(side="left")

    def remove(self, item_id):
        self.log.remove(item_id)
        self.render()

    def forget(self, session_id):
        """The first press asks, the second one deletes."""
        if self.asked == session_id:
            self.log.forget(session_id)
            self.asked = None
        else:
            self.asked = session_id
        self.render()
