"""The atlas passive tree: nodes, the shortest way to a node and the points spent."""
import functools
import heapq
import json
import pathlib
from collections import deque, namedtuple

FOLDER = pathlib.Path(__file__).resolve().parent / "atlas"
MAIN = "Main"
BRANCHES = {MAIN: "Головне", "Breach": "Розлом", "Ritual": "Ритуал", "Delirium": "Деліріум", "Abyss": "Безодня",
            "Expedition": "Експедиція", "Incursion": "Інкурсія"}
Node = namedtuple("Node", "x y kind branch name text")


class Atlas:
    def __init__(self, data):
        self.version = data["version"]
        self.nodes = {int(key): Node(*value) for key, value in data["nodes"].items()}
        self.edges = [tuple(edge) for edge in data["edges"]]
        self.options = {int(key): [tuple(option) for option in options] for key, options in data.get("options", {}).items()}
        self.near = {key: [] for key in self.nodes}
        for a, b in self.edges:
            self.near[a].append(b)
            self.near[b].append(a)
        self.starts = {node.branch: key for key, node in self.nodes.items() if node.kind == "start"}

    def way(self, taken, target):
        """The nodes to take, in order, to reach `target` from the start or from what is taken."""
        have = {*taken, *self.starts.values()}
        if target in have or target not in self.nodes:
            return []
        came, queue = {target: None}, deque([target])
        while queue:
            key = queue.popleft()
            for other in self.near[key]:
                if other in have:
                    way = []
                    while key is not None:
                        way.append(key)
                        key = came[key]
                    return way
                if other not in came:
                    came[other] = key
                    queue.append(other)
        return []

    def valid(self, taken):
        """Known nodes connected to a start: a code or an older tree may hold anything.

        The order is kept, but a node never comes before the way to it.
        """
        place = {}
        for key in taken:
            if key in self.nodes and self.nodes[key].kind != "start":
                place.setdefault(key, len(place))
        result, seen, ready = [], set(), []

        def reach(key):
            for other in self.near[key]:
                if other in place and other not in seen:
                    seen.add(other)
                    heapq.heappush(ready, (place[other], other))

        for start in self.starts.values():
            reach(start)
        while ready:
            result.append(heapq.heappop(ready)[1])
            reach(result[-1])
        return result

    def toggle(self, taken, key):
        """Takes a node with the way to it, or gives it back with everything that hung on it."""
        if key in taken:
            return self.valid([other for other in taken if other != key])
        return [*taken, *self.way(taken, key)]

    def points(self, taken):
        """Points spent in every branch."""
        spent = dict.fromkeys(BRANCHES, 0)
        for key in taken:
            spent[self.nodes[key].branch] += 1
        return spent

    def numbers(self, taken):
        """{node: which point of its branch it is}: every branch has points of its own."""
        spent, result = dict.fromkeys(BRANCHES, 0), {}
        for key in taken:
            branch = self.nodes[key].branch
            spent[branch] += 1
            result[key] = spent[branch]
        return result

    def bonuses(self, taken, text):
        """Splits lines like "Nemesis Rising: Effectiveness": ({branch: [(number, name, bonus)]}, other lines)."""
        numbers = self.numbers(taken)
        known = {self.nodes[key].name.casefold(): key for key in taken if self.nodes[key].kind == "choice"}
        found, rest = {}, []
        for line in text.split("\n"):
            name, _, bonus = line.partition(":")
            key = known.get(name.strip().casefold())
            if key is None or not bonus.strip():
                rest.append(line)
            else:
                found.setdefault(self.nodes[key].branch, []).append((numbers[key], self.nodes[key].name, bonus.strip()))
        return ({branch: sorted(found[branch]) for branch in BRANCHES if branch in found}, "\n".join(rest).strip())

    def option(self, key, bonus):
        """The number of a bonus in the game's own window, or None when the name is not known."""
        name = bonus.casefold().strip(" .")
        return next((number for number, (option, _) in enumerate(self.options.get(key, []), start=1)
                     if name in (option.casefold().strip(" ."), str(number))), None)

    def wanted(self, taken, text):
        """{node: (number of its option or None, bonus as the author wrote it)}."""
        known = {self.nodes[key].name: key for key in taken if self.nodes[key].kind == "choice"}
        return {known[name]: (self.option(known[name], bonus), bonus)
                for rows in self.bonuses(taken, text)[0].values() for _, name, bonus in rows}

    def open_choices(self, taken, text):
        """Taken nodes with options about which the author says nothing."""
        told = self.wanted(taken, text)
        return [key for key in taken if key in self.options and key not in told]

    def choose(self, key, number, text):
        """The text of a strategy with this option in it."""
        name = self.nodes[key].name
        lines = [line for line in text.split("\n") if line.partition(":")[0].strip().casefold() != name.casefold()]
        return "\n".join([*lines, f"{name}: {self.options[key][number - 1][0]}"]).strip()

    def explained(self, key, bonus):
        """The bonus with its number and the words of the game: "3 · Extension. Abysses have ..."."""
        number = self.option(key, bonus)
        if not number:
            return bonus
        name, text = self.options[key][number - 1]
        return f"{number} · {name.rstrip('.')}" + (f". {text}".replace("\n", ". ") if text else "")

    def mechanic(self, taken):
        """The league mechanic with the most points, or ""."""
        spent = {name: count for name, count in self.points(taken).items() if name != MAIN and count}
        return BRANCHES[max(spent, key=spent.get)] if spent else ""

    def choices(self, taken):
        """Names of the taken nodes where the game lets the player choose a bonus."""
        return [self.nodes[key].name for key in taken if self.nodes[key].kind == "choice"]

    def search(self, text):
        words = text.casefold().split()
        return [key for key, node in self.nodes.items()
                if words and all(word in f"{node.name} {node.text}".casefold() for word in words)]


@functools.cache
def load(game):
    """The tree of a game, or None when there is no data for it."""
    try:
        return Atlas(json.loads((FOLDER / f"{game}.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError) as error:
        if not isinstance(error, FileNotFoundError):
            print(f"atlas not loaded: {error}", flush=True)
        return None
