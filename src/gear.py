"""Stores gear changes made in the overlay, separately from the Path of Building file."""
import json
import os
import pathlib
import time
import uuid


def new_entry(slot, raw, name, replaced, base_item):
    return {
        "id": uuid.uuid4().hex, "slot": slot, "raw": raw, "name": name,
        "replaced": replaced, "base_item": base_item, "time": time.time(),
    }


def reconcile(entries, base_gear):
    """Keep a change only while PoB still holds the same item in that slot."""
    return [entry for entry in entries if base_gear.get(entry["slot"], "") == entry["base_item"]]


class GearStore:
    def __init__(self, path):
        self.path = pathlib.Path(path)
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}

    def entries(self, build_name):
        return list(self.data.get(build_name, []))

    def save(self, build_name, entries):
        if entries:
            self.data[build_name] = entries
        else:
            self.data.pop(build_name, None)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, self.path)
