"""Build files for the Build Planner of Path of Exile 2.

The game itself lights up the nodes, skills and gear of a *.build file from its BuildPlanner folder.
Format: https://www.pathofexile.com/developer/docs/game#buildplanner
"""
import ctypes as C
import ctypes.wintypes as W
import json
import os
import pathlib
import re
import time
import zipfile
import zlib
import xml.etree.ElementTree as ET

from collections import Counter

from compare import decode_build_code
from games import GAMES
from passive_tree import PassiveTree
from storage import read_json, write_json

MAX_BYTES = 20_000_000
DOCUMENTS = 5
FO_DELETE, SILENT_TO_BIN = 3, 0x40 | 0x10 | 0x4 | 0x400


class NotABuild(ValueError):
    """The player gave something else; the argument says what: empty, link, poe1, old or unknown."""


def planner_folder():
    path = C.create_unicode_buffer(260)
    C.windll.shell32.SHGetFolderPathW(None, DOCUMENTS, None, 0, path)
    documents = path.value or str(pathlib.Path.home() / "Documents")
    return pathlib.Path(documents) / "My Games" / "Path of Exile 2" / "BuildPlanner"


def current_tree(pob_dir=GAMES["poe2"].pob_dir):
    """The newest tree Path of Building knows; empty when it cannot be read."""
    trees = tree_folders(pob_dir)
    if not trees:
        return PassiveTree()
    newest = max(trees, key=lambda path: tuple(map(int, path.name.split("_"))))
    return PassiveTree((newest / "tree.lua").read_text(encoding="utf-8", errors="replace"))


def parse_build(data):
    """The build inside the bytes of a *.build file, or None."""
    try:
        build = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(build, dict) or not isinstance(build.get("name"), str) or not build["name"].strip():
        return None
    if not any(isinstance(build.get(key), list) for key in ("passives", "skills", "inventory_slots")):
        return None
    return build


def tree_folders(pob_dir=GAMES["poe2"].pob_dir):
    return [path.parent for path in (pob_dir / "TreeData").glob("*_*/tree.lua") if re.fullmatch(r"\d+_\d+", path.parent.name)]


def with_known_trees(xml):
    """Leaves out passive trees of old patches that are not installed: one of them would stop the whole build."""
    root = ET.fromstring(xml)
    tree = root.find("Tree")
    specs = tree.findall("Spec") if tree is not None else []
    known = {path.name for path in tree_folders()}
    old = [spec for spec in specs if spec.get("treeVersion") not in known]
    if not old:
        return xml
    if len(old) == len(specs):
        raise NotABuild("old")
    for spec in old:
        tree.remove(spec)
    tree.set("activeSpec", "1")
    return ET.tostring(root, encoding="unicode")


def pob_xml(text):
    """Path of Building 2 data from its code or its saved file."""
    text = text.strip().lstrip("\ufeff")
    if not text:
        raise NotABuild("empty")
    if re.match(r"https?://\S+$", text):
        raise NotABuild("link")
    if not text.startswith("<"):
        try:
            text = decode_build_code(text)
        except (ValueError, zlib.error):
            raise NotABuild("unknown") from None
    try:
        root = ET.fromstring(text).tag
    except ET.ParseError:
        raise NotABuild("unknown") from None
    if root != "PathOfBuilding2":
        raise NotABuild("poe1" if root == "PathOfBuilding" else "unknown")
    return with_known_trees(text)


def read_source(path):
    """What a chosen file holds: (list of (file name, bytes), None) or ([], PoB xml)."""
    path = pathlib.Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise NotABuild("unknown")
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            inside = [entry for entry in archive.infolist()
                      if entry.filename.lower().endswith(".build") and entry.file_size <= MAX_BYTES]
            found = [(pathlib.PurePosixPath(entry.filename.replace("\\", "/")).stem, archive.read(entry)) for entry in inside]
        found = [item for item in found if parse_build(item[1])]
        if not found:
            raise NotABuild("unknown")
        return found, None
    data = path.read_bytes()
    if parse_build(data):
        return [(path.stem, data)], None
    return [], pob_xml(data.decode("utf-8", "replace"))


def read_text(text):
    """The same for text from the clipboard."""
    data = text.strip().encode("utf-8")
    build = parse_build(data)
    return ([(build["name"], data)], None) if build else ([], pob_xml(text))


def safe_name(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", name).strip(" .")[:100].strip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        name = f"_{name}"
    return name or "Build"


def entry_id(entry):
    return entry.get("id") if isinstance(entry, dict) else entry


def taken_nodes(build):
    """Every node of the build with its weapon set: 1, 2 or 0 for both."""
    taken = {}
    for entry in build.get("passives") or []:
        weapon = entry.get("weapon_set") if isinstance(entry, dict) else 0
        node = entry_id(entry)
        if isinstance(node, str):
            taken[node] = weapon if weapon in (1, 2) and taken.get(node, weapon) == weapon else 0
    return taken


def repaired(build, tree, note):
    """(the build with one unbroken path, how many nodes were added, how many left out)."""
    added, dropped = tree.repair(taken_nodes(build))
    dropped = dropped | {node for node in taken_nodes(build) if node not in tree.nodes}
    kept = [entry for entry in build["passives"] if entry_id(entry) not in dropped]
    picks = Counter(entry["additional_text"] for entry in kept if isinstance(entry, dict) and entry_id(entry) in tree.attributes
                    and str(entry.get("additional_text")).startswith("Allocate "))
    for node, weapon in sorted(added.items()):
        text = [picks.most_common(1)[0][0]] if picks and node in tree.attributes else []
        kept.append({"id": node, "weapon_set": weapon, "additional_text": "\n".join([*text, note])})
    return {**build, "passives": kept}, len(added), len(dropped)


def family(name):
    """The guide a stage belongs to: "Guide - 15-26" and "Guide - endgame" are stages of "Guide"."""
    return name.rsplit(" - ", 1)[0]


PICK = re.compile(r"<gold>\{(\d+) · [^}]*\}")


def without_ascendancy(build, tree):
    kept = [entry for entry in build.get("passives") or [] if entry_id(entry) not in tree.ascendancy]
    return {**{key: value for key, value in build.items() if key != "ascendancy"}, "passives": kept}


def picks_of(build, tree):
    """{node: number of the option} for the nodes that let the player pick one."""
    found = {}
    for entry in build.get("passives") or []:
        options = tree.options.get(entry_id(entry)) if isinstance(entry, dict) and isinstance(entry_id(entry), str) else None
        pick = PICK.search(str(entry.get("additional_text"))) if options else None
        if pick and 1 <= int(pick[1]) <= len(options):
            found[entry_id(entry)] = int(pick[1])
    return found


def with_picks(build, picks, tree):
    """The build whose nodes say, when pointed at in the game, which option to take."""
    passives = []
    for entry in build.get("passives") or []:
        node = entry_id(entry)
        if isinstance(node, str) and node in picks and node in tree.options:
            entry = entry if isinstance(entry, dict) else {"id": node}
            lines = [line for line in str(entry.get("additional_text") or "").split("\n") if line and not PICK.fullmatch(line)]
            text = f"<gold>{{{picks[node]} · {tree.options[node][picks[node] - 1]}}}"
            entry = {**entry, "additional_text": "\n".join([text, *lines])}
        passives.append(entry)
    return {**build, "passives": passives}


def with_ascendancy(build, ascendancy, order, starts, note):
    """The build with the whole ascendancy of its guide; `note` tells which point a node is."""
    have = taken_nodes(build)
    nodes = [{"id": node, "weapon_set": 0} for node in sorted(starts) if node not in have]
    nodes += [{"id": node, "weapon_set": 0, "additional_text": note(number)} for number, node in enumerate(order, start=1)]
    return {**build, "ascendancy": ascendancy, "passives": [*(build.get("passives") or []), *nodes]}


class _FileOperation(C.Structure):
    _fields_ = [("hwnd", W.HWND), ("func", W.UINT), ("source", W.LPCWSTR), ("target", W.LPCWSTR), ("flags", W.WORD),
                ("aborted", W.BOOL), ("mappings", C.c_void_p), ("title", W.LPCWSTR)]


def to_recycle_bin(path):
    operation = _FileOperation(func=FO_DELETE, source=str(path) + "\0", flags=SILENT_TO_BIN)
    if C.windll.shell32.SHFileOperationW(C.byref(operation)) or operation.aborted:
        raise OSError(f"could not remove {path.name}")


def patiently(action, *args):
    """The game reads a changed file at once, and Windows keeps the file busy for that moment."""
    for _ in range(9):
        try:
            return action(*args)
        except OSError:
            time.sleep(0.15)
    return action(*args)


class BuildFiles:
    """The build files of the game, and what the player chose for each guide: ascendancy, its order and options."""

    def __init__(self, folder=None, tree=None, discard=to_recycle_bin, memory=None):
        self.folder = pathlib.Path(folder or planner_folder())
        self.memory = pathlib.Path(memory) if memory else (self.folder.parent if folder else GAMES["poe2"].user_dir) / "ascents.json"
        self._tree, self.discard = tree, discard

    @property
    def tree(self):
        if self._tree is None:
            self._tree = current_tree()
        return self._tree

    def list(self):
        """The builds the game offers, by name."""
        found = []
        for path in self.folder.glob("*.build"):
            try:
                build = parse_build(path.read_bytes())
            except OSError:
                continue
            if build:
                passives = [entry_id(entry) for entry in build.get("passives") or []]
                gone = sum(node not in self.tree.nodes for node in passives) if self.tree.nodes else 0
                cut = sum(map(len, self.tree.groups(taken_nodes(build))[1]))
                author = build.get("author")
                ascendancy = build.get("ascendancy")
                found.append({"ascendancy": ascendancy if isinstance(ascendancy, str) else "", "classes": self.classes_of(build),
                              "climb": [node for node in passives if isinstance(node, str) and node in self.tree.ascendancy],
                              "picks": picks_of(build, self.tree), "path": path, "name": build["name"], "author": author if isinstance(author, str) else "",
                              "passives": len(passives), "skills": len(build.get("skills") or []), "gone": gone, "cut": cut})
        return sorted(found, key=lambda item: item["name"].lower())

    def classes_of(self, build):
        """The class of a build; two of them when only the shared start of the tree tells it."""
        ascendancy = build.get("ascendancy")
        if isinstance(ascendancy, str) and ascendancy in self.tree.ascendancies:
            return [re.sub(r"\d.*", "", ascendancy)]
        taken = set(taken_nodes(build))
        return next((names for start, names in self.tree.classes.items() if taken & {start, *self.tree.links[start]}), [])

    def guides(self, builds):
        """Every guide with the ascendancies its class can take; `ascent` is None while it is not clear which one is meant."""
        ascents = {ascent["guide"]: ascent for ascent in self.ascents(builds)}
        stages = {}
        for item in builds:
            stages.setdefault(family(item["name"]), []).append(item)
        found = []
        for name, items in stages.items():
            named = [item["ascendancy"] for item in items if item["ascendancy"] in self.tree.ascendancies]
            classes = [re.sub(r"\d.*", "", named[0])] if named else next((item["classes"] for item in items if item["classes"]), [])
            offered = self.tree.of_class(classes)
            if offered:
                found.append({"guide": name, "ascent": ascents.get(name), "offered": offered, "named": list(dict.fromkeys(named)),
                              "picks": {node: pick for item in items for node, pick in item["picks"].items()},
                              "own": "id" in self.choices().get(name, {})})
        return found

    def choices(self):
        saved = read_json(self.memory)
        return {name: choice for name, choice in saved.items() if isinstance(choice, dict)}

    def remember(self, name, choice):
        choices = self.choices()
        choices.pop(name, None)
        if choice:
            choices[name] = choice
        self.memory.parent.mkdir(parents=True, exist_ok=True)
        write_json(self.memory, choices)

    def stages(self, name):
        for item in self.list():
            if family(item["name"]) == name:
                yield item, parse_build(item["path"].read_bytes())

    def write(self, item, build):
        self.save(item["path"].stem, json.dumps(build, ensure_ascii=False, indent=1).encode("utf-8"))

    def own_part(self, build):
        """What the author wrote about the ascendancy, to be able to bring it back."""
        return {"ascendancy": build.get("ascendancy"), "nodes": [entry for entry in build.get("passives") or [] if entry_id(entry) in self.tree.ascendancy]}

    def choose(self, name, ascendancy, order, note):
        """Puts the ascendancy the player chose into every stage of the guide."""
        stages, choice = list(self.stages(name)), self.choices().get(name, {})
        guide = choice.get("guide") if "id" in choice else {item["name"]: self.own_part(build) for item, build in stages}
        picks = {node: pick for item, _ in stages for node, pick in item["picks"].items()}
        self.remember(name, {"picks": {**picks, **choice.get("picks", {})}, "id": ascendancy, "order": order, "guide": guide})
        self.apply(name, note)

    def apply(self, name, note):
        choice = self.choices()[name]
        for item, build in self.stages(name):
            if "id" in choice:
                order = choice["order"]
                starts = {node for node in self.tree.ascendancy_starts if self.tree.home[node] == choice["id"]}
                build = with_ascendancy(without_ascendancy(build, self.tree), choice["id"], order, starts, note)
            self.write(item, with_picks(build, choice.get("picks", {}), self.tree))

    def give_back(self, name):
        """The ascendancy as the author of the guide wrote it."""
        choice = self.choices().get(name, {})
        for item, build in self.stages(name):
            part = choice.get("guide", {}).get(item["name"])
            if part:
                build = without_ascendancy(build, self.tree)
                build = {**build, "passives": [*build["passives"], *part["nodes"]], **({"ascendancy": part["ascendancy"]} if part["ascendancy"] else {})}
                self.write(item, with_picks(build, choice.get("picks", {}), self.tree))
        self.remember(name, {"picks": choice.get("picks", {})})

    def pick(self, name, node, number):
        choice = self.choices().get(name, {})
        choice["picks"] = {**choice.get("picks", {}), node: number}
        self.remember(name, choice)
        for item, build in self.stages(name):
            self.write(item, with_picks(build, {node: number}, self.tree))

    def keep_choices(self, names, note):
        """After an import: the player's choice goes into the fresh files, unless the guide is for another class now."""
        kept = []
        for name in dict.fromkeys(map(family, names)):
            choice = self.choices().get(name)
            if not choice:
                continue
            stages = list(self.stages(name))
            if "id" in choice:
                fresh = {item["name"]: self.own_part(build) for item, build in stages if item["name"] in names}
                known = {*choice["order"]} <= self.tree.ascendancy and choice["id"] in self.tree.ascendancies
                if not known or not any(choice["id"] in self.tree.of_class(item["classes"]) for item, _ in stages if item["name"] in names):
                    self.remember(name, None)
                    continue
                choice["guide"] = {**choice["guide"], **fresh}
                self.remember(name, choice)
                kept.append(self.tree.ascendancies[choice["id"]])
            self.apply(name, note)
        return kept

    def ascents(self, builds):
        """What every guide takes in its ascendancy: its id, the nodes in order and the stages where the author left it out."""
        guides = {}
        for item in builds:
            guides.setdefault(family(item["name"]), []).append(item)
        found = []
        for name, stages in guides.items():
            ids = {item["ascendancy"] for item in stages if item["climb"]}
            if len(ids) == 1 and ids <= set(self.tree.ascendancies):  # Two different ones: nobody can tell which is meant.
                order = self.tree.ascent([item["climb"] for item in stages])
                full = set(max((item["climb"] for item in stages), key=len))
                if not set(order) <= full:  # The guide changes its mind on the way: the fullest stage counts.
                    order = self.tree.ascent([[node for node in item["climb"] if node in full] for item in stages])
                bare = [item for item in stages if not item["climb"] and item["ascendancy"] in {"", *ids}]
                found.append({"guide": name, "id": ids.pop(), "order": order, "missing": bare if order else []})
        return found

    def add_ascents(self, note):
        """Writes the ascendancy into the stages that lack it; the older files go to the recycle bin."""
        changed = 0
        for ascent in self.ascents(self.list()):
            starts = {node for node in self.tree.ascendancy_starts if any(node in self.tree.links[other] for other in ascent["order"])}
            picks = {node: pick for item, _ in self.stages(ascent["guide"]) for node, pick in item["picks"].items()}
            for item in ascent["missing"]:
                build = with_ascendancy(parse_build(item["path"].read_bytes()), ascent["id"], ascent["order"], starts, note)
                self.write(item, with_picks(build, picks, self.tree))
                changed += 1
        return changed

    def save(self, name, data):
        """Writes one file; an older one with the same name goes to the recycle bin."""
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{safe_name(name)}.build"
        if path.exists():
            if path.read_bytes() == data:
                return path
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(data)
        if path.exists():
            patiently(self.discard, path)
        patiently(os.replace, temporary, path)  # The game watches the folder and must not see half a file.
        return path

    def repair(self, path, note):
        """Joins the path on the current tree; the older file goes to the recycle bin."""
        build, added, dropped = repaired(parse_build(path.read_bytes()), self.tree, note)
        self.save(path.stem, json.dumps(build, ensure_ascii=False, indent=1).encode("utf-8"))
        return added, dropped

    def remove(self, path):
        patiently(self.discard, path)
