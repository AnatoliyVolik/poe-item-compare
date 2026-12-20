"""Lists every interface text of the program: the keys of src/lang/*.json."""
import ast
import pathlib
import re

SRC = pathlib.Path(__file__).resolve().parent.parent / "src"
UKRAINIAN = re.compile("[а-яіїєґ]", re.I)
# Not interface texts: the translator of game items and the language names.
OTHER_FILES = ("translate.py", "screen_text.py", "pob_host.py", "i18n.py")
# Russian words of the game client and patterns that find them.
GAME_TEXT = re.compile(r"Осквернено|Редкость|Класс предмета|\[а-я|\[А-Я|\|Гадальн|Монстр\||меньш\||больш\||Вы вошли|достигает|"
                       r"^(Обычный|Волшебный|Редкий|Уникальный|Неопознано)$|Обычный\|| урон|^Урон|^Атак в секунду$|^Уклонение$|"
                       r"^Энерг|^Мова / |Уровень|\\|[\^?]:|\[\^|xхX|^авсенк|^[йеио]$|Карт\[|\(\?:")


def constants(path):
    """(text, line, whether it is inside t(), whether it is a piece of a function) for every Ukrainian string."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            child.parent = node
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str) and UKRAINIAN.search(node.value)):
            continue
        if isinstance(node.parent, ast.Expr) or GAME_TEXT.search(node.value):
            continue
        up, wrapped, function = node, False, None
        while hasattr(up, "parent"):
            up = up.parent
            if isinstance(up, ast.Call) and "t" in (
                    getattr(up.func, "id", ""), "t" if getattr(up.func, "attr", "") == "choice" else ""):
                wrapped = True
            if isinstance(up, (ast.FunctionDef, ast.Lambda)) and function is None:
                function = getattr(up, "name", "lambda")
        yield node.value, node.lineno, wrapped, function


def all_texts():
    found = {}
    for path in sorted(SRC.glob("*.py")):
        if path.name in OTHER_FILES:
            continue
        for text, _, _, function in constants(path):
            if (path.name, function) not in (("compare.py", "render"), ("games.py", "slot_group")):
                found.setdefault(text, path.name)
    return found


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for text, name in all_texts().items():
        print(text)
