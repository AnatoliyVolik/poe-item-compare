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
from game_log import GameLog, log_path_for  # noqa: E402
from gear import GearStore, new_entry, reconcile  # noqa: E402
from gear_panel import GearPanel  # noqa: E402
from translate import looks_russian, translator_for  # noqa: E402
from games import GAMES, game_for_window, slot_label, weapon_set  # noqa: E402
from price_panel import PriceMarks, PricePanel, source_note  # noqa: E402
from prices import PriceStore  # noqa: E402
from screen_text import ScreenReader  # noqa: E402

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

COLORS = {"better": "#4ade80", "worse": "#f87171", "mixed": "#fbbf24", "same": "#a1a1aa"}
BG, FG, MUTED, WARN = "#15151a", "#f4f4f5", "#a1a1aa", "#fbbf24"
APPROXIMATE_TYPES = ("Flask", "Tincture", "Jewel")
CARD_SECONDS = 12
CURSOR_LEAVE_PX = 160
MAX_SLOTS = 3
PER_WEAPON_SET = 2
PRICE_ROWS = 12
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


def message_card(title, body, tone="mixed"):
    return {"title": title, "rows": [], "note": body, "tone": tone}


def status_card(status):
    if status == "language":
        return message_card("Мова не підтримується", "Переключи гру на англійську або російську.")
    if status == "untranslated":
        return message_card("Не вдалося перекласти", "Базовий тип цього предмета немає в словнику.")
    return message_card("Предмет не знайдено", "Наведи курсор на річ в інвентарі.", "same")


def build_card(result, build_time, now=None):
    if "error" in result:
        return message_card("Не порівнюється", "Цей предмет не можна вдягнути або PoB його не знає.")
    if not result["options"]:
        return message_card(result["item"], "У поточному білді немає слота для цього предмета.", "same")
    rows = []
    best = result["options"][0]
    for option in shown_options(result["options"]):
        rows.append({
            "slot": slot_label(option["slot"]), "replaces": option["replaces"] or "порожній слот",
            "verdict": option["verdict"], "label": LABELS[option["verdict"]],
            "dps": option["dps_pct"], "ehp": option["ehp_pct"], "warnings": option["warnings"][:3],
            "best": option is best, "set": weapon_set(option["slot"]),
        })
    minutes = int(((now or time.time()) - build_time) // 60)
    age = "щойно" if minutes < 1 else f"{minutes} хв тому"
    note = f"Білд збережено: {age}"
    if result.get("activation"):
        note = "Ефект при активації: F9. " + note
    elif result["type"].startswith(APPROXIMATE_TYPES):
        note = "Оцінка приблизна для цього типу. " + note
    return {"title": result["item"], "rows": rows, "note": note, "tone": best["verdict"]}


def build_extended_card(result, build_time, now=None):
    base = build_card(result, build_time, now)
    if "error" in result or not result["options"]:
        return base
    best = result["options"][0]
    activation = result.get("activation")
    target = activation or best["after"]
    headline = next(row for row in base["rows"] if row["best"])
    subtitle = "Якщо активувати цей предмет" if activation else f"{slot_label(best['slot'])} · {best['replaces'] or 'порожній слот'}"
    others = [
        f"{row['slot']}: {row['label']}  DPS {row['dps']:+.1f}%  EHP {row['ehp']:+.1f}%"
        for row in base["rows"] if row is not headline
    ]
    effects = [f"+ {name}" for name in best["effects_gained"]] + [f"− {name}" for name in best["effects_lost"]]
    return {
        "title": result["item"], "subtitle": subtitle, "rows": [], "groups": stat_groups(result["before"] if activation else best["before"], target),
        "headline": headline, "others": others, "effects": effects,
        "warnings": headline["warnings"], "unsupported": result.get("unsupported", [])[:4],
        "unsupported_more": max(0, len(result.get("unsupported", [])) - 4),
        "note": base["note"].replace("Ефект при активації: F9. ", ""), "tone": headline["verdict"],
    }


def newest_build(game="poe1"):
    builds = GAMES[game].pob_dir / "Builds"
    files = sorted(builds.rglob("*.xml"), key=lambda path: path.stat().st_mtime)
    return files[-1] if files else None


class Engine:
    def __init__(self, profile, store_path=None, game="poe1"):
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

    def prepare(self, text):
        """Returns (status, English item text, untranslated Russian lines, Russian title or None)."""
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

    def candidate_for(self, text):
        """Returns (candidate, None) for the gear panel or (None, message card)."""
        status, text, missed, title = self.prepare(text)
        if status != "ok":
            return None, status_card(status)
        result = self.comparator.compare(text, self.profile)
        if title and "error" not in result:
            result["item"] = title
        if "error" in result:
            return None, message_card("Не порівнюється", "Цей предмет не можна вдягнути або PoB його не знає.")
        if not result["options"]:
            return None, message_card(result["item"], "У поточному білді немає слота для цього предмета.", "same")
        options = [{
            "slot": option["slot"], "replaces": option["replaces"], "verdict": option["verdict"],
            "label": LABELS[option["verdict"]], "dps": option["dps_pct"], "ehp": option["ehp_pct"],
            "warnings": option["warnings"][:2],
        } for option in sorted(result["options"], key=lambda o: weapon_set(o["slot"]))]
        return {"raw": text, "item": result["item"], "title": title, "options": options,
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
            card["note"] = f"Змін поза PoB: {len(self.entries)}. {card['note']}"
        text = self.log.stale_text() if self.log else None
        if text:
            card["note"] = f"{text}\n{card['note']}"
            card["stale"] = True
        return card

    def card_for(self, text, extended=False):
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
            if missed:
                card["note"] = f"Не перекладено рядків: {len(missed)}, вони не враховані. {card['note']}"
            return self.with_reminder(card)
        except Exception as error:  # A single bad item must not stop the overlay.
            print(f"compare error: {error}", flush=True)
            return message_card("Помилка розрахунку", "Цей предмет не вдалося порахувати.", "worse")


def cursor_position():
    point = W.POINT()
    user32.GetCursorPos(C.byref(point))
    return point.x, point.y


def run_gear_command(engine, command, events):
    kind = command[0]
    if engine.path is None:
        events.put(("gear_message", "Спершу збережи білд у PoB"))
        return
    try:
        if kind == "equip":
            if not engine.equip(command[1], command[2], command[3] if len(command) > 3 else None):
                events.put(("gear_message", "Цю річ не вдалося вдягнути в цей слот"))
        elif kind == "undo":
            engine.undo(command[1])
        elif kind == "undo_last":
            engine.undo_last()
        elif kind == "revert_all":
            engine.revert_all()
        events.put(("gear_state", engine.gear_state()))
    except Exception as error:  # A failed change must not stop the overlay.
        print(f"gear error: {error}", flush=True)
        events.put(("gear_message", "Не вдалося застосувати зміну"))


def price_card(book, entries, hovered=None):
    """Card for F7: what is on the screen, most valuable first; a hovered item comes on its own line."""
    rows = [{"title": entry["title"] + (f" ×{entry['count']}" if entry["count"] > 1 else ""),
             "price": book.price_label(entry)} for entry in entries[:PRICE_ROWS]]
    more = len(entries) - len(rows)
    note = source_note(book)
    if more > 0:
        note = f"і ще {more}. " + note
    if any(entry["unsure"] or entry["thin"] for entry in entries + ([hovered] if hovered else [])):
        note = "≈: мало угод або текст прочитано невпевнено. " + note
    single = None
    if hovered:
        count = hovered["count"]
        each = f" ({count} × {book.format(hovered['value'])})" if count > 1 else ""
        single = {"title": hovered["title"], "price": book.price_label(hovered) + each}
    return {"prices": rows, "hovered": single, "note": note, "tone": "better" if rows or single else "same",
            "title": "Найдорожче на екрані" if len(rows) > 1 else "Ціна"}


def scan_prices(store, reader, copy=copy_hovered_item, area=foreground_area):
    """One F7 press: one Ctrl+C for the hovered item and one look at the game window."""
    if not store.book:
        return message_card("Цін ще немає", f"Не вдалося завантажити: {store.error or 'зачекай кілька секунд'}"), [], None
    hovered = store.book.for_item_text(copy())
    box = area()
    try:
        entries = store.book.find(reader.read(*box))
    except (OSError, ValueError) as error:
        print(f"screen read error: {error}", flush=True)
        if not hovered:
            return message_card("Екран не прочитано", str(error), "worse"), [], None
        entries = []
    if not entries and not hovered:
        return message_card("Знайомих назв не видно", "Відкрий вікно з назвами нагород або наведи курсор на предмет "
                                                     "і натисни F7 ще раз."), [], None
    return price_card(store.book, entries, hovered), entries, box


def worker(events, commands, stop, hotkeys, profile, use_log, game="poe1", follow_game=False, store=None):
    reader = ScreenReader()
    message = W.MSG()
    user32.PeekMessageW(C.byref(message), None, 0, 0, 0)
    registered = False
    asked_switch = None
    try:
        engine = Engine(profile, game=game)
        engine.refresh()
        events.put(("ready", engine.path.name) if engine.path else ("need_build", None))
        events.put(("gear_state", engine.gear_state()))
        next_check = 0
        while not stop.is_set():
            while not commands.empty():
                run_gear_command(engine, commands.get_nowait(), events)
            foreground, game_exe = foreground_game()
            active = foreground == game
            if follow_game and foreground and foreground != game and foreground != asked_switch:
                asked_switch = foreground
                events.put(("switch_game", foreground))
            if active and use_log and engine.log is None:
                engine.attach_log(game_exe)
                use_log = engine.log is not None
            if active != registered:
                if active:
                    results = [user32.RegisterHotKey(None, index, MOD_NOREPEAT, key)
                               for index, key in enumerate(hotkeys, start=1)]
                    registered = all(results)
                    if not registered:
                        for index in range(1, len(hotkeys) + 1):
                            user32.UnregisterHotKey(None, index)
                        events.put(("fatal", "Клавішу вже зайняла інша програма. Вибери іншу через "
                                             "--hotkey, --extended-hotkey, --equip-hotkey або --price-hotkey."))
                        return
                else:
                    for index in range(1, len(hotkeys) + 1):
                        user32.UnregisterHotKey(None, index)
                    registered = False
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
                    if engine.path is None:
                        card = message_card("Немає білду", "Імпортуй персонажа в Path of Building і натисни Save.")
                    elif message.wParam == 3:
                        try:
                            candidate, card = engine.candidate_for(copy_hovered_item())
                        except Exception as error:  # A single bad item must not stop the overlay.
                            print(f"compare error: {error}", flush=True)
                            card = message_card("Помилка розрахунку", "Цей предмет не вдалося порахувати.", "worse")
                    else:
                        card = engine.card_for(copy_hovered_item(), extended)
                    if candidate:
                        events.put(("gear_state", engine.gear_state()))
                        events.put(("gear_candidate", candidate))
                    else:
                        events.put(("card", (card, x, y)))
            time.sleep(0.02)
    except Exception as error:
        events.put(("fatal", f"Не вдалося запустити: {error}"))
    finally:
        reader.close()
        if registered:
            for index in range(1, len(hotkeys) + 1):
                user32.UnregisterHotKey(None, index)


def read_launcher_commands(events):
    """The tray app asks for the gear window through standard input."""
    try:
        for line in sys.stdin:
            if line.strip() == "open_gear":
                events.put(("open_gear", None))
            elif line.strip() == "open_prices":
                events.put(("open_prices", None))
    except (OSError, ValueError):
        pass


class Overlay:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("PoE Item Compare")
        self.root.overrideredirect(True)
        self.root.configure(bg=COLORS["same"])
        self.root.geometry("10x10-3000-3000")
        self.root.attributes("-topmost", True, "-alpha", 0.96)
        self.frame = tk.Frame(self.root, bg=BG, padx=12, pady=9)
        self.frame.pack(padx=2, pady=2)
        self.root.update()
        self.hwnd = self.click_through(self.root)
        self.marks = PriceMarks(self.root, self.click_through)
        self.anchor = None
        self.stay = False
        self.hide_at = 0
        self.hide()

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

    def label(self, parent, text, color=FG, size=10, bold=False, **grid):
        font = ("Segoe UI", size, "bold" if bold else "normal")
        widget = tk.Label(parent, text=text, fg=color, bg=BG, font=font, anchor="w", justify="left", wraplength=340)
        widget.grid(sticky="w", **grid)
        return widget

    def draw(self, card):
        for child in self.frame.winfo_children():
            child.destroy()
        self.root.configure(bg=COLORS[card["tone"]])
        if "groups" in card:
            self.draw_extended(card)
            return
        if "prices" in card:
            self.draw_prices(card)
            return
        self.label(self.frame, card["title"], size=11, bold=True, row=0, column=0, columnspan=2)
        sets = sorted({entry.get("set", 0) for entry in card["rows"]})
        if len(sets) > 1:
            # Weapons: one column per weapon set.
            for column, number in enumerate(sets):
                box = tk.Frame(self.frame, bg=BG)
                box.grid(row=1, column=column, sticky="nw", padx=(0 if column == 0 else 22, 0))
                self.label(box, f"Сет {number}" if number else "Інше", FG, 10, True, row=0, column=0,
                           columnspan=2, pady=(6, 0))
                self.draw_rows(box, [entry for entry in card["rows"] if entry.get("set", 0) == number], 1, True)
        else:
            box = tk.Frame(self.frame, bg=BG)
            box.grid(row=1, column=0, columnspan=2, sticky="nw")
            self.draw_rows(box, card["rows"], 0)
        if card["note"]:
            note = self.label(self.frame, card["note"], WARN if card.get("stale") else MUTED, 9,
                              row=2, column=0, columnspan=2, pady=(7, 0))
            note.configure(wraplength=340 if len(sets) < 2 else 520)

    def draw_rows(self, parent, rows, row, by_set=False):
        for entry in rows:
            color = COLORS[entry["verdict"]]
            slot = entry["slot"].split(" · сет ")[0] if by_set else entry["slot"]
            self.label(parent, entry["label"], color, 12, True, row=row, column=0, pady=(7, 0))
            self.label(parent, f"{slot} · {entry['replaces']}", MUTED, 9,
                       row=row, column=1, columnspan=2, padx=(10, 0), pady=(7, 0)).configure(wraplength=260)
            row += 1
            for offset, (name, value) in enumerate((("DPS", entry["dps"]), ("EHP", entry["ehp"]))):
                tone = COLORS["better"] if value >= 0.5 else COLORS["worse"] if value <= -0.5 else MUTED
                self.label(parent, f"{name} {value:+.1f}%", tone, 11, True,
                           row=row, column=offset, padx=(0 if offset == 0 else 10, 0))
            row += 1
            for warning in entry["warnings"]:
                self.label(parent, f"⚠ {warning}", WARN, 9, row=row, column=0, columnspan=3)
                row += 1

    def draw_prices(self, card):
        row = 0
        if card["hovered"]:
            self.label(self.frame, card["hovered"]["title"], size=11, bold=True, row=row, column=0)
            self.label(self.frame, card["hovered"]["price"], COLORS["better"], 12, True, row=row, column=1, padx=(18, 0))
            row += 1
        if card["prices"]:
            self.label(self.frame, card["title"], MUTED, 9, True, row=row, column=0, columnspan=2,
                       pady=(6 if row else 0, 2))
            row += 1
        for index, entry in enumerate(card["prices"]):
            best = index == 0 and len(card["prices"]) > 1
            color = COLORS["better"] if best else FG
            self.label(self.frame, ("★ " if best else "") + entry["title"], color, 11 if best else 10, best,
                       row=row, column=0)
            self.label(self.frame, entry["price"], color, 11 if best else 10, True, row=row, column=1, padx=(18, 0))
            row += 1
        self.label(self.frame, card["note"], MUTED, 9, row=row, column=0, columnspan=2, pady=(7, 0))

    def show_prices(self, card, entries, area, x, y, label):
        """A list goes to the corner of the game window so that it does not cover the rewards."""
        if not area or not entries:
            self.show(card, x, y)
            return
        self.marks.show(area, entries, label)
        self.show(card, area[0], area[1] + area[3] // 3)
        self.stay = True
        self.hide_at = time.monotonic() + PRICE_SECONDS

    def draw_extended(self, card):
        head = card["headline"]
        self.label(self.frame, card["title"], size=11, bold=True, row=0, column=0, columnspan=2)
        summary = tk.Frame(self.frame, bg=BG)
        summary.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.label(summary, head["label"], COLORS[head["verdict"]], 12, True, row=0, column=0)
        for column, (name, value) in enumerate((("DPS", head["dps"]), ("EHP", head["ehp"])), start=1):
            tone = COLORS["better"] if value >= 0.5 else COLORS["worse"] if value <= -0.5 else MUTED
            self.label(summary, f"{name} {value:+.1f}%", tone, 11, True, row=0, column=column, padx=(12, 0))
        self.label(self.frame, card["subtitle"], MUTED, 9, row=2, column=0, columnspan=2)

        columns = [tk.Frame(self.frame, bg=BG), tk.Frame(self.frame, bg=BG)]
        columns[0].grid(row=3, column=0, sticky="nw", pady=(6, 0))
        columns[1].grid(row=3, column=1, sticky="nw", pady=(6, 0), padx=(18, 0))
        heights, rows = [0, 0], [0, 0]
        for group in card["groups"]:
            index = 0 if heights[0] <= heights[1] else 1
            parent = columns[index]
            self.label(parent, group["title"], FG, 9, True, row=rows[index], column=0, columnspan=2, pady=(4, 0))
            rows[index] += 1
            for entry in group["rows"]:
                self.label(parent, entry["label"], MUTED, 9, row=rows[index], column=0)
                color = COLORS["better"] if entry["improved"] else COLORS["worse"]
                self.label(parent, f"{entry['old']} → {entry['new']}", color, 9,
                           row=rows[index], column=1, padx=(10, 0))
                rows[index] += 1
            heights[index] += len(group["rows"]) + 2
        if not card["groups"]:
            self.label(columns[0], "Показники не змінюються", MUTED, 9, row=0, column=0)

        row = 4
        sections = [
            ("Постійні ефекти флаконів", card["effects"], FG),
            ("Попередження", [f"⚠ {text}" for text in card["warnings"]], WARN),
            ("Інші слоти", card["others"], MUTED),
        ]
        unsupported = list(card["unsupported"])
        if card["unsupported_more"]:
            unsupported.append(f"і ще {card['unsupported_more']}")
        sections.append(("Не враховано в розрахунку", unsupported, WARN))
        for title, lines, color in sections:
            if not lines:
                continue
            self.label(self.frame, title, FG, 9, True, row=row, column=0, columnspan=2, pady=(6, 0))
            row += 1
            for line in lines:
                widget = self.label(self.frame, line, color, 9, row=row, column=0, columnspan=2)
                widget.configure(wraplength=520)
                row += 1
        if card["note"]:
            self.label(self.frame, card["note"], WARN if card.get("stale") else MUTED, 9,
                       row=row, column=0, columnspan=2, pady=(6, 0))

    def show(self, card, x, y):
        self.stay = False
        self.draw(card)
        self.root.update_idletasks()
        width, height = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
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
        self.hide_at = time.monotonic() + CARD_SECONDS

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
    parser.add_argument("--hotkey", default="F8", choices=[f"F{n}" for n in range(2, 13)])
    parser.add_argument("--extended-hotkey", default="F9", choices=[f"F{n}" for n in range(2, 13)])
    parser.add_argument("--equip-hotkey", default="F10", choices=[f"F{n}" for n in range(2, 13)])
    parser.add_argument("--price-hotkey", default="F7", choices=[f"F{n}" for n in range(2, 13)])
    parser.add_argument("--profile", default="balanced", choices=PROFILES)
    parser.add_argument("--game", default="poe1", choices=GAMES)
    parser.add_argument("--no-log", action="store_true", help="do not read the game's Client.txt")
    parser.add_argument("--parent-pid", type=int, help="exit when this launcher process ends")
    args = parser.parse_args()
    parent = kernel32.OpenProcess(SYNCHRONIZE, False, args.parent_pid) if args.parent_pid else None
    keys = (args.hotkey, args.extended_hotkey, args.equip_hotkey, args.price_hotkey)
    if len(set(keys)) != len(keys):
        parser.error("hotkeys must be different")
    C.windll.user32.SetProcessDPIAware()
    hotkeys = [0x70 + int(key[1:]) - 1 for key in keys]
    overlay = Overlay()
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
            panel.set_message(f"Не вдалося відкрити PoB: {error}", WARN)

    panel = GearPanel(overlay.root, commands.put, open_pob)
    store = PriceStore(args.game, game.user_dir)
    price_panel = PricePanel(overlay.root, f"Ціни {game.name} · PoE Item Compare")
    price_panel.set_book(store.book, store.error)

    def keep_prices():
        while not stop.is_set():
            if store.refresh() or store.error:
                events.put(("prices_loaded", None))
            stop.wait(60)

    threading.Thread(target=keep_prices, daemon=True).start()
    thread = threading.Thread(target=worker, args=(events, commands, stop, hotkeys, args.profile, not args.no_log,
                                    args.game, bool(args.parent_pid), store),
                              daemon=True)
    thread.start()
    if args.parent_pid:
        threading.Thread(target=read_launcher_commands, args=(events,), daemon=True).start()
    print("This product isn't affiliated with or endorsed by Grinding Gear Games in any way.", flush=True)
    print("Програма читає буфер обміну один раз на натискання клавіші.", flush=True)
    if not args.no_log:
        print("Лог Client.txt читається лише для нагадування про застарілі дані (вимкнути: --no-log).", flush=True)
    panel.win.title(f"Спорядження {game.name} · PoE Item Compare")
    print(f"Гра: {game.name}. Завантаження білду...", flush=True)

    def tick():
        try:
            while True:
                kind, value = events.get_nowait()
                if kind == "card":
                    overlay.show(*value)
                elif kind == "hide":
                    overlay.hide()
                elif kind == "ready":
                    print(f"Готово ({game.name}): {value}. Наведи курсор на річ у грі: {args.hotkey} коротко, "
                          f"{args.extended_hotkey} розширено, {args.equip_hotkey} вдягнути, {args.price_hotkey} ціни.", flush=True)
                elif kind == "gear_state":
                    panel.update(value)
                    panel.set_message("Файл PoB не змінюється")
                elif kind == "gear_candidate":
                    overlay.hide()
                    panel.show_candidate(value)
                elif kind == "gear_message":
                    panel.set_message(value, WARN)
                elif kind == "open_gear":
                    panel.present()
                elif kind == "prices":
                    card, entries, area, x, y = value
                    overlay.show_prices(card, entries, area, x, y, store.book.price_label if store.book else str)
                elif kind == "prices_loaded":
                    price_panel.set_book(store.book, store.error)
                elif kind == "open_prices":
                    price_panel.present()
                elif kind == "switch_game":
                    print(f"SWITCH_GAME {value}", flush=True)
                elif kind == "need_build":
                    print("NEED_BUILD", flush=True)
                elif kind == "reloaded":
                    print(f"Білд оновлено: {value}", flush=True)
                elif kind == "fatal":
                    print(value, flush=True)
                    overlay.root.destroy()
                    return
        except queue.Empty:
            pass
        if parent and kernel32.WaitForSingleObject(parent, 0) == WAIT_OBJECT_0:
            overlay.root.destroy()
            return
        overlay.tick_visibility()
        overlay.root.after(30, tick)

    overlay.root.after(30, tick)
    try:
        overlay.root.mainloop()
    except KeyboardInterrupt:
        pass
    stop.set()
    thread.join(timeout=1)


if __name__ == "__main__":
    main()
