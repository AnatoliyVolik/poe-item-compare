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
from build_files import BuildFiles, NotABuild, current_nodes, entry_id, parse_build, planner_folder, pob_xml, read_source, read_text, safe_name  # noqa: E402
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
    nodes = current_nodes()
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

        def discard(path):
            thrown.append(path.read_bytes())
            path.unlink()

        files = BuildFiles(temporary / "new" / "BuildPlanner", nodes, discard)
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

        root = tk.Tk()
        root.withdraw()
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
