"""A note over the game and ready texts (stash regexes) to copy."""
import tkinter as tk

from i18n import t
from storage import read_json, write_json
from theme import BG, FG, GOLD, INK, LINE, MUTED, RAISED, TEXT_FONT, Button, Choice, ScrollArea, field, label

CORNERS = (("nw", "Зліва вгорі"), ("ne", "Справа вгорі"), ("w", "Зліва"), ("e", "Справа"))
SAVE_MS = 700
MAX_WIDTH = 420


class Notes:
    def __init__(self, path):
        self.path = path
        saved = read_json(path)
        self.text = saved["text"] if isinstance(saved.get("text"), str) else ""
        self.corner = next((key for key, _ in CORNERS if key == saved.get("corner")), "w")
        snippets = saved.get("snippets") if isinstance(saved.get("snippets"), list) else []
        self.snippets = [{"name": s["name"], "text": s["text"]} for s in snippets
                         if isinstance(s, dict) and isinstance(s.get("name"), str) and isinstance(s.get("text"), str)]

    def save(self):
        try:
            write_json(self.path, {"text": self.text, "corner": self.corner, "snippets": self.snippets})
        except OSError as error:
            print(f"notes not saved: {error}", flush=True)


class NoteWindow:
    """The note on the screen; clicks go through it."""

    def __init__(self, root, make_click_through, scale=1):
        self.scale, self.on, self.area = scale, False, None
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=LINE)
        self.win.attributes("-topmost", True, "-alpha", 0.9)
        self.label = tk.Label(self.win, bg=BG, fg=FG, justify="left", anchor="nw", padx=round(12 * scale),
                              pady=round(9 * scale), font=(TEXT_FONT, -round(14 * scale)),
                              wraplength=round(MAX_WIDTH * scale))
        self.label.pack(padx=1, pady=1)
        self.make_click_through = make_click_through

    def toggle(self, notes, area):
        self.on = not self.on
        self.refresh(notes, area)

    def refresh(self, notes, area=None):
        self.area = area or self.area
        if not self.on or not self.area:
            self.win.withdraw()
            return
        self.label.configure(text=notes.text.strip() or t("Нотатка порожня. Напиши її у вкладці «Нотатки»."))
        self.win.update_idletasks()
        left, top, width, height = self.area
        own_width, own_height = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        gap = round(16 * self.scale)
        x = left + gap if "w" in notes.corner else left + width - own_width - gap
        y = top + gap if "n" in notes.corner else top + max(gap, (height - own_height) // 2)
        self.win.geometry(f"+{x}+{y}")
        self.win.deiconify()
        self.win.update_idletasks()
        self.make_click_through(self.win)

    def suspend(self):
        self.win.withdraw()


class NotesPanel(tk.Frame):
    """The "Нотатки" tab."""

    def __init__(self, parent, fonts, notes, changed=lambda: None):
        super().__init__(parent, bg=BG)
        self.fonts, self.notes, self.changed, self.timer = fonts, notes, changed, None
        px = fonts.px
        head = tk.Frame(self, bg=BG, padx=px(20), pady=px(14))
        head.pack(fill="x")
        Choice(head, fonts, [(key, t(text)) for key, text in CORNERS], notes.corner, self.pick_corner).pack(side="right")
        label(head, fonts, t("Нотатка поверх гри"), size=20, name=True).pack(anchor="w")
        self.hint = label(head, fonts, "", MUTED, 12, wrap=400)
        self.hint.pack(anchor="w", pady=(px(2), 0))
        self.text = tk.Text(self, height=9, wrap="word", bg=RAISED, fg=FG, insertbackground=FG, relief="flat", bd=0,
                            padx=px(10), pady=px(8), font=fonts.get(14), undo=True, selectbackground=GOLD,
                            selectforeground=INK, highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD)
        self.text.insert("1.0", notes.text)
        self.text.edit_modified(False)
        self.text.pack(fill="x", padx=px(20))
        self.text.bind("<<Modified>>", self.typed)

        label(self, fonts, t("Тексти для копіювання"), GOLD, 14, bold=True).pack(
            anchor="w", padx=px(20), pady=(px(16), px(2)))
        label(self, fonts, t("Наприклад, вирази для пошуку у сховищі чи в торговця: скопіюй і встав у грі через Ctrl+V"),
              MUTED, 12).pack(anchor="w", padx=px(20))
        line = tk.Frame(self, bg=BG, padx=px(20), pady=px(8))
        line.pack(fill="x")
        self.name, self.value = tk.StringVar(self), tk.StringVar(self)
        for variable, width, title in ((self.name, 16, t("Назва")), (self.value, 40, t("Текст"))):
            label(line, fonts, title, MUTED, 12).pack(side="left", padx=(0, px(6)))
            entry = field(line, fonts, variable, width)
            entry.pack(side="left", padx=(0, px(12)), ipady=px(4))
            entry.bind("<Return>", lambda _: self.add())
        Button(line, fonts, t("Додати"), self.add).pack(side="left")
        self.area = ScrollArea(self, fonts)
        self.area.pack(fill="both", expand=True, padx=(px(20), px(6)))
        self.render()

    def set_key(self, key):
        self.hint.configure(text=t("{key} у грі показує і ховає її. Кліки проходять крізь текст.", key=key))

    def typed(self, _):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if self.timer:
            self.after_cancel(self.timer)
        self.timer = self.after(SAVE_MS, self.store)

    def store(self):
        self.timer = None
        self.notes.text = self.text.get("1.0", "end-1c")
        self.notes.save()
        self.changed()

    def pick_corner(self, corner):
        self.notes.corner = corner
        self.notes.save()
        self.changed()

    def add(self):
        name, value = self.name.get().strip(), self.value.get().strip()
        if value:
            self.notes.snippets.append({"name": name or value[:20], "text": value})
            self.notes.save()
            self.name.set("")
            self.value.set("")
            self.render()

    def copy(self, button, value):
        self.clipboard_clear()
        self.clipboard_append(value)
        button.configure(text=t("Скопійовано"))
        self.after(1500, lambda: button.winfo_exists() and button.configure(text=t("Копіювати")))

    def remove(self, index):
        del self.notes.snippets[index]
        self.notes.save()
        self.render()

    def render(self):
        px = self.fonts.px
        for child in self.area.body.winfo_children():
            child.destroy()
        for index, snippet in enumerate(self.notes.snippets):
            row = tk.Frame(self.area.body, bg=BG)
            row.pack(fill="x", padx=(0, px(8)), pady=px(3))
            Button(row, self.fonts, t("Видалити"), lambda index=index: self.remove(index), "quiet").pack(side="right")
            button = Button(row, self.fonts, t("Копіювати"), None)
            button.command = lambda button=button, value=snippet["text"]: self.copy(button, value)
            button.pack(side="right", padx=px(6))
            label(row, self.fonts, snippet["name"], FG, 14).pack(anchor="w")
            label(row, self.fonts, snippet["text"], MUTED, 12, wrap=560).pack(anchor="w")
