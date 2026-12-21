"""Farming strategies the player writes down or receives from others as a text code."""
import base64
import json
import math
import re
import time
import uuid
import zlib
from urllib.parse import urlparse

from storage import read_json, write_json

PREFIX = "POEFARM1."
CODE = re.compile(re.escape(PREFIX) + r"([\w-]+={0,2})")
MAX_CODE, MAX_JSON = 40_000, 60_000
LINES = {"title": 60, "mechanic": 40, "league": 60, "author": 40, "date": 10, "link": 400}
TEXTS = {"nodes": 6000, "setup": 3000, "tips": 3000}
MAX_NODES = 400
RESULT = {"sessions": 100_000, "seconds": 1e8, "hour": 1e6}


def clean(value, limit, lines=False):
    """Plain text only: a code may come from anybody."""
    if not isinstance(value, str):
        raise ValueError("text expected")
    value = "".join(c for c in value.replace("\r\n", "\n") if c.isprintable() or (lines and c == "\n"))
    return value.strip()[:limit]


def safe_link(value):
    """An https address, or "" for anything else."""
    value = value.strip()
    if value and "://" not in value:
        value = "https://" + value
    try:
        parts = urlparse(value)
        good = parts.scheme == "https" and "." in (parts.hostname or "") and not parts.username and not re.search(r"\s", value)
    except ValueError:
        good = False
    return value if good else ""


def checked_result(value):
    """The income another player reports, or None."""
    if not isinstance(value, dict):
        return None
    result = {}
    for name, limit in RESULT.items():
        number = value.get(name)
        if isinstance(number, bool) or not isinstance(number, (int, float)) or abs(number) > limit or not math.isfinite(number):
            return None
        result[name] = number
    maps = value.get("maps")
    if type(maps) is int and 0 < maps < 1_000_000:
        result["maps"] = maps
    return result if result["sessions"] >= 1 and result["seconds"] > 0 else None


def checked_tree(value):
    """Ids of atlas nodes in the order they are taken. Whether they exist is decided when the tree is drawn."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_NODES or any(type(key) is not int or not 0 < key < 2 ** 32 for key in value):
        raise ValueError("damaged code")
    return list(dict.fromkeys(value))


def checked(data, game):
    """A strategy with every field cleaned; ValueError when it is not one."""
    if not isinstance(data, dict) or data.get("game") != game:
        raise ValueError("another game" if isinstance(data, dict) and data.get("game") in ("poe1", "poe2") else "not a strategy")
    item = {"game": game}
    item.update({name: clean(data.get(name, ""), limit) for name, limit in LINES.items()})
    item.update({name: clean(data.get(name, ""), limit, True) for name, limit in TEXTS.items()})
    item["link"] = safe_link(item["link"])
    item["tree"] = checked_tree(data.get("tree"))
    item["result"] = checked_result(data.get("result"))
    if not item["title"]:
        raise ValueError("no title")
    return item


def encode(item, result=None):
    """The code to share. `result` is the player's own income: sessions, seconds, div per hour."""
    data = {name: item[name] for name in ("game", *LINES, *TEXTS, "tree") if item.get(name)}
    if result or item.get("result"):
        data["result"] = result or item["result"]
    packed = zlib.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), 9)
    return PREFIX + base64.urlsafe_b64encode(packed).decode().rstrip("=")


def decode(text, game):
    match = CODE.search(text or "")
    if not match or len(match[1]) > MAX_CODE:
        raise ValueError("no code")
    body = match[1].rstrip("=")
    try:
        packed = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        unpacker = zlib.decompressobj()
        raw = unpacker.decompress(packed, MAX_JSON)
        if not unpacker.eof:
            raise ValueError("damaged code")
        data = json.loads(raw)
    except (zlib.error, RecursionError, ValueError) as error:
        raise ValueError("damaged code") from error
    return checked(data, game)


class Strategies:
    def __init__(self, path, game):
        self.path, self.game, self.items = path, game, []
        saved = read_json(path).get("items")
        for data in saved if isinstance(saved, list) else []:
            try:
                item = checked(data, game)
            except ValueError:
                continue
            self.items.append({**item, "id": str(data.get("id") or uuid.uuid4().hex[:8]), "own": bool(data.get("own"))})

    def save(self):
        try:
            write_json(self.path, {"items": self.items})
        except OSError as error:
            print(f"strategies not saved: {error}", flush=True)

    def by_title(self, title):
        return next((item for item in self.items if item["title"].casefold() == title.casefold()), None)

    def free_title(self, title, keep=None):
        """Sessions are matched by title, so every title is used once."""
        name, number = title, 2
        while (other := self.by_title(name)) and other["id"] != keep:
            name, number = f"{title[:LINES['title'] - 5]} ({number})", number + 1
        return name

    def put(self, data, item_id=None, own=True):
        """Adds a strategy or replaces the one with `item_id`; returns the stored one."""
        item = checked({**data, "game": self.game, "date": data.get("date") or time.strftime("%Y-%m-%d")}, self.game)
        item = {**item, "title": self.free_title(item["title"], item_id), "id": item_id or uuid.uuid4().hex[:8], "own": own}
        old = next((i for i, known in enumerate(self.items) if known["id"] == item_id), None)
        if old is None:
            self.items.insert(0, item)
        else:
            self.items[old] = item
        self.save()
        return item

    def receive(self, text):
        return self.put(decode(text, self.game), own=False)

    def remove(self, item_id):
        self.items = [item for item in self.items if item["id"] != item_id]
        self.save()
