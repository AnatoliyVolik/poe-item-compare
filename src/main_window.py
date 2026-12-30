"""The main window with all tabs."""
import tkinter as tk
from tkinter import ttk

from atlas_guide import AtlasGuide
from build_panel import BuildPanel
from card_view import CardView
from games import GAMES, slot_label
from farm import FarmLog
from farm_panel import FarmPanel
from gear_panel import GearPanel
from i18n import LANGUAGES, t
from map_panel import MapPanel
from maps import MapRules
from notes import Notes, NotesPanel
from price_panel import PricePanel
from settings import KEYS
from strategies import Strategies
from strategy_panel import StrategyPanel
from trade_panel import TradePanel
from upgrade_panel import UpgradePanel
from theme import (BG, FG, GOLD, LINE, MUTED, PANEL, WARN, Button, Choice, Fonts, ScrollArea, dark_title_bar, install_styles,
                   label, screen_scale)

WIDTH, HEIGHT = 860, 800
TABS = (("gear", "Спорядження"), ("upgrades", "Апгрейди"), ("trade", "Оцінка"), ("prices", "Ціни"), ("maps", "Мапи"),
        ("farm", "Фарм"), ("strategies", "Стратегії"), ("builds", "Білди"), ("notes", "Нотатки"), ("settings", "Налаштування"))
KEY_HINTS = (("compare", "порівняти"), ("details", "детально"), ("equip", "вдягнути"), ("prices", "ціни"),
             ("trade", "оцінити річ"), ("craft", "крафт"), ("farm", "у фарм"), ("notes", "нотатка"), ("bag", "сумка"), ("atlas", "підсвітити"))
KEY_TEXTS = (("compare", "Порівняти річ", "Краще чи гірше; на мапі: чим вона небезпечна"),
             ("details", "Показати детально", "Усі показники, що зміняться"),
             ("equip", "Вдягнути", "Додає річ у «Спорядження»"),
             ("prices", "Ціни на екрані", "Підписує нагороди й виділяє найдорожчу"),
             ("trade", "Оцінити річ", "Ціна предмета або пошук схожих на торговому сайті"),
             ("craft", "Що скрафтити", "Які властивості дадуть цій речі найбільше"),
             ("farm", "Додати у фарм", "Рахує здобич і прибуток за годину"),
             ("bag", "Порахувати сумку", "Знімок відкритого інвентарю: що знайдено і скільки коштує"),
             ("atlas", "Підсвітити вибір", "Вузли стратегії на дереві атласу або варіант гайда у вікні «Select One»"),
             ("notes", "Показати нотатку", "Твій текст поверх гри; ще раз: сховати"))


def sample():
    """The card shown in the settings."""
    return {
        "title": "Storm Mark, Sapphire Ring", "rarity": "RARE", "tone": "better", "note": t("Так виглядатиме картка в грі"),
        "rows": [{"slot": slot_label("Ring 1"), "replaces": "Golem Nail, Coral Ring", "verdict": "better",
                  "label": t("КРАЩЕ"), "dps": 12.4, "ehp": -0.2, "warnings": [], "best": True, "set": 0}],
    }


class SettingsPanel(tk.Frame):
    def __init__(self, parent, fonts, settings, changed, game, tell):
        super().__init__(parent, bg=BG)
        self.fonts, self.settings, self.changed = fonts, settings, changed
        px = fonts.px
        self.area = ScrollArea(self, fonts)
        self.area.pack(fill="both", expand=True, padx=(px(20), px(6)))
        body = self.area.body

        self.section(body, t("Клавіші"))
        grid = tk.Frame(body, bg=BG)
        grid.pack(anchor="w")
        self.choosers = {}
        for row, (action, title, text) in enumerate(KEY_TEXTS):
            chooser = ttk.Combobox(grid, values=KEYS, state="readonly", width=5, height=11, style="Dark.TCombobox",
                                   font=fonts.get(13))
            chooser.grid(row=row, column=0, pady=px(4))
            chooser.bind("<<ComboboxSelected>>", lambda _, action=action: self.pick_key(action))
            self.choosers[action] = chooser
            label(grid, fonts, t(title), size=14).grid(row=row, column=1, sticky="w", padx=(px(14), px(20)))
            label(grid, fonts, t(text), MUTED).grid(row=row, column=2, sticky="w")
        self.busy = label(body, fonts, "", WARN, 13, wrap=680)
        self.busy.pack(anchor="w")

        self.choice(body, "Мова / Language", "language", LANGUAGES)
        self.choice(body, "Що для тебе важливіше", "profile",
                    (("balanced", "Порівну"), ("dps", "Шкода"), ("defence", "Виживання")),
                    "Визначає, який слот показати першим")
        self.choice(body, "Скільки тримати картку", "seconds", ((8, "8 с"), (12, "12 с"), (20, "20 с")),
                    "Картка сховається раніше, якщо відвести курсор")
        self.choice(body, "Розмір картки", "scale", ((90, "90%"), (100, "100%"), (120, "120%"), (140, "140%")))
        self.preview = tk.Canvas(body, bg=BG, highlightthickness=0, bd=0)
        self.preview.pack(anchor="w", pady=(px(12), px(20)))
        self.view = CardView(self.preview, 1)
        if tell:
            self.program(body, game, tell)
        self.refresh()

    def program(self, body, game, tell):
        """What only the launcher can do."""
        px = self.fonts.px
        self.section(body, t("Гра"))
        Choice(body, self.fonts, [(key, item.name) for key, item in GAMES.items()], game,
               lambda key: tell(f"GAME {key}")).pack(anchor="w")
        label(body, self.fonts, t("Програма й сама перемикається на гру, у якій ти зараз"), MUTED).pack(anchor="w", pady=(px(5), 0))
        self.section(body, t("Програма"))
        row = tk.Frame(body, bg=BG)
        row.pack(anchor="w", pady=(0, px(20)))
        for text, command in ((t("Перевірити оновлення"), "UPDATE"), (t("Журнал"), "LOG"), (t("Про програму"), "ABOUT")):
            Button(row, self.fonts, text, lambda command=command: tell(command)).pack(side="left", padx=(0, px(8)))

    def section(self, parent, title):
        px = self.fonts.px
        label(parent, self.fonts, title, GOLD, 14, bold=True).pack(anchor="w", pady=(px(18), px(6)))

    def choice(self, parent, title, name, options, text=""):
        self.section(parent, t(title))
        Choice(parent, self.fonts, [(key, t(option)) for key, option in options], getattr(self.settings, name),
               lambda value: self.pick(name, value)).pack(anchor="w")
        if text:
            label(parent, self.fonts, t(text), MUTED).pack(anchor="w", pady=(self.fonts.px(5), 0))

    def pick(self, name, value):
        setattr(self.settings, name, value)
        self.refresh()
        self.changed()

    def pick_key(self, action):
        self.settings.set_key(action, self.choosers[action].get())
        self.choosers[action].selection_clear()
        self.show_busy([])
        self.refresh()
        self.changed()

    def refresh(self):
        for action, chooser in self.choosers.items():
            chooser.set(self.settings.keys[action])
        self.view.set_scale(screen_scale(self) * self.settings.scale / 100)
        self.view.draw(sample())

    def ask_restart(self):
        self.busy.configure(text=t("Нова мова з'явиться після перезапуску програми."))

    def show_busy(self, keys):
        self.busy.configure(text=t("{keys}: клавішу вже зайняла інша програма. Вибери іншу.", keys=", ".join(keys)) if keys else "")


class MainWindow:
    def __init__(self, root, title, settings, send, open_pob=None, changed=lambda: None, game="poe1", map_rules=None, notes=None, farm=None, note_changed=lambda: None,
                 strategies_path=None, close=None, tell=None, build_files=None, atlas_guide=None):
        self.settings, self.changed = settings, changed
        self.fonts = Fonts(root, screen_scale(root))
        px = self.fonts.px
        install_styles(root, self.fonts)
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.title(title)
        self.win.configure(bg=BG)
        self.win.minsize(px(790), px(440))
        self.close = close or self.win.withdraw
        self.over_game = False  # Opened with a key in the game: stays above it until minimized.
        self.win.protocol("WM_DELETE_WINDOW", self.close_pressed)
        self.win.bind("<Escape>", lambda _: self.win.iconify())
        self.win.bind("<Map>", self.shown)
        self.win.bind("<Unmap>", self.minimized)
        self.win.bind("<MouseWheel>", self.wheel)

        bar = tk.Frame(self.win, bg=PANEL, padx=px(8))
        bar.pack(fill="x")
        self.tabs = {}
        for key, text in TABS:
            if key == "builds" and game != "poe2":
                continue  # Only PoE 2 has a Build Planner.
            holder = tk.Frame(bar, bg=PANEL)
            holder.pack(side="left")
            tab = tk.Label(holder, text=t(text), bg=PANEL, font=self.fonts.get(14), padx=px(12), pady=px(9),
                           cursor="hand2", takefocus=1, bd=0, highlightthickness=1, highlightbackground=PANEL,
                           highlightcolor=FG)
            tab.pack()
            line = tk.Frame(holder, height=max(2, px(2)), bg=PANEL)
            line.pack(fill="x", padx=px(12))
            for event in ("<Button-1>", "<Return>", "<space>"):
                tab.bind(event, lambda _, key=key: self.select(key))
            self.tabs[key] = (tab, line)
        tk.Frame(self.win, bg=LINE, height=1).pack(fill="x")

        self.hints = tk.Frame(self.win, bg=PANEL, padx=px(20), pady=px(8))
        self.hints.pack(side="bottom", fill="x")
        self.notices = {}
        self.notice = label(self.win, self.fonts, "", WARN, 13, wrap=740)
        holder = tk.Frame(self.win, bg=BG)
        holder.pack(fill="both", expand=True)
        self.gear = GearPanel(holder, self.fonts, send, open_pob)
        self.upgrades = UpgradePanel(holder, self.fonts, send, game)
        self.prices = PricePanel(holder, self.fonts)
        self.trade = TradePanel(holder, self.fonts)
        self.maps = MapPanel(holder, self.fonts, map_rules or MapRules(GAMES[game].user_dir / "maps.json"))
        farm = farm or FarmLog(GAMES[game].user_dir / "farm.json")
        self.farm = FarmPanel(holder, self.fonts, farm, game)
        store = Strategies(strategies_path or GAMES[game].user_dir / "strategies.json", game)

        def titles_changed():
            self.farm.set_strategies([item["title"] for item in store.items])

        self.strategies = StrategyPanel(holder, self.fonts, store, farm, self.farm_strategy, titles_changed,
                                        guide=atlas_guide or AtlasGuide(GAMES[game].user_dir / "atlas_guide.json", game))
        titles_changed()
        self.notes = NotesPanel(holder, self.fonts, notes or Notes(GAMES[game].user_dir / "notes.json"), note_changed)
        self.options = SettingsPanel(holder, self.fonts, settings, self.settings_changed, game, tell)
        self.pages = {"gear": self.gear, "upgrades": self.upgrades, "prices": self.prices, "trade": self.trade, "maps": self.maps, "farm": self.farm,
                      "strategies": self.strategies, "notes": self.notes,
                      "settings": self.options}
        self.builds = BuildPanel(holder, self.fonts, build_files) if game == "poe2" else None
        if self.builds:
            self.pages["builds"] = self.builds
        self.show_hints()
        self.select("gear")
        self.placed = False

    def settings_changed(self):
        self.show_hints()
        self.changed()

    def show_hints(self):
        px = self.fonts.px
        for child in self.hints.winfo_children():
            child.destroy()
        label(self.hints, self.fonts, t("У грі:"), MUTED, 12).pack(side="left", padx=(0, px(10)))
        self.trade.set_key(self.settings.keys["trade"])
        self.maps.set_key(self.settings.keys["compare"])
        self.farm.set_key(self.settings.keys["farm"], self.settings.keys["bag"])
        self.notes.set_key(self.settings.keys["notes"])
        self.strategies.set_key(self.settings.keys["atlas"])
        if self.builds:
            self.builds.set_key(self.settings.keys["atlas"])
        for action, text in KEY_HINTS:
            label(self.hints, self.fonts, self.settings.keys[action], GOLD, 12, bold=True).pack(side="left")
            label(self.hints, self.fonts, t(text), FG, 12).pack(side="left", padx=(px(5), px(10)))

    def wheel(self, event):
        # Lists of open drop-downs send their wheel events here too, with a path instead of a widget.
        area = getattr(self.pages[self.current], "area", None)
        if area and not isinstance(event.widget, (str, tk.Text)):
            area.wheel(event)

    def select(self, name):
        name = name if name in self.pages else "gear"
        self.current = name
        for key, (tab, line) in self.tabs.items():
            tab.configure(fg=FG if key == name else MUTED)
            line.configure(bg=GOLD if key == name else PANEL)
        for page in self.pages.values():
            page.pack_forget()
        self.pages[name].pack(fill="both", expand=True)
        if name in ("upgrades", "maps", "strategies", "builds"):
            self.pages[name].opened_tab()

    def set_book(self, book):
        self.farm.set_book(book)
        self.strategies.set_book(book)

    def farm_strategy(self, title):
        if not self.farm.choose(title):
            return False
        self.select("farm")
        return True

    def notify(self, topic, text):
        """A warning above the key hints, on every tab; an empty text removes the one on that topic."""
        self.notices[topic] = text
        text = "\n".join(filter(None, self.notices.values()))
        self.notice.configure(text=text)
        if text:
            self.notice.pack(side="bottom", fill="x", padx=self.fonts.px(20), pady=self.fonts.px(8), after=self.hints)
        else:
            self.notice.pack_forget()

    def close_pressed(self):
        # Closing a window that came up during the game must not switch the keys off.
        if self.over_game:
            self.win.iconify()
        else:
            self.close()

    def shown(self, event):
        if event.widget is self.win:
            self.win.attributes("-topmost", self.over_game)

    def minimized(self, event):
        if event.widget is self.win:
            self.over_game = False

    def minimize(self):
        self.place()
        self.win.iconify()

    def place(self):
        if not self.placed:
            px, screen = self.fonts.px, (self.win.winfo_screenwidth(), self.win.winfo_screenheight())
            width, height = px(WIDTH), min(px(HEIGHT), screen[1] - px(110))
            self.win.geometry(f"{width}x{height}+{max(0, screen[0] - width - px(40))}+{px(40)}")
            dark_title_bar(self.win)
            self.placed = True

    def present(self, name, over_game=False):
        self.select(name)
        self.place()
        self.over_game = over_game
        self.win.attributes("-topmost", over_game)
        self.win.deiconify()
        self.win.lift()
        if name == "prices":
            self.prices.entry.focus_set()
