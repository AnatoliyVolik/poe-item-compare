"""Interface language. Ukrainian is the language of the source; other languages are dictionaries next to this file."""
import ctypes
import json
import pathlib

LANGUAGES = (("uk", "Українська"), ("en", "English"), ("ru", "Русский"))
FOLDER = pathlib.Path(__file__).resolve().parent / "lang"
_table = {}


def system_language():
    """The Windows display language when we have it, else English."""
    primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
    return {0x22: "uk", 0x19: "ru"}.get(primary, "en")


def load(language):
    path = FOLDER / f"{language}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def set_language(language):
    global _table
    _table = load(language)


def t(text, **values):
    """The text in the chosen language; a missing translation falls back to Ukrainian."""
    text = _table.get(text, text)
    return text.format(**values) if values else text
