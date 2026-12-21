"""Shared look: colours, fonts and the few widgets that Windows would otherwise draw in light grey."""
import ctypes as C
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from i18n import t

BG, PANEL, RAISED, LINE = "#100e0c", "#1a1714", "#2a251f", "#3d352b"
FG, MUTED, FAINT = "#ece4d6", "#a89c8a", "#857a6b"
GOLD, GOLD_HOVER, INK = "#d3ae62", "#e6c47d", "#17120a"
GOOD, BAD, WARN = "#86cf6e", "#ef7361", "#eeb04e"
TONES = {"better": GOOD, "worse": BAD, "mixed": WARN, "same": MUTED}
TINTS = {"better": "#1a2516", "worse": "#2d1815", "mixed": "#2c2213", "same": "#1e1b17"}
RARITY = {"NORMAL": FG, "MAGIC": "#9a9aff", "RARE": "#f5ec7a", "UNIQUE": "#dd8243", "RELIC": "#8fd0a0"}
TEXT_FONT, NAME_FONT = "Segoe UI", "Palatino Linotype"  # Both ship with Windows and have Cyrillic.


def change_color(value):
    return GOOD if value >= 0.5 else BAD if value <= -0.5 else MUTED


def short_verdict(label):
    return label.capitalize()


def age_text(seconds):
    minutes = int(seconds // 60)
    if minutes < 1:
        return t("щойно")
    if minutes < 120:
        return t("{count} хв тому", count=minutes)
    return t("{count} год тому", count=minutes // 60) if minutes < 2880 else t("{days} дн. тому", days=minutes // 1440)


def split_name(item):
    """"Golem Nail, Coral Ring" -> ("Golem Nail", "Coral Ring")."""
    name, _, base = item.rpartition(", ")
    return (name, base) if name else (item, "")


class Fonts:
    """Pixel-sized fonts for one scale, so text and drawn shapes grow together."""

    def __init__(self, root, scale):
        self.root, self.scale, self.cache = root, scale, {}

    def px(self, value):
        return round(value * self.scale)

    def get(self, size, bold=False, name=False):
        key = (size, bold, name)
        if key not in self.cache:
            self.cache[key] = tkfont.Font(self.root, family=NAME_FONT if name else TEXT_FONT, size=-self.px(size),
                                          weight="bold" if bold else "normal")
        return self.cache[key]


def screen_scale(root):
    return root.winfo_fpixels("1i") / 96


def fit(font, text, width):
    """Text cut with an ellipsis to fit the width."""
    if font.measure(text) <= width:
        return text
    while text and font.measure(text + "…") > width:
        text = text[:-1]
    return text.rstrip(" ,·") + "…"


def dark_title_bar(window):
    """Windows 11 draws the caption in our colours; older versions ignore the calls."""
    window.update_idletasks()
    hwnd = C.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
    for attribute, value in ((20, 1), (35, 0x0C0E10), (36, 0xD6E4EC), (34, 0x2B353D)):
        data = C.c_int(value)
        C.windll.dwmapi.DwmSetWindowAttribute(C.c_void_p(hwnd), attribute, C.byref(data), C.sizeof(data))


def cyrillic_shortcut(event):
    """Tk knows Ctrl+V and the like only by their Latin letters; other layouts are told by the key itself."""
    action = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>", 65: "<<SelectAll>>", 90: "<<Undo>>"}.get(event.keycode)
    if action and event.keysym.lower() not in tuple("vcxaz") and hasattr(event.widget, "event_generate"):
        event.widget.event_generate(action)


def install_styles(root, fonts):
    root.bind_all("<Control-KeyPress>", cyrillic_shortcut)
    style = ttk.Style(root)
    style.theme_use("clam")
    px = fonts.px
    style.layout("Slim.Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("Slim.Vertical.TScrollbar", troughcolor=BG, background=LINE, bordercolor=BG, lightcolor=LINE,
                    darkcolor=LINE, borderwidth=0, relief="flat", width=px(10), gripcount=0)
    style.map("Slim.Vertical.TScrollbar", background=[("disabled", BG), ("active", FAINT)],
              lightcolor=[("disabled", BG), ("active", FAINT)], darkcolor=[("disabled", BG), ("active", FAINT)])
    style.configure("Dark.Treeview", background=BG, fieldbackground=BG, foreground=FG, rowheight=px(30),
                    borderwidth=0, relief="flat", font=fonts.get(13))
    style.layout("Dark.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [
        ("Treeitem.text", {"side": "left", "sticky": ""})]})])  # No space for an expand arrow.
    style.configure("Dark.Treeview.Item", padding=(px(4), 0, 0, 0))
    style.layout("Dark.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.configure("Dark.Treeview.Heading", background=BG, foreground=MUTED, relief="flat", borderwidth=0,
                    bordercolor=BG, lightcolor=BG, darkcolor=BG, font=fonts.get(12), padding=(px(4), px(6)))
    style.map("Dark.Treeview.Heading", background=[("active", BG)])
    style.map("Dark.Treeview", background=[("selected", RAISED)], foreground=[("selected", FG)])
    style.configure("Dark.TCombobox", fieldbackground=RAISED, background=RAISED, foreground=FG, arrowcolor=MUTED,
                    bordercolor=LINE, lightcolor=RAISED, darkcolor=RAISED, insertcolor=FG, arrowsize=px(13),
                    padding=(px(8), px(5)), selectbackground=RAISED, selectforeground=FG)
    style.map("Dark.TCombobox", fieldbackground=[("readonly", RAISED)], foreground=[("readonly", FG)],
              bordercolor=[("focus", GOLD)], arrowcolor=[("active", FG)], background=[("active", RAISED)])
    for option, value in (("background", RAISED), ("foreground", FG), ("selectBackground", GOLD),
                          ("selectForeground", INK), ("font", fonts.get(13)), ("borderWidth", 0)):
        root.option_add(f"*TCombobox*Listbox.{option}", value)


def label(parent, fonts, text="", color=FG, size=13, bold=False, name=False, wrap=0, **options):
    return tk.Label(parent, text=text, fg=color, bg=parent["bg"], anchor="w", justify="left", bd=0, padx=0, pady=0,
                    font=fonts.get(size, bold, name), wraplength=fonts.px(wrap), **options)


def field(parent, fonts, variable, width, **options):
    return tk.Entry(parent, textvariable=variable, width=width, bg=RAISED, fg=FG, relief="flat", bd=0,
                    insertbackground=FG, selectbackground=GOLD, selectforeground=INK, font=fonts.get(13),
                    highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD, **options)


class Button(tk.Label):
    """Flat button with hover, keyboard focus and a disabled state."""

    LOOKS = {"main": (GOLD, INK, GOLD_HOVER), "plain": (RAISED, FG, LINE), "quiet": (None, MUTED, RAISED)}

    def __init__(self, parent, fonts, text, command, look="plain", **options):
        back, ink, hover = self.LOOKS[look]
        self.back, self.ink, self.over = back or parent["bg"], ink, hover
        self.command, self.enabled = command, True
        options = {"padx": fonts.px(12), "pady": fonts.px(5), **options}
        super().__init__(parent, text=text, bg=self.back, fg=ink, cursor="hand2", takefocus=1, bd=0,
                         font=fonts.get(13), highlightthickness=1,
                         highlightbackground=self.back, highlightcolor=FG, **options)
        self.bind("<Enter>", lambda _: self.enabled and self.configure(bg=self.over))
        self.bind("<Leave>", lambda _: self.enabled and self.configure(bg=self.back))
        self.bind("<ButtonRelease-1>", self.released)
        for key in ("<Return>", "<space>"):
            self.bind(key, lambda _: self.press())

    def released(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.press()

    def press(self):
        if self.enabled:
            self.command()

    def enable(self, on):
        self.enabled = bool(on)
        self.configure(bg=self.back, fg=self.ink if on else "#6b6256", cursor="hand2" if on else "arrow",
                       takefocus=int(self.enabled))


class Check(Button):
    """A square check box."""

    def __init__(self, parent, fonts, on, command):
        super().__init__(parent, fonts, "", self.flip, width=2, padx=fonts.px(2), pady=fonts.px(1))
        self.on, self.changed = on, command
        self.draw()

    def draw(self):
        self.back, self.ink, self.over = (GOLD, INK, GOLD_HOVER) if self.on else (RAISED, FG, LINE)
        self.configure(text="✓" if self.on else "", bg=self.back, fg=self.ink,
                       highlightbackground=GOLD if self.on else FAINT)

    def flip(self):
        self.on = not self.on
        self.draw()
        self.changed(self.on)


class Choice(tk.Frame):
    """A row of options with one selected."""

    def __init__(self, parent, fonts, options, value, command):
        super().__init__(parent, bg=LINE, padx=1, pady=1)
        self.command, self.buttons = command, {}
        for index, (key, text) in enumerate(options):
            button = Button(self, fonts, text, lambda key=key: self.pick(key), padx=fonts.px(14))
            button.pack(side="left", padx=(1 if index else 0, 0))
            self.buttons[key] = button
        self.show(value)

    def show(self, value):
        self.value = value
        for key, button in self.buttons.items():
            button.back, button.ink = (GOLD, INK) if key == value else (PANEL, FG)
            button.over = GOLD_HOVER if key == value else RAISED
            button.configure(bg=button.back, fg=button.ink, highlightbackground=button.back)

    def pick(self, key):
        if key != self.value:
            self.show(key)
            self.command(key)


class ScrollArea(tk.Frame):
    """A frame whose `body` scrolls; the bar is hidden while everything fits."""

    def __init__(self, parent, fonts):
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0, yscrollincrement=fonts.px(20))
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Slim.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.bar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=BG)
        self.window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window, width=e.width))

    def wheel(self, event):
        if self.body.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(-event.delta // 40, "units")

    def to_top(self):
        self.canvas.yview_moveto(0)
