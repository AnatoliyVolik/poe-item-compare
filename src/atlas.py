"""The atlas passive tree: nodes, the shortest way to a node and the points spent."""
import functools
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
        """Known nodes connected to a start, in the same order: a code or an older tree may hold anything."""
        wanted = [key for key in dict.fromkeys(taken) if key in self.nodes and self.nodes[key].kind != "start"]
        left, reached, queue = set(wanted), set(), deque(self.starts.values())
        while queue:
            for other in self.near[queue.popleft()]:
                if other in left:
                    left.remove(other)
                    reached.add(other)
                    queue.append(other)
        return [key for key in wanted if key in reached]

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
