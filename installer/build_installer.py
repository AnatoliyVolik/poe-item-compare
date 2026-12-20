"""Builds dist/PoE Item Compare Setup.exe using only Python and the .NET compiler in Windows."""
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "installer"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
POB = ROOT / "vendor" / "pob"
POB_COPIES = ("pob", "pob2")  # PoE 1 and PoE 2
PYTHON = pathlib.Path(sys.base_prefix)
FRAMEWORK = pathlib.Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319")
CSC = FRAMEWORK / "csc.exe"
APP_EXE = "PoE Item Compare.exe"
SETUP_EXE = "PoE Item Compare Setup.exe"

# Personal or machine-specific PoB files must never ship in the installer.
POB_EXCLUDED_DIRS = {"builds", "update"}
POB_EXCLUDED_FILES = {"settings.xml", "imgui.ini", "first.run"}
LIB_EXCLUDED = {"test", "idlelib", "ensurepip", "venv", "turtledemo", "pydoc_data", "site-packages", "__pycache__", "lib2to3"}


def icon_pixels(size):
    pixels = bytearray()
    radius = size * 0.2
    for y in range(size - 1, -1, -1):
        for x in range(size):
            cx = min(x + 0.5, size - x - 0.5)
            cy = min(y + 0.5, size - y - 0.5)
            inside = not (cx < radius and cy < radius and (radius - cx) ** 2 + (radius - cy) ** 2 > radius ** 2)
            color = (0x2a, 0x1e, 0x1a, 255) if inside else (0, 0, 0, 0)
            u, v = (x + 0.5) / size, (y + 0.5) / size
            if inside and 0.14 <= u <= 0.46 and 0.2 <= v <= 0.8:
                if (v < 0.5 and abs(u - 0.3) <= (v - 0.2) * 0.55) or (v >= 0.5 and abs(u - 0.3) <= 0.06):
                    color = (0x80, 0xde, 0x4a, 255)
            if inside and 0.54 <= u <= 0.86 and 0.2 <= v <= 0.8:
                if (v > 0.5 and abs(u - 0.7) <= (0.8 - v) * 0.55) or (v <= 0.5 and abs(u - 0.7) <= 0.06):
                    color = (0x71, 0x71, 0xf8, 255)
            pixels.extend(color)
    return bytes(pixels)


def write_icon(path):
    images = []
    for size in (16, 24, 32, 48, 64):
        mask_row = ((size + 31) // 32) * 4
        header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, size * size * 4 + mask_row * size, 0, 0, 0, 0)
        images.append((size, header + icon_pixels(size) + bytes(mask_row * size)))
    offset = 6 + 16 * len(images)
    data = struct.pack("<HHH", 0, 1, len(images))
    for size, image in images:
        data += struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(image), offset)
        offset += len(image)
    path.write_bytes(data + b"".join(image for _, image in images))


def compile_exe(source, output, icon):
    command = [
        str(CSC), "/nologo", "/target:winexe", "/optimize+", "/platform:x64", "/codepage:65001",
        f"/out:{output}", f"/win32icon:{icon}", f"/win32manifest:{INSTALLER / 'app.manifest'}",
        "/r:System.dll", "/r:System.Core.dll", "/r:Microsoft.CSharp.dll", "/r:System.Drawing.dll",
        "/r:System.Windows.Forms.dll", f"/r:{FRAMEWORK / 'System.IO.Compression.dll'}", str(source),
        str(INSTALLER / "Version.cs"), str(INSTALLER / "Lang.cs"),
    ]
    result = subprocess.run(command, capture_output=True, text=True, encoding="mbcs", errors="replace")
    if result.returncode:
        raise SystemExit(f"compile failed: {source.name}\n{result.stdout}\n{result.stderr}")


def compile_screen_text(output):
    """The OCR helper needs the Windows Runtime metadata that every Windows 10/11 has."""
    metadata = pathlib.Path(os.environ["WINDIR"]) / "System32" / "WinMetadata"
    names = ("System", "System.Core", "System.Drawing", "System.Runtime",
             "System.Runtime.InteropServices.WindowsRuntime", "System.Runtime.WindowsRuntime")
    command = [str(CSC), "/nologo", "/target:exe", "/optimize+", "/platform:x64", "/codepage:65001", f"/out:{output}"]
    command += [f"/r:{FRAMEWORK / (name + '.dll')}" for name in names]
    command += [f"/r:{metadata / f'Windows.{name}.winmd'}"
                for name in ("Foundation", "Globalization", "Graphics", "Media", "Storage")]
    result = subprocess.run(command + [str(INSTALLER / "ScreenText.cs")], capture_output=True, text=True,
                            encoding="mbcs", errors="replace")
    if result.returncode:
        raise SystemExit(f"compile failed: ScreenText.cs\n{result.stdout}\n{result.stderr}")


def pob_files():
    for copy in POB_COPIES:
        yield from pob_copy_files(copy)


def pob_copy_files(copy):
    folder = ROOT / "vendor" / copy
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if not path.is_file() or relative.parts[0].lower() in POB_EXCLUDED_DIRS:
            continue
        if path.name.lower() in POB_EXCLUDED_FILES or "__pycache__" in relative.parts:
            continue
        yield path, f"app/vendor/{copy}/{relative.as_posix()}"


def i18n_files():
    """Russian dictionaries (MIT) with their licenses."""
    folder = ROOT / "vendor" / "i18n"
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            yield path, f"app/vendor/i18n/{path.relative_to(folder).as_posix()}"


def source_files():
    for path in sorted((ROOT / "src").iterdir()):
        if path.suffix in (".py", ".lua"):
            yield path, f"app/src/{path.name}"
    for path in sorted((ROOT / "src" / "lang").glob("*.json")):
        yield path, f"app/src/lang/{path.name}"


def runtime_files():
    for name in ("python.exe", "python3.dll", "python314.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        yield PYTHON / name, f"runtime/{name}"
    for path in sorted((PYTHON / "DLLs").iterdir()):
        if path.is_file() and path.suffix in (".pyd", ".dll") and not path.name.startswith("_test"):
            yield path, f"runtime/DLLs/{path.name}"
    for path in sorted((PYTHON / "Lib").rglob("*")):
        relative = path.relative_to(PYTHON / "Lib")
        if path.is_file() and not LIB_EXCLUDED.intersection(relative.parts) and path.suffix != ".pyc":
            yield path, f"runtime/Lib/{relative.as_posix()}"
    for path in sorted((PYTHON / "tcl").rglob("*")):
        relative = path.relative_to(PYTHON / "tcl")
        if path.is_file() and "demos" not in relative.parts and path.suffix != ".lib":
            yield path, f"runtime/tcl/{relative.as_posix()}"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for copy in POB_COPIES:
        if not (ROOT / "vendor" / copy / "lua51.dll").is_file():
            raise SystemExit(f"vendor/{copy} is missing")
    for game in ("poe1", "poe2"):
        if not (ROOT / "vendor" / "i18n" / game / "stats.ndjson").is_file():
            raise SystemExit(f"vendor/i18n/{game} is missing")
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()
    DIST.mkdir(exist_ok=True)
    icon = BUILD / "app.ico"
    write_icon(icon)
    app = BUILD / APP_EXE
    stub = BUILD / "setup_stub.exe"
    compile_exe(INSTALLER / "Launcher.cs", app, icon)
    compile_exe(INSTALLER / "Setup.cs", stub, icon)
    compile_screen_text(BUILD / "ScreenText.exe")
    print("compiled")

    target = DIST / SETUP_EXE
    temporary = DIST / (SETUP_EXE + ".tmp")
    shutil.copyfile(stub, temporary)
    count = 0
    with zipfile.ZipFile(temporary, "a", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.write(app, APP_EXE)
        archive.write(BUILD / "ScreenText.exe", "app/ScreenText.exe")
        archive.writestr("runtime/python314._pth", "Lib\r\nDLLs\r\n.\r\n")
        for group in (source_files(), pob_files(), i18n_files(), runtime_files()):
            for path, name in group:
                archive.write(path, name)
                count += 1
    leaked = [name for name in zipfile.ZipFile(temporary).namelist()
              if name.lower().endswith(("settings.xml", "imgui.ini")) or "/builds/" in name.lower()]
    if leaked:
        temporary.unlink()
        raise SystemExit(f"personal files in payload: {leaked}")
    temporary.replace(target)
    print(f"files: {count}, size: {target.stat().st_size / 1048576:.0f} MB")
    print(target)


if __name__ == "__main__":
    main()
