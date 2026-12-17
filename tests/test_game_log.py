"""Checks the stale-data reminder and the one-read-per-key-press clipboard rule."""
import pathlib
import sys
import tempfile
import time
import types

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import overlay as O  # noqa: E402
from game_log import GameLog  # noqa: E402

checks = []


def check(name, condition):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}")


def line(epoch, text, sep="] : "):
    stamp = time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(epoch))
    return f"{stamp} 1 abc [INFO Client 1{sep}{text}\n"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    now = int(time.time())
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "Client.txt"
        path.write_text(
            line(now - 100, "You have entered Old Zone.")
            + line(now - 100, "Hero (Ascendant) is now level 60")
            + line(now, "You have entered Zone A.")
            + line(now, "Other (Juggernaut) is now level 90")
            + line(now, "#Spammer: You have entered Fake.", sep="] ")
            + line(now, "Hero (Ascendant) is now level 57"),
            encoding="utf-8",
        )
        log = GameLog(path)
        log.reset(now - 1, 56, ("Scion", "Ascendant"))
        check("old entries ignored, one zone counted", log.zones == 1)
        check("own class level counted, other class ignored", log.top_level == 57)
        check("level-up gives reminder", "рівень +1" in (log.stale_text() or ""))

        with open(path, "a", encoding="utf-8") as file:
            file.write(line(now, "You have entered Zone B.")[:-1])
        log.poll()
        check("unfinished line waits", log.zones == 1)
        with open(path, "a", encoding="utf-8") as file:
            file.write("\n")
        log.poll()
        check("finished line counted once", log.zones == 2)

        log.reset(time.time() + 5, 57, ("Scion", "Ascendant"))
        check("new save clears reminder", log.stale_text() is None)
        for _ in range(10):
            with open(path, "a", encoding="utf-8") as file:
                file.write(line(now + 10, "You have entered Zone C."))
        log.poll()
        check("many zones give reminder", "локацій: 10" in (log.stale_text() or ""))

        path.write_text(line(now + 10, "You have entered Zone D."), encoding="utf-8")
        log.poll()
        check("recreated log is handled", log.zones == 11)

    reads, presses, sequence = [], [], [1]
    real_user32, real_send, real_read = O.user32, O.send_ctrl_c, O.read_clipboard_text
    O.user32 = types.SimpleNamespace(GetClipboardSequenceNumber=lambda: sequence[0])
    O.send_ctrl_c = lambda: (presses.append(1), sequence.__setitem__(0, 2), True)[-1]
    O.read_clipboard_text = lambda: (reads.append(1), "Item Class: Rings")[-1]
    try:
        text = O.copy_hovered_item()
    finally:
        O.user32, O.send_ctrl_c, O.read_clipboard_text = real_user32, real_send, real_read
    check("one key press: one Ctrl+C", len(presses) == 1)
    check("one key press: one clipboard read", len(reads) == 1 and text)

    source = (ROOT / "src" / "game_log.py").read_text(encoding="utf-8")
    check("log module cannot send input", "send_ctrl_c" not in source and "SendInput" not in source)
    print(f"\nfailed: {checks.count(False)}")
    return 1 if False in checks else 0


if __name__ == "__main__":
    raise SystemExit(main())
