"""The logo files match the drawing script and the program's windows really show the logo."""
import ctypes as C
import pathlib
import struct
import sys
import tkinter as tk

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
import logo  # noqa: E402
import overlay  # noqa: E402

failed = 0
user32, gdi32 = C.WinDLL("user32"), C.WinDLL("gdi32")
P, I = C.c_void_p, C.c_int
for library, name, result, arguments in (
        (user32, "GetParent", P, [P]), (user32, "SendMessageW", P, [P, C.c_uint, P, P]), (user32, "GetClassLongPtrW", P, [P, I]),
        (user32, "GetDC", P, [P]), (user32, "ReleaseDC", I, [P, P]), (user32, "DrawIconEx", I, [P, I, I, P, I, I, C.c_uint, P, C.c_uint]),
        (gdi32, "CreateCompatibleDC", P, [P]), (gdi32, "CreateCompatibleBitmap", P, [P, I, I]), (gdi32, "SelectObject", P, [P, P]),
        (gdi32, "GetPixel", C.c_uint, [P, I, I]), (gdi32, "DeleteDC", I, [P]), (gdi32, "DeleteObject", I, [P])):
    function = getattr(library, name)
    function.restype, function.argtypes = result, arguments


def check(name, good):
    global failed
    failed += not good
    print("ok  " if good else "FAIL", name)


def window_icon(window, big):
    """The picture Windows shows for the window: its own icon or the one of its class."""
    frame = user32.GetParent(window.winfo_id())
    return user32.SendMessageW(frame, 0x7F, big, None) or user32.GetClassLongPtrW(frame, -14 if big else -34)


def pixels(icon, size=32):
    screen = user32.GetDC(None)
    memory, bitmap = gdi32.CreateCompatibleDC(screen), gdi32.CreateCompatibleBitmap(screen, size, size)
    old = gdi32.SelectObject(memory, bitmap)
    user32.DrawIconEx(memory, 0, 0, icon, size, size, 0, None, 3)
    found = [gdi32.GetPixel(memory, x, y) for y in range(size) for x in range(size)]
    gdi32.SelectObject(memory, old)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(None, screen)
    return [(value & 255, value >> 8 & 255, value >> 16 & 255) for value in found]


def is_logo(icon):
    """Mostly the dark plate, with a golden half on the right and a grey one on the left."""
    def gold(pixel):
        return pixel[0] > 150 and pixel[0] - pixel[2] > 70
    picture = pixels(icon)
    right = sum(gold(pixel) for index, pixel in enumerate(picture) if index % 32 >= 16)
    left = sum(gold(pixel) for index, pixel in enumerate(picture) if index % 32 < 15)
    return right > 80 and left < 10


data = overlay.ICON.read_bytes()
count = struct.unpack("<HHH", data[:6])[2]
entries = [struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i]) for i in range(count)]
check("all sizes", [entry[0] or 256 for entry in entries] == list(logo.SIZES))
check("no truncated picture", entries[-1][6] + entries[-1][7] == len(data))
first = logo.bitmap(logo.draw(16, logo.shapes(True)))
check("16 px is current", data[entries[0][7]:entries[0][7] + entries[0][6]] == first)

app = overlay.Overlay()
window = tk.Toplevel(app.root)
window.geometry("50x50-4000-4000")
window.update()
check("big icon of a window", is_logo(window_icon(window, 1)))
check("small icon of a window", is_logo(window_icon(window, 0)))
app.root.destroy()
print("failed:", failed)
sys.exit(bool(failed))
