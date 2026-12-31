"""Turns Atlas.json of github.com/repoe-fork/poe2 into the small file the program draws the atlas from.

Usage: python -I tools/atlas_data.py Atlas.json 1.0.0.5.3
"""
import json
import math
import pathlib
import re
import sys

OUT = pathlib.Path(__file__).resolve().parent.parent / "src" / "atlas" / "poe2.json"
MARKUP = re.compile(r"\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]")


def main(source, version):
    data = json.loads(pathlib.Path(source).read_text(encoding="utf-8"))
    radii, slots, passives = data["orbit_radii"], data["skills_per_orbit"], data["passives"]
    nodes, edges, options = {}, [], {}
    for group in data["groups"]:
        for spot in group["passives"]:
            angle, radius = 2 * math.pi * spot["position_clockwise"] / slots[spot["radius"]], radii[spot["radius"]]
            info = passives[str(spot["hash"])]
            kind = ("start" if spot["hash"] in data["roots"] else "choice" if info["is_keystone"]
                    else "big" if info["is_notable"] else "small")
            text = "\n".join(MARKUP.sub(r"\1", line) for line in info["stat_text"])
            nodes[spot["hash"]] = [round(group["x"] + radius * math.sin(angle)), round(group["y"] - radius * math.cos(angle)),
                                   kind, (info.get("atlas_subtree") or {}).get("id", "Main"), info["name"], text]
            if info.get("variants"):  # In the order of the numbers in the game: [name, text].
                options[spot["hash"]] = [[passives[str(key)]["name"].partition(": ")[2],
                                          "\n".join(MARKUP.sub(r"\1", line) for line in passives[str(key)]["stat_text"])] for key in info["variants"]]
            edges += [[spot["hash"], other] for other in spot["connections"]]
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"version": version, "source": "https://github.com/repoe-fork/poe2", "nodes": nodes, "edges": edges, "options": options},
                              ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")
    print(f"{len(nodes)} nodes, {len(edges)} edges, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(*sys.argv[1:])
