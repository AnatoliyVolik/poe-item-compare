"""Turns a Path of Building 2 build (standard input) into Build Planner files (JSON on standard output).

A process of its own: a build of somebody else may break Path of Building, and the overlay must go on with the player's own.
"""
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from games import ROOT  # noqa: E402

CREATE_NO_WINDOW = 0x08000000
SECONDS = 90


def export(xml, name):
    """[(title, bytes of the file)] for every loadout; empty when Path of Building cannot read the build."""
    installed = ROOT / "PoE Item Compare Overlay.exe"  # Takes the arguments of python.exe.
    command = [str(installed if installed.is_file() else sys.executable), "-I", "-X", "utf8", str(pathlib.Path(__file__).resolve()), name]
    try:
        done = subprocess.run(command, input=xml.encode("utf-8"), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              creationflags=CREATE_NO_WINDOW, timeout=SECONDS)
        lines = done.stdout.decode("utf-8", "replace").splitlines()
        return [(title, text.encode("utf-8")) for title, text in json.loads(lines[-1])]
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired) as error:
        print(f"tree export error: {error}", flush=True)
        return []


def main():
    from compare import Comparator
    comparator = Comparator("poe2")
    comparator.load_xml(sys.stdin.buffer.read().decode("utf-8"))
    print(json.dumps(comparator.tree_files(sys.argv[1])), flush=True)


if __name__ == "__main__":
    main()
