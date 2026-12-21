"""Read-only view of Client.txt, used only to say that saved build data may be old.

Nothing here may ever trigger a key press or any other game action.
"""
import pathlib
import re
import time

from i18n import t

MAX_SCAN_BYTES = 4 * 1024 * 1024
STALE_ZONES = 10
SYSTEM_LINE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) .*?\] : (.*)$")
ZONE = re.compile(r"^(?:You have entered .+\.|Вы вошли в .+)$")
LEVEL = re.compile(r"^.+ \((\w+)\) is now level (\d+)$")
# The Russian client writes the class in Russian, so these lines are matched by level order instead.
LEVEL_RU = re.compile(r"^.+ \(.+\) достигает (\d+) уровня$")


AREA = re.compile(r'Generating level \d+ area "([^"]+)" with seed (\d+)')
RUSSIAN = re.compile(r"Set Source \[[А-Яа-яЁё]")


def log_path_for(game_exe):
    return pathlib.Path(game_exe).parent / "logs" / "Client.txt"


class GameLog:
    def __init__(self, path):
        self.path = pathlib.Path(path)
        self.position = 0
        self.since = 0
        self.base_level = 0
        self.top_level = 0
        self.classes = set()
        self.zones = 0

    def reset(self, since, level, classes):
        self.since, self.base_level, self.top_level = since, level, level
        self.classes = {name for name in classes if name}
        self.zones = 0
        size = self.path.stat().st_size
        self.position = max(0, size - MAX_SCAN_BYTES)
        self._read(skip_partial=self.position > 0)

    def poll(self):
        if self.path.stat().st_size < self.position:
            self.position = 0
        self._read()

    def _read(self, skip_partial=False):
        with open(self.path, "rb") as file:
            file.seek(self.position)
            data = file.read()
        if skip_partial:
            first = data.find(b"\n")
            if first < 0:
                return
            self.position += first + 1
            data = data[first + 1:]
        end = data.rfind(b"\n")
        if end < 0:
            return
        self.position += end + 1
        for raw in data[:end].splitlines():
            self._line(raw.decode("utf-8", "replace"))

    def _line(self, line):
        match = SYSTEM_LINE.match(line)
        if not match:
            return
        stamp = time.mktime(time.strptime(match.group(1), "%Y/%m/%d %H:%M:%S"))
        if stamp < int(self.since):
            return
        text = match.group(2)
        if ZONE.match(text):
            self.zones += 1
            return
        level = LEVEL.match(text)
        if level and level.group(1) in self.classes:
            self.top_level = max(self.top_level, int(level.group(2)))
            return
        level = LEVEL_RU.match(text)
        if level and int(level.group(1)) == self.top_level + 1:
            self.top_level += 1

    def stale_text(self):
        levels = self.top_level - self.base_level
        if levels <= 0 and self.zones < STALE_ZONES:
            return None
        parts = [t("рівень +{count}", count=levels)] if levels > 0 else []
        parts.append(t("локацій: {count}", count=self.zones))
        return t("Дані могли застаріти ({parts}). Онови білд у PoB і натисни Save.", parts=", ".join(parts))


class AreaLog:
    """Areas the player enters, for the farm counter."""

    def __init__(self, path):
        self.path = pathlib.Path(path)
        size = self.path.stat().st_size
        self.position = max(0, size - MAX_SCAN_BYTES)
        self.russian = False
        self.last = (self._new() or [None])[-1]

    def _new(self):
        if self.path.stat().st_size < self.position:
            self.position = 0
        with open(self.path, "rb") as file:
            file.seek(self.position)
            data = file.read()
        end = data.rfind(b"\n") + 1
        self.position += end
        text = data[:end].decode("utf-8", "replace")
        self.russian = self.russian or bool(RUSSIAN.search(text))
        return AREA.findall(text)

    def poll(self):
        """[(area, seed)] entered since the last call; the first call also names the current area."""
        areas = self._new()
        if self.last:
            areas.insert(0, self.last)
            self.last = None
        return areas
