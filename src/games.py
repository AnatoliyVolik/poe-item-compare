"""The two supported games and where their Path of Building copies live."""
import pathlib
import re
from dataclasses import dataclass

from i18n import t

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


def newest_build(game="poe1"):
    builds = GAMES[game].pob_dir / "Builds"
    files = sorted(builds.rglob("*.xml"), key=lambda path: path.stat().st_mtime)
    return files[-1] if files else None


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


SLOT_NAMES = {
    "Weapon 1": "Основна рука", "Weapon 2": "Друга рука", "Helmet": "Шолом", "Body Armour": "Обладунок",
    "Gloves": "Рукавиці", "Boots": "Чоботи", "Amulet": "Амулет", "Belt": "Пояс", "Ring": "Кільце",
    "Flask": "Флакон", "Charm": "Оберіг", "Head": "Голова", "Body": "Тіло", "Arm": "Рука", "Leg": "Нога", "Jewel": "Самоцвіт",
}


def slot_label(slot):
    """PoB slot name as shown to the player: weapons are named by their weapon set."""
    number = weapon_set(slot)
    if number:
        return t("{slot} · сет {number}", slot=t(SLOT_NAMES[slot[:8]]), number=number)
    if slot in SLOT_NAMES:
        return t(SLOT_NAMES[slot])
    match = re.fullmatch(r"(Ring|Flask|Charm|Jewel|Arm|Leg) (\d+)", slot)
    if not match:
        return slot
    # Jewel numbers are passive tree node ids and mean nothing to the player.
    name = t(SLOT_NAMES[match[1]])
    return name if match[1] == "Jewel" else f"{name} {match[2]}"


def slot_group(slot):
    """Section of the gear list a slot belongs to, in the language of the source."""
    if weapon_set(slot):
        return f"Зброя, сет {weapon_set(slot)}"
    if slot in ("Helmet", "Body Armour", "Gloves", "Boots"):
        return "Броня"
    if slot in ("Amulet", "Belt") or slot.startswith("Ring"):
        return "Прикраси"
    if slot.startswith(("Flask", "Charm")):
        return "Флакони"
    if slot.startswith("Jewel"):
        return "Самоцвіти"
    return "Інше"
