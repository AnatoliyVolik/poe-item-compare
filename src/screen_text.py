"""Text from the game window through ScreenText.exe (Windows' own OCR, nothing is saved or sent)."""
import json
import pathlib
import queue
import subprocess
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent
CREATE_NO_WINDOW = 0x08000000


class ScreenReader:
    def __init__(self):
        places = (ROOT / "ScreenText.exe", ROOT / "build" / "ScreenText.exe")
        self.exe = next((path for path in places if path.is_file()), None)
        self.process, self.answers = None, None

    def _start(self):
        self.process = subprocess.Popen([str(self.exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        answers, output = queue.Queue(), self.process.stdout
        self.answers = answers

        def pump():
            for line in output:
                answers.put(line)
            answers.put(None)

        threading.Thread(target=pump, daemon=True).start()

    def read(self, left, top, width, height, timeout=8):
        """OCR lines of a screen area, with positions relative to it. Raises OSError with a reason."""
        return self._ask(f"{left} {top} {width} {height}", timeout)["lines"]

    def bag(self, left, top, width, height, timeout=8):
        """Cells of the open inventory in the game window; see bag.recognise."""
        return self._ask(f"bag {left} {top} {width} {height}", timeout)

    def tree(self, left, top, width, height, shape, timeout=8):
        """Where a shape of discs is in a screen area: {"score", "zoom", "x", "y"}; shape is "x y kind ..."."""
        return self._ask(f"tree {left} {top} {width} {height} {shape}", timeout)

    def still(self, left, top, width, height, zoom, x, y, shape, timeout=8):
        """How well a shape found by tree() still fits its place."""
        return self._ask(f"still {left} {top} {width} {height} {zoom} {x} {y} {shape}", timeout)["score"]

    def _ask(self, request, timeout):
        if not self.exe:
            raise OSError("ScreenText.exe не знайдено")
        if self.process is None or self.process.poll() is not None:
            self._start()
        try:
            self.process.stdin.write(f"{request}\n".encode("ascii"))
            self.process.stdin.flush()
            line = self.answers.get(timeout=timeout)
        except queue.Empty:
            line = None
        if line is None:
            self.close()
            raise OSError("розпізнавання не відповіло")
        answer = json.loads(line.decode("utf-8"))
        if answer.get("error") == "no_language":
            raise OSError("у Windows немає мовного пакета OCR для російської або англійської")
        if "error" in answer:
            raise OSError(answer["error"])
        return answer

    def close(self):
        if self.process:
            self.process.kill()
            self.process = None
