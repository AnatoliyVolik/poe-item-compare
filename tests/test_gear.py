"""Checks gear changes and undo on the saved real build, and draws the panel."""
import ctypes as C
import ctypes.wintypes as W
import hashlib
import pathlib
import subprocess
import sys
import tempfile
import time
import tkinter as tk

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import overlay as O  # noqa: E402
from gear import new_entry, reconcile  # noqa: E402
from main_window import MainWindow  # noqa: E402
from settings import Settings  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def ring(name, life):
    return "\n".join([
        "Item Class: Rings", "Rarity: Rare", name, "Coral Ring", "--------",
        "Requirements:", "Level: 1", "--------", "Item Level: 80", "--------",
        "+25 to maximum Life (implicit)", "--------", f"+{life} to maximum Life", "+30% to Lightning Resistance",
    ])


TWO_HAND = "\n".join([
    "Item Class: Two Hand Swords", "Rarity: Rare", "Test Greatblade", "Corroded Blade", "--------",
    "Requirements:", "Level: 1", "--------", "Item Level: 80", "--------", "Adds 10 to 20 Physical Damage",
])


def slot_item(engine, slot):
    return next(entry["item"] for entry in engine.comparator.gear() if entry["slot"] == slot)


def same(a, b):
    return abs(a["DPS"] - b["DPS"]) < 0.001 and abs(a["TotalEHP"] - b["TotalEHP"]) < 0.001


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    C.windll.user32.SetProcessDPIAware()
    build_file = O.newest_build()
    file_hash = hashlib.sha256(build_file.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as folder:
        store = pathlib.Path(folder) / "gear.json"
        engine = O.Engine("balanced", store)
        engine.refresh()
        base = engine.comparator.stats()
        original = slot_item(engine, "Ring 1")

        candidate, card = engine.candidate_for(ring("First Loop", 70))
        check("F10 item offers both ring slots", candidate and {o["slot"] for o in candidate["options"]} == {"Ring 1", "Ring 2"})
        check("equip into chosen slot", engine.equip(ring("First Loop", 70), "Ring 1"))
        check("slot shows new item", "First Loop" in slot_item(engine, "Ring 1"))
        check("stats changed", not same(engine.comparator.stats(), base))
        check("later comparisons use new item", any("First Loop" in o["replaces"] for o in engine.comparator.compare(ring("X", 1))["options"]))
        state = engine.gear_state()
        check("state marks changed slot", any(s["slot"] == "Ring 1" and s["entry_id"] for s in state["slots"]))
        print(f"   vs PoB: DPS {state['dps_pct']:+.1f}% EHP {state['ehp_pct']:+.1f}%")

        engine.equip(ring("Second Loop", 90), "Ring 1")
        check("second change stacks", "Second Loop" in slot_item(engine, "Ring 1") and len(engine.entries) == 2)
        check("history remembers replaced item", "First Loop" in engine.entries[-1]["replaced"])
        engine.undo_last()
        check("undo returns previous change", "First Loop" in slot_item(engine, "Ring 1"))

        reopened = O.Engine("balanced", store)
        reopened.refresh()
        check("changes survive restart", "First Loop" in slot_item(reopened, "Ring 1"))
        reopened.revert_all()
        check("revert all restores item", slot_item(reopened, "Ring 1") == original)
        check("revert all restores exact stats", same(reopened.comparator.stats(), base))

        engine = reopened
        off_hand = slot_item(engine, "Weapon 2")
        check("two-hander equips", engine.equip(TWO_HAND, "Weapon 1"))
        check("two-hander clears off-hand", slot_item(engine, "Weapon 2") == "")
        engine.undo_last()
        check("undo restores off-hand", slot_item(engine, "Weapon 2") == off_hand)
        check("wrong slot rejected", not engine.equip(ring("Bad", 1), "Helmet") and not engine.entries)

        entry = new_entry("Ring 1", "raw", "A", "B", "B")
        check("kept while PoB slot is unchanged", reconcile([entry], {"Ring 1": "B"}) == [entry])
        check("dropped after real gear import", reconcile([entry], {"Ring 1": "A"}) == [])
        check("PoB build file untouched", hashlib.sha256(build_file.read_bytes()).hexdigest() == file_hash)

        engine.equip(ring("First Loop", 70), "Ring 1")
        candidate, _ = engine.candidate_for(ring("Second Loop", 90))
        sent = []
        root = tk.Tk()
        root.withdraw()
        foreground = C.windll.user32.GetForegroundWindow()
        window = MainWindow(root, "Test", Settings(pathlib.Path(folder) / "ui.json"), sent.append)
        panel, panel.win = window.gear, window.win
        window.win.attributes("-topmost", False)
        window.win.geometry("780x800-4000-4000")  # Off the screen: the player may be in the game.
        window.placed = True
        panel.update_state(engine.gear_state())
        panel.show_candidate(candidate)
        window.present("gear")
        for _ in range(25):
            root.update()
            time.sleep(0.02)
        check("panel is visible", panel.win.winfo_viewable())
        print("   focus kept by previous window:", C.windll.user32.GetForegroundWindow() == foreground)
        if len(sys.argv) > 1:
            hwnd = C.windll.user32.GetParent(panel.win.winfo_id()) or panel.win.winfo_id()
            rect = W.RECT()
            C.windll.user32.GetWindowRect(hwnd, C.byref(rect))
            script = (
                "Add-Type -AssemblyName System.Drawing;"
                f"$b=New-Object Drawing.Bitmap {rect.right-rect.left},{rect.bottom-rect.top};"
                "$g=[Drawing.Graphics]::FromImage($b);"
                f"$g.CopyFromScreen({rect.left},{rect.top},0,0,$b.Size);$b.Save('{sys.argv[1]}')"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
        panel.equip("Ring 2")
        check("panel sends chosen slot", sent and sent[-1][0] == "equip" and sent[-1][2] == "Ring 2")
        panel.ask_reset()
        check("first press only asks", sent[-1][0] == "equip" and "Точно" in panel.reset_button["text"])
        panel.ask_reset()
        check("second press reverts all", sent[-1] == ("revert_all",) and "Точно" not in panel.reset_button["text"])
        root.destroy()
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
