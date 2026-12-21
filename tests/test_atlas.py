"""Checks the atlas tree: the data, the way to a node, giving nodes back, and picking nodes in the window."""
import pathlib
import sys
import tempfile
import tkinter as tk
import types

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from atlas import BRANCHES, load  # noqa: E402
from farm import FarmLog  # noqa: E402
from main_window import MainWindow  # noqa: E402
from settings import Settings  # noqa: E402
from strategies import Strategies, decode, encode  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def click(canvas, key, move=0):
    x, y = canvas.spot(key)
    canvas.motion(types.SimpleNamespace(x=x, y=y))
    canvas.press(types.SimpleNamespace(x=x, y=y))
    if move:
        canvas.pull(types.SimpleNamespace(x=x + move, y=y))
    canvas.release(types.SimpleNamespace(x=x + move, y=y))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    atlas = load("poe2")
    check("no tree for PoE 1", load("poe1") is None)
    check("all branches have a start", set(atlas.starts) == set(BRANCHES) == {node.branch for node in atlas.nodes.values()})
    check("no game markup left", not any("[" in node.text + node.name for node in atlas.nodes.values()))
    everything = [key for key, node in atlas.nodes.items() if node.kind != "start"]
    check("every node can be reached", all(atlas.way([], key)[-1] == key for key in everything)
          and set(atlas.valid(everything)) == set(everything))
    check("every way is connected", all(atlas.valid(atlas.way([], key)) == atlas.way([], key) for key in everything))
    named = {node.name: key for key, node in atlas.nodes.items() if node.branch == "Breach" and node.name}
    hives, queen = named["Swelling Hives"], named["Sole Purpose"]
    taken = atlas.toggle([], hives)
    more = atlas.toggle(taken, queen)
    check("the second way starts from what is taken", more[:len(taken)] == taken and more[-1] == queen and len(set(more)) == len(more))
    check("giving back a node drops what hung on it", atlas.toggle(more, more[0]) == atlas.valid(more[1:]) and
          more[0] not in atlas.toggle(more, more[0]))
    check("a leaf goes alone", atlas.toggle(more, queen) == more[:-1])
    check("the way comes before a node, the rest keeps its order", atlas.valid(more[::-1])[-1] in (more[0], *more) and
          all(any(near in atlas.starts.values() or near in atlas.valid(more[::-1])[:at] for near in atlas.near[key])
              for at, key in enumerate(atlas.valid(more[::-1]))) and set(atlas.valid(more[::-1])) == set(more) and atlas.valid(more) == more)
    rarest = next(key for key, node in atlas.nodes.items() if node.name == "Nemesis Rising")
    both = atlas.toggle(more, rarest)
    check("every branch is counted from 1", [atlas.numbers(both)[key] for key in both] ==
          [*range(1, len(more) + 1), *range(1, len(both) - len(more) + 1)])
    bonuses, rest = atlas.bonuses(both, "nemesis rising: Rarity\nmy note: x\nSole Purpose:\nBalance of Power: A\nSole Purpose: Fire")
    check("bonuses by branch", list(bonuses) == ["Main", "Breach"] and bonuses["Breach"] == [(len(more), "Sole Purpose", "Fire")]
          and rest == "my note: x\nSole Purpose:\nBalance of Power: A")
    check("mechanic by points", atlas.mechanic(more) == "Розлом" and atlas.mechanic([]) == "")
    check("unknown, loose and start nodes are dropped", atlas.valid([1, queen, *atlas.starts.values(), taken[0], taken[0]]) == [taken[0]])
    check("search", hives in atlas.search("hives additional wave") and not atlas.search("  ") and not atlas.search("qqq"))

    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        store = Strategies(folder / "a.json", "poe2")
        item = store.put({"title": "x", "tree": more})
        check("tree saved in order", Strategies(folder / "a.json", "poe2").items[0]["tree"] == more)
        big = encode(store.put({"title": "all", "tree": everything}))
        check(f"tree in the code (whole tree: {len(big)} chars)", decode(encode(item), "poe2")["tree"] == more
              and decode(big, "poe2")["tree"] == everything)
        for bad in ("a", [1.5], [True], [-1], ["1"], [10 ** 30], list(range(1, 1000)), {"a": 1}):
            try:
                store.put({"title": "bad", "tree": bad})
                check(f"bad tree {str(bad)[:20]}", False)
            except ValueError:
                pass
        check("bad trees are refused", len(store.items) == 2)

        root = tk.Tk()
        root.withdraw()
        window = MainWindow(root, "x", Settings(folder / "ui.json"), lambda c: None, game="poe2",
                            farm=FarmLog(folder / "farm.json"), strategies_path=folder / "s.json")
        window.win.overrideredirect(True)
        window.win.geometry("860x800+-9000+-9000")
        window.win.deiconify()
        window.select("strategies")
        panel = window.strategies
        panel.start_form()
        panel.edit_tree()
        window.win.update()
        page, canvas = panel.page, panel.page.canvas
        page.show("Breach")
        click(canvas, hives, move=60)
        check("dragging picks nothing", canvas.taken == [])
        click(canvas, hives)
        click(canvas, queen)
        check("clicks pick nodes with the way", canvas.taken == more)
        check("the order is listed", page.keys == more and page.order.size() == len(more) and page.order.get(0).startswith(" 1. "))
        page.order.selection_set(len(more) - 1)
        page.pick()
        check("a line of the list shows its node", canvas.hover == queen and page.name.cget("text").endswith(f"№{len(more)}"))
        page.undo()
        check("undo", canvas.taken == taken)
        click(canvas, queen)
        x, y = canvas.spot(queen)
        stopped = canvas.wheel(types.SimpleNamespace(x=x, y=y, delta=120))
        after = canvas.spot(queen)
        check("zoom keeps the node under the mouse", abs(after[0] - x) < 1 and abs(after[1] - y) < 1 and stopped == "break")
        page.query.set("hives")
        page.next()
        check("search marks and names a node", canvas.found and page.name.cget("text"))
        page.close = None
        panel.close_tree()
        check("cancel keeps the old tree", panel.form["tree"] == [])
        panel.edit_tree()
        window.win.update()
        done = next(c for c in panel.page.winfo_children()[0].winfo_children() if c.cget("text") == "Готово")
        panel.page.canvas.set(more)
        done.command()
        text = panel.form["texts"]["nodes"].get("1.0", "end-1c")
        check("mechanic and bonuses are suggested", panel.form["mechanic"].get() == "Розлом" and "Sole Purpose: " in text)
        panel.form["texts"]["nodes"].insert("end", "melee")
        panel.edit_tree()
        done = next(c for c in panel.page.winfo_children()[0].winfo_children() if c.cget("text") == "Готово")
        done.command()
        text = panel.form["texts"]["nodes"].get("1.0", "end-1c")
        check("the typed bonus stays", text.count("Sole Purpose") == 1 and text.endswith("melee"))
        panel.store_form()
        saved = panel.store.items[0]
        check("a tree is enough to save", saved["title"] == "Розлом" and saved["tree"] == more and saved["nodes"] == "Sole Purpose: melee")
        window.win.update()
        panel.open_tree(more, "x")
        window.win.update()
        click(panel.page.canvas, queen)
        check("a shown tree cannot be changed", panel.page.canvas.taken == more)
        panel.close_tree()
        panel.start_form(saved)
        panel.store_form()
        check("editing keeps the tree", panel.store.items[0]["tree"] == more and len(panel.store.items) == 1)
        root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
