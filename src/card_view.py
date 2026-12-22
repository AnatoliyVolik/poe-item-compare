"""Draws overlay cards on a canvas. The same drawing is used in the game and in the settings preview."""
from i18n import t
from theme import (BG, FAINT, FG, GOLD, INK, LINE, MUTED, RARITY, TINTS, TONES, WARN, Fonts, change_color, fit,
                   short_verdict, split_name)

PAD = 14
FULL_BAR = 40  # A change of this many percent fills half of the bar.


def spaced(number):
    """1,450 as 1 450."""
    return number.replace(",", "\u202f")


class CardView:
    def __init__(self, canvas, scale):
        self.canvas = canvas
        self.set_scale(scale)

    def set_scale(self, scale):
        self.fonts = Fonts(self.canvas, scale)
        self.px = self.fonts.px

    def draw(self, card):
        """Draws the card and returns its size in pixels."""
        self.canvas.delete("all")
        if "prices" in card:
            width, height = self.prices(card)
        elif "craft" in card:
            width, height = self.craft(card)
        elif "map" in card:
            width, height = self.map(card)
        elif "groups" in card:
            width, height = self.extended(card)
        else:
            width, height = self.compare(card)
        self.canvas.create_rectangle(0, 0, width - 1, height - 1, outline=TONES[card["tone"]])
        self.canvas.configure(width=width, height=height)
        return width, height

    # Building blocks. Each one takes the top position and returns the bottom one.
    def text(self, x, y, text, color=FG, size=13, bold=False, name=False, anchor="nw", wrap=None):
        item = self.canvas.create_text(x, y, text=text, fill=color, anchor=anchor, width=wrap or 0,
                                       font=self.fonts.get(size, bold, name))
        return self.canvas.bbox(item)[3]

    def rule(self, y, width):
        self.canvas.create_line(self.px(PAD), y, width - self.px(PAD), y, fill=LINE)

    def header(self, card, width):
        px = self.px
        name, base = split_name(card["title"]) if card.get("rarity") else (card["title"], "")
        inner = width - 2 * px(PAD)
        y = self.text(px(PAD), px(9), name, RARITY.get(card.get("rarity"), FG), 18, name=True, wrap=inner)
        if base:
            y = self.text(px(PAD), y - px(2), base, MUTED, 13, name=True, wrap=inner)
        back = self.canvas.create_rectangle(0, 0, width, y + px(8), fill=TINTS[card["tone"]], outline="")
        self.canvas.tag_lower(back)
        return y + px(8)

    def verdict(self, x, y, row, right, wide=False):
        px, font = self.px, self.fonts.get(13, True)
        text = short_verdict(row["label"])
        width, height = font.measure(text) + px(16), px(22)
        self.canvas.create_rectangle(x, y, x + width, y + height, fill=TONES[row["verdict"]], outline="")
        self.canvas.create_text(x + width / 2, y + height / 2, text=text, fill=INK, font=font)
        slot_font = self.fonts.get(13)
        self.canvas.create_text(x + width + px(10), y + height / 2, anchor="w", fill=FG, font=slot_font,
                                text=fit(slot_font, row["slot"], right - x - width - px(10)))
        replaced = t("замість {item}", item=row["replaces"]) if row["replaces"] else t("порожній слот")
        return self.text(x, y + height + px(4), fit(self.fonts.get(12), replaced, right - x), MUTED, 12)

    def meter(self, x, y, right, name, value):
        """A bar to the right of the middle is a gain, to the left a loss."""
        px, height = self.px, self.px(22)
        middle_y = y + height / 2
        self.canvas.create_text(x, middle_y, text=name, fill=MUTED, anchor="w", font=self.fonts.get(12))
        self.canvas.create_text(right, middle_y, text=f"{value:+.1f}%", fill=change_color(value), anchor="e",
                                font=self.fonts.get(16, True))
        start, end = x + px(40), right - px(78)
        centre, half = (start + end) / 2, (end - start) / 2
        self.canvas.create_rectangle(start, middle_y - px(3), end, middle_y + px(3), fill=LINE, outline="")
        length = half * max(-1, min(1, value / FULL_BAR))
        if abs(value) >= 0.5:
            length = length if abs(length) >= 2 else 2 if value > 0 else -2
            self.canvas.create_rectangle(min(centre, centre + length), middle_y - px(3), max(centre, centre + length),
                                         middle_y + px(3), fill=change_color(value), outline="")
        self.canvas.create_line(centre, middle_y - px(6), centre, middle_y + px(6), fill=FAINT)
        return y + height

    def option(self, x, y, right, row):
        px = self.px
        y = self.verdict(x, y, row, right) + px(4)
        y = self.meter(x, y, right, "DPS", row["dps"])
        y = self.meter(x, y, right, "EHP", row["ehp"])
        for warning in row["warnings"]:
            y = self.text(x, y + px(2), f"⚠ {warning}", WARN, 12, wrap=right - x)
        return y

    def note(self, card, y, width):
        px = self.px
        if not card["note"]:
            return y + px(10)
        self.rule(y + px(8), width)
        return self.text(px(PAD), y + px(14), card["note"], WARN if card.get("stale") else MUTED, 12,
                         wrap=width - 2 * px(PAD)) + px(10)

    def compare(self, card):
        px = self.px
        sets = sorted({row.get("set", 0) for row in card["rows"]})
        columns = [[row for row in card["rows"] if row.get("set", 0) == number] for number in sets]
        if not card["rows"]:
            width = px(320)
            y = self.header(card, width)
            return width, self.text(px(PAD), y + px(10), card["note"], FG, 13, wrap=width - 2 * px(PAD)) + px(12)
        side_by_side = len(sets) > 1
        column, gap = px(268 if side_by_side else 300), px(24)
        width = 2 * px(PAD) + len(columns) * column + (len(columns) - 1) * gap
        top = bottom = self.header(card, width) + px(10)
        for index, (number, rows) in enumerate(zip(sets, columns)):
            x, y = px(PAD) + index * (column + gap), top
            if side_by_side:
                y = self.text(x, y, t("Сет {number}", number=number) if number else t("Інше"), GOLD, 14, True) + px(6)
            for position, row in enumerate(rows):
                if position:
                    y += px(12)
                if side_by_side:
                    row = {**row, "slot": row["slot"].split(" · ")[0]}
                y = self.option(x, y, x + column, row)
            bottom = max(bottom, y)
        for index in range(1, len(columns)):
            x = px(PAD) + index * (column + gap) - gap // 2
            self.canvas.create_line(x, top, x, bottom, fill=LINE)
        return width, self.note(card, bottom, width)

    def prices(self, card):
        px = self.px
        name_font, price_font = self.fonts.get(15, name=True), self.fonts.get(15, True)
        rows = card["prices"]
        shown = rows + ([card["hovered"]] if card["hovered"] else [])
        widest = max([name_font.measure(row["title"]) + price_font.measure(row["price"]) for row in shown] or [0])
        width = max(px(300), min(px(460), widest + px(2 * PAD + 28)))
        right, y = width - px(PAD), px(8)

        def line(row, y, best):
            height = px(30 if best else 26)
            if best:
                self.canvas.create_rectangle(1, y, width - 1, y + height, fill=GOLD, outline="")
            middle, room = y + height / 2, right - px(PAD) - price_font.measure(row["price"]) - px(16)
            self.canvas.create_text(px(PAD), middle, anchor="w", text=fit(name_font, row["title"], room),
                                    fill=INK if best else FG, font=name_font)
            self.canvas.create_text(right, middle, anchor="e", text=row["price"], fill=INK if best else FG,
                                    font=price_font)
            return y + height

        if card["hovered"]:
            y = line(card["hovered"], y if rows else 1, not rows) + px(4)
            if rows:
                self.rule(y, width)
                y += px(4)
        if rows:
            y = self.text(px(PAD), y, card["title"], MUTED, 12) + px(6)
            for index, row in enumerate(rows):
                y = line(row, y, index == 0 and card.get("best", len(rows) > 1))
        return width, self.note(card, y, width)

    def map(self, card):
        """Modifiers of a map, the dangerous ones first."""
        px, width = self.px, self.px(440)
        x, right = px(PAD), width - px(PAD)
        y = self.header(card, width) + px(10)
        y = self.text(x, y, card["verdict"], TONES[card["tone"]], 15, True) + px(4)
        if max(abs(card["dps"]), abs(card["ehp"])) >= 0.5:
            y = self.meter(x, y, right, "DPS", card["dps"])
            y = self.meter(x, y, right, "EHP", card["ehp"]) + px(4)
        for mod in card["map"]:
            color = {"danger": TONES["worse"], "watch": WARN, "ok": FAINT}[mod["level"]]
            top = y + px(5)
            y = self.text(x + px(12), top, mod["text"], MUTED if mod["level"] == "ok" else FG, 13, wrap=right - x - px(12))
            if mod["why"]:
                y = self.text(x + px(12), y, mod["why"], color if mod["level"] != "ok" else MUTED, 12, wrap=right - x - px(12))
            self.canvas.create_rectangle(x, top + px(2), x + px(4), y - px(1), fill=color, outline="")
        return width, self.note(card, y, width)

    def changes(self, x, y, right, mod, color=FG):
        """A modifier with what it gives underneath."""
        y = self.text(x, y, mod["text"], color, 13, wrap=right - x)
        left = x
        for name, value in (("DPS", mod["dps"]), ("EHP", mod["ehp"])):
            if abs(value) >= 0.1:
                item = self.canvas.create_text(left, y, text=f"{name} {value:+.1f}%", anchor="nw", fill=change_color(value),
                                               font=self.fonts.get(12, True))
                left = self.canvas.bbox(item)[2] + self.px(10)
        return y + (self.px(17) if left > x else 0)

    def craft(self, card):
        px, advice = self.px, card["craft"]
        column, gap = px(270), px(28)
        width = 2 * px(PAD) + 2 * column + gap
        x = px(PAD)
        top = self.text(x, self.header(card, width) + px(10), card["verdict"], TONES[card["tone"]], 15, True) + px(8)
        bottom = top
        for index, (side, title) in enumerate((("Prefix", t("Префікси")), ("Suffix", t("Суфікси")))):
            left, free = x + index * (column + gap), advice["free"][side]
            y = self.text(left, top, title + " · " + (t("вільно {count}", count=free) if free else t("місця немає")),
                          GOLD if free else MUTED, 13, True) + px(4)
            for mod in advice[side]["mods"]:
                y = self.changes(left, y, left + column, mod, FG if free else MUTED) + px(5)
            if not advice[side]["mods"]:
                y = self.text(left, y, t("Нічого корисного для білда"), MUTED, 13)
            bottom = max(bottom, y)
        if advice["weak"]:
            y = bottom + px(6)
            self.rule(y, width)
            bottom = self.text(x, y + px(8), t("Найменше дають зараз"), GOLD, 13, True) + px(3)
            for line in advice["weak"]:
                bottom = self.changes(x, bottom, width - px(PAD), line) + px(3)
                if max(abs(line["dps"]), abs(line["ehp"])) < 0.1:
                    bottom = self.text(x, bottom - px(3), t("нічого для DPS і EHP"), MUTED, 12) + px(3)
        return width, self.note(card, bottom, width)

    def extended(self, card):
        px, head = self.px, card["headline"]
        column, gap = px(270), px(28)
        width = 2 * px(PAD) + 2 * column + gap
        x, right = px(PAD), width - px(PAD)
        y = self.header(card, width) + px(10)
        row = {**head, "slot": card["subtitle"] if card.get("activated") else head["slot"], "warnings": []}
        top = y
        self.verdict(x, y, row, x + column)
        meter_y = self.meter(x + column + gap, top, right, "DPS", head["dps"])
        y = max(self.meter(x + column + gap, meter_y, right, "EHP", head["ehp"]), top + px(44)) + px(8)
        self.rule(y, width)
        y += px(8)
        bottoms = [y, y]
        for group in card["groups"]:
            side = 0 if bottoms[0] <= bottoms[1] else 1
            left = x + side * (column + gap)
            line = self.text(left, bottoms[side], group["title"], GOLD, 13, True) + px(3)
            for entry in group["rows"]:
                self.text(left, line, entry["label"], MUTED, 13)
                new = self.canvas.create_text(left + column, line, text=spaced(entry["new"]), anchor="ne",
                                              fill=TONES["better" if entry["improved"] else "worse"],
                                              font=self.fonts.get(13, True))
                line = self.text(self.canvas.bbox(new)[0] - px(4), line, f"{spaced(entry['old'])} →", MUTED, 13, anchor="ne")
            bottoms[side] = line + px(9)
        if not card["groups"]:
            bottoms[0] = self.text(x, y, t("Показники не змінюються"), MUTED, 13) + px(8)
        y = max(bottoms)
        unsupported = list(card["unsupported"])
        if card["unsupported_more"]:
            unsupported.append(t("і ще {count}", count=card["unsupported_more"]))
        for title, lines, color in ((t("Постійні ефекти флаконів"), card["effects"], FG),
                                    (t("Попередження"), [f"⚠ {text}" for text in card["warnings"]], WARN),
                                    (t("Інші слоти"), card["others"], FG),
                                    (t("Не враховано в розрахунку"), unsupported, WARN)):
            if lines:
                y = self.text(x, y, title, GOLD, 13, True) + px(2)
                for line in lines:
                    y = self.text(x, y, line, color, 13, wrap=right - x)
                y += px(8)
        return width, self.note(card, y - px(6), width)
