"""Checks that every interface text goes through t() and has an English and a Russian version."""
import pathlib
import re
import sys
import tkinter as tk

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
import tempfile  # noqa: E402

import i18n  # noqa: E402
from games import slot_label  # noqa: E402
from main_window import MainWindow  # noqa: E402
from settings import Settings  # noqa: E402
from texts import OTHER_FILES, SRC, all_texts, constants  # noqa: E402

FIELDS = re.compile(r"\{\w+\}")
ONLY_UKRAINIAN = re.compile("[іїєґ]", re.I)
# Console tool, and group names that are translated where they are drawn.
NOT_SHOWN = {("compare.py", "render"), ("games.py", "slot_group")}
checks = []


def check(name, condition, detail=""):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}" + ("" if condition else f": {detail}"))


def shown_texts(widget):
    found = []
    for child in widget.winfo_children():
        if isinstance(child, (tk.Label, tk.Button)):
            found.append(str(child.cget("text")))
        if isinstance(child, tk.Canvas):
            found += [child.itemcget(item, "text") for item in child.find_all() if child.type(item) == "text"]
        found += shown_texts(child)
    return found


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    texts = all_texts()
    for language in ("en", "ru"):
        table = i18n.load(language)
        check(f"{language}: every text is translated", not set(texts) - set(table), sorted(set(texts) - set(table))[:5])
        check(f"{language}: no leftovers", not set(table) - set(texts), sorted(set(table) - set(texts))[:5])
        wrong = [key for key, value in table.items() if sorted(FIELDS.findall(key)) != sorted(FIELDS.findall(value))]
        check(f"{language}: same fields", not wrong, wrong[:5])
        pattern = re.compile("[а-яіїєґ]", re.I) if language == "en" else ONLY_UKRAINIAN
        wrong = [value for value in table.values() if pattern.search(value)]
        check(f"{language}: no other language inside", not wrong, wrong[:5])

    loose = []
    for path in sorted(SRC.glob("*.py")):
        if path.name not in OTHER_FILES:
            loose += [(path.name, line, text) for text, line, wrapped, function in constants(path)
                      if function and not wrapped and (path.name, function) not in NOT_SHOWN]
    check("no text outside t()", not loose, loose[:5])

    root = tk.Tk()
    root.withdraw()
    with tempfile.TemporaryDirectory() as folder:
        for language, ring in (("uk", "Кільце 1"), ("en", "Ring 1"), ("ru", "Кольцо 1")):
            i18n.set_language(language)
            check(f"{language}: slot name", slot_label("Ring 1") == ring)
            for game in ("poe1", "poe2"):
                window = MainWindow(root, "x", Settings(pathlib.Path(folder) / "ui.json"), lambda c: None, lambda: None, game=game)
                window.farm.show_bag({}, 2)
                window.strategies.start_form()
                if window.strategies.atlas:
                    window.strategies.edit_tree()
                texts_seen = [text for text in shown_texts(window.win) if text not in dict(i18n.LANGUAGES).values()
                              and not text.startswith("Мова / Language")]
                window.farm.name.set(i18n.t("Ритуал"))
                check(f"{language} {game}: farm strategy is saved the same way", window.farm.current_name() == "Ритуал")
                window.win.destroy()
                check(f"{language} {game}: window has texts", len(texts_seen) > 40)
                if language != "uk":
                    pattern = re.compile("[а-яіїєґ]", re.I) if language == "en" else ONLY_UKRAINIAN
                    wrong = [text for text in texts_seen if pattern.search(text)]
                    check(f"{language} {game}: nothing left untranslated", not wrong, wrong[:8])
    i18n.set_language("uk")
    root.destroy()
    failed = checks.count(False)
    print(f"\nfailed: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
