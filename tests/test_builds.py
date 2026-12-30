"""Checks files for the Build Planner: reading, saving and turning a Path of Building build into them."""
import base64
import json
import pathlib
import sys
import tempfile
import time
import tkinter as tk
import zipfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from build_export import export  # noqa: E402
from build_files import BuildFiles, NotABuild, current_tree, entry_id, parse_build, picks_of, planner_folder, pob_xml, read_source, read_text, repaired, safe_name, taken_nodes  # noqa: E402
from build_panel import BuildPanel  # noqa: E402
from theme import Fonts  # noqa: E402

GOOD = {"name": "Titan", "author": "GGG", "ascendancy": "Warrior1", "passives": ["melee17", {"id": "strength89"}, "no_such_node"],
        "skills": ["Metadata/Items/Gems/SkillGemEarthquake"]}
XML = """<?xml version="1.0" encoding="UTF-8"?>
<PathOfBuilding2>
<Build ascendClassName="None" className="Monk" level="17" mainSocketGroup="1" targetVersion="0_1" viewMode="TREE"/>
<Tree activeSpec="1">
<Spec title="Campaign" ascendClassId="0" classId="10" nodes="7576,10364,14725,17366,17386,18970,27910,29361,32545,33866,34233,34570,36931,38676,42857,44683,46213,48198,49220,52980,53938,56045,61196" treeVersion="1_0">
<Overrides><AttributeOverride dexNodes="56045" intNodes="" strNodes="61196"/></Overrides></Spec>
<Spec title="Endgame" ascendClassId="0" classId="10" nodes="7576,10364,14725,56045" treeVersion="1_0"/>
</Tree>
<Skills activeSkillSet="1"><SkillSet id="1"><Skill enabled="true" mainActiveSkill="1">
<Gem enabled="true" enableGlobal1="true" gemId="Metadata/Items/Gems/SkillGemLightningArrow" level="2" nameSpec="Lightning Arrow" quality="0" skillId="LightningArrowPlayer" variantId="LightningArrow"/>
</Skill></SkillSet></Skills>
</PathOfBuilding2>"""
OLD = """attack13_ attack14 attack16 attack41__ attack42 attack43 attack45 attack_damage1 attack_damage3 attack_speed25
attack_speed27 attack_speed37 attack_speed46 attack_speed47 attack_speed57 attack_speed58 attack_speed60_
cold29 cold39__ cold49 cold50 cold51 dexterity10 dexterity11 dexterity39 dexterity40 dexterity5 dexterity6
elemental16 elemental18 elemental25 elemental26 elemental27 elemental28 elemental32 intelligence10
shadow_monk_notable1 six704 jewel_slot1960""".split()
checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def problem(action, *args):
    try:
        action(*args)
    except NotABuild as error:
        return str(error)
    return None


def code(xml):
    return base64.urlsafe_b64encode(zlib.compress(xml.encode())).decode()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    good = json.dumps(GOOD).encode()
    check("game folder", planner_folder().parts[-3:] == ("My Games", "Path of Exile 2", "BuildPlanner"))
    tree = current_tree()
    nodes = tree.nodes
    check("nodes of the tree are known", len(nodes) > 4000 and {"melee17", "strength89", "AscendancyWarrior1Notable4"} <= nodes)
    check("build file is read, with a byte order mark too", parse_build(good) == GOOD and parse_build(b"\xef\xbb\xbf" + good) == GOOD)
    check("other JSON is refused", not any(map(parse_build, (b"[]", b"{}", b'{"name": 5, "passives": []}', b'{"name": "x"}', b"\xff\x00"))))
    check("file names are safe", (safe_name('a/b:c?"'), safe_name(" .. "), safe_name("con")) == ("a-b-c--", "Build", "_con"))
    check("text: build, code, saved file", read_text(good.decode())[0][0][0] == "Titan" and read_text(code(XML)) == ([], XML)
          and read_text(XML) == ([], XML))
    check("text: what is wrong", [problem(read_text, text) for text in
                                 ("  ", "https://pobb.in/abc", code("<PathOfBuilding/>"), "hello there", "<a", code("<x/>"))]
          == ["empty", "link", "poe1", "unknown", "unknown", "unknown"])

    with tempfile.TemporaryDirectory() as temporary:
        temporary, thrown = pathlib.Path(temporary), []

        busy = [1, 1]

        def discard(path):
            if busy:
                busy.pop()
                raise OSError("busy")  # As while the game reads the file.
            thrown.append(path.read_bytes())
            path.unlink()

        files = BuildFiles(temporary / "new" / "BuildPlanner", tree, discard)
        check("no folder yet: an empty list", files.list() == [])
        archive = temporary / "guide.zip"
        with zipfile.ZipFile(archive, "w") as packed:
            packed.writestr("../../evil.build", good)
            packed.writestr("Late.build", good.replace(b"Titan", b"Late"))
            packed.writestr("readme.txt", "hi")
        for name, data in read_source(archive)[0]:
            files.save(name, data)
        check("archive: only build files, only into the folder", sorted(path.name for path in files.folder.iterdir()) == ["Late.build", "evil.build"]
              and not list(temporary.glob("*.build")))
        (temporary / "x.build").write_bytes(b"nonsense")
        check("broken file is refused", problem(read_source, temporary / "x.build") == "unknown")
        shown = files.list()
        check("list", [(item["name"], item["passives"], item["skills"], item["gone"]) for item in shown] == [("Late", 3, 1, 1), ("Titan", 3, 1, 1)])
        files.save("Late", b"same?")
        files.save("Late", b"same?")
        check("older file goes to the bin once", len(thrown) == 1 and b"Late" in thrown[0] and len(files.list()) == 1)

        made = export(XML, "Guide · їжак")
        builds = {title: parse_build(data) for title, data in made}
        check("a file for every tree of the code", sorted(builds) == ["Guide · їжак - Campaign", "Guide · їжак - Endgame"])
        campaign = builds.get("Guide · їжак - Campaign") or {"passives": [], "skills": []}
        ids = [entry_id(entry) for entry in campaign["passives"]]
        check("nodes have the ids of the game", len(ids) >= 20 and set(ids) <= nodes)
        check("attributes to pick are named", sorted(entry["additional_text"] for entry in campaign["passives"] if entry.get("additional_text"))
              == ["Allocate Dexterity", "Allocate Strength"])
        check("skills are there", [entry_id(entry) for entry in campaign["skills"]] == ["Metadata/Items/Gems/SkillGemLightningArrow"])
        check("unreadable build gives nothing", export("<PathOfBuilding2/>", "Odd") == [])
        mixed = pob_xml(XML.replace('treeVersion="1_0"', 'treeVersion="0_0"', 1))
        check("tree of an old patch is left out", "Campaign" not in mixed and "Endgame" in mixed)
        check("only old trees: said so", problem(pob_xml, XML.replace("1_0", "0_0")) == "old")

        # A guide drawn on the tree of 0.5: Hail and its two small nodes hung on dexterity39 then, now they hang two nodes further.
        guide = {"name": "Old", "passives": [
            {"id": entry_id(entry), "additional_text": "Allocate Dexterity"} if entry_id(entry) in tree.attributes else entry_id(entry)
            for entry in OLD]}
        main, cut = tree.groups(taken_nodes(guide))
        check("nodes cut off are found", sorted(map(len, cut)) == [1, 3] and len(main) == len(OLD) - 4)
        fixed, added, dropped = repaired({**guide, "passives": [*guide["passives"], "no_such_node"]}, tree, "note")
        ids = taken_nodes(fixed)
        check("path is joined, a far jewel socket is left out", (added, dropped) == (2, 2) and not tree.groups(ids)[1]
              and {"dexterity41", "dexterity42", "cold51"} <= set(ids) and "jewel_slot1960" not in ids)
        check("added nodes say what to pick", fixed["passives"][-1]["additional_text"] == "Allocate Dexterity\nnote")
        check("a good path stays as it is", repaired(fixed, tree, "note") == (fixed, 0, 0))
        check("nodes of weapon sets 1 and 2 do not join each other", len(tree.groups(
            {node: {"cold49": 1, "cold50": 2}.get(node, 0) for node in ids})[1]) == 1)
        check("bridge to a node of set 1 is of set 1", set(tree.repair(
            {node: int(node.startswith("cold")) for node in taken_nodes(guide)})[0].values()) == {1})

        # The author wrote the ascendancy into one stage only.
        climb = ["AscendancyMonk1Start", "AscendancyMonk1Small8", "AscendancyMonk1Notable6"]
        more = [*climb, "AscendancyMonk1Small3", "AscendancyMonk1Notable8"]
        stages = BuildFiles(temporary / "stages", tree, discard)
        for name, passives, chosen in (("Way - 1", ["melee17"], None), ("Way - 2", ["melee17", *climb], "Monk1"),
                                       ("Way - 3", ["melee17", *more], "Monk1"), ("Alone", ["melee17"], None)):
            build = {"name": name, "passives": passives, **({"ascendancy": chosen} if chosen else {})}
            stages.save(name, json.dumps(build).encode())
        found = stages.ascents(stages.list())
        order = ["AscendancyMonk1Small8", "AscendancyMonk1Notable6", "AscendancyMonk1Small3", "AscendancyMonk1Notable8"]
        check("ascendancy of a guide: order and stages without it", [(a["guide"], a["id"], a["order"], [i["name"] for i in a["missing"]]) for a in found]
              == [("Way", "Monk1", order, ["Way - 1"])])
        check("ascendancy nodes are described", tree.ascendancies["Monk1"] == "Martial Artist" and tree.about[order[1]][:2] == ("Way of the Mountain", True)
              and "Mountain's Teachings" in tree.about[order[1]][2])
        check("ascendancy is added once", (stages.add_ascents(str), stages.add_ascents(str)) == (1, 0))
        first = parse_build((stages.folder / "Way - 1.build").read_bytes())
        check("added nodes carry their point", first["ascendancy"] == "Monk1" and set(taken_nodes(first)) == {"melee17", *more}
              and next(e for e in first["passives"] if entry_id(e) == order[2])["additional_text"] == "3")
        stages.save("Way - 4", json.dumps({"name": "Way - 4", "passives": ["AscendancyMonk3Start", "AscendancyMonk3Small1"], "ascendancy": "Monk3"}).encode())
        check("two different ascendancies: no guessing", stages.ascents(stages.list()) == [])

        guides = {guide["guide"]: guide for guide in stages.guides(stages.list())}
        check("two ascendancies in one guide: both are named, three are offered", guides["Way"]["ascent"] is None
              and guides["Way"]["named"] == ["Monk1", "Monk3"] and guides["Way"]["offered"] == ["Monk1", "Monk2", "Monk3"])

        # The player's own ascendancy instead of the guide's.
        def passives(name):
            build = parse_build((stages.folder / f"{name}.build").read_bytes())
            return build.get("ascendancy"), taken_nodes(build), build

        before = {name: passives(name)[:2] for name in ("Way - 1", "Way - 3", "Way - 4")}
        lucid, dream, gift = (f"AscendancyMonk3{end}" for end in ("Notable6_Choice", "Notable5", "Notable4"))
        own = tree.climb_to(tree.climb_to([], lucid), gift)
        check("the way to a node is added", len(own) == 6 and own[1] == dream and own[3] == lucid and tree.is_climb(own))
        check("without a node what hung on it goes too", tree.climb_without(own, dream) == own[4:] and tree.climb_without(own, lucid) == [*own[:2], *own[4:]])
        stages.choose("Way", "Monk3", own, str)
        check("own ascendancy is in every stage, the tree is kept", all(passives(f"Way - {n}")[0] == "Monk3" and set(own) <= set(passives(f"Way - {n}")[1])
              and not any("Monk1" in node for node in passives(f"Way - {n}")[1]) for n in (1, 2, 3, 4)) and "melee17" in passives("Way - 3")[1])
        way = next(guide for guide in stages.guides(stages.list()) if guide["guide"] == "Way")
        check("order of the player is kept", way["own"] and way["ascent"]["order"] == own and not way["ascent"]["missing"])
        check("options of a node", [text.split()[-1] for text in tree.options[lucid]] == ["Purple", "Blue", "Red"])
        stages.pick("Way", lucid, 2)
        stages.pick("Way", lucid, 1)
        note = next(e for e in passives("Way - 2")[2]["passives"] if entry_id(e) == lucid)["additional_text"]
        check("picked option is written once", note.count("<gold>") == 1 and note.startswith("<gold>{1 · All Flames") and note.endswith("\n4"))
        fresh = json.dumps({"name": "Way - 3", "passives": ["melee17", *more], "ascendancy": "Monk1"}).encode()
        stages.save("Way - 3", fresh)
        check("own choice comes back after an import", stages.keep_choices(["Way - 3"], str) == ["Acolyte of Chayula"]
              and passives("Way - 3")[0] == "Monk3" and stages.list()[-2]["picks"] == {lucid: 1})
        stages.give_back("Way")
        check("back to the guide's version", {name: passives(name)[:2] for name in before} == before)
        stages.choose("Way", "Monk3", own, str)
        stages.save("Way - 3", json.dumps({"name": "Way - 3", "passives": ["AscendancyWitch1Start"], "ascendancy": "Witch1"}).encode())
        check("a guide for another class drops the choice", stages.keep_choices(["Way - 3"], str) == [] and "Way" not in stages.choices()
              and passives("Way - 3")[0] == "Witch1")
        chosen = XML.replace('ascendClassName="None"', 'ascendClassName="Acolyte of Chayula"').replace('ascendClassId="0"', 'ascendClassId="3"').replace(
            'nodes="7576,10364,14725,56045"', 'nodes="7576,10364,14725,56045,74,1347,50098,11771,52395"').replace(
            'treeVersion="1_0"/>', 'treeVersion="1_0"><Overrides><VariantOverride nodeId="52395" effectId="26283"/></Overrides></Spec>')
        late = next((parse_build(data) for title, data in export(chosen, "Pick") if title.endswith("Endgame")), None)
        check("option chosen in Path of Building is taken over", late and picks_of(late, tree) == {lucid: 2})

        root = tk.Tk()
        root.withdraw()
        shown = BuildPanel(root, Fonts(root, 1), stages)
        shown.render()
        shown.edit("Alone", "Monk3", [])
        shown.toggle(lucid)
        shown.toggle(gift)
        shown.toggle("AscendancyMonk3Notable1")
        full = list(shown.draft["order"])
        shown.toggle("AscendancyMonk3Notable9")
        check("no more than eight points", len(full) == 8 and shown.draft["order"] == full)
        shown.change(stages.choose, "Alone", "Monk3", full, str)
        check("chosen in the window", shown.draft is None and passives("Alone")[0] == "Monk3" and set(full) <= set(passives("Alone")[1]))
        shown.destroy()
        sent = []
        panel = BuildPanel(root, Fonts(root, 1), files, lambda *given: sent.append(given) or made)
        panel.clipboard_get = lambda: code(XML)
        panel.paste()
        for _ in range(50):
            root.update()
            time.sleep(0.01)
        check("pasted code goes to Path of Building", sent and sent[0][0] == XML and not panel.waiting)
        check("made files are saved and shown", len(files.list()) == 3 and len(panel.files.list()) == 3)
        item, button = files.list()[0], tk.Label(root)
        panel.remove(item, button)
        check("first press only asks", item["path"].exists())
        panel.remove(item, button)
        check("second press removes", not item["path"].exists())
        root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
