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
    def __init__(self, folder=None, tree=None, discard=to_recycle_bin):
        self.folder = pathlib.Path(folder or planner_folder())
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
                found.append({"path": path, "name": build["name"], "author": author if isinstance(author, str) else "",
                              "passives": len(passives), "skills": len(build.get("skills") or []), "gone": gone, "cut": cut})
        return sorted(found, key=lambda item: item["name"].lower())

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
