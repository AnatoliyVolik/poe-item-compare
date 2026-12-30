"""The "Білди" tab: puts build guides into the game's own Build Planner."""
import os
import pathlib
import queue
import threading
import tkinter as tk
from tkinter import filedialog

from build_export import export
from build_files import BuildFiles, NotABuild, parse_build, pob_xml, read_source, read_text
from games import newest_build
from i18n import t
from passive_tree import POINTS
from theme import BG, FG, GOLD, MUTED, PANEL, WARN, Button, Choice, ScrollArea, label

STEPS = ("У гайді на Mobalytics чи Maxroll скачай Build File або скопіюй код Path of Building.",
         "Додай його сюди кнопкою вище.",
         "У грі відкрий дерево пасивок, натисни Build Planner угорі ліворуч і вибери білд. Гра сама підсвітить шлях.")
PROBLEMS = {"empty": "У буфері обміну нічого немає. Спершу скопіюй код білда.",
            "link": "Це посилання. Відкрий його, скопіюй сам код Path of Building і встав ще раз.",
            "poe1": "Це білд для PoE 1, а планувальник є тільки в PoE 2.",
            "old": "Цей білд зроблено для дерева зі старого патча. Пошукай свіжий гайд.",
            "unknown": "Тут немає білда. Підходить файл .build, .zip із такими файлами або код Path of Building."}


def point_note(number):
    return t("Сходження: очко {number}", number=number)


class BuildPanel(tk.Frame):
    def __init__(self, parent, fonts, files=None, convert=export):
        super().__init__(parent, bg=BG)
        self.fonts, self.files, self.convert = fonts, files or BuildFiles(), convert
        self.made, self.waiting = queue.Queue(), 0
        self.asked, self.draft, self.key = None, None, "F11"
        px = fonts.px
        head = tk.Frame(self, bg=BG, padx=px(20), pady=px(14))
        head.pack(fill="x")
        label(head, fonts, t("Білд у дереві гри"), size=20, name=True).pack(anchor="w")
        line = tk.Frame(head, bg=BG)
        line.pack(anchor="w", pady=(px(10), 0))
        for text, command, look in ((t("Додати файл"), self.add_file, "main"), (t("Вставити код"), self.paste, "plain"),
                                    (t("Мій білд із PoB"), self.take_own, "plain"), (t("Відкрити папку"), self.open_folder, "quiet")):
            Button(line, fonts, text, command, look).pack(side="left", padx=(0, px(8)))
        self.message = label(head, fonts, "", MUTED, 13, wrap=740)
        self.message.pack(anchor="w", pady=(px(10), 0))
        self.area = ScrollArea(self, fonts)
        self.area.pack(fill="both", expand=True, padx=(px(20), px(6)))
        self.body = self.area.body

    def set_key(self, key):
        self.key = key

    def opened_tab(self):
        self.render()

    def tell(self, text, color=MUTED):
        self.message.configure(text=text, fg=color)

    def add_file(self):
        downloads = pathlib.Path.home() / "Downloads"
        paths = filedialog.askopenfilenames(
            parent=self, title=t("Вибери файл білда"), initialdir=downloads if downloads.is_dir() else None,
            filetypes=[(t("Файли білдів"), "*.build *.zip *.xml *.txt"), (t("Усі файли"), "*.*")])
        for path in paths:
            self.take(lambda path=path: read_source(path), pathlib.Path(path).stem)

    def paste(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            text = ""
        self.take(lambda: read_text(text), t("Білд із гайда"))

    def take_own(self):
        path = newest_build("poe2")
        if path is None:
            self.tell(t("Спершу збережи білд у PoB"), WARN)
        else:
            self.take(lambda: ([], pob_xml(path.read_text(encoding="utf-8"))), path.stem)

    def take(self, read, name):
        try:
            found, xml = read()
        except NotABuild as problem:
            self.tell(t(PROBLEMS[str(problem)]), WARN)
        except Exception as error:  # Any file may be chosen: a broken archive must not stop the program.
            print(f"build not read: {error}", flush=True)
            self.tell(t(PROBLEMS["unknown"]), WARN)
        else:
            if xml:
                self.start(xml, name)
            else:
                self.store(found)

    def start(self, xml, name):
        """Path of Building needs a few seconds, so the window must not wait for it."""
        self.tell(t("Готую файли…"))
        self.waiting += 1
        threading.Thread(target=lambda: self.made.put(self.convert(xml, name)), daemon=True).start()
        if self.waiting == 1:
            self.after(100, self.poll)

    def poll(self):
        while not self.made.empty():
            self.waiting -= 1
            self.store(self.made.get_nowait())
        if self.waiting:
            self.after(100, self.poll)

    def store(self, found):
        """Saves ready files; an empty list means that Path of Building could not read the build."""
        if not found:
            self.tell(t("Path of Building не зміг прочитати цей білд."), WARN)
            return
        try:
            for name, data in found:
                self.files.save(name, data)
            kept = self.files.keep_choices([parse_build(data)["name"] for _, data in found], point_note)
            self.files.add_ascents(point_note)
        except OSError as error:
            self.tell(t("Не вдалося записати файл: {error}", error=error), WARN)
        else:
            self.tell(t("Додано білдів: {count}. У грі відкрий дерево пасивок і вибери білд у Build Planner.", count=len(found))
                      + (" " + t("Твоє сходження лишилося: {name}.", name=", ".join(kept)) if kept else ""), GOLD)
        self.draft = None
        self.render()

    def open_folder(self):
        try:
            self.files.folder.mkdir(parents=True, exist_ok=True)
            os.startfile(self.files.folder)
        except OSError as error:
            self.tell(t("Не вдалося відкрити папку: {error}", error=error), WARN)

    def remove(self, item, button):
        """The first press asks, the second one moves the file to the recycle bin."""
        if self.asked != item["path"]:
            self.asked = item["path"]
            button.configure(text=t("Точно прибрати?"))
            self.after(4000, lambda: self.calm(item, button))
            return
        self.asked = None
        try:
            self.files.remove(item["path"])
            self.tell(t("Файл перенесено в кошик."))
        except OSError as error:
            self.tell(t("Не вдалося прибрати файл: {error}", error=error), WARN)
        self.render()

    def repair(self):
        added = dropped = 0
        try:
            for item in self.files.list():
                if item["cut"] or item["gone"]:
                    more, less = self.files.repair(item["path"], t("Додано, щоб з'єднати шлях"))
                    added, dropped = added + more, dropped + less
        except OSError as error:
            self.tell(t("Не вдалося записати файл: {error}", error=error), WARN)
        else:
            self.tell(t("Шлях виправлено. Додано нод: {added}, прибрано: {dropped}. Старі файли в кошику.", added=added, dropped=dropped), GOLD)
        self.render()

    def fill_ascents(self):
        try:
            count = self.files.add_ascents(point_note)
        except OSError as error:
            self.tell(t("Не вдалося записати файл: {error}", error=error), WARN)
        else:
            self.tell(t("Сходження додано в білдів: {count}. Старі файли в кошику.", count=count), GOLD)
        self.render()

    def change(self, action, *args):
        """Writes a choice of the player into the files of the game."""
        try:
            action(*args)
        except OSError as error:
            self.tell(t("Не вдалося записати файл: {error}", error=error), WARN)
        else:
            self.draft = None
            self.tell(t("Записано у файли білда. Якщо в грі нічого не змінилося, вибери білд у Build Planner ще раз."), GOLD)
        self.render()

    def edit(self, guide, ascendancy, order=None):
        """Opens the choice of nodes; an order known from another guide saves the work."""
        if order is None:
            known = [other["order"] for other in self.files.ascents(self.files.list()) if other["id"] == ascendancy]
            order = known[0] if known else []
        self.draft = {"guide": guide, "id": ascendancy, "order": list(order)}
        self.render()

    def toggle(self, node):
        tree, order = self.files.tree, self.draft["order"]
        new = tree.climb_without(order, node) if node in order else tree.climb_to(order, node)
        if len(new) > POINTS:
            self.tell(t("Очок сходження лише {count}. Спершу прибери щось.", count=POINTS), WARN)
            return
        self.draft["order"] = new
        self.tell("")
        self.render()

    def show_guide(self, guide):
        """The ascendancy of one guide: which one, its nodes in order, the options to pick."""
        px, tree, ascent, name = self.fonts.px, self.files.tree, guide["ascent"], guide["guide"]
        draft = self.draft if self.draft and self.draft["guide"] == name else None
        box = tk.Frame(self.body, bg=PANEL, padx=px(12), pady=px(10))
        box.pack(fill="x", padx=(0, px(8)), pady=(0, px(10)))
        chosen = draft["id"] if draft else ascent["id"] if ascent else None
        title = t("Сходження: {name}", name=tree.ascendancies[chosen]) if chosen else t("Сходження: не вибрано")
        label(box, self.fonts, title, GOLD, 17, name=True, wrap=700).pack(anchor="w")
        label(box, self.fonts, name + (" · " + t("твій вибір") if guide["own"] else ""), MUTED, 12, wrap=700).pack(anchor="w")
        if not chosen and len(guide["named"]) > 1:
            names = " → ".join(tree.ascendancies[key] for key in guide["named"])
            label(box, self.fonts, t("У гайді різні сходження на різних етапах: {names}. Вибери своє, і воно буде в усіх етапах.", names=names),
                  WARN, 12, wrap=700).pack(anchor="w", pady=(px(4), 0))
        Choice(box, self.fonts, [(key, tree.ascendancies[key]) for key in guide["offered"]], chosen,
               lambda key: self.edit(name, key)).pack(anchor="w", pady=(px(8), 0))
        if draft:
            self.show_nodes(box, draft)
        elif ascent:
            self.show_order(box, ascent, guide)

    def show_nodes(self, box, draft):
        """Every big node of the ascendancy as a button; the way to it is added by itself."""
        px, tree, order = self.fonts.px, self.files.tree, draft["order"]
        label(box, self.fonts, t("Натискай великі вузли в тому порядку, у якому їх братимеш. Очок: {count} із {all}.", count=len(order), all=POINTS),
              FG, 13, wrap=700).pack(anchor="w", pady=(px(10), px(4)))
        nodes = sorted((node for node, home in tree.home.items() if home == draft["id"] and tree.about[node][1]),
                       key=lambda node: (order.index(node) if node in order else POINTS, tree.about[node][0]))
        for node in nodes:
            title, _, text = tree.about[node]
            text = text or " / ".join(tree.options.get(node, ()))
            taken = node in order
            line = tk.Frame(box, bg=PANEL)
            line.pack(anchor="w", pady=(px(4), 0))
            Button(line, self.fonts, f"{order.index(node) + 1} · {title}" if taken else title, lambda node=node: self.toggle(node),
                   "main" if taken else "plain").pack(anchor="w")
            if text:
                label(line, self.fonts, text, MUTED, 12, wrap=700).pack(anchor="w")
        line = tk.Frame(box, bg=PANEL)
        line.pack(anchor="w", pady=(px(12), 0))
        save = Button(line, self.fonts, t("Зберегти в усі етапи"),
                      lambda: self.change(self.files.choose, draft["guide"], draft["id"], draft["order"], point_note), "main")
        save.enable(order)
        save.pack(side="left")
        Button(line, self.fonts, t("Скасувати"), lambda: (setattr(self, "draft", None), self.render()), "quiet").pack(side="left", padx=(px(8), 0))

    def show_order(self, box, ascent, guide):
        """The nodes in the order they are taken; every trial gives two points."""
        px, tree, name = self.fonts.px, self.files.tree, guide["guide"]
        for number, node in enumerate(ascent["order"], start=1):
            title, notable, text = tree.about[node]
            line = tk.Frame(box, bg=PANEL)
            line.pack(anchor="w", pady=(px(8 if number % 2 else 2), 0))
            label(line, self.fonts, str(number), GOLD, 14, bold=True, width=2).pack(side="left", anchor="n")
            words = tk.Frame(line, bg=PANEL)
            words.pack(side="left", padx=(px(6), 0))
            label(words, self.fonts, title, FG if notable else MUTED, 14 if notable else 12, bold=notable, wrap=660).pack(anchor="w")
            if text:
                label(words, self.fonts, text, MUTED, 12, wrap=660).pack(anchor="w")
            if node in tree.options:
                self.show_options(words, name, node, guide["picks"].get(node))
        if ascent["missing"]:
            names = ", ".join(item["name"].removeprefix(f"{name} - ") for item in ascent["missing"])
            label(box, self.fonts, "⚠ " + t("Автор не вписав сходження в етапи: {names}. Там гра його не підсвітить.", names=names),
                  WARN, 12, wrap=700).pack(anchor="w", pady=(px(8), 0))
        line = tk.Frame(box, bg=PANEL)
        line.pack(anchor="w", pady=(px(12), 0))
        if ascent["missing"]:
            Button(line, self.fonts, t("Додати в усі етапи"), self.fill_ascents, "main").pack(side="left", padx=(0, px(8)))
        Button(line, self.fonts, t("Змінити вузли"), lambda: self.edit(name, ascent["id"], ascent["order"])).pack(side="left")
        if guide["own"]:
            Button(line, self.fonts, t("Повернути як у гайді"), lambda: self.change(self.files.give_back, name), "quiet").pack(side="left", padx=(px(8), 0))

    def show_options(self, parent, name, node, picked):
        px = self.fonts.px
        for number, text in enumerate(self.files.tree.options[node], start=1):
            look = "main" if number == picked else "plain"
            Button(parent, self.fonts, f"{number} · {text}", lambda number=number: self.change(self.files.pick, name, node, number), look,
                   wraplength=px(620), justify="left").pack(anchor="w", pady=(px(4), 0))
        text = (t("У грі відкрий цей вибір і натисни {key}: програма обведе потрібний рядок.", key=self.key) if picked else
                t("Файл гайда не каже, що тут брати. Вибери варіант, і програма обведе його в грі."))
        label(parent, self.fonts, text, MUTED if picked else WARN, 12, wrap=660).pack(anchor="w", pady=(px(4), 0))

    def calm(self, item, button):
        if self.asked == item["path"]:
            self.asked = None
        if button.winfo_exists():
            button.configure(text=t("Прибрати"))

    def render(self):
        px, builds = self.fonts.px, self.files.list()
        for child in self.body.winfo_children():
            child.destroy()
        for guide in self.files.guides(builds):
            self.show_guide(guide)
        if builds:
            line = tk.Frame(self.body, bg=BG)
            line.pack(fill="x", padx=(0, px(8)), pady=(px(4), px(6)))
            label(line, self.fonts, t("Є в грі"), GOLD, 14, bold=True).pack(side="left")
            if any(item["cut"] or item["gone"] for item in builds):
                Button(line, self.fonts, t("Виправити шлях"), self.repair, "main").pack(side="right")
        for item in builds:
            row = tk.Frame(self.body, bg=PANEL, padx=px(12), pady=px(8))
            row.pack(fill="x", padx=(0, px(8)), pady=(0, px(6)))
            button = Button(row, self.fonts, t("Прибрати"), None, "quiet")
            button.command = lambda item=item, button=button: self.remove(item, button)
            button.pack(side="right")
            label(row, self.fonts, item["name"], FG, 15, name=True, wrap=560).pack(anchor="w")
            facts = [t("пасивок: {count}", count=item["passives"]), t("навичок: {count}", count=item["skills"]), item["author"]]
            label(row, self.fonts, " · ".join(filter(None, facts)), MUTED, 12, wrap=560).pack(anchor="w")
            if item["cut"]:
                label(row, self.fonts, "⚠ " + t("Нод без зв'язку зі шляхом: {count}. Схоже, гайд намальовано на старому дереві.", count=item["cut"]),
                      WARN, 12, wrap=560).pack(anchor="w")
            if item["gone"]:
                label(row, self.fonts, "⚠ " + t("Немає в поточному дереві: {count}. Гайд може бути для старого патча.", count=item["gone"]),
                      WARN, 12, wrap=560).pack(anchor="w")
        label(self.body, self.fonts, t("Як це працює"), GOLD, 14, bold=True).pack(anchor="w", pady=(px(14), 0))
        for number, text in enumerate(STEPS, start=1):
            line = tk.Frame(self.body, bg=BG)
            line.pack(anchor="w", pady=(px(8), 0))
            label(line, self.fonts, str(number), GOLD, 18, name=True, width=2).pack(side="left", anchor="n")
            label(line, self.fonts, t(text), size=13, wrap=690).pack(side="left", padx=(px(6), 0))
        label(self.body, self.fonts, t("Код PoB із кількома деревами стає кількома білдами: перемикай їх у грі, коли ростеш. Де треба вибрати атрибут, гра напише його при наведенні на ноду."),
              MUTED, 12, wrap=720).pack(anchor="w", pady=px(14))
