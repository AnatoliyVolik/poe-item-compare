"""Price tags over the game and the window with all prices by farming mechanic."""
import tkinter as tk
from tkinter import ttk

from i18n import t
from prices import STALE_SECONDS, category_label, fold, trend_of
from theme import BG, FG, GOLD, INK, LINE, MUTED, RAISED, TEXT_FONT, WARN, age_text, label
from trend_chart import TrendChart

KEY = "#010203"  # drawn as see-through
ALL = "Усі категорії"
MAX_ROWS = 300


def source_note(book):
    note = f"poe.ninja · {book.league} · {age_text(book.age())}"
    return note + t(" (ціни застарілі)") if book.age() > STALE_SECONDS else note


def has_best(entries):
    """Whether the first entry can be called the most valuable: there is something to compare it with."""
    return len(entries) > 1 and not entries[0].get("unpriced")


def sentence_end(name, texts):
    """Right edge of the text that goes on after the name in the same line."""
    x, y, w, h = name
    end = x + w
    for left, top, width, height in sorted(texts):
        if y < top + height / 2 < y + h and left + width > end:
            if left - end > 3.5 * h:
                break
            end = left + width
    return end


def tag_place(name, size, area, taken, end=None, tags=()):
    """Where a price tag fits: right of the name, else after its line (tags queue there in the order of
    the names), else below, above or left of it."""
    (x, y, w, h), (width, height) = name, size
    middle = y + (h - height) / 2
    places = [(x + w + 9, middle), (x + (w - width) / 2, y + h + 7), (x + (w - width) / 2, y - height - 7),
              (x - width - 9, middle)]
    if end is not None:
        after = end + 9
        for bx, by, bw, bh in sorted(tags):
            if bx < after + width and after < bx + bw and by < middle + height and middle < by + bh:
                after = bx + bw + 4
        places.insert(1, (after, middle))

    def free(place):
        inside = 0 <= place[0] and place[0] + width <= area[0] and 0 <= place[1] and place[1] + height <= area[1]
        return inside and not any(place[0] < bx + bw and bx < place[0] + width and place[1] < by + bh
                                  and by < place[1] + height for bx, by, bw, bh in taken)

    return next((place for place in places if free(place)),
                (max(0, min(places[0][0], area[0] - width)), max(0, min(middle, area[1] - height))))


class PriceMarks:
    """Click-through tags next to every priced name; the most valuable one gets a frame and a gold tag."""

    def __init__(self, root, make_click_through):
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=KEY)
        self.win.attributes("-topmost", True, "-transparentcolor", KEY)
        self.canvas = tk.Canvas(self.win, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.make_click_through = make_click_through

    def show(self, area, entries, price):
        left, top, width, height = area
        self.canvas.delete("all")
        texts = entries[0].get("texts", []) if entries else []
        taken, tags = [entry["box"] for entry in entries] + list(texts), []
        top_entry = entries[0] if has_best(entries) else None
        for entry in sorted(entries, key=lambda entry: entry["box"][0]):
            x, y, w, h = entry["box"]
            best = entry is top_entry
            if best:
                self.canvas.create_rectangle(x - 6, y - 5, x + w + 6, y + h + 5, outline=GOLD, width=2)
            # Boxes of names in one line differ a little; their tags have to stand level and be of one size.
            line = [e["box"] for e in entries if abs(e["box"][1] + e["box"][3] / 2 - y - h / 2) < h / 2]
            y, h = min(b[1] for b in line), max(b[1] + b[3] for b in line) - min(b[1] for b in line)
            size = -max(13, min(20, int(h)))
            item = self.canvas.create_text(0, 0, text=price(entry), fill=INK if best else FG, anchor="nw",
                                           font=(TEXT_FONT, size, "bold"))
            box = self.canvas.bbox(item)
            size = (box[2] - box[0] + 10, box[3] - box[1] + 4)
            place = tag_place((x, y, w, h), size, (width, height), taken, sentence_end((x, y, w, h), texts), tags)
            taken.append((*place, *size))
            tags.append((*place, *size))
            self.canvas.move(item, place[0] + 5 - box[0], place[1] + 2 - box[1])
            box = self.canvas.bbox(item)
            back = self.canvas.create_rectangle(box[0] - 5, box[1] - 2, box[2] + 5, box[3] + 2, fill=GOLD if best else BG,
                                                outline=GOLD if best else LINE)
            self.canvas.tag_lower(back, item)
        self.win.geometry(f"{width}x{height}+{left}+{top}")
        self.win.deiconify()
        self.win.update_idletasks()
        self.make_click_through(self.win)

    def hide(self):
        self.win.withdraw()


class PricePanel(tk.Frame):
    """The "Ціни" tab."""

    def __init__(self, parent, fonts):
        super().__init__(parent, bg=BG)
        self.book, px = None, fonts.px
        top = tk.Frame(self, bg=BG, padx=px(20), pady=px(14))
        top.pack(fill="x")
        self.query = tk.StringVar(self)
        field = tk.Frame(top, bg=RAISED, highlightthickness=1, highlightbackground=LINE)
        field.pack(side="left", fill="x", expand=True)
        self.entry = tk.Entry(field, textvariable=self.query, bg=RAISED, fg=FG, insertbackground=FG, relief="flat",
                              bd=0, highlightthickness=0, font=fonts.get(14), selectbackground=GOLD,
                              selectforeground=INK)
        self.entry.pack(fill="x", padx=px(10), pady=px(6))
        self.hint = label(field, fonts, t("Назва російською або англійською"), MUTED, 14)
        self.hint.bind("<Button-1>", lambda _: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda _: field.configure(highlightbackground=GOLD))
        self.entry.bind("<FocusOut>", lambda _: field.configure(highlightbackground=LINE))
        self.category = tk.StringVar(self, value=t(ALL))
        self.chooser = ttk.Combobox(top, textvariable=self.category, state="readonly", width=24, height=24,
                                    style="Dark.TCombobox", font=fonts.get(13))
        self.chooser.pack(side="left", fill="y", padx=(px(10), 0))
        self.note = label(self, fonts, "", MUTED, 12, wrap=700)
        self.note.pack(side="bottom", anchor="w", padx=px(20), pady=px(10))

        holder = self.holder = tk.Frame(self, bg=BG)
        holder.pack(fill="both", expand=True, padx=(px(20), px(6)))
        self.table = ttk.Treeview(holder, columns=("english", "category", "trend", "price"), style="Dark.Treeview",
                                  selectmode="browse", height=5)
        for column, text, width, anchor in (("#0", t("Назва"), 240, "w"), ("english", t("Англійською"), 200, "w"),
                                            ("category", t("Категорія"), 140, "w"),
                                            ("trend", t("7 днів"), 80, "e"), ("price", t("Ціна"), 110, "e")):
            self.table.heading(column, text=t(text), anchor=anchor)
            self.table.column(column, width=px(width), minwidth=px(70), anchor=anchor,
                              stretch=column in ("#0", "english"))
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.table.yview, style="Slim.Vertical.TScrollbar")
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y", padx=(px(6), 0))
        self.table.pack(side="left", fill="both", expand=True)
        self.empty = label(holder, fonts, t("Нічого не знайдено"), MUTED, 14)
        self.query.trace_add("write", lambda *_: self.fill())
        self.chooser.bind("<<ComboboxSelected>>", lambda _: (self.chooser.selection_clear(), self.fill()))
        self.chart = TrendChart(self, fonts)
        self.table.bind("<<TreeviewSelect>>", lambda _: self.show_trend())
        self.set_book(None, None)

    def set_book(self, book, error):
        self.book = book
        if book:
            labels = sorted({category_label(item["category"]) for item in book.items})
            self.chooser.configure(values=[t(ALL)] + labels)
            self.note.configure(text=source_note(book) + t(". «≈»: мало угод, ціна неточна. «від»: залежить від ролів."),
                                fg=WARN if book.age() > STALE_SECONDS else MUTED)
        else:
            self.note.configure(text=t("Ціни ще не завантажено") + (f": {error}" if error else "..."), fg=WARN)
        self.fill()

    def show_trend(self):
        chosen = self.table.selection()
        item = self.listed.get(chosen[0]) if chosen else None
        if item:
            self.chart.show(item, self.book)
            self.chart.pack(side="bottom", fill="x", padx=self.chart.fonts.px(20), before=self.holder)

    def rows(self):
        words, category = fold(self.query.get()).split(), self.category.get()
        found = [item for item in self.book.items
                 if category in (t(ALL), category_label(item["category"]))
                 and all(word in fold(f"{item['name']} {item['ru'] or ''}") for word in words)]
        return sorted(found, key=lambda item: -item["value"])[:MAX_ROWS]

    def fill(self):
        if self.query.get():
            self.hint.place_forget()
        else:
            self.hint.place(in_=self.entry, x=2, rely=0.5, anchor="w")
        top = self.table.yview()[0]
        self.table.delete(*self.table.get_children())
        self.chart.pack_forget()
        self.listed = {}
        rows = self.rows() if self.book else []
        for item in rows:
            entry = {"total": item["value"], "value": item["value"], "max": item.get("max", item["value"]),
                     "thin": item["thin"], "unsure": False, "seen": item.get("seen")}
            row = self.table.insert("", "end", text=item["ru"] or item["name"],
                              values=(item["name"] if item["ru"] else "", category_label(item["category"]),
                                      f"{trend_of(item)[0]:+.0f}%" if trend_of(item) else "",
                                      self.book.price_label(entry)))
            self.listed[row] = item
        shown = (self.query.get(), self.category.get())
        if shown == getattr(self, "shown", None):
            self.table.yview_moveto(top)  # Fresh prices must not throw the list back to the start.
        self.shown = shown
        if self.book and not rows:
            self.empty.place(in_=self.table, relx=0.5, rely=0.4, anchor="center")
        else:
            self.empty.place_forget()
