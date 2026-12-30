"""Checks the light over the atlas tree: from two nodes the player points at to the places of all others."""
import pathlib
import sys
import tempfile
import tkinter as tk

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from atlas_guide import AtlasGuide, AtlasMarks  # noqa: E402
from main_window import MainWindow  # noqa: E402
from settings import ACTIONS, Settings  # noqa: E402
from strategies import Strategies  # noqa: E402

checks = []
AREA = (100, 50, 1600, 900)


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "guide.json"
        guide = AtlasGuide(path, "poe2")
        atlas = guide.atlas
        target = next(key for key, node in atlas.nodes.items() if node.branch == "Ritual" and node.kind == "choice")
        tree = atlas.way([], target) + atlas.way([], next(key for key, node in atlas.nodes.items() if node.branch == "Main" and node.kind == "big"))
        root = tk.Tk()
        root.withdraw()
        marks = AtlasMarks(root, guide, lambda win: None)
        check("nothing chosen: said so", not marks.press(AREA, 0, 0))
        guide.choose("Farm", tree, "Ritual")
        check("only the chosen branch", guide.nodes() and all(atlas.nodes[key].branch == "Ritual" for key in guide.nodes()))

        # A game that shows the tree at some zoom and place: the player points at two nodes in it.
        def seen(key, size=0.11, at=(900, 400)):
            return at[0] + atlas.nodes[key].x * size - atlas.nodes[start].x * size, at[1] + (atlas.nodes[key].y - atlas.nodes[start].y) * size

        start, far = guide.anchors()
        check("first press asks", marks.press(AREA, 5, 5) and marks.step == "first")
        marks.press(AREA, *seen(start))
        check("then the second node", marks.step == "second")
        wrong = seen(start)
        marks.press(AREA, wrong[0] + 300, wrong[1] + 300 * (1 if seen(far)[1] < wrong[1] else -1))
        check("a wrong node is refused", marks.step == "first" and guide.zoom is None)
        marks.press(AREA, *seen(start))
        marks.press(AREA, *seen(far))
        places = guide.places((seen(start)[0] - 100, seen(start)[1] - 50), 900)
        check("rings are where the nodes are", marks.step == "on" and all(
            abs(places[key][0] + 100 - seen(key)[0]) < 1 and abs(places[key][1] + 50 - seen(key)[1]) < 1 for key in guide.nodes()))
        check("a ring and a number for every node", sum(marks.canvas.type(item) == "oval" for item in marks.canvas.find_all()) == 2 * len(guide.nodes()))
        marks.suspend()
        marks.resume(AREA)
        check("back after another window", marks.rings.winfo_viewable() or marks.rings.state() == "normal")
        marks.press(AREA, 0, 0)
        check("one more press hides", marks.step == "off" and marks.rings.state() == "withdrawn")
        marks.press(AREA, 0, 0)
        marks.press(AREA, 700, 300)
        check("known zoom: one node is enough", marks.step == "on")
        marks.resume((0, 0, 800, 600))
        check("another size of the game window: start again", marks.step == "off")
        again = AtlasGuide(path, "poe2")
        check("remembered", (again.tree, again.branch, again.title, again.zoom) == (guide.tree, "Ritual", "Farm", guide.zoom))
        path.write_text('{"tree": ["x", 999999], "branch": 5, "zoom": "a", "title": 3}', encoding="utf-8")
        broken = AtlasGuide(path, "poe2")
        check("damaged file is harmless", broken.nodes() == [] and broken.zoom is None and broken.title == "")
        check("no atlas for PoE 1", not AtlasMarks(root, AtlasGuide(path, "poe1"), lambda win: None).press(AREA, 0, 0))

        store = Strategies(pathlib.Path(folder) / "s.json", "poe2")
        item = store.put({"title": "Farm", "tree": tree})
        old = Settings(pathlib.Path(folder) / "ui.json")
        check("the new key", old.keys["atlas"] == "F11" and ACTIONS[-1] == "atlas")
        window = MainWindow(root, "x", old, lambda c: None, game="poe2", strategies_path=pathlib.Path(folder) / "s.json", atlas_guide=broken)
        called = []
        window.strategies.guide_changed = lambda: called.append(1)
        window.strategies.toggle(item["id"])

        def button(text, widget=window.strategies):
            for child in widget.winfo_children():
                if getattr(child, "command", None) and child.cget("text") == text:
                    return child
                found = button(text, child)
                if found:
                    return found
            return None

        button("Ритуал").command()
        check("a branch is chosen in the card", broken.branch == "Ritual" and broken.nodes() and called)
        button("Ритуал").command()
        check("pressing it again switches off", broken.branch == "" and not broken.nodes())
        root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
