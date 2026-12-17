"""End-to-end check against a small synthetic character in real PoB calculations."""
import base64
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from compare import Comparator, render  # noqa: E402


def ring(name, *mods):
    return "\n".join([
        "Item Class: Rings", "Rarity: Rare", name, "Iron Ring", "--------",
        "Requirements:", "Level: 1", "--------", "Item Level: 80", "--------",
        "Adds 1 to 4 Physical Damage to Attacks (implicit)", "--------", *mods,
    ])


def sword(name, damage_mod):
    return "\n".join([
        "Item Class: One Hand Swords", "Rarity: Rare", name, "Rusted Sword", "--------",
        "Requirements:", "Level: 1", "--------", "Item Level: 80", "--------", damage_mod,
    ])


CURRENT_RING = ring("Current Loop", "+50 to maximum Life", "+40% to Fire Resistance")
CURRENT_SWORD = sword("Current Blade", "Adds 10 to 20 Physical Damage")
CASES = {
    "better ring": (ring("Better Loop", "+90 to maximum Life", "+45% to Fire Resistance"), "Ring 1", "better"),
    "worse ring": (ring("Worse Loop", "+5 to maximum Life", "+1% to Fire Resistance"), "Ring 1", "worse"),
    "trade-off sword": (sword("Glass Blade", "Adds 40 to 80 Physical Damage\n-60 to maximum Life"), "Weapon 1", "mixed"),
}


def equip(comparator, raw, slot):
    comparator._set_input(raw)
    comparator.host.run(f"""
        local tab = main.modes.BUILD.itemsTab
        local item = new("Item"):Item(POB_INPUT)
        assert(item.base, "fixture item not parsed")
        tab:AddItem(item, true)
        tab.slots["{slot}"]:SetSelItemId(item.id)
        tab:PopulateSlots()
        tab:AddUndoState()
        main.modes.BUILD.buildFlag = true
        POB_frames(2)
    """)


def setup(comparator):
    comparator.host.run('main:SetMode("BUILD", false, "Fixture"); POB_frames(3)')
    equip(comparator, CURRENT_RING, "Ring 1")
    equip(comparator, CURRENT_SWORD, "Weapon 1")
    comparator._set_input("Slot: Weapon 1\nCleave 20/0 Default 1\n")
    comparator.host.run("""
        local build = main.modes.BUILD
        build.characterLevel = 90
        build.skillsTab:PasteSocketGroup(POB_INPUT)
        build.mainSocketGroup = #build.skillsTab.socketGroupList
        build.skillsTab:AddUndoState()
        build.buildFlag = true
        POB_frames(3)
    """)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    comparator = Comparator()
    print(f"boot: {comparator.host.boot_seconds:.1f}s")
    setup(comparator)
    failed = 0
    skill = comparator.host.eval("return main.modes.BUILD.calcsTab.mainEnv.player.mainSkill.activeEffect.grantedEffect.name")
    ok = skill == "Cleave"
    failed += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] main skill is {skill}")
    for name, (raw, slot, expected) in CASES.items():
        started = time.perf_counter()
        result = comparator.compare(raw)
        elapsed = (time.perf_counter() - started) * 1000
        option = next((o for o in result.get("options", []) if o["slot"] == slot), None)
        actual = option["verdict"] if option else "missing"
        ok = actual == expected
        failed += not ok
        print(f"\n[{'PASS' if ok else 'FAIL'}] {name}: expected {expected}, got {actual}, {elapsed:.0f} ms")
        print(render(result))
    unknown = comparator.compare("Rarity: Rare\nNope\nNot A Real Base\n--------\n+1 to Strength")
    ok = "error" in unknown
    failed += not ok
    print(f"\n[{'PASS' if ok else 'FAIL'}] unknown item is rejected")

    # A real export code must load and give the same numbers, through the CLI too.
    expected = comparator.compare(CASES["better ring"][0])["options"]
    xml = comparator.host.eval('return main.modes.BUILD:SaveDB("code")')
    code = base64.urlsafe_b64encode(zlib.compress(xml.encode("utf-8"))).decode()
    comparator.load_code(code)
    reloaded = comparator.compare(CASES["better ring"][0])["options"]
    pairs = {o["slot"]: o for o in reloaded}
    ok = all(
        o["slot"] in pairs
        and abs(o["dps_pct"] - pairs[o["slot"]]["dps_pct"]) < 0.01
        and abs(o["ehp_pct"] - pairs[o["slot"]]["ehp_pct"]) < 0.01
        for o in expected
    )
    failed += not ok
    print(f"\n[{'PASS' if ok else 'FAIL'}] build code round trip")

    with tempfile.TemporaryDirectory() as folder:
        build_file = pathlib.Path(folder) / "build.txt"
        item_file = pathlib.Path(folder) / "item.txt"
        build_file.write_text(code, encoding="utf-8")
        item_file.write_text(CASES["better ring"][0], encoding="utf-8")
        cli = subprocess.run(
            [sys.executable, "-I", str(ROOT / "src" / "compare.py"), "--build", str(build_file), "--item", str(item_file)],
            capture_output=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    ok = cli.returncode == 0 and "Ring 1" in cli.stdout and "КРАЩЕ" in cli.stdout
    failed += not ok
    print(f"[{'PASS' if ok else 'FAIL'}] command line")
    if not ok:
        print(cli.stdout[-800:], cli.stderr[-800:])
    print(f"\nfailed: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
