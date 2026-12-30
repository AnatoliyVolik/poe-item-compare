"""The character passive tree of PoE 2: which nodes exist, and whether the nodes of a guide make one path.

Guides are sometimes drawn on the tree of an older patch: the nodes are still there, but the links between them have moved.
"""
import re
from collections import deque

NODE = re.compile(r"\n\t\t\[(\d+)\]=\{(.*?)\n\t\t\}", re.S)
NAME = re.compile(r'\n\t\t\tstringId="([^"]+)"')
LINKS = re.compile(r"\n\t\t\tconnections=\{(.*?)\n\t\t\t\}", re.S)
START = re.compile(r"\n\t\t\tclassesStart=")
STATS = re.compile(r"\n\t\t\tstats=\{(.*?)\n\t\t\t\}", re.S)
TITLE = re.compile(r'\n\t\t\tname="((?:[^"\\]|\\.)*)"')
QUOTED = re.compile(r'\]="((?:[^"\\]|\\.)*)"')
ASCENDANCIES = re.compile(r'\binternalId="([^"]+)",\s*name="([^"]+)"')
HOME = re.compile(r'\n\t\t\tascendancyName="([^"]+)"')
CLASSES = re.compile(r"\n\t\t\tclassesStart=\{(.*?)\n\t\t\t\}", re.S)
OPTIONS = re.compile(r"\n\t\t\toptions=\{(.*?)\n\t\t\t\}", re.S)
OPTION = re.compile(r"\n\t\t\t\t\[\d+\]=\{(.*?)\n\t\t\t\t\}", re.S)
POINTS = 8
CLOSED = re.compile(r"\n\t\t\t(?:isKeystone=true|isJewelSocket=true|isOnlyImage=true|ascendancyName=|classesStart=)")


class PassiveTree:
    def __init__(self, text=""):
        found = {}
        for number, body in NODE.findall(text):
            name = NAME.search(body)
            if name:
                found[number] = (name[1], body)
        self.nodes = frozenset(name for name, _ in found.values())
        self.links = {name: set() for name in self.nodes}
        self.starts = {name for name, body in found.values() if START.search(body)}
        self.ascendancy = {name for name, body in found.values() if "\n\t\t\tascendancyName=" in body}
        self.attributes = {name for name, body in found.values() if "\n\t\t\tisAttribute=true" in body}
        self.closed = {name for name, body in found.values() if CLOSED.search(body)}  # Never added to a path.
        self.ascendancies = dict(ASCENDANCIES.findall(text))  # {"Monk1": "Martial Artist"}
        self.ascendancy_starts = {name for name, body in found.values() if "\n\t\t\tisAscendancyStart=true" in body}
        self.about = {name: self.describe(body) for name, body in found.values() if name in self.ascendancy}
        self.classes = {name: QUOTED.findall(CLASSES.search(body)[1]) for name, body in found.values() if CLASSES.search(body)}
        ids = {title: key for key, title in self.ascendancies.items()}
        self.home = {name: ids.get(HOME.search(body)[1], "") for name, body in found.values() if name in self.ascendancy}
        self.options = {name: self.read_options(body) for name, body in found.values()
                        if name in self.ascendancy and "\n\t\t\tisMultipleChoiceVariant=true" in body}  # "Select One" in the game.
        for name, body in found.values():
            links = LINKS.search(body)
            for other in re.findall(r"\bid=(\d+)", links[1]) if links else ():
                if other in found:
                    self.links[name].add(found[other][0])
                    self.links[found[other][0]].add(name)

    @staticmethod
    def describe(body):
        """(name, is it a notable, what it gives)."""
        title, stats = TITLE.search(body), STATS.search(body)
        lines = [line.replace("\\n", " ").replace('\\"', '"') for line in QUOTED.findall(stats[1])] if stats else []
        return title[1] if title else "", "\n\t\t\tisNotable=true" in body, re.sub(r"(?<!:)\n(?=\+?\d)", " · ", "\n".join(lines)).replace("\n", " ")

    @staticmethod
    def read_options(body):
        """What a node lets the player pick: the text of every option that the others do not have."""
        rows = []
        for option in OPTION.findall(OPTIONS.search(body)[1]):
            title = re.search(r'\n\t\t\t\t\tname="((?:[^"\\]|\\.)*)"', option)
            stats = option.split("stats={", 1)[-1]
            rows.append((title[1] if title else "", [line.replace("\\n", " ") for line in QUOTED.findall(stats)]))
        shared = set(rows[0][1]).intersection(*(stats for _, stats in rows)) if rows else set()
        return [" · ".join(line for line in stats if line not in shared) or title for title, stats in rows]

    def of_class(self, classes):
        """Ids of the ascendancies these classes choose from."""
        return [key for key in self.ascendancies if re.sub(r"\d.*", "", key) in classes]

    def climb_to(self, order, node):
        """The order with this node and the fewest nodes on the way to it."""
        home = self.home[node]
        came = {other: None for other in [*order, *self.ascendancy_starts] if self.home[other] == home}
        queue = deque(came)
        while queue and node not in came:
            here = queue.popleft()
            for other in sorted(self.links[here]):
                if other not in came and self.home.get(other) == home:
                    came[other] = here
                    queue.append(other)
        path = []
        while node in came and node not in order and node not in self.ascendancy_starts:
            path.insert(0, node)
            node = came[node]
        return [*order, *path]

    def climb_without(self, order, node):
        """The order without this node and everything that leads only to it or hangs on it."""
        kept, left = [], [other for other in order if other != node]
        while near := [other for other in left if self.links[other] & {*kept, *self.ascendancy_starts}]:
            kept.append(near[0])
            left.remove(near[0])
        while loose := [other for other in kept if not self.about[other][1] and len(self.links[other] & {*kept, *self.ascendancy_starts}) < 2]:
            kept = [other for other in kept if other not in loose]
        return [other for other in order if other in kept]

    def is_climb(self, order):
        return all(self.links[node] & {*order[:index], *self.ascendancy_starts} for index, node in enumerate(order))

    def ascent(self, stages):
        """Ascendancy nodes of all stages of a guide in the order they are taken; a stage is a list or a set of nodes."""
        full = [node for node in max(stages, key=len, default=[]) if node in self.ascendancy and node not in self.ascendancy_starts]
        parts = [{node for node in stage if node in self.ascendancy} - self.ascendancy_starts for stage in stages]
        if full != sorted(full) and self.is_climb(full) and all(part == set(full[:len(part)]) for part in parts):
            return full  # Written in the order of the climb by this program; other files are sorted by name.
        order, last = [], None
        for stage in sorted(stages, key=len):
            left = {node for node in stage if node in self.ascendancy} - self.ascendancy_starts - set(order)
            while left:
                near = [node for node in left if self.links[node] & {*order, *self.ascendancy_starts}] or left
                last = min(near, key=lambda node: (last not in self.links[node], node))
                order.append(last)
                left.remove(last)
        return order

    def groups(self, taken):
        """(the group at the start of a class, the groups cut off from it). `taken` maps a node to its weapon set, 0 for both."""
        left = {node for node in taken if node in self.nodes and node not in self.ascendancy}
        found = []
        while left:
            group, queue = set(), deque([left.pop()])
            while queue:
                node = queue.popleft()
                group.add(node)
                for other in self.links[node] & left:
                    if {taken[node], taken[other]} != {1, 2}:
                        left.remove(other)
                        queue.append(other)
            found.append(group)
        if not found:
            return set(), []
        near = self.starts.union(*(self.links[node] for node in self.starts)) if self.starts else set()
        main = max(found, key=lambda group: (bool(group & near), len(group)))
        return main, [group for group in found if group is not main]

    def bridge(self, taken, main, group):
        """The fewest free nodes that join the group to the main one, or None."""
        sets = {taken[node] for node in group}
        weapon = sets.pop() if len(sets) == 1 else 0
        allowed = {0, weapon}
        came = {node: None for node in main if taken[node] in allowed}
        ends = {node for node in group if taken[node] in allowed}
        queue = deque(sorted(came))
        while queue:
            node = queue.popleft()
            for other in sorted(self.links[node]):
                if other in ends:
                    path = []
                    while node not in main:
                        path.append(node)
                        node = came[node]
                    return path, weapon
                if other not in came and other not in taken and other not in self.closed:
                    came[other] = node
                    queue.append(other)
        return None

    def repair(self, taken):
        """(nodes to add with their weapon sets, nodes to leave out).

        A group is joined while that costs no more points than the group itself; a lone node far away is not worth it.
        """
        taken, added = dict(taken), {}
        while True:
            main, cut = self.groups(taken)
            bridges = [(found, group) for group in cut if (found := self.bridge(taken, main, group)) and len(found[0]) <= len(group)]
            if not bridges:
                return added, set().union(*cut)
            path, weapon = min(bridges, key=lambda item: (len(item[0][0]), sorted(item[1])))[0]
            added.update(dict.fromkeys(path, weapon))
            taken.update(dict.fromkeys(path, weapon))
