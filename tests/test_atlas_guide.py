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
from farm import FarmLog  # noqa: E402
from strategy_panel import StrategyPanel  # noqa: E402
from overlay import follow_branch  # noqa: E402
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
        check("the zoom may have changed: both nodes are asked again", marks.step == "second")
        marks.off()
        marks.press(AREA, 0, 0, ("Ritual", guide.zoom, (800, 350)))
        check("found on the screen: one press is enough", marks.step == "on" and marks.first == (800, 350))
        marks.press(AREA, 0, 0, ("Ritual", guide.zoom, (800, 350)))
        check("the next press hides it", marks.step == "off")
        marks.press(AREA, 0, 0)
        marks.press(AREA, 0, 0, ("Main", 0.0004, (800, 350)))
        check("another open branch of the strategy is lit instead", marks.step == "on" and guide.branch == "Main")
        guide.branch = "Ritual"

        def look(scores, asked):
            def answer(shape):
                asked.append(shape)
                branch = next(branch for branch in atlas.starts if guide.shape(branch) == shape)
                return {"score": scores.get(branch, 0.4), "zoom": 0.0004, "x": 5.0, "y": 6.0}
            return answer

        asked = []
        check("the chosen branch is looked for first", guide.find(look({"Ritual": 0.9}, asked)) == ("Ritual", 0.0004, (5.0, 6.0)) and len(asked) == 1)
        check("something else on the screen", guide.find(look({}, asked)) is None and guide.find(look({}, asked), True) is None)
        asked.clear()
        check("then the other ones the strategy has", guide.find(look({"Main": 0.9, "Abyss": 0.99}, asked), True)[0] == "Main" and len(asked) == 1)
        marks.by_hand = True
        check("shown by hand: not taken away", marks.check(1e9) is None)
        marks.resume((0, 0, 800, 600))
        check("another size of the game window: start again", marks.step == "off")
        again = AtlasGuide(path, "poe2")
        check("remembered", (again.tree, again.branch, again.title, again.zoom) == (guide.tree, "Ritual", "Farm", None))
        path.write_text('{"tree": ["x", 999999], "branch": 5, "zoom": "a", "title": 3}', encoding="utf-8")
        broken = AtlasGuide(path, "poe2")
        check("damaged file is harmless", broken.nodes() == [] and broken.zoom is None and broken.title == "")
        check("no atlas for PoE 1", not AtlasMarks(root, AtlasGuide(path, "poe1"), lambda win: None).press(AREA, 0, 0))

        # The cursor on a node with an option: the rings make room, one look at a time, the option is framed.
        pit = next(key for key, node in atlas.nodes.items() if node.name == "Lord of the Pit")
        lit = AtlasGuide(pathlib.Path(folder) / "pit.json", "poe2")
        lit.choose("Pit", atlas.way([], pit), "Abyss", "Lord of the Pit: Extension")
        marks = AtlasMarks(root, lit, lambda win: None)
        marks.press(AREA, 0, 0, ("Abyss", 0.0004, (800, 700)))
        x, y = (round(a + b) for a, b in zip(marks.places[pit], AREA))
        check("the number of the option is on the tree", any(
            marks.canvas.type(item) == "text" and marks.canvas.itemcget(item, "text") == "3 · Extension" for item in marks.canvas.find_all()))
        check("cursor on empty ground: nothing", marks.watch(0, 60, 10) is None and marks.rings.state() == "normal")
        check("a node only passed by: nothing", marks.watch(x, y, 11) is None and marks.watch(x, y, 11.1) is None and marks.rings.state() == "normal")
        check("the rings make room first", marks.watch(x, y, 11.3) is None and marks.rings.state() == "withdrawn")
        check("then one look, not two at once", marks.watch(x, y, 11.5) == pit and marks.watch(x, y, 15) is None)
        marks.seen(pit, (1, 2, 3, 4), 15)
        check("framed: looked at again, also with the cursor on the option", marks.watch(0, 60, 15.1) is None and marks.watch(0, 60, 16) == pit)
        marks.seen(pit, None, 16)
        marks.watch(0, 60, 16.1)
        check("nothing under the cursor: first a look whether the tree is there", marks.watch(0, 60, 16.5) is None and marks.rings.state() == "withdrawn")
        place = marks.check(1e9)
        check("one look at a time", place == ("Abyss", 0.0004, (800, 700)) and marks.check(1e9) is None)
        marks.checked(place, place)
        check("it is: the rings are back", marks.step == "on" and marks.rings.state() == "normal")
        check("not again at once", marks.check() is None)
        place = marks.check(1e9)
        marks.checked(place, ("Abyss", 0.0004, (820, 700)))
        check("the tree was moved: the rings follow", marks.step == "on" and marks.first == (820, 700) and marks.rings.state() == "normal")
        marks.checked(place, None)
        check("an answer about the older place is dropped", marks.step == "on")
        marks.check(1e9)
        marks.checked(("Abyss", 0.0004, (820, 700)), ("Abyss", 0.0004, (800, 700)))
        marks.under = pit
        check("no look while a node is read", marks.check(1e9) is None)
        marks.under = None
        looks = 0
        for step in range(200):
            if marks.watch(x, y, 20 + step / 10):
                looks += 1
                marks.seen(pit, None, 20 + step / 10)
        check("not looked for forever", looks == 5)
        small = next(key for key in marks.places if atlas.nodes[key].kind == "small")
        spot = [round(a + b) for a, b in zip(marks.places[small], AREA)]
        check("a node without options gets no look", [marks.watch(*spot, 50 + step) for step in range(5)] == [None] * 5 and marks.rings.state() == "withdrawn")
        marks.wanted[small] = (1, "x")
        marks.watch(x, y, 70)
        marks.watch(x, y, 70.3)
        marks.watch(x, y, 70.5)
        marks.seen(pit, (1, 2, 3, 4), 70.5)
        marks.watch(*spot, 71)
        check("on to the next node: that one is looked at", marks.watch(*spot, 71.4) == small)
        marks.off()
        evil = next(key for key, node in atlas.nodes.items() if node.name == "Armaments of Evil")
        cards = Strategies(pathlib.Path(folder) / "open.json", "poe2")
        way = atlas.valid(atlas.way([], evil))
        cards.put({"title": "Evil", "tree": way, "nodes": "A note", "author": "Somebody"}, own=False)
        panel = StrategyPanel(root, marks.fonts, cards, FarmLog(pathlib.Path(folder) / "farm.json"), lambda title: True, guide=lit)
        lit.choose("Evil", way, "Abyss", "A note")
        marks.press(AREA, 0, 0, ("Abyss", 0.0004, (800, 700)))
        said = lambda: [marks.canvas.itemcget(item, "text") for item in marks.canvas.find_all() if marks.canvas.type(item) == "text"]  # noqa: E731
        check("an option nobody told is said to be open", "вибір не вказано" in said() and atlas.open_choices(way, "A note") == [
            key for key in way if key in atlas.options] and evil in way)
        panel.guide_changed = marks.off
        for number in (2, 1):
            panel.pick(cards.items[0], way, evil, number)
        marks.press(AREA, 0, 0, ("Abyss", 0.0004, (800, 700)))
        kept = Strategies(pathlib.Path(folder) / "open.json", "poe2").items[0]
        check("the player picks it, the last pick counts", kept["nodes"] == "A note\nArmaments of Evil: Desecration" and "1 · Desecration" in said()
              and (kept["own"], kept["author"]) == (False, "Somebody"))
        marks.checked(marks.check(1e9), None)
        check("the tree is closed: the rings go away", marks.step == "off" and marks.rings.state() == "withdrawn" and marks.check(1e9) is None)

        class Reader:
            def __init__(self, still, tree):
                self.score, self.found = still, {"score": tree, "zoom": 0.0004, "x": 5.0, "y": 6.0}

            def still(self, *_):
                return self.score

            def tree(self, *_):
                return self.found

        here, hidden = ("Abyss", 0.0003, (1.0, 2.0)), []
        follow = lambda still, tree: follow_branch(lit, Reader(still, tree), AREA, here, lambda: hidden.append(1))  # noqa: E731
        check("still there: the rings stay on", follow(0.9, 0) == here and not hidden)
        check("moved or closed: looked for without the rings", follow(0.59, 0.9) == ("Abyss", 0.0004, (5.0, 6.0)) and follow(0.59, 0.59) is None and len(hidden) == 2)
        check("a late answer changes nothing", marks.seen(pit, (1, 2, 3, 4)) is False and marks.watch(x, y, 60) is None)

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
