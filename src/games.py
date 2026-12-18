"""The two supported games and where their Path of Building copies live."""
import pathlib
import re
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Game:
    key: str
    name: str
    pob_dir: pathlib.Path
    user_dir: pathlib.Path
    pob_exe: str


GAMES = {
    "poe1": Game("poe1", "PoE 1", ROOT / "vendor" / "pob", ROOT / ".pob-user", "Path of Building.exe"),
    "poe2": Game("poe2", "PoE 2", ROOT / "vendor" / "pob2", ROOT / ".pob-user2", "Path of Building-PoE2.exe"),
}


def game_for_window(exe_name, title):
    """Which game a foreground window belongs to, or None. Both games use PathOfExile*.exe."""
    if not exe_name.lower().startswith("pathofexile"):
        return None
    return "poe2" if re.search(r"path of exile\s*2", title, re.I) else "poe1"


def weapon_set(slot):
    """Weapon set of a PoB slot (1, 2 or 3), or 0 for slots that are not weapons."""
    match = re.fullmatch(r"Weapon [12]( Swap| Set 3)?", slot)
    if not match:
        return 0
    return {None: 1, " Swap": 2, " Set 3": 3}[match.group(1)]


def slot_label(slot):
    """PoB slot name as shown to the player: weapons are named by their weapon set."""
    number = weapon_set(slot)
    return f"{slot[:8]} · сет {number}" if number else slot
