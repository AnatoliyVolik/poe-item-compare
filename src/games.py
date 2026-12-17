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


def slot_label(slot):
    """PoB slot name as shown to the player: swap weapons are named by their weapon set."""
    match = re.fullmatch(r"(Weapon [12]) (Swap|Set 3)", slot)
    if not match:
        return slot
    return f"{match.group(1)} · сет {2 if match.group(2) == 'Swap' else 3}"
