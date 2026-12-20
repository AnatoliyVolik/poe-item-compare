"""The "Спорядження" tab: pick a slot for a new item and undo gear changes."""
import time
import tkinter as tk

from games import slot_group, slot_label
from i18n import t
from theme import (BG, FG, GOLD, LINE, MUTED, PANEL, RARITY, TONES, WARN, Button, ScrollArea, change_color, label,
                   short_verdict, split_name)

NO_BUILD = ("Відкрий Path of Building і зайди в Import/Export Build.",
            "Імпортуй свого персонажа: дерево, навички та предмети.",
            "Натисни Save. Білд з'явиться тут сам.")
SECTIONS = ("Зброя, сет 1", "Броня", "Зброя, сет 2", "Прикраси", "Зброя, сет 3", "Флакони", "Самоцвіти", "Інше")


class GearPanel(tk.Frame):
    def __init__(self, parent, fonts, send, open_pob=None):
        super().__init__(parent, bg=BG)
        self.fonts, self.send, self.open_pob = fonts, send, open_pob
        self.state = self.candidate = self.reset_timer = None
        px = fonts.px

        head = tk.Frame(self, bg=BG, padx=px(20), pady=px(14))
        head.pack(fill="x")
        if open_pob:
            self.pob_button = Button(head, fonts, t("Відкрити PoB"), open_pob)
        self.build = label(head, fonts, "", size=20, name=True)
        self.build.pack(anchor="w")
        self.summary = tk.Frame(head, bg=BG)
        self.summary.pack(anchor="w", pady=(px(2), 0))

        foot = tk.Frame(self, bg=BG, padx=px(20), pady=px(10))
        foot.pack(side="bottom", fill="x")
        self.undo_button = Button(foot, fonts, t("Скасувати останню"), lambda: self.send(("undo_last",)))
        self.undo_button.pack(side="left")
        self.reset_button = Button(foot, fonts, t("Повернути як у PoB"), self.ask_reset)
        self.reset_button.pack(side="left", padx=(px(8), 0))
        self.message = label(foot, fonts, "", MUTED, 12, wrap=330)
        self.message.pack(side="right")

        self.area = ScrollArea(self, fonts)
        self.area.pack(fill="both", expand=True, padx=(px(20), px(6)))
        self.body = self.area.body
        self.set_message(t("Файл PoB не змінюється"))
        self.render()

    def label(self, parent, text, color=FG, size=13, **options):
        return label(parent, self.fonts, text, color, size, **options)

    def ask_reset(self):
        """The first press asks, the second one within a few seconds reverts everything."""
        if self.reset_timer:
            self.calm_reset()
            self.send(("revert_all",))
        else:
            self.reset_button.configure(text=t("Точно скасувати всі зміни ({count})?", count=len(self.state["history"])))
            self.reset_timer = self.after(4000, self.calm_reset)

    def calm_reset(self):
        if self.reset_timer:
            self.after_cancel(self.reset_timer)
        self.reset_timer = None
        self.reset_button.configure(text=t("Повернути як у PoB"))

    def show_candidate(self, candidate):
        self.candidate = candidate
        self.set_message(t("Вибери слот для нової речі"))
        self.render()
        self.area.to_top()

    def equip(self, slot):
        raw, title = self.candidate["raw"], self.candidate.get("title")
        self.candidate = None
        self.send(("equip", raw, slot, title))

    def cancel_candidate(self):
        self.candidate = None
        self.set_message(t("Файл PoB не змінюється"))
        self.render()

    def set_message(self, text, color=MUTED):
        self.message.configure(text=text, fg=color)

    def update_state(self, state):
        self.state = state
        self.calm_reset()
        self.render()

    def render(self):
        for parent in (self.body, self.summary):
            for child in parent.winfo_children():
                child.destroy()
        state = self.state
        changed = bool(state and state["history"])
        self.undo_button.enable(changed)
        self.reset_button.enable(changed)
        if not state:
            self.render_empty()
            return
        if self.open_pob:
            self.pob_button.pack(side="right", anchor="n", before=self.build)
        self.build.configure(text=state["build"])
        if changed:
            self.label(self.summary, t("Разом зі змінами:"), MUTED).pack(side="left")
            for name, value in (("DPS", state["dps_pct"]), ("EHP", state["ehp_pct"])):
                self.label(self.summary, f"{name} {value:+.1f}%", change_color(value), bold=True).pack(
                    side="left", padx=(self.fonts.px(10), 0))
        else:
            self.label(self.summary, t("Усе як у PoB"), MUTED).pack(side="left")
        if self.candidate:
            self.render_candidate()
        self.render_slots(state["slots"])
        if changed:
            self.render_history(state["history"])
        tk.Frame(self.body, bg=BG, height=self.fonts.px(12)).pack()

    def render_empty(self):
        px = self.fonts.px
        self.build.configure(text=t("Білду ще немає"))
        self.label(self.summary, t("Порівняння запрацює, щойно програма побачить твій білд"), MUTED).pack(side="left")
        for number, text in enumerate(NO_BUILD, start=1):
            line = tk.Frame(self.body, bg=BG)
            line.pack(anchor="w", pady=(px(10), 0))
            self.label(line, str(number), GOLD, 20, name=True, width=2).pack(side="left")
            self.label(line, t(text), size=14).pack(side="left", padx=(px(6), 0))
        if self.open_pob:
            Button(self.body, self.fonts, t("Відкрити PoB"), self.open_pob, "main").pack(anchor="w", pady=px(18))

    def section(self, parent, title):
        px = self.fonts.px
        self.label(parent, title, GOLD, 14, bold=True).pack(anchor="w", pady=(px(12), px(4)))

    def render_slots(self, slots):
        """Two columns; sections go in order into the shorter one."""
        groups = {}
        for slot in slots:
            groups.setdefault(slot_group(slot["slot"]), []).append(slot)
        holder = tk.Frame(self.body, bg=BG)
        holder.pack(fill="x")
        columns, heights = [], [0, 0]
        for index in range(2):
            holder.columnconfigure(index, weight=1, uniform="half")
            column = tk.Frame(holder, bg=BG)
            column.grid(row=0, column=index, sticky="new", padx=(0 if index == 0 else self.fonts.px(20), 0))
            columns.append(column)
        for title in sorted(groups, key=SECTIONS.index):
            side = 0 if heights[0] <= heights[1] else 1
            heights[side] += len(groups[title]) + 1
            self.section(columns[side], t(title))
            for slot in groups[title]:
                self.render_slot(columns[side], slot)

    def render_slot(self, parent, slot):
        px, marked = self.fonts.px, bool(slot["entry_id"])
        row = tk.Frame(parent, bg=PANEL if marked else BG, padx=px(8) if marked else 0, pady=px(4))
        row.pack(fill="x")
        if marked:
            Button(row, self.fonts, t("Повернути"), lambda: self.send(("undo", slot["entry_id"])), "quiet",
                   padx=px(6), pady=px(2)).pack(side="right")
        name, base = split_name(slot["item"])
        caption = slot_label(slot["slot"]).split(" · ")[0]
        color = RARITY.get(slot.get("rarity"), FG) if name else MUTED
        wrap = 240 if marked else 330
        self.label(row, name or t("порожньо"), color, 15, name=bool(name), wrap=wrap).pack(anchor="w")
        self.label(row, (f"{caption} · {base}" if base else caption) + (" · " + t("змінено") if marked else ""),
                   MUTED, 12, wrap=wrap).pack(anchor="w")

    def render_history(self, history):
        self.section(self.body, t("Історія змін"))
        for entry in history:
            line = tk.Frame(self.body, bg=BG)
            line.pack(anchor="w", pady=self.fonts.px(2))
            self.label(line, time.strftime("%H:%M", time.localtime(entry["time"])), MUTED, 12, width=6).pack(
                side="left", anchor="n")
            was = entry["replaced"] or t("порожнього слота")
            self.label(line, t("{slot}: {item} замість {old}", slot=slot_label(entry["slot"]), item=entry["name"], old=was), wrap=600).pack(side="left")

    def render_candidate(self):
        px, candidate = self.fonts.px, self.candidate
        box = tk.Frame(self.body, bg=PANEL, padx=px(14), pady=px(12), highlightthickness=1, highlightbackground=GOLD)
        box.pack(fill="x", pady=(px(2), px(6)), padx=(0, px(8)))
        top = tk.Frame(box, bg=PANEL)
        top.pack(fill="x")
        Button(top, self.fonts, t("Скасувати"), self.cancel_candidate, "quiet").pack(side="right", anchor="n")
        self.label(top, t("Куди вдягнути?"), MUTED).pack(anchor="w")
        self.label(top, candidate["item"], RARITY.get(candidate.get("rarity"), FG), 17, name=True,
                   wrap=540).pack(anchor="w")
        if candidate.get("untranslated"):
            self.label(box, "⚠ " + t("Не перекладено рядків: {count}, вони не враховані", count=candidate["untranslated"]),
                       WARN, 12).pack(anchor="w", pady=(px(4), 0))
        for option in candidate["options"]:
            tk.Frame(box, bg=LINE, height=1).pack(fill="x", pady=px(8))
            self.render_option(box, option)

    def render_option(self, box, option):
        px = self.fonts.px
        row = tk.Frame(box, bg=PANEL)
        row.pack(fill="x")
        Button(row, self.fonts, t("Вдягнути"), lambda: self.equip(option["slot"]),
               "main" if option.get("best") else "plain").pack(side="right")
        numbers = tk.Frame(row, bg=PANEL)
        numbers.pack(side="right", padx=px(16))
        numbers.columnconfigure(1, minsize=px(66))
        for line, (name, value) in enumerate((("DPS", option["dps"]), ("EHP", option["ehp"]))):
            self.label(numbers, name, MUTED, 12).grid(row=line, column=0, sticky="w", padx=(0, px(8)))
            self.label(numbers, f"{value:+.1f}%", change_color(value), 14, bold=True).grid(row=line, column=1, sticky="e")
        text = tk.Frame(row, bg=PANEL)
        text.pack(side="left", anchor="w")
        title = tk.Frame(text, bg=PANEL)
        title.pack(anchor="w")
        self.label(title, short_verdict(option["label"]), TONES[option["verdict"]], 14, bold=True).pack(side="left")
        self.label(title, slot_label(option["slot"]), FG, 14).pack(side="left", padx=(px(8), 0))
        self.label(text, t("замість {item}", item=option["replaces"]) if option["replaces"] else t("порожній слот"),
                   MUTED, 12, wrap=380).pack(anchor="w")
        for warning in option["warnings"]:
            self.label(text, f"⚠ {warning}", WARN, 12, wrap=380).pack(anchor="w")
