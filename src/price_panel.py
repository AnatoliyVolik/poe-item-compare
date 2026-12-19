"""Price tags over the game and the window with all prices by farming mechanic."""
import tkinter as tk
from tkinter import ttk

from prices import STALE_SECONDS, category_label, fold

BG, FG, MUTED, WARN, GOOD, LINE = "#15151a", "#f4f4f5", "#a1a1aa", "#fbbf24", "#4ade80", "#2a2a33"
KEY = "#010203"  # drawn as see-through
ALL = "Усі категорії"
MAX_ROWS = 300


def age_text(seconds):
    minutes = int(seconds // 60)
    return f"{minutes} хв тому" if minutes < 120 else f"{minutes // 60} год тому"


def source_note(book):
    note = f"poe.ninja · {book.league} · {age_text(book.age())}"
    return note + " (ціни застарілі)" if book.age() > STALE_SECONDS else note


def tag_place(name, size, area, taken):
    """Where a price tag fits: right of the name, else below, above or left of it."""
    (x, y, w, h), (width, height) = name, size
    middle = y + (h - height) / 2
    places = [(x + w + 9, middle), (x + (w - width) / 2, y + h + 7), (x + (w - width) / 2, y - height - 7),
              (x - width - 9, middle)]

    def free(place):
        inside = 0 <= place[0] and place[0] + width <= area[0] and 0 <= place[1] and place[1] + height <= area[1]
        return inside and not any(place[0] < bx + bw and bx < place[0] + width and place[1] < by + bh
                                  and by < place[1] + height for bx, by, bw, bh in taken)

    return next((place for place in places if free(place)),
                (max(0, min(places[0][0], area[0] - width)), max(0, min(middle, area[1] - height))))


class PriceMarks:
    """Click-through tags next to every priced name; the most valuable one gets a frame."""

    def __init__(self, root, make_click_through):
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)
        self.win.attributes("-topmost", True, "-transparentcolor", KEY)
        self.canvas = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.make_click_through = make_click_through

    def show(self, area, entries, label):
        left, top, width, height = area
        self.canvas.delete("all")
        taken = [entry["box"] for entry in entries]
        for index, entry in enumerate(entries):
            x, y, w, h = entry["box"]
            best = index == 0 and len(entries) > 1
            color = GOOD if best else FG
            if best:
                self.canvas.create_rectangle(x - 6, y - 5, x + w + 6, y + h + 5, outline=GOOD, width=2)
            text = ("★ " if best else "") + label(entry)
            size = -max(13, min(20, int(h)))
            item = self.canvas.create_text(0, 0, text=text, fill=color, anchor="nw", font=("Segoe UI", size, "bold"))
            box = self.canvas.bbox(item)
            place = tag_place((x, y, w, h), (box[2] - box[0] + 10, box[3] - box[1] + 4), (width, height), taken)
            taken.append((*place, box[2] - box[0] + 10, box[3] - box[1] + 4))
            self.canvas.move(item, place[0] + 5 - box[0], place[1] + 2 - box[1])
            box = self.canvas.bbox(item)
            back = self.canvas.create_rectangle(box[0] - 5, box[1] - 2, box[2] + 5, box[3] + 2, fill=BG,
                                                outline=GOOD if best else LINE)
            self.canvas.tag_lower(back, item)
        self.win.geometry(f"{width}x{height}+{left}+{top}")
        self.win.deiconify()
        self.win.update_idletasks()
        self.make_click_through(self.win)

    def hide(self):
        self.win.withdraw()


class PricePanel:
    def __init__(self, root, title):
        self.book, self.categories = None, {}
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.title(title)
        self.win.configure(bg=BG)
        self.win.geometry("640x620")
        self.win.minsize(480, 360)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.win.withdraw)
        style = ttk.Style(self.win)
        style.theme_use("clam")
        style.configure("Price.Treeview", background=BG, fieldbackground=BG, foreground=FG, rowheight=24,
                        borderwidth=0, font=("Segoe UI", 10))
        style.configure("Price.Treeview.Heading", background=LINE, foreground=MUTED, relief="flat",
                        font=("Segoe UI", 9, "bold"))
        style.map("Price.Treeview", background=[("selected", "#3a3a47")], foreground=[("selected", FG)])
        style.configure("Price.TCombobox", fieldbackground=LINE, background=LINE, foreground=FG, arrowcolor=FG)
        style.map("Price.TCombobox", fieldbackground=[("readonly", LINE)], foreground=[("readonly", FG)])

        top = tk.Frame(self.win, bg=BG, padx=14, pady=12)
        top.pack(fill="x")
        self.query = tk.StringVar()
        entry = tk.Entry(top, textvariable=self.query, bg=LINE, fg=FG, insertbackground=FG, relief="flat",
                         font=("Segoe UI", 11))
        entry.pack(side="left", fill="x", expand=True, ipady=5)
        self.category = tk.StringVar(value=ALL)
        self.chooser = ttk.Combobox(top, textvariable=self.category, state="readonly", width=30, height=30,
                                    style="Price.TCombobox")
        self.chooser.pack(side="left", padx=(10, 0), ipady=3)
        self.note = tk.Label(self.win, bg=BG, fg=MUTED, anchor="w", padx=14, pady=8, font=("Segoe UI", 9),
                             justify="left", wraplength=600)
        self.note.pack(side="bottom", fill="x")
        holder = tk.Frame(self.win, bg=BG, padx=14)
        holder.pack(fill="both", expand=True)
        self.table = ttk.Treeview(holder, columns=("category", "price"), style="Price.Treeview")
        for column, text, width, anchor in (("#0", "Назва", 310, "w"), ("category", "Категорія", 170, "w"),
                                            ("price", "Ціна", 110, "e")):
            self.table.heading(column, text=text, anchor=anchor)
            self.table.column(column, width=width, anchor=anchor, stretch=column == "#0")
        scroll = tk.Scrollbar(holder, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.query.trace_add("write", lambda *_: self.fill())
        self.chooser.bind("<<ComboboxSelected>>", lambda _: self.fill())
        self.set_book(None, None)

    def set_book(self, book, error):
        self.book = book
        if not book:
            self.note.configure(text="Ціни ще не завантажено" + (f": {error}" if error else "..."), fg=WARN)
            return
        labels = sorted({category_label(item["category"]) for item in book.items})
        self.chooser.configure(values=[ALL] + labels)
        self.note.configure(text=source_note(book) + ". «≈»: мало угод, ціна неточна. «від»: залежить від ролів.",
                            fg=MUTED)
        self.fill()

    def rows(self):
        words, category = fold(self.query.get()).split(), self.category.get()
        found = [item for item in self.book.items
                 if category in (ALL, category_label(item["category"]))
                 and all(word in fold(f"{item['name']} {item['ru'] or ''}") for word in words)]
        return sorted(found, key=lambda item: -item["value"])[:MAX_ROWS]

    def fill(self):
        self.table.delete(*self.table.get_children())
        if not self.book:
            return
        for item in self.rows():
            entry = {"total": item["value"], "value": item["value"], "max": item.get("max", item["value"]),
                     "thin": item["thin"], "unsure": False}
            name = f"{item['ru']}  ·  {item['name']}" if item["ru"] else item["name"]
            self.table.insert("", "end", text=name, values=(category_label(item["category"]), self.book.price_label(entry)))

    def present(self):
        self.win.deiconify()
        self.win.lift()
