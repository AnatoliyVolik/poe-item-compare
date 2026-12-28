"""The character passive tree of PoE 2: which nodes exist, and whether the nodes of a guide make one path.

Guides are sometimes drawn on the tree of an older patch: the nodes are still there, but the links between them have moved.
"""
import re
from collections import deque

NODE = re.compile(r"\n\t\t\[(\d+)\]=\{(.*?)\n\t\t\}", re.S)
NAME = re.compile(r'\n\t\t\tstringId="([^"]+)"')
LINKS = re.compile(r"\n\t\t\tconnections=\{(.*?)\n\t\t\t\}", re.S)
START = re.compile(r"\n\t\t\tclassesStart=")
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
        for name, body in found.values():
            links = LINKS.search(body)
            for other in re.findall(r"\bid=(\d+)", links[1]) if links else ():
                if other in found:
                    self.links[name].add(found[other][0])
                    self.links[found[other][0]].add(name)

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
