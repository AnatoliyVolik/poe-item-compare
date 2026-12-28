"""Compare a PoE 1 or PoE 2 item against a Path of Building character.

Usage: python -I src/compare.py --build build.txt --item item.txt [--game poe1|poe2] [--profile balanced|dps|defence]
"""
import argparse
import base64
import json
import pathlib
import sys
import zlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from games import GAMES  # noqa: E402
from i18n import t  # noqa: E402
from pob_host import ROOT, LUA_GLOBALSINDEX, PobHost, lua_quote  # noqa: E402

PROFILES = {"balanced": (0.5, 0.5), "dps": (0.8, 0.2), "defence": (0.2, 0.8)}
RESISTS = {"FireResist": "Вогонь", "ColdResist": "Холод", "LightningResist": "Блискавка"}
ATTRIBUTES = {"Str": "Сила", "Dex": "Спритність", "Int": "Інтелект"}
LABELS = {"better": "КРАЩЕ", "worse": "ГІРШЕ", "mixed": "СПІРНО", "same": "БЕЗ ЗМІН"}
NOISE_PCT = 0.5


def decode_build_code(code):
    text = "".join(code.split()).replace("-", "+").replace("_", "/")
    text += "=" * (-len(text) % 4)
    return zlib.decompress(base64.b64decode(text)).decode("utf-8")


def percent(old, new):
    if old == new:
        return 0.0
    if old <= 0:
        return 100.0 if new > 0 else -100.0
    return (new - old) / old * 100


def warnings_for(before, after):
    found = []
    for key, name in RESISTS.items():
        if after[key] < before[key]:
            found.append(f"{t(name)}: {before[key]:.0f}% → {after[key]:.0f}%")
    for key, name in ATTRIBUTES.items():
        need = after[f"Req{key}"]
        if after[key] < need <= before[key]:
            found.append(t("{name}: не вистачає ({now} з {need})", name=t(name), now=f"{after[key]:.0f}", need=f"{need:.0f}"))
    return found


def judge(dps_pct, ehp_pct, warnings, profile):
    dps_weight, ehp_weight = PROFILES[profile]
    score = dps_pct * dps_weight + ehp_pct * ehp_weight
    if abs(dps_pct) < NOISE_PCT and abs(ehp_pct) < NOISE_PCT:
        verdict = "mixed" if warnings else "same"
    elif dps_pct > -NOISE_PCT and ehp_pct > -NOISE_PCT:
        verdict = "mixed" if warnings else "better"
    elif dps_pct < NOISE_PCT and ehp_pct < NOISE_PCT:
        verdict = "worse"
    else:
        verdict = "mixed"
    return verdict, score


def evaluate(raw, profile):
    if "error" in raw:
        return raw
    options = []
    for slot in raw["slots"]:
        before = slot.get("before") or raw["before"]
        after = slot["after"]
        dps_pct = percent(before["DPS"], after["DPS"])
        ehp_pct = percent(before["TotalEHP"], after["TotalEHP"])
        warnings = warnings_for(before, after)
        verdict, score = judge(dps_pct, ehp_pct, warnings, profile)
        options.append({
            "slot": slot["slot"], "replaces": slot["replaces"], "replaces_type": slot.get("replacesType") or "",
            "verdict": verdict,
            "score": score, "dps_pct": dps_pct, "ehp_pct": ehp_pct, "warnings": warnings,
            "before": before, "after": after,
            "effects_gained": slot.get("effectsGained") or [], "effects_lost": slot.get("effectsLost") or [],
        })
    options.sort(key=lambda o: (bool(o["warnings"]), -o["score"]))
    return {
        "item": raw["item"], "type": raw["itemType"], "dps_source": raw["dpsSource"], "options": options,
        "before": raw["before"], "activation": raw.get("activation"), "unsupported": raw.get("unsupported") or [],
    }


class Comparator:
    def __init__(self, game="poe1"):
        self.game = GAMES[game]
        self.host = PobHost(self.game.pob_dir, self.game.user_dir)
        self.host.run_file(ROOT / "src" / "pob_compare.lua")

    def _set_input(self, text):
        data = text.replace("\r\n", "\n").encode("utf-8")
        lua = self.host.lua
        lua.lua_pushlstring(self.host.L, data, len(data))
        lua.lua_setfield(self.host.L, LUA_GLOBALSINDEX, b"POB_INPUT")

    def load_code(self, code):
        self.load_xml(decode_build_code(code))

    def load_xml(self, xml):
        self._set_input(xml)
        self.host.eval("return POB_load_xml()")

    def tree_files(self, name):
        """[title, text] of a Build Planner file for every loadout of the loaded build."""
        return json.loads(self.host.eval(f"return POB_tree_files({lua_quote(name)})"))

    def new_build(self):
        self.host.eval("return POB_new_build()")

    def compare(self, item_text, profile="balanced"):
        self._set_input(item_text)
        return evaluate(json.loads(self.host.eval("return POB_compare()")), profile)

    def gear(self):
        return json.loads(self.host.eval("return POB_gear()"))

    def stats(self):
        return json.loads(self.host.eval("return POB_stats()"))

    def upgrade_slots(self):
        return json.loads(self.host.eval("return POB_upgrade_slots()"))

    def slot_mods(self, slot, level, item_text=None):
        if item_text:
            self._set_input(item_text)
        use_input = "true" if item_text else "false"
        return json.loads(self.host.eval(f"return POB_slot_mods({json.dumps(slot)}, {int(level)}, {use_input})"))

    def map_effects(self, groups):
        self._set_input(json.dumps(groups))
        return json.loads(self.host.eval("return POB_map_effects()"))

    def traits(self):
        return json.loads(self.host.eval("return POB_traits()"))

    def equip(self, item_text, slot):
        self._set_input(item_text)
        return self.host.eval(f"return POB_equip({json.dumps(slot)})") == "ok"


def amount(value):
    return f"{value:,.2f}" if abs(value) < 100 else f"{value:,.0f}"


def render(result):
    if "error" in result:
        return "Предмет не розпізнано. Скопіюй його в грі через Ctrl+C."
    if not result["options"]:
        return f"{result['item']}: немає слота для цього предмета в поточному білді."
    lines = [result["item"]]
    for option in result["options"]:
        target = f" (замість {option['replaces']})" if option["replaces"] else " (порожній слот)"
        lines.append(f"\n{option['slot']}{target}: {LABELS[option['verdict']]}")
        lines.append(f"  DPS  {option['dps_pct']:+.1f}%  ({amount(option['before']['DPS'])} → {amount(option['after']['DPS'])})")
        lines.append(f"  EHP  {option['ehp_pct']:+.1f}%  ({option['before']['TotalEHP']:,.0f} → {option['after']['TotalEHP']:,.0f})")
        lines.extend(f"  ⚠ {warning}" for warning in option["warnings"])
    return "\n".join(lines)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=pathlib.Path, help="file with a PoB build code")
    parser.add_argument("--item", required=True, type=pathlib.Path, help="file with text copied by Ctrl+C")
    parser.add_argument("--profile", choices=PROFILES, default="balanced")
    parser.add_argument("--game", choices=GAMES, default="poe1")
    args = parser.parse_args()
    build_code = args.build.resolve().read_text(encoding="utf-8")
    item_text = args.item.resolve().read_text(encoding="utf-8")
    comparator = Comparator(args.game)
    comparator.load_code(build_code)
    print(render(comparator.compare(item_text, args.profile)))


if __name__ == "__main__":
    main()
