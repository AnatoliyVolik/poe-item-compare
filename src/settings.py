"""Player's choices, shared by both games and kept between updates."""
import json
import os
import pathlib

from games import ROOT
from i18n import LANGUAGES, system_language

KEYS = [f"F{n}" for n in range(2, 13)]
ACTIONS = ("compare", "details", "equip", "prices", "trade", "craft", "farm", "notes", "bag", "atlas")  # Same order as the hotkey numbers in the overlay.
DEFAULTS = {"keys": {"compare": "F8", "details": "F9", "equip": "F10", "prices": "F7", "trade": "F6",
                     "craft": "F5", "farm": "F4", "notes": "F3", "bag": "F2", "atlas": "F11"},
            "profile": "balanced", "scale": 100, "seconds": 12, "language": "uk"}
ALLOWED = {"profile": ("balanced", "dps", "defence"), "scale": (90, 100, 120, 140), "seconds": (8, 12, 20),
           "language": tuple(key for key, _ in LANGUAGES)}


class Settings:
    def __init__(self, path=None):
        self.path = pathlib.Path(path or ROOT / ".pob-user" / "ui.json")
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        saved = saved if isinstance(saved, dict) else {}
        keys = saved.get("keys")
        if isinstance(keys, dict):
            # Files from older versions lack newer actions; those get a key nobody uses yet.
            for action in ACTIONS:
                if action not in keys:
                    free = [DEFAULTS["keys"][action], *KEYS]
                    keys = {**keys, action: next(key for key in free if key not in keys.values())}
        good = (isinstance(keys, dict) and set(keys) == set(ACTIONS) and all(key in KEYS for key in keys.values())
                and len(set(keys.values())) == len(ACTIONS))
        self.keys = dict(keys if good else DEFAULTS["keys"])
        for name, allowed in ALLOWED.items():
            value = saved.get(name)
            setattr(self, name, value if value in allowed else DEFAULTS[name])
        if not self.path.is_file():
            self.language = system_language()  # Files without a language come from the Ukrainian-only versions.

    def set_key(self, action, key):
        """A key already in use is swapped, so two actions never share one."""
        for other, used in self.keys.items():
            if used == key:
                self.keys[other] = self.keys[action]
        self.keys[action] = key

    def codes(self):
        return [0x70 + int(self.keys[action][1:]) - 1 for action in ACTIONS]

    def save(self):
        data = {"keys": self.keys, **{name: getattr(self, name) for name in ALLOWED}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data), encoding="utf-8")
        os.replace(temporary, self.path)
