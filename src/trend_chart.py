"""The price of one item over the last days."""
import tkinter as tk

from i18n import t
from prices import trend_of
from theme import FG, GOLD, LINE, MUTED, PANEL, change_color


def trend_text(points):
    """Where the price stands now. Past prices say nothing certain about tomorrow, so there is no advice."""
    now, low, high = points[-1], min(points), max(points)
    if high - low < 0.05 * high:
        return t("Ціна майже не змінюється")
    place = (now - low) / (high - low)
    if place >= 0.85:
        return t("Зараз біля найвищої ціни за тиждень")
    if place <= 0.15:
        return t("Зараз біля найнижчої ціни за тиждень")
    return t("Зараз між найнижчою і найвищою ціною за тиждень")


class TrendChart(tk.Canvas):
    def __init__(self, parent, fonts):
        super().__init__(parent, bg=PANEL, height=fonts.px(150), highlightthickness=0, bd=0)
        self.fonts, self.item, self.book = fonts, None, None
        self.bind("<Configure>", lambda _: self.draw())
        self.bind("<Motion>", lambda event: self.draw(event.x))
        self.bind("<Leave>", lambda _: self.draw())

    def show(self, item, book):
        self.item, self.book = item, book
        self.draw()

    def draw(self, mouse=None):
        self.delete("all")
        if not self.item:
            return
        px, width, height = self.fonts.px, self.winfo_width(), self.winfo_height()
        self.create_text(px(14), px(8), anchor="nw", text=self.item["ru"] or self.item["name"], fill=FG,
                         font=self.fonts.get(15, name=True))
        trend = trend_of(self.item)
        if not trend:
            self.create_text(px(14), px(36), anchor="nw", text=t("За цим предметом замало даних для графіка"), fill=MUTED,
                             font=self.fonts.get(13))
            return
        change, points = trend
        self.create_text(width - px(14), px(10), anchor="ne", text=t("{change}% за 7 днів", change=f"{change:+.0f}"),
                         fill=change_color(change), font=self.fonts.get(14, True))
        self.create_text(px(14), px(30), anchor="nw", text=trend_text(points), fill=MUTED, font=self.fonts.get(12))
        left, right, top, bottom = px(24), width - px(130), px(66), height - px(16)
        low, high = min(points), max(points)
        spread = (high - low) or high or 1
        spots = [(left + (right - left) * index / (len(points) - 1), bottom - (bottom - top) * (value - low) / spread)
                 for index, value in enumerate(points)]
        for value, y in ((high, top), (low, bottom)) if high > low else ((high, bottom),):
            self.create_line(left, y, right, y, fill=LINE)
            self.create_text(right + px(12), y, anchor="w", text=self.book.format(value), fill=MUTED,
                             font=self.fonts.get(12))
        self.create_line(*[number for spot in spots for number in spot], fill=GOLD, width=max(2, px(2)))
        chosen = len(points) - 1 if mouse is None else min(range(len(spots)), key=lambda i: abs(spots[i][0] - mouse))
        (x, y), size = spots[chosen], px(4)
        self.create_oval(x - size, y - size, x + size, y + size, fill=GOLD, outline=PANEL, width=2)
        if mouse is not None:
            days = len(points) - 1 - chosen
            when = t("{days} дн. тому", days=days) if days else t("зараз")
            self.create_text(min(max(x, left + px(60)), right - px(60)), y - px(8) if y > top + px(10) else y + px(24),
                             anchor="s", text=f"{self.book.format(points[chosen])} · {when}", fill=FG,
                             font=self.fonts.get(12, True))
