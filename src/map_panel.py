"""The "Мапи" tab: the player's own opinion on every dangerous map modifier."""
import tkinter as tk

from i18n import t
from maps import GROUPS, RULES
from theme import BG, FG, GOLD, LINE, MUTED, Button, Choice, ScrollArea, label

CHOICES = (("auto", "Авто"), ("danger", "Небезпечно"), ("watch", "Увага"), ("ok", "Байдуже"))


class MapPanel(tk.Frame):
    def __init__(self, parent, fonts, rules):
        super().__init__(parent, bg=BG)
        self.fonts, self.rules, self.built = fonts, rules, False
        px = fonts.px
        head = tk.Frame(self, bg=BG, padx=px(20), pady=px(14))
        head.pack(fill="x")
        self.reset = Button(head, fonts, t("Усе на «Авто»"), self.clear)
        self.reset.pack(side="right", anchor="n")
        label(head, fonts, t("Небезпечні властивості мап"), size=20, name=True).pack(anchor="w")
        self.hint = label(head, fonts, "", MUTED, 13, wrap=600)
        self.hint.pack(anchor="w", pady=(px(2), 0))
        self.area = ScrollArea(self, fonts)
        self.area.pack(fill="both", expand=True, padx=(px(20), px(6)))
        self.choices = {}

    def set_key(self, key):
        self.hint.configure(text=t("Наведи курсор на мапу в грі й натисни {key}. «Авто» рахує небезпеку з чисел "
                                   "твого білда, решта варіантів важливіші за розрахунок.", key=key))

    def opened_tab(self):
        """About two hundred widgets, so they are made when the tab is first needed."""
        if self.built:
            return
        self.built = True
        px = self.fonts.px
        for group, title in GROUPS:
            label(self.area.body, self.fonts, t(title), GOLD, 14, bold=True).pack(anchor="w", pady=(px(12), px(4)))
            for rule in RULES:
                if rule[1] != group:
                    continue
                row = tk.Frame(self.area.body, bg=BG)
                row.pack(fill="x", padx=(0, px(8)))
                choice = Choice(row, self.fonts, [(key, t(text)) for key, text in CHOICES],
                                self.rules.levels.get(rule[0], "auto"),
                                lambda level, rule_id=rule[0]: self.pick(rule_id, level))
                choice.pack(side="right", pady=px(4))
                label(row, self.fonts, t(rule[2]), FG, 13, wrap=380).pack(side="left")
                tk.Frame(self.area.body, bg=LINE, height=1).pack(fill="x", padx=(0, px(8)))
                self.choices[rule[0]] = choice
        tk.Frame(self.area.body, bg=BG, height=px(12)).pack()

    def pick(self, rule_id, level):
        try:
            self.rules.set(rule_id, level)
        except OSError as error:
            print(f"map rules not saved: {error}", flush=True)

    def clear(self):
        for rule_id, choice in self.choices.items():
            if choice.value != "auto":
                choice.show("auto")
                self.pick(rule_id, "auto")
