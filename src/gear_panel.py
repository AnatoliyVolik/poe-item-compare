"""The "Спорядження" window: pick a slot for a new item and undo gear changes."""
import time
import tkinter as tk
from tkinter import messagebox

from games import slot_label

BG, PANEL, LINE = "#15151a", "#1f1f27", "#2d2d38"
FG, MUTED, ACCENT = "#f4f4f5", "#a1a1aa", "#fbbf24"
GOOD, BAD = "#4ade80", "#f87171"
VERDICTS = {"better": GOOD, "worse": BAD, "mixed": ACCENT, "same": MUTED}
WIDTH, HEIGHT = 600, 760


def delta_color(value):
    return GOOD if value >= 0.5 else BAD if value <= -0.5 else MUTED


class GearPanel:
    def __init__(self, root, send, open_pob=None):
        self.send = send
        self.state = None
        self.candidate = None
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.title("Спорядження · PoE Item Compare")
        self.win.configure(bg=BG)
        self.win.minsize(520, 420)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", self.win.withdraw)

        head = tk.Frame(self.win, bg=BG, padx=16, pady=12)
        head.pack(fill="x")
        tk.Label(head, text="Спорядження", fg=FG, bg=BG, font=("Segoe UI", 15, "bold")).pack(side="left")
        if open_pob:
            self.button(head, "Відкрити PoB", open_pob).pack(side="right")
        self.summary = tk.Label(head, text="", fg=MUTED, bg=BG, font=("Segoe UI", 10, "bold"))
        self.summary.pack(side="right", padx=(0, 12))

        foot = tk.Frame(self.win, bg=BG, padx=16, pady=10)
        foot.pack(side="bottom", fill="x")
        self.undo_button = self.button(foot, "↩ Скасувати останню", lambda: self.send(("undo_last",)))
        self.undo_button.pack(side="left")
        self.reset_button = self.button(foot, "Повернути все як у PoB", self.confirm_reset)
        self.reset_button.pack(side="left", padx=(8, 0))
        self.message = tk.Label(foot, text="Файл PoB не змінюється", fg=MUTED, bg=BG, font=("Segoe UI", 9))
        self.message.pack(side="right")

        holder = tk.Frame(self.win, bg=BG)
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, bg=BG, highlightthickness=0)
        scroll = tk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=BG, padx=16)
        self.body_id = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.body_id, width=e.width))
        self.win.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-e.delta // 120, "units"))
        self.placed = False

    def button(self, parent, text, command, accent=False):
        return tk.Button(
            parent, text=text, command=command, relief="flat", bd=0, padx=10, pady=4, cursor="hand2",
            font=("Segoe UI", 9, "bold" if accent else "normal"),
            fg="#111114" if accent else FG, bg=GOOD if accent else LINE,
            activeforeground="#111114" if accent else FG, activebackground="#86efac" if accent else "#3a3a47",
            disabledforeground="#62626d",
        )

    def text(self, parent, value, color=FG, size=10, bold=False, wrap=0):
        return tk.Label(parent, text=value, fg=color, bg=parent["bg"], anchor="w", justify="left",
                        font=("Segoe UI", size, "bold" if bold else "normal"), wraplength=wrap)

    def present(self):
        if not self.placed:
            x = max(0, self.win.winfo_screenwidth() - WIDTH - 40)
            height = min(HEIGHT, self.win.winfo_screenheight() - 120)
            self.win.geometry(f"{WIDTH}x{height}+{x}+60")
            self.placed = True
        self.win.deiconify()
        self.win.lift()

    def confirm_reset(self):
        count = len(self.state["history"]) if self.state else 0
        if count and messagebox.askyesno("Спорядження", f"Скасувати всі зміни ({count}) і повернутися до збереженого білду PoB?",
                                         parent=self.win):
            self.send(("revert_all",))

    def show_candidate(self, candidate):
        self.candidate = candidate
        self.set_message("Вибери слот для нової речі")
        self.render()
        self.present()
        self.canvas.yview_moveto(0)

    def equip(self, slot):
        raw, title = self.candidate["raw"], self.candidate.get("title")
        self.candidate = None
        self.send(("equip", raw, slot, title))

    def cancel_candidate(self):
        self.candidate = None
        self.render()

    def set_message(self, text, color=MUTED):
        self.message.configure(text=text, fg=color)

    def update(self, state):
        self.state = state
        self.render()

    def render(self):
        for child in self.body.winfo_children():
            child.destroy()
        state = self.state
        if not state:
            self.text(self.body, "Білд ще не завантажено", MUTED).pack(anchor="w", pady=8)
            return
        dps, ehp = state["dps_pct"], state["ehp_pct"]
        changed = bool(state["history"])
        self.summary.configure(text=f"Проти PoB:  DPS {dps:+.1f}%   EHP {ehp:+.1f}%" if changed else "Як у PoB",
                               fg=delta_color(dps + ehp) if changed else MUTED)
        self.undo_button.configure(state="normal" if changed else "disabled")
        self.reset_button.configure(state="normal" if changed else "disabled")
        if self.candidate:
            self.render_candidate()
        self.section("Вдягнено зараз")
        table = tk.Frame(self.body, bg=BG)
        table.pack(fill="x")
        table.columnconfigure(1, weight=1)
        for row, slot in enumerate(state["slots"]):
            marked = bool(slot["entry_id"])
            self.text(table, slot_label(slot["slot"]), ACCENT if marked else MUTED, 9).grid(row=row, column=0, sticky="nw", pady=2, padx=(0, 12))
            name = slot["item"] or "порожньо"
            self.text(table, name, FG if slot["item"] else "#62626d", 9, marked, 340).grid(row=row, column=1, sticky="w", pady=2)
            if marked:
                self.button(table, "↩", lambda entry=slot["entry_id"]: self.send(("undo", entry))).grid(row=row, column=2, padx=(6, 0))
        if state["history"]:
            self.section("Історія змін")
            for entry in state["history"]:
                stamp = time.strftime("%H:%M", time.localtime(entry["time"]))
                was = entry["replaced"] or "порожньо"
                self.text(self.body, f"{stamp}  {slot_label(entry['slot'])}: {entry['name']}  (було: {was})", MUTED, 9, wrap=540).pack(anchor="w", pady=1)
        tk.Frame(self.body, bg=BG, height=10).pack()

    def section(self, title):
        self.text(self.body, title, FG, 11, True).pack(anchor="w", pady=(12, 4))

    def render_candidate(self):
        box = tk.Frame(self.body, bg=PANEL, padx=12, pady=10, highlightthickness=1, highlightbackground=ACCENT)
        box.pack(fill="x", pady=(2, 0))
        top = tk.Frame(box, bg=PANEL)
        top.pack(fill="x")
        self.text(top, f"Нова річ: {self.candidate['item']}", FG, 11, True, 430).pack(side="left")
        self.button(top, "Скасувати", self.cancel_candidate).pack(side="right")
        if self.candidate.get("untranslated"):
            self.text(box, f"⚠ Не перекладено рядків: {self.candidate['untranslated']}, вони не враховані",
                      ACCENT, 8).pack(anchor="w", pady=(4, 0))
        grid = tk.Frame(box, bg=PANEL)
        grid.pack(fill="x", pady=(8, 0))
        grid.columnconfigure(0, weight=1)
        row = 0
        for option in self.candidate["options"]:
            where = f"{slot_label(option['slot'])} · {option['replaces'] or 'порожній слот'}"
            self.text(grid, where, FG, 9, wrap=250).grid(row=row, column=0, sticky="w", pady=3)
            self.text(grid, option["label"], VERDICTS[option["verdict"]], 9, True).grid(row=row, column=1, padx=6)
            self.text(grid, f"DPS {option['dps']:+.1f}%", delta_color(option["dps"]), 9).grid(row=row, column=2, padx=4)
            self.text(grid, f"EHP {option['ehp']:+.1f}%", delta_color(option["ehp"]), 9).grid(row=row, column=3, padx=4)
            self.button(grid, "Вдягнути", lambda slot=option["slot"]: self.equip(slot), True).grid(row=row, column=4, padx=(6, 0))
            row += 1
            for warning in option["warnings"]:
                self.text(grid, f"⚠ {warning}", ACCENT, 8).grid(row=row, column=0, columnspan=5, sticky="w")
                row += 1
