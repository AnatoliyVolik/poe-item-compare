"""PoE 1 and PoE 2 item comparison overlay.

One process serves one game. Press the hotkey while hovering an item in Path of Exile. One key press sends one
Ctrl+C to the game; the game is never read from memory or automated.
"""
import argparse
import ctypes as C
import ctypes.wintypes as W
import pathlib
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import xml.etree.ElementTree as ET

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from compare import LABELS, PROFILES, Comparator, percent  # noqa: E402
from extended import stat_groups  # noqa: E402
import bag  # noqa: E402
from atlas_guide import SURE, AtlasGuide, AtlasMarks  # noqa: E402
from choice_guide import ChoiceGuide, ChoiceMark, framed_option  # noqa: E402
from game_log import AreaLog, GameLog, log_path_for  # noqa: E402
from crafting import craft_advice, craft_card, original_lines  # noqa: E402
from farm import FarmLog  # noqa: E402
from gear import GearStore, new_entry, reconcile  # noqa: E402
from card_view import CardView  # noqa: E402
from i18n import set_language, t  # noqa: E402
from main_window import KEY_HINTS, TABS, MainWindow  # noqa: E402
from notes import Notes, NoteWindow  # noqa: E402
from translate import looks_russian, translator_for  # noqa: E402
from games import GAMES, ROOT, game_for_window, newest_build, slot_label, weapon_set  # noqa: E402
from price_panel import PriceMarks, has_best, source_note  # noqa: E402
from prices import PriceStore  # noqa: E402
from maps import MapRules, judge_map, map_card, parse_map  # noqa: E402
from trade import parse_item  # noqa: E402
from upgrades import analyse_slot  # noqa: E402
from screen_text import ScreenReader  # noqa: E402
from settings import ACTIONS, KEYS, Settings  # noqa: E402
from taskbar import PROGRAM_ID, taskbar_identity  # noqa: E402
from theme import BG, WARN, age_text, screen_scale, short_verdict  # noqa: E402

ICON = pathlib.Path(__file__).resolve().parent / "icons" / "app.ico"

user32 = C.WinDLL("user32", use_last_error=True)
kernel32 = C.WinDLL("kernel32", use_last_error=True)

WM_HOTKEY = 0x0312
PM_REMOVE = 1
MOD_NOREPEAT = 0x4000
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 2
VK_CONTROL = 0x11
VK_C = 0x43
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x100000
WAIT_OBJECT_0 = 0
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x8
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_LAYERED = 0x80000
WS_EX_NOACTIVATE = 0x8000000
HWND_TOPMOST = -1
SWP_NOACTIVATE = 0x10
SWP_SHOWWINDOW = 0x40
SWP_HIDEWINDOW = 0x80
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79

APPROXIMATE_TYPES = ("Flask", "Tincture", "Jewel")
CURSOR_LEAVE_PX = 160
MAX_SLOTS = 3
CLOSED_BY_PLAYER = 10  # Exit code; the same number is in Launcher.cs.
PER_WEAPON_SET = 2
PRICE_ROWS = 16
PRICE_SECONDS = 20


def shown_options(options):
    """Options for the card. Weapons get their own rows for every weapon set, in set order."""
    sets = sorted({weapon_set(o["slot"]) for o in options} - {0})
    if len(sets) < 2:
        return options[:MAX_SLOTS]
    shown = []
    for number in sets:
        shown += [o for o in options if weapon_set(o["slot"]) == number][:PER_WEAPON_SET]
    return shown


class MOUSEINPUT(C.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", C.c_size_t)]


class KEYBDINPUT(C.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD),
                ("dwExtraInfo", C.c_size_t)]


class _INPUTUNION(C.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(C.Structure):
    _fields_ = [("type", W.DWORD), ("u", _INPUTUNION)]


user32.GetForegroundWindow.restype = W.HWND
user32.GetWindowThreadProcessId.argtypes = [W.HWND, C.POINTER(W.DWORD)]
user32.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
user32.RegisterHotKey.argtypes = [W.HWND, C.c_int, W.UINT, W.UINT]
user32.UnregisterHotKey.argtypes = [W.HWND, C.c_int]
user32.PeekMessageW.argtypes = [C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT]
user32.SendInput.argtypes = [W.UINT, C.POINTER(INPUT), C.c_int]
user32.OpenClipboard.argtypes = [W.HWND]
user32.GetClipboardData.argtypes = [W.UINT]
user32.GetClipboardData.restype = W.HANDLE
user32.SetClipboardData.argtypes = [W.UINT, W.HANDLE]
user32.SetClipboardData.restype = W.HANDLE
user32.IsClipboardFormatAvailable.argtypes = [W.UINT]
user32.CountClipboardFormats.restype = C.c_int
user32.GetClipboardSequenceNumber.restype = W.DWORD
user32.GetParent.argtypes = [W.HWND]
user32.GetParent.restype = W.HWND
user32.GetWindowLongPtrW.argtypes = [W.HWND, C.c_int]
user32.GetWindowLongPtrW.restype = C.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [W.HWND, C.c_int, C.c_ssize_t]
user32.SetWindowLongPtrW.restype = C.c_ssize_t
user32.SetWindowPos.argtypes = [W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT]
user32.GetClientRect.argtypes = [W.HWND, C.POINTER(W.RECT)]
user32.ClientToScreen.argtypes = [W.HWND, C.POINTER(W.POINT)]
user32.GetForegroundWindow.restype = W.HWND
kernel32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
kernel32.OpenProcess.restype = W.HANDLE
kernel32.CloseHandle.argtypes = [W.HANDLE]
kernel32.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
kernel32.WaitForSingleObject.restype = W.DWORD
kernel32.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)]
kernel32.GlobalAlloc.argtypes = [W.UINT, C.c_size_t]
kernel32.GlobalAlloc.restype = W.HGLOBAL
kernel32.GlobalLock.argtypes = [W.HGLOBAL]
kernel32.GlobalLock.restype = C.c_void_p
kernel32.GlobalUnlock.argtypes = [W.HGLOBAL]
kernel32.GlobalFree.argtypes = [W.HGLOBAL]
kernel32.GlobalFree.restype = W.HGLOBAL


def is_poe1_window(exe_name, title):
    return game_for_window(exe_name, title) == "poe1"


def foreground_game():
    """Returns (game key, game exe path) for the foreground window, or (None, None)."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None, None
    pid = W.DWORD()
    user32.GetWindowThreadProcessId(hwnd, C.byref(pid))
    process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not process:
        return None, None
    try:
        size = W.DWORD(1024)
        path = C.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(process, 0, path, C.byref(size)):
            return None, None
    finally:
        kernel32.CloseHandle(process)
    title = C.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, title, 256)
    game = game_for_window(pathlib.PureWindowsPath(path.value).name, title.value)
    return (game, path.value) if game else (None, None)


def foreground_area():
    """Client area of the foreground window on the screen: (left, top, width, height)."""
    hwnd, box, corner = user32.GetForegroundWindow(), W.RECT(), W.POINT(0, 0)
    user32.GetClientRect(hwnd, C.byref(box))
    user32.ClientToScreen(hwnd, C.byref(corner))
    return corner.x, corner.y, box.right, box.bottom


def send_ctrl_c():
    keys = [(VK_CONTROL, 0), (VK_C, 0), (VK_C, KEYEVENTF_KEYUP), (VK_CONTROL, KEYEVENTF_KEYUP)]
    inputs = (INPUT * len(keys))()
    for entry, (vk, flags) in zip(inputs, keys):
        entry.type = INPUT_KEYBOARD
        entry.u.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), flags, 0, 0)
    return user32.SendInput(len(keys), inputs, C.sizeof(INPUT)) == len(keys)


def open_clipboard():
    for _ in range(20):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.01)
    return False


def read_clipboard_text():
    if not open_clipboard():
        return None
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return None
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return None
        try:
            return C.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def copy_hovered_item(timeout=0.4):
    """One manual key press: one Ctrl+C and at most one clipboard read."""
    sequence = user32.GetClipboardSequenceNumber()
    if not send_ctrl_c():
        return None
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if user32.GetClipboardSequenceNumber() != sequence:
            time.sleep(0.015)
            return read_clipboard_text()
        time.sleep(0.005)
    return None


def classify_item_text(text):
    if not text or not text.strip():
        return "empty"
    first_line = text.strip().splitlines()[0]
    if first_line.startswith("Item Class:"):
        return "ok"
    if re.search(r"[А-Яа-яЁёІіЇїЄє]", first_line):
        return "language"
    return "unknown"


def item_rarity(text):
    match = re.search(r"^Rarity: (\w+)", text, re.M)
    return match[1].upper() if match else ""


def message_card(title, body, tone="mixed"):
    return {"title": title, "rows": [], "note": body, "tone": tone}


def status_card(status):
    if status == "language":
        return message_card(t("Мова не підтримується"), t("Переключи гру на англійську або російську."))
    if status == "untranslated":
        return message_card(t("Не вдалося перекласти"), t("Базовий тип цього предмета немає в словнику."))
    return message_card(t("Предмет не знайдено"), t("Наведи курсор на річ в інвентарі."), "same")


def build_card(result, build_time, now=None):
    if "error" in result:
        return message_card(t("Не порівнюється"), t("Цей предмет не можна вдягнути або PoB його не знає."))
    if not result["options"]:
        return message_card(result["item"], t("У поточному білді немає слота для цього предмета."), "same")
    rows = []
    best = result["options"][0]
    for option in shown_options(result["options"]):
        rows.append({
            "slot": slot_label(option["slot"]), "replaces": option["replaces"],
            "verdict": option["verdict"], "label": t(LABELS[option["verdict"]]),
            "dps": option["dps_pct"], "ehp": option["ehp_pct"], "warnings": option["warnings"][:3],
            "best": option is best, "set": weapon_set(option["slot"]),
        })
    note = t("Білд збережено: {age}", age=age_text((now or time.time()) - build_time))
    if result.get("activation"):
        note = t("Це після активації: дивись детальну картку. ") + note
    elif result["type"].startswith(APPROXIMATE_TYPES):
        note = t("Оцінка приблизна для цього типу. ") + note
    return {"title": result["item"], "rows": rows, "note": note, "tone": best["verdict"]}


def build_extended_card(result, build_time, now=None):
    base = build_card(result, build_time, now)
    if "error" in result or not result["options"]:
        return base
    best = result["options"][0]
    activation = result.get("activation")
    target = activation or best["after"]
    headline = next(row for row in base["rows"] if row["best"])
    subtitle = t("Якщо активувати цей предмет") if activation else f"{slot_label(best['slot'])} · {best['replaces'] or t('порожній слот')}"
    others = [
        f"{row['slot']}: {short_verdict(row['label'])}  DPS {row['dps']:+.1f}%  EHP {row['ehp']:+.1f}%"
        for row in base["rows"] if row is not headline
    ]
    effects = [f"+ {name}" for name in best["effects_gained"]] + [f"− {name}" for name in best["effects_lost"]]
    return {
        "title": result["item"], "subtitle": subtitle, "activated": bool(activation), "rows": [], "groups": stat_groups(result["before"] if activation else best["before"], target),
        "headline": headline, "others": others, "effects": effects,
        "warnings": headline["warnings"], "unsupported": result.get("unsupported", [])[:4],
        "unsupported_more": max(0, len(result.get("unsupported", [])) - 4),
        "note": base["note"].replace(t("Це після активації: дивись детальну картку. "), ""), "tone": headline["verdict"],
    }


class Engine:
    def __init__(self, profile, store_path=None, game="poe1", map_rules=None):
        self.profile = profile
        self.game = game
        self.comparator = Comparator(game)
        self.store = GearStore(store_path or GAMES[game].user_dir / "gear.json")
        self.path = None
        self.mtime = 0
        self.level = 0
        self.classes = ()
        self.log = None
        self.xml = ""
        self.entries = []
        self.base_gear = {}
        self.base_stats = {}
        self.translator = None
        self.map_rules = map_rules or MapRules(GAMES[game].user_dir / "maps.json")
        self.russian = None  # Language of the game client, known after the first copied item.

    def prepare(self, text):
        """Returns (status, English item text, untranslated Russian lines, Russian title or None)."""
        if (text or "").strip():
            self.russian = looks_russian(text)
        if not looks_russian(text):
            return classify_item_text(text), text, [], None
        if self.translator is None:
            self.translator = translator_for(self.game)
        english, missed = self.translator.translate(text)
        if not english:
            return "untranslated", None, [], None
        return "ok", english, missed, self.translator.title(text)

    def refresh(self):
        path = newest_build(self.game)
        if path is None:
            return False
        mtime = path.stat().st_mtime
        if path == self.path and mtime == self.mtime:
            return False
        xml = path.read_text(encoding="utf-8")
        build = ET.fromstring(xml).find("Build")
        self.xml = xml
        self.level = int(build.get("level") or 0)
        self.classes = (build.get("className"), build.get("ascendClassName"))
        self.path, self.mtime = path, mtime
        self.entries = self.store.entries(path.name)
        self._rebuild()
        self._reset_log()
        return True

    def _rebuild(self):
        """Reload the saved PoB build, then replay the changes still valid for it."""
        self.comparator.load_xml(self.xml)
        self.base_gear = {slot["slot"]: slot["item"] for slot in self.comparator.gear()}
        self.base_stats = self.comparator.stats()
        applied = [entry for entry in reconcile(self.entries, self.base_gear)
                   if self.comparator.equip(entry["raw"], entry["slot"])]
        self.entries = applied
        self.store.save(self.path.name, applied)

    def shown_gear(self):
        """PoB's gear list, with the names of items changed here as the player saw them."""
        names = {entry["slot"]: entry["name"] for entry in self.entries}
        return [{**slot, "item": names.get(slot["slot"], slot["item"]) if slot["item"] else ""}
                for slot in self.comparator.gear()]

    def equip(self, raw, slot, title=None):
        current = {entry["slot"]: entry["item"] for entry in self.shown_gear()}
        result = self.comparator.compare(raw, self.profile)
        if "error" in result or not self.comparator.equip(raw, slot):
            return False
        entry = new_entry(slot, raw, title or result["item"], current.get(slot, ""), self.base_gear.get(slot, ""))
        self.entries.append(entry)
        self.store.save(self.path.name, self.entries)
        return True

    def undo(self, entry_id):
        remaining = [entry for entry in self.entries if entry["id"] != entry_id]
        if len(remaining) != len(self.entries):
            self.entries = remaining
            self._rebuild()

    def undo_last(self):
        if self.entries:
            self.undo(self.entries[-1]["id"])

    def revert_all(self):
        if self.entries:
            self.entries = []
            self._rebuild()

    def gear_state(self):
        if self.path is None:
            return None
        latest = {entry["slot"]: entry["id"] for entry in self.entries}
        slots = [{**slot, "entry_id": latest.get(slot["slot"])} for slot in self.shown_gear()]
        stats = self.comparator.stats()
        return {
            "build": self.path.stem, "slots": slots, "history": list(reversed(self.entries)),
            "dps_pct": percent(self.base_stats["DPS"], stats["DPS"]),
            "ehp_pct": percent(self.base_stats["TotalEHP"], stats["TotalEHP"]),
        }

    def upgrades(self):
        """(slots with room to grow, biggest first; character level; whether the player's client is Russian)."""
        russian = self.russian if self.russian is not None else True
        slots = [analyse_slot(self.comparator, slot, self.level + 5, self.profile, russian)
                 for slot in self.comparator.upgrade_slots()]
        names = {slot["slot"]: slot["item"] for slot in self.shown_gear()}
        slots = [{**slot, "item": names.get(slot["slot"]) or slot["item"]} for slot in slots if slot]
        return sorted(slots, key=lambda slot: -slot["gap"]), self.level, russian

    def craft_card_for(self, text):
        status, english, _, title = self.prepare(text)
        if status != "ok":
            return status_card(status)
        result = self.comparator.compare(english, self.profile)
        if "error" in result or not result["options"]:
            return build_card(result, self.mtime)
        lines = original_lines(text, self.translator) if title else None
        # PoE 1 counts the main skill for the swap set too, which says little; the first set is the one in use.
        slots = [option["slot"] for option in result["options"]]
        slot = next((name for name in slots if self.game == "poe2" or weapon_set(name) < 2), slots[0])
        advice = craft_advice(self.comparator, english, slot, self.profile, bool(title), lines)
        if not advice:
            return message_card(t("Не порівнюється"), t("Цей предмет не можна вдягнути або PoB його не знає."))
        return craft_card(title or result["item"], item_rarity(english), advice, text, slot_label(slot))

    def candidate_for(self, text):
        """Returns (candidate, None) for the gear panel or (None, message card)."""
        status, text, missed, title = self.prepare(text)
        if status != "ok":
            return None, status_card(status)
        result = self.comparator.compare(text, self.profile)
        if title and "error" not in result:
            result["item"] = title
        if "error" in result:
            return None, message_card(t("Не порівнюється"), t("Цей предмет не можна вдягнути або PoB його не знає."))
        if not result["options"]:
            return None, message_card(result["item"], t("У поточному білді немає слота для цього предмета."), "same")
        options = [{
            "slot": option["slot"], "replaces": option["replaces"], "verdict": option["verdict"],
            "label": t(LABELS[option["verdict"]]), "dps": option["dps_pct"], "ehp": option["ehp_pct"],
            "warnings": option["warnings"][:2],
        } for option in sorted(result["options"], key=lambda o: weapon_set(o["slot"]))]
        for option in options:
            option["best"] = option["slot"] == result["options"][0]["slot"]
        return {"raw": text, "rarity": item_rarity(text), "item": result["item"], "title": title, "options": options,
                "untranslated": len(missed)}, None

    def _reset_log(self):
        if self.log:
            try:
                self.log.reset(self.mtime, self.level, self.classes)
            except OSError as error:
                print(f"game log unavailable: {error}", flush=True)
                self.log = None

    def attach_log(self, game_exe):
        path = log_path_for(game_exe)
        if path.is_file():
            self.log = GameLog(path)
            self._reset_log()

    def poll_log(self):
        if self.log:
            try:
                self.log.poll()
            except OSError as error:
                print(f"game log unavailable: {error}", flush=True)
                self.log = None

    def with_reminder(self, card):
        if self.entries:
            card["note"] = t("Змін поза PoB: {count}.", count=len(self.entries)) + " " + card["note"]
        text = self.log.stale_text() if self.log else None
        if text:
            card["note"] = f"{text}\n{card['note']}"
            card["stale"] = True
        return card

    def map_card_for(self, text, extended):
        found = parse_map(text, self.game)
        if not found:
            return None
        mods, dps, ehp = judge_map(found, self.comparator, self.map_rules.levels)
        return map_card(found, mods, dps, ehp, "", extended)

    def card_for(self, text, extended=False):
        try:
            card = self.map_card_for(text, extended)
            if card:
                return card
        except Exception as error:  # A single bad item must not stop the overlay.
            print(f"map error: {error}", flush=True)
            return message_card(t("Помилка розрахунку"), t("Цю мапу не вдалося прочитати."), "worse")
        status, text, missed, title = self.prepare(text)
        if status != "ok":
            return status_card(status)
        try:
            make_card = build_extended_card if extended else build_card
            result = self.comparator.compare(text, self.profile)
            if missed and "error" not in result:
                result["unsupported"] = missed + result.get("unsupported", [])
            if title and "error" not in result:
                result["item"] = title
            card = make_card(result, self.mtime)
            if "error" not in result and result["options"]:
                card["rarity"] = item_rarity(text)
            if missed:
                card["note"] = t("Не перекладено рядків: {count}, вони не враховані", count=len(missed)) + ". " + card["note"]
            return self.with_reminder(card)
        except Exception as error:  # A single bad item must not stop the overlay.
            print(f"compare error: {error}", flush=True)
            return message_card(t("Помилка розрахунку"), t("Цей предмет не вдалося порахувати."), "worse")


def cursor_position():
    point = W.POINT()
    user32.GetCursorPos(C.byref(point))
    return point.x, point.y


def run_gear_command(engine, command, events):
    kind = command[0]
    if engine.path is None:
        events.put(("gear_message", t("Спершу збережи білд у PoB")))
        return
    try:
        if kind == "equip":
            if not engine.equip(command[1], command[2], command[3] if len(command) > 3 else None):
                events.put(("gear_message", t("Цю річ не вдалося вдягнути в цей слот")))
        elif kind == "undo":
            engine.undo(command[1])
        elif kind == "undo_last":
            engine.undo_last()
        elif kind == "revert_all":
            engine.revert_all()
        elif kind == "upgrades":
            events.put(("upgrades", engine.upgrades()))
            return
        events.put(("gear_state", engine.gear_state()))
    except Exception as error:  # A failed change must not stop the overlay.
        print(f"gear error: {error}", flush=True)
        if kind == "upgrades":
            events.put(("upgrades", ([], engine.level, True)))
        events.put(("gear_message", t("Не вдалося застосувати зміну")))


def price_card(book, entries, hovered=None):
    """Card for F7: what is on the screen, most valuable first; a hovered item comes on its own line."""
    # The marks show every place on the screen; the card needs each reward once.
    entries = list({(entry["name"], entry["count"]): entry for entry in reversed(entries)}.values())[::-1]
    rows = [{"title": entry["title"] + (f" ×{entry['count']}" if entry["count"] > 1 else ""),
             "price": book.price_label(entry)} for entry in entries[:PRICE_ROWS]]
    more = len(entries) - len(rows)
    note = source_note(book)
    if more > 0:
        note = t("і ще {count}", count=more) + ". " + note
    if any(entry["unsure"] or entry["thin"] for entry in entries + ([hovered] if hovered else [])):
        note = t("≈: мало угод або текст прочитано невпевнено. ") + note
    if any(entry.get("unpriced") for entry in entries + ([hovered] if hovered else [])):
        note = t("Без ціни: poe.ninja не стежить за цими каменями, глянь їх на трейді. ") + note
    if any(entry.get("seen") for entry in entries + ([hovered] if hovered else [])):
        note = t("Ціна з датою: приблизна ціна найдешевших лотів на трейді, переглянутих вручну того дня. ") + note
    single = None
    if hovered:
        count = hovered["count"]
        each = f" ({count} × {book.format(hovered['value'])})" if count > 1 else ""
        single = {"title": hovered["title"], "price": book.price_label(hovered) + each}
        if hovered.get("trend"):
            note = t("За 7 днів: {change}%.", change=f"{hovered['trend'][0]:+.0f}") + " " + note
    return {"prices": rows, "hovered": single, "note": note, "tone": "same",
            "best": has_best(entries),
            "title": t("На екрані, від найдорожчого") if has_best(entries) else t("На екрані")}


def scan_prices(store, reader, copy=copy_hovered_item, area=foreground_area):
    """One F7 press: one Ctrl+C for the hovered item and one look at the game window."""
    if not store.book:
        return message_card(t("Цін ще немає"), t("Не вдалося завантажити: {error}", error=store.error) if store.error else t("Зачекай кілька секунд.")), [], None
    hovered = store.book.for_item_text(copy(), unpriced=True)
    box = area()
    try:
        entries = store.book.find(reader.read(*box))
    except (OSError, ValueError) as error:
        print(f"screen read error: {error}", flush=True)
        if not hovered:
            return message_card(t("Екран не прочитано"), str(error), "worse"), [], None
        entries = []
    if not entries and not hovered:
        return message_card(t("Знайомих назв не видно"), t("Відкрий вікно з назвами нагород або наведи курсор на предмет "
                                                     "і натисни F7 ще раз.")), [], None
    return price_card(store.book, entries, hovered), entries, box


def scan_bag(store, reader, game, russian, area=foreground_area):
    """One key press: one look at the open inventory. (card, None) for problems, (None, what is there) otherwise."""
    icons = bag.load(game)
    if not icons:
        return message_card(t("Поки лише для PoE 2"), t("Для PoE 1 зразків іконок ще немає, додавай здобич по одній.")), None
    if not store.book:
        return message_card(t("Цін ще немає"), t("Зачекай кілька секунд.")), None
    try:
        answer = reader.bag(*area())
        if not answer["cells"] and min(answer["score"]) < 3:
            return message_card(t("Інвентар не видно"), t("Відкрий інвентар, прибери курсор з речей і натисни ще раз.")), None
        found, unknown = bag.recognise(answer, icons)
    except (OSError, ValueError, KeyError) as error:
        print(f"inventory error: {error}", flush=True)
        return message_card(t("Екран не прочитано"), str(error), "worse"), None
    return None, (found, unknown, russian)


def price_check(store, text, game):
    """One key press: (card, None) for currency and problems, (None, details for the window) for gear."""
    item = parse_item(text, game)
    entry = store.book.for_item_text(text) if store.book else None
    if entry and (not item or not (item["category"] or item["name"])):
        return price_card(store.book, [], entry), None
    if not item:
        return message_card(t("Предмет не знайдено"), t("Наведи курсор на річ і натисни клавішу ще раз."), "same"), None
    price = store.book.price_label(entry) if entry and item["name"] else None
    return None, (item, store.book.league if store.book else None, price, source_note(store.book) if price else "")


def read_choice(choices, reader, area):
    """What the open "Select One" window shows, or None: then the key belongs to the atlas."""
    try:
        return choices.look(lambda: reader.read(*area))
    except Exception as error:  # A bad look must not stop the overlay.
        print(f"choice not read: {error}", flush=True)
        return None


def find_branch(guide, reader, area, others=False):
    """Where the branch of the player's strategy is in the game window, or None."""
    try:
        return guide.find(lambda shape: reader.tree(*area, shape), others)
    except Exception as error:  # A bad look must not stop the overlay.
        print(f"atlas not read: {error}", flush=True)
        return None


def follow_branch(guide, reader, area, place, hide):
    """The same place while the tree is there, a new one after it was moved, None when it is closed."""
    branch, zoom, first = place
    try:
        if reader.still(*area, zoom, *first, guide.shape(branch)) >= SURE:
            return place
        hide()  # The rings must not be taken for the tree.
        time.sleep(0.08)
        answer = reader.tree(*area, guide.shape(branch))
        return (branch, answer["zoom"], (answer["x"], answer["y"])) if answer["score"] >= SURE else None
    except Exception as error:  # A bad look must not stop the overlay.
        print(f"atlas not followed: {error}", flush=True)
        return None


def read_atlas_choice(guide, reader, area, node):
    """The box of the option the strategy takes in a node of the atlas, or None while it is not on the screen."""
    try:
        number = guide.atlas.wanted(guide.nodes(), guide.text)[node][0]
        return framed_option(reader.read(*area), [text for _, text in guide.atlas.options[node]], number,
                             guide.atlas.nodes[node].text, guide.atlas.nodes[node].name)
    except Exception as error:  # A bad look must not stop the overlay.
        print(f"atlas choice not read: {error}", flush=True)
        return None


def unregister_keys(hotkeys):
    for index in range(1, len(hotkeys) + 1):
        user32.UnregisterHotKey(None, index)


def worker(events, commands, stop, hotkeys, profile, use_log, game="poe1", follow_game=False, store=None,
           map_rules=None, guide=None, atlas_step=lambda: "off"):
    reader = ScreenReader()
    choices = ChoiceGuide() if game == "poe2" else None
    message = W.MSG()
    user32.PeekMessageW(C.byref(message), None, 0, 0, 0)
    registered = False
    busy = []
    asked_switch = None
    areas = None
    try:
        engine = Engine(profile, game=game, map_rules=map_rules)
        engine.refresh()
        events.put(("ready", engine.path.name) if engine.path else ("need_build", None))
        events.put(("gear_state", engine.gear_state()))
        next_check = 0
        while not stop.is_set():
            while not commands.empty():
                command = commands.get_nowait()
                if command[0] == "settings":
                    if registered:
                        unregister_keys(hotkeys)
                        registered = False
                    _, hotkeys, engine.profile = command
                    busy = []
                elif command[0] == "atlas_check":
                    area, place = command[1:]
                    if registered and area == foreground_area():
                        events.put(("atlas_place", (place, follow_branch(guide, reader, area, place, lambda: events.put(("atlas_lost", None))))))
                    else:  # Another window is in front: the answer waits for the game.
                        events.put(("atlas_place", (place, place)))
                elif command[0] == "atlas_choice":
                    area, node = command[1:]
                    if registered and area == foreground_area():
                        events.put(("atlas_choice", (area, node, read_atlas_choice(guide, reader, area, node))))
                    else:
                        events.put(("atlas_choice", (area, node, None)))
                else:
                    run_gear_command(engine, command, events)
            foreground, game_exe = foreground_game()
            active = foreground == game
            if follow_game and foreground and foreground != game and foreground != asked_switch:
                asked_switch = foreground
                events.put(("switch_game", foreground))
            if active and use_log and engine.log is None:
                engine.attach_log(game_exe)
                use_log = engine.log is not None
                if use_log:
                    try:
                        areas = AreaLog(engine.log.path)
                    except OSError as error:
                        print(f"areas unavailable: {error}", flush=True)
            if active != registered:
                registered = active
                if active:
                    events.put(("active", foreground_area()))
                    failed = [index for index, key in enumerate(hotkeys)
                              if not user32.RegisterHotKey(None, index + 1, MOD_NOREPEAT, key)]
                    if failed != busy:
                        busy = failed
                        events.put(("keys_busy", failed))
                else:
                    unregister_keys(hotkeys)
                    events.put(("hide", None))
            now = time.monotonic()
            if now >= next_check:
                next_check = now + 1
                try:
                    had_build = engine.path is not None
                    if engine.refresh():
                        events.put(("reloaded" if had_build else "ready", engine.path.name))
                        events.put(("gear_state", engine.gear_state()))
                except Exception as error:  # PoB may still be writing the file.
                    print(f"build reload failed: {error}", flush=True)
                engine.poll_log()
                if areas:
                    try:
                        for place in areas.poll():
                            events.put(("area", place))
                    except OSError as error:
                        print(f"areas unavailable: {error}", flush=True)
                        areas = None
            while user32.PeekMessageW(C.byref(message), None, 0, 0, PM_REMOVE):
                if message.message == WM_HOTKEY:
                    x, y = cursor_position()
                    extended = message.wParam == 2
                    candidate = None
                    if message.wParam == 4:
                        events.put(("hide", None))
                        time.sleep(0.08)  # Our own card must not be read back from the screen.
                        events.put(("prices", (*scan_prices(store, reader), x, y)))
                        continue
                    if message.wParam == 5:
                        try:
                            card, found = price_check(store, copy_hovered_item(), game)
                        except Exception as error:  # A single bad item must not stop the overlay.
                            print(f"price check error: {error}", flush=True)
                            card, found = message_card(t("Помилка оцінки"), t("Цей предмет не вдалося прочитати."), "worse"), None
                        events.put(("trade", found) if found else ("card", (card, x, y)))
                        continue
                    if message.wParam == 7:
                        text = copy_hovered_item()
                        entry = store.book.for_item_text(text) if store.book else None
                        if entry:
                            events.put(("farm", (entry, x, y)))
                        elif classify_item_text(text) == "empty":
                            events.put(("card", (status_card("empty"), x, y)))
                        else:
                            events.put(("card", (message_card(t("Ціни цього предмета немає"),
                                                              t("Додай його вручну у вкладці «Фарм».")), x, y)))
                        continue
                    if message.wParam == 8:
                        events.put(("notes", foreground_area()))
                        continue
                    if message.wParam == 10:
                        area, step, found, place = foreground_area(), atlas_step(), None, None
                        if choices and step in ("off", "first"):
                            events.put(("hide", None))
                            time.sleep(0.08)
                            place = find_branch(guide, reader, area)
                            found = read_choice(choices, reader, area) if not place and step == "off" else None
                            place = place or (None if found else find_branch(guide, reader, area, True))
                        events.put(("choice", (area, *found, x, y)) if found else ("atlas", (area, x, y, place)))
                        continue
                    if message.wParam == 9:
                        events.put(("hide", None))
                        time.sleep(0.08)
                        card, found = scan_bag(store, reader, game, bool(areas and areas.russian))
                        events.put(("bag", found) if found else ("card", (card, x, y)))
                        continue
                    if engine.path is None:
                        card = message_card(t("Немає білду"), t("Імпортуй персонажа в Path of Building і натисни Save."))
                    elif message.wParam == 3:
                        try:
                            candidate, card = engine.candidate_for(copy_hovered_item())
                        except Exception as error:  # A single bad item must not stop the overlay.
                            print(f"compare error: {error}", flush=True)
                            card = message_card(t("Помилка розрахунку"), t("Цей предмет не вдалося порахувати."), "worse")
                    elif message.wParam == 6:
                        try:
                            card = engine.craft_card_for(copy_hovered_item())
                        except Exception as error:  # A single bad item must not stop the overlay.
                            print(f"craft error: {error}", flush=True)
                            card = message_card(t("Помилка розрахунку"), t("Цей предмет не вдалося порахувати."), "worse")
                    else:
                        card = engine.card_for(copy_hovered_item(), extended)
                    if candidate:
                        events.put(("gear_state", engine.gear_state()))
                        events.put(("gear_candidate", candidate))
                    else:
                        events.put(("card", (card, x, y)))
            time.sleep(0.02)
    except Exception as error:
        events.put(("fatal", t("Не вдалося запустити: {error}", error=error)))
    finally:
        reader.close()
        if registered:
            unregister_keys(hotkeys)


def read_launcher_commands(events):
    """The launcher shows the window and its own messages through standard input."""
    try:
        for line in sys.stdin:
            command, _, text = line.strip().partition(" ")
            if command == "show":
                events.put(("show", None))
            elif command == "open" and text in dict(TABS):
                events.put(("show", text))
            elif command == "say":
                events.put(("say", text))
    except (OSError, ValueError):
        pass


def set_logo(root):
    """The program's own icon on every window, instead of the feather of Tk."""
    try:
        root.iconbitmap(default=str(ICON))
    except tk.TclError as error:
        print(f"icon not set: {error}", flush=True)


class Overlay:
    def __init__(self, settings=None):
        self.root = tk.Tk()
        self.root.title("PoE Item Compare")
        set_logo(self.root)
        self.root.overrideredirect(True)
        self.root.configure(bg=BG)
        self.root.geometry("10x10-3000-3000")
        self.root.attributes("-topmost", True, "-alpha", 0.97)
        self.canvas = tk.Canvas(self.root, bg=BG, highlightthickness=0, bd=0)
        self.canvas.pack()
        self.view = CardView(self.canvas, 1)
        self.root.update()
        self.hwnd = self.click_through(self.root)
        self.marks = PriceMarks(self.root, self.click_through)
        self.anchor = None
        self.stay = False
        self.hide_at = 0
        self.apply(settings or Settings())
        self.hide()

    def apply(self, settings):
        self.seconds = settings.seconds
        self.view.set_scale(screen_scale(self.root) * settings.scale / 100)

    @staticmethod
    def click_through(window):
        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
                                 | WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOPMOST)
        return hwnd

    def hide(self):
        self.marks.hide()
        user32.SetWindowPos(self.hwnd, None, 0, 0, 0, 0, SWP_HIDEWINDOW | SWP_NOACTIVATE | 0x1 | 0x2 | 0x4)
        self.anchor = None

    def draw(self, card):
        return self.view.draw(card)

    def show_prices(self, card, entries, area, x, y, label):
        """A list goes to the corner of the game window so that it does not cover the rewards."""
        if not area or not entries:
            self.show(card, x, y)
            return
        self.marks.show(area, entries, label)
        self.show(card, area[0], area[1] + area[3] // 3)
        self.stay = True
        self.hide_at = time.monotonic() + PRICE_SECONDS

    def show(self, card, x, y):
        self.stay = False
        width, height = self.draw(card)
        left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        right = left + user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        bottom = top + user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        px = x + 24 if x + 24 + width <= right else x - width - 24
        py = max(top, min(y - height // 2, bottom - height))
        self.root.geometry(f"{width}x{height}+{max(left, px)}+{py}")
        self.root.update()
        user32.SetWindowPos(self.hwnd, W.HWND(HWND_TOPMOST), max(left, px), py, width, height,
                            SWP_NOACTIVATE | SWP_SHOWWINDOW)
        self.anchor = (x, y)
        self.hide_at = time.monotonic() + self.seconds

    def tick_visibility(self):
        if not self.anchor:
            return
        x, y = cursor_position()
        moved = max(abs(x - self.anchor[0]), abs(y - self.anchor[1])) > CURSOR_LEAVE_PX
        if (moved and not self.stay) or time.monotonic() >= self.hide_at:
            self.hide()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hotkey", choices=KEYS)
    parser.add_argument("--extended-hotkey", choices=KEYS)
    parser.add_argument("--equip-hotkey", choices=KEYS)
    parser.add_argument("--price-hotkey", choices=KEYS)
    parser.add_argument("--trade-hotkey", choices=KEYS)
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--game", default="poe1", choices=GAMES)
    parser.add_argument("--window", default="gear", choices=[*dict(TABS), "minimized"], help="what to show at the start")
    parser.add_argument("--no-log", action="store_true", help="do not read the game's Client.txt")
    parser.add_argument("--parent-pid", type=int, help="exit when this launcher process ends")
    args = parser.parse_args()
    parent = kernel32.OpenProcess(SYNCHRONIZE, False, args.parent_pid) if args.parent_pid else None
    settings = Settings()
    for action, key in zip(ACTIONS, (args.hotkey, args.extended_hotkey, args.equip_hotkey, args.price_hotkey,
                                     args.trade_hotkey)):
        if key:
            settings.set_key(action, key)
    if args.profile:
        settings.profile = args.profile
    set_language(settings.language)
    C.windll.user32.SetProcessDPIAware()
    # Without its own name the taskbar groups the window with other Python programs.
    C.windll.shell32.SetCurrentProcessExplicitAppUserModelID(C.c_wchar_p(PROGRAM_ID))
    overlay = Overlay(settings)
    events, commands, stop = queue.Queue(), queue.Queue(), threading.Event()
    game = GAMES[args.game]

    def open_pob():
        # The launcher focuses a running PoB or starts it; standalone runs start it directly.
        if args.parent_pid:
            print("OPEN_POB", flush=True)
            return
        try:
            subprocess.Popen([str(game.pob_dir / game.pob_exe)], cwd=game.pob_dir)
        except OSError as error:
            window.gear.set_message(t("Не вдалося відкрити PoB: {error}", error=error), WARN)

    language = [settings.language]

    def settings_changed():
        try:
            settings.save()
        except OSError as error:
            print(f"settings not saved: {error}", flush=True)
        if settings.language != language[0]:
            language[0] = settings.language
            farm.save()
            window.options.ask_restart()
            print("LANGUAGE", flush=True)  # The launcher starts the overlay again in the new language.
            return
        overlay.apply(settings)
        commands.put(("settings", settings.codes(), settings.profile))

    closed = []

    def close():
        closed.append(True)
        overlay.root.destroy()

    def tell_launcher(command):
        user32.AllowSetForegroundWindow(-1)  # Its answer is a window of another process.
        print(command, flush=True)

    map_rules = MapRules(game.user_dir / "maps.json")
    notes, farm = Notes(game.user_dir / "notes.json"), FarmLog(game.user_dir / "farm.json")
    note = NoteWindow(overlay.root, overlay.click_through, screen_scale(overlay.root))
    guide = AtlasGuide(game.user_dir / "atlas_guide.json", args.game)
    marks = AtlasMarks(overlay.root, guide, overlay.click_through, screen_scale(overlay.root))
    choice = ChoiceMark(overlay.root, overlay.click_through, screen_scale(overlay.root))
    window = MainWindow(overlay.root, f"PoE Item Compare · {game.name}", settings, commands.put, open_pob,
                        settings_changed, args.game, map_rules, notes, farm, lambda: note.refresh(notes),
                        close=close, tell=tell_launcher if args.parent_pid else None, atlas_guide=guide)
    window.strategies.guide_changed = marks.off
    panel = window.gear
    store = PriceStore(args.game, game.user_dir)
    window.prices.set_book(store.book, store.error)
    window.upgrades.set_league(store.book and store.book.league)
    window.set_book(store.book)
    if args.parent_pid:
        taskbar_identity(window.win, ROOT.parent / "PoE Item Compare.exe")
    if args.window == "minimized":
        window.minimize()
    else:
        window.present(args.window)

    def keep_prices():
        while not stop.is_set():
            if store.refresh() or store.error:
                events.put(("prices_loaded", None))
            stop.wait(60)

    threading.Thread(target=keep_prices, daemon=True).start()
    thread = threading.Thread(target=worker, args=(events, commands, stop, settings.codes(), settings.profile, not args.no_log,
                                    args.game, bool(args.parent_pid), store, map_rules, guide, lambda: marks.step),
                              daemon=True)
    thread.start()
    if args.parent_pid:
        threading.Thread(target=read_launcher_commands, args=(events,), daemon=True).start()
    print("This product isn't affiliated with or endorsed by Grinding Gear Games in any way.", flush=True)
    print("The clipboard is read once per key press.", flush=True)
    if not args.no_log:
        print("Client.txt is read only to count maps and to remind about outdated data (turn off: --no-log).", flush=True)
    print(f"Game: {game.name}. Loading the build...", flush=True)

    def tick():
        try:
            while True:
                kind, value = events.get_nowait()
                if kind == "card":
                    overlay.show(*value)
                elif kind == "hide":
                    overlay.hide()
                    note.suspend()
                    marks.suspend()
                    choice.hide()
                elif kind == "active":
                    note.refresh(notes, value)
                    marks.resume(value)
                elif kind == "notes":
                    note.toggle(notes, value)
                elif kind == "choice":
                    area, name, boxes, chosen, x, y = value
                    note.refresh(notes)
                    if boxes:
                        choice.show(area, boxes)
                    elif chosen:
                        overlay.show(message_card(name, t("Рядок зі своїм варіантом не прочитано. Прибери з нього курсор і натисни ще раз.")), x, y)
                    else:
                        overlay.show(message_card(name, t("Спершу вибери варіант у вкладці «Білди», і програма обведе його тут.")), x, y)
                elif kind == "atlas":
                    area, x, y, place = value
                    note.refresh(notes)
                    marks.key = settings.keys["atlas"]
                    choice.hide()
                    if not marks.press(area, x, y, place):
                        text = (t("Вибери гілку у вкладці «Стратегії»: відкрий картку й натисни її біля «Підсвітити в грі». Варіанти «Select One» вибирай у вкладці «Білди».")
                                if guide.atlas else t("Дерево атласу є тільки для PoE 2."))
                        overlay.show(message_card(t("Нічого підсвічувати"), text), x, y)
                elif kind == "atlas_lost":
                    marks.rings.withdraw()
                elif kind == "atlas_place":
                    marks.checked(*value)
                elif kind == "atlas_choice":
                    area, node, box = value
                    if marks.seen(node, box) and box:
                        choice.show(area, [box])
                    elif marks.step == "on":
                        choice.hide()
                elif kind == "farm":
                    entry, x, y = value
                    text = window.farm.add(entry)
                    count = f" ×{entry['count']}" if entry["count"] > 1 else ""
                    overlay.show({"prices": [], "note": text, "tone": "better", "title": "",
                                  "hovered": {"title": f"+ {entry['title']}{count}",
                                              "price": store.book.price_label(entry)}}, x, y)
                elif kind == "bag":
                    window.farm.show_bag(*value)
                    window.present("farm", True)
                elif kind == "area":
                    window.farm.entered(*value)
                    marks.off()
                elif kind == "ready":
                    window.notify("build", "")
                    print(f"BUILD {value}", flush=True)
                    keys = [f"{settings.keys[action]} {t(text)}" for action, text in KEY_HINTS[:5]]
                    print("READY " + t("Наведи курсор на річ у грі: {keys}.", keys=", ".join(keys)), flush=True)
                elif kind == "gear_state":
                    panel.update_state(value)
                    window.upgrades.set_ready(bool(value))
                    panel.set_message(t("Файл PoB не змінюється"))
                elif kind == "gear_candidate":
                    overlay.hide()
                    panel.show_candidate(value)
                    window.present("gear", True)
                elif kind == "upgrades":
                    window.upgrades.show(*value)
                elif kind == "gear_message":
                    panel.set_message(value, WARN)
                elif kind == "trade":
                    overlay.hide()
                    window.trade.show_item(*value)
                    window.present("trade", True)
                elif kind == "show":
                    window.present(value or window.current)
                    window.win.focus_force()
                elif kind == "say":
                    window.notify("launcher", value)
                elif kind == "keys_busy":
                    names = [settings.keys[ACTIONS[index]] for index in value]
                    window.options.show_busy(names)
                    window.notify("keys", window.options.busy["text"])
                elif kind == "prices":
                    card, entries, area, x, y = value
                    note.refresh(notes)
                    marks.resume()
                    overlay.show_prices(card, entries, area, x, y, store.book.price_label if store.book else str)
                elif kind == "prices_loaded":
                    window.prices.set_book(store.book, store.error)
                    window.upgrades.set_league(store.book and store.book.league)
                    window.set_book(store.book)
                elif kind == "switch_game":
                    print(f"SWITCH_GAME {value}", flush=True)
                elif kind == "need_build":
                    window.notify("build", t("Імпортуй персонажа в Path of Building і натисни Save."))
                    print("NEED_BUILD", flush=True)
                elif kind == "reloaded":
                    print(f"RELOADED {value}", flush=True)
                elif kind == "fatal":
                    print(value, flush=True)
                    overlay.root.destroy()
                    return
        except queue.Empty:
            pass
        if closed:
            return
        if parent and kernel32.WaitForSingleObject(parent, 0) == WAIT_OBJECT_0:
            overlay.root.destroy()
            return
        node = marks.watch(*cursor_position())
        if node:
            commands.put(("atlas_choice", marks.area, node))
        elif place := marks.check():
            commands.put(("atlas_check", marks.area, place))
        overlay.tick_visibility()
        overlay.root.after(30, tick)

    overlay.root.after(30, tick)
    try:
        overlay.root.mainloop()
    except KeyboardInterrupt:
        pass
    stop.set()
    farm.pause()
    thread.join(timeout=1)
    if closed:
        sys.exit(CLOSED_BY_PLAYER)


if __name__ == "__main__":
    main()
