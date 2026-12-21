"""The "Стратегії" tab: how to set up a farm, what it really earned and a code to share it."""
import tkinter as tk
import webbrowser
from tkinter import ttk
from urllib.parse import urlparse

from farm import MECHANICS, clock_text, mechanic_key, per_hour
from i18n import t
from strategies import encode, safe_link
from theme import (BG, FG, GOLD, INK, LINE, MUTED, PANEL, RAISED, WARN, Button, ScrollArea, field, label)

TEXTS = (("nodes", "Вузли атласу по порядку"), ("setup", "Мапи, таблички й витрати"), ("tips", "Що підбирати і поради"))
PROBLEMS = {"another game": "Ця стратегія для іншої гри. Переключи гру в меню програми.",
            "damaged code": "Код пошкоджений: скопіюй його ще раз повністю."}


class StrategyPanel(tk.Frame):
    def __init__(self, parent, fonts, store, log, farm_it, changed=lambda: None, open_url=webbrowser.open):
        super().__init__(parent, bg=BG)
        self.fonts, self.store, self.log, self.farm_it, self.changed = fonts, store, log, farm_it, changed
        self.open_url, self.book, self.opened, self.asked, self.form = open_url, None, set(), None, None
        px = fonts.px
        head = tk.Frame(self, bg=BG, padx=px(20), pady=px(14))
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

    def say(self, text="", color=MUTED):
        self.note.configure(fg=color, text=text or t("Запиши, як ти фармиш, і поділися кодом. Прибуток береться з вкладки «Фарм»."))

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
        return {"sessions": sessions, "seconds": int(seconds), "hour": round(per_hour(value, seconds) / self.book.divine, 3)}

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
        return t("сесій: {count} · {time}", count=result["sessions"], time=clock_text(result["seconds"]))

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
        for name, title in TEXTS:
            if item[name]:
                label(box, fonts, t(title), GOLD, 13, bold=True).pack(anchor="w", pady=(px(10), px(2)))
                label(box, fonts, item[name], wrap=740).pack(anchor="w")
        foot = tk.Frame(box, bg=back)
        foot.pack(fill="x", pady=(px(12), 0))
        Button(foot, fonts, t("Фармити"), lambda: self.farm(item), "main").pack(side="left")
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

    def start_form(self, item=None):
        """The editor; a received strategy is edited as the player's own copy."""
        for child in self.body.winfo_children():
            child.destroy()
        px, fonts = self.fonts.px, self.fonts
        self.say()
        self.new.enable(False)
        self.paste.enable(False)
        self.form = {"item": item if item and item["own"] else None, "old": item, "texts": {}}
        old = item or {"title": self.suggested(), "mechanic": "", "author": "", "link": ""}
        grid = tk.Frame(self.body, bg=BG)
        grid.pack(fill="x", padx=(0, px(8)))
        grid.columnconfigure(1, weight=1)
        for row, (name, title) in enumerate((("title", t("Назва")), ("mechanic", t("Механіка")),
                                             ("author", t("Автор, необов'язково")), ("link", t("Посилання на гайд або дерево")))):
            label(grid, fonts, title, MUTED).grid(row=row, column=0, sticky="w", padx=(0, px(12)), pady=px(4))
            value = old[name] if name != "author" or self.form["item"] or not item else ""
            variable = self.form[name] = tk.StringVar(self, value=t(value) if name == "mechanic" and value else value)
            if name == "mechanic":
                entry = ttk.Combobox(grid, textvariable=variable, values=[t(key) for key in MECHANICS], width=24,
                                     style="Dark.TCombobox", font=fonts.get(13))
                entry.grid(row=row, column=1, sticky="w", pady=px(4))
            else:
                entry = field(grid, fonts, variable, 30)
                entry.grid(row=row, column=1, sticky="ew", pady=px(4), ipady=px(4))
            if name == "title":
                self.title_field = entry
            elif name == "link":
                self.link_field = entry
        for name, title in TEXTS:
            label(self.body, fonts, t(title), MUTED).pack(anchor="w", pady=(px(8), px(3)))
            box = tk.Text(self.body, height=6 if name == "nodes" else 4, wrap="word", bg=RAISED, fg=FG, insertbackground=FG,
                          relief="flat", bd=0, padx=px(10), pady=px(6), font=fonts.get(13), undo=True, selectbackground=GOLD,
                          selectforeground=INK, highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD)
            box.insert("1.0", item[name] if item else "")
            box.pack(fill="x", padx=(0, px(8)))
            self.form["texts"][name] = box
        foot = tk.Frame(self.body, bg=BG)
        foot.pack(fill="x", pady=px(12))
        Button(foot, fonts, t("Зберегти"), self.store_form, "main").pack(side="left")
        Button(foot, fonts, t("Скасувати"), self.close_form, "quiet").pack(side="left", padx=px(8))
        self.area.to_top()
        self.title_field.focus_set()

    def suggested(self):
        """A name the player already farms under but has not described yet."""
        for name in [self.log.active["name"]] if self.log.active else [session["name"] for session in self.log.past[:1]]:
            if name not in MECHANICS and not self.store.by_title(name):
                return name
        return ""

    def store_form(self):
        form, old = self.form, self.form["old"]
        title, link = form["title"].get().strip(), form["link"].get().strip()
        for entry, bad in ((self.title_field, not title), (self.link_field, bool(link) and not safe_link(link))):
            entry.configure(highlightbackground=WARN if bad else LINE)
            if bad:
                self.say(t("Впиши назву.") if not title else t("Посилання має починатися з https://"), WARN)
                entry.focus_set()
                self.area.to_top()
                return
        data = {"title": title, "link": link, "author": form["author"].get(), "mechanic": mechanic_key(form["mechanic"].get().strip()),
                "league": self.book.league if self.book else old["league"] if old else "",
                **{name: box.get("1.0", "end-1c") for name, box in form["texts"].items()}}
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
