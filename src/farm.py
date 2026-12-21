"""Loot of farming sessions. Values are kept in the league's primary currency of poe.ninja."""
import re
import time
import uuid

from i18n import t
from storage import read_json, write_json

MECHANICS = ("Мапи", "Експедиція", "Ритуал", "Розлом", "Деліріум", "Безодня", "Делв", "Гайст", "Інкурсія", "Боси")
MAX_PAST = 200
MAX_SEEN = 60
HOME = re.compile(r"hideout|town|campsite|heisthub", re.I)
BEAT_SECONDS = 60


def mechanic_key(name):
    """Known mechanics are saved in the language of the source, so a new language does not split their totals."""
    return next((key for key in MECHANICS if t(key) == name), name)


def is_map(area):
    return area.startswith(("Map", "ExpeditionLogBook")) and not HOME.search(area)


def valid(session):
    try:
        return (isinstance(session["name"], str) and session["seconds"] >= 0 and session["started"] >= 0
                and session.get("maps", 0) >= 0 and session.get("away", 0) >= 0
                and bool(session["id"])
                and all(isinstance(i["title"], str) and i["id"] and i["value"] + i["count"] is not None
                        for i in session["items"]))
    except (TypeError, KeyError):
        return False


class FarmLog:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = path, clock
        saved = read_json(path)
        # A session that was running when the app closed waits on pause.
        self.active = saved.get("active") if valid(saved.get("active")) else None
        past = saved.get("past")
        self.past = [session for session in past if valid(session)] if isinstance(past, list) else []
        self.auto = saved.get("auto") is True
        self.stash = saved.get("stash") is not False
        skip, before = saved.get("skip"), saved.get("before")
        self.skip = [name for name in skip if isinstance(name, str)] if isinstance(skip, list) else []
        self.before = ({name: count for name, count in before.items() if isinstance(count, int)}
                       if isinstance(before, dict) else {})
        self.since, self.place, self.out_since = None, None, None
        self.beat = clock()

    def save(self):
        active = {**self.active, "seconds": self.seconds(), "away": self.away()} if self.active else None
        try:
            write_json(self.path, {"active": active, "past": self.past, "auto": self.auto, "stash": self.stash,
                                   "skip": self.skip, "before": self.before})
        except OSError as error:
            print(f"farm log not saved: {error}", flush=True)
        self.beat = self.clock()

    def keep(self):
        """Saves the running time now and then."""
        if self.running and self.clock() - self.beat >= BEAT_SECONDS:
            self.save()

    @property
    def running(self):
        return self.since is not None

    def seconds(self):
        return (self.active["seconds"] if self.active else 0) + (max(0, self.clock() - self.since) if self.running else 0)

    def away(self):
        """Seconds of the session outside towns and the hideout."""
        since = self.clock() - self.out_since if self.out_since is not None else 0
        return (self.active.get("away", 0) if self.active else 0) + max(0, since)

    def _mark(self):
        """Closes the current stretch outside and opens the next one if the player is there."""
        if self.active:
            self.active["away"] = self.away()
        out = self.running and self.place and not HOME.search(self.place[0])
        self.out_since = self.clock() if out else None
        if out and is_map(self.place[0]):
            seen = self.active.setdefault("seen", [])
            key = "/".join(self.place)
            if key not in seen:
                self.active["maps"] = self.active.get("maps", 0) + 1
                self.active["seen"] = [*seen, key][-MAX_SEEN:]

    def enter(self, area, seed):
        """The player came to another area. The same map entered again has the same seed."""
        self.place = (area, str(seed))
        self._mark()
        if self.active:
            self.save()

    def start(self, name):
        """Starts a new session or continues the paused one."""
        if not self.active:
            self.active = {"id": uuid.uuid4().hex[:8], "name": name, "started": int(self.clock()), "seconds": 0,
                           "items": []}
        if not self.running:
            self.since = self.clock()
            self._mark()
        self.save()

    def pause(self):
        if self.running:
            self.active["seconds"], self.since = self.seconds(), None
            self._mark()
            self.save()

    def rename(self, name):
        if self.active and name and name != self.active["name"]:
            self.active["name"] = name
            self.save()

    def rename_all(self, old, new):
        """A strategy got another title: its sessions follow."""
        for session in [*self.past, *([self.active] if self.active else [])]:
            if session["name"] == old:
                session["name"] = new
        self.save()

    def finish(self):
        self.pause()
        if self.active and (self.active["items"] or self.active.get("maps")):
            self.active.pop("seen", None)
            self.past = [self.active, *self.past][:MAX_PAST]
        self.active = None
        self.save()

    def add(self, title, count, value, name):
        """`value` is for all pieces together; a negative one is an expense."""
        if not self.active:
            self.start(name)
        same = next((item for item in self.active["items"]
                     if item["title"] == title and (item["value"] < 0) == (value < 0)), None)
        if same:
            same["count"], same["value"] = same["count"] + count, same["value"] + value
        else:
            self.active["items"].append({"id": uuid.uuid4().hex[:8], "title": title, "count": count, "value": value})
        self.save()

    def remove(self, item_id):
        self.active["items"] = [item for item in self.active["items"] if item["id"] != item_id]
        self.save()

    def forget(self, session_id):
        self.past = [session for session in self.past if session["id"] != session_id]
        self.save()

    def found(self, counts):
        """What of the inventory is new: without skipped things and without what lay there at the start."""
        left = {name: count - self.before.get(name, 0) for name, count in counts.items() if name not in self.skip}
        return {name: count for name, count in left.items() if count > 0}

    def maps(self, name):
        """(maps, seconds on them) of all finished sessions of a strategy."""
        mine = [session for session in self.past if session["name"].casefold() == name.casefold()]
        return sum(session.get("maps", 0) for session in mine), sum(session.get("away", 0) for session in mine)

    def summary(self):
        """[(strategy, sessions, seconds, total)], the best per hour first."""
        groups = {}
        for session in self.past:
            group = groups.setdefault(session["name"], [0, 0, 0])
            group[0] += 1
            group[1] += session["seconds"]
            group[2] += total(session)
        return sorted(((name, *group) for name, group in groups.items()), key=lambda row: -per_hour(row[3], row[2]))


def total(session):
    return sum(item["value"] for item in session["items"])


def per_hour(value, seconds):
    """The first minutes would give absurd numbers, so at least ten minutes are counted."""
    return value / max(seconds, 600) * 3600


def clock_text(seconds):
    """Hours:minutes:seconds."""
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02d}:{seconds:02d}"
