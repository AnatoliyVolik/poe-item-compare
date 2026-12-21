"""Builds the installers using only Python and the .NET compiler in Windows.

dist/PoE Item Compare Setup.exe   everything, for a new installation
dist/PoE.Item.Compare.Update.exe  only what changed since the latest release on GitHub
dist/components.txt               hashes of the large parts; the program uses them to pick the small package
Publish all three files with the release. Without an earlier components.txt there is no small package.
"""
import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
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
OVERLAY_EXE = "PoE Item Compare Overlay.exe"  # The same name is in Launcher.cs.
SETUP_EXE = "PoE Item Compare Setup.exe"
UPDATE_EXE = "PoE.Item.Compare.Update.exe"  # The same name is in Update.cs.
COMPONENTS = "components.txt"
PREVIOUS = f"https://github.com/AnatoliyVolik/poe-item-compare/releases/latest/download/{COMPONENTS}"

# Personal or machine-specific PoB files must never ship in the installer.
POB_EXCLUDED_DIRS = {"builds", "update"}
POB_EXCLUDED_FILES = {"settings.xml", "imgui.ini", "first.run"}
LIB_EXCLUDED = {"test", "idlelib", "ensurepip", "venv", "turtledemo", "pydoc_data", "site-packages", "__pycache__", "lib2to3"}


def compile_exe(source, output, icon, manifest="app.manifest"):
    command = [
        str(CSC), "/nologo", "/target:winexe", "/optimize+", "/platform:x64", "/codepage:65001",
        f"/out:{output}", f"/win32icon:{icon}", f"/win32manifest:{INSTALLER / manifest}",
        "/r:System.dll", "/r:System.Core.dll", "/r:Microsoft.CSharp.dll", "/r:System.Web.Extensions.dll", "/r:System.Drawing.dll",
        "/r:System.Windows.Forms.dll", f"/r:{FRAMEWORK / 'System.IO.Compression.dll'}", str(source),
        str(INSTALLER / "Version.cs"), str(INSTALLER / "Lang.cs"),
        str(INSTALLER / "Update.cs"), str(INSTALLER / "UpdateForm.cs"),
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
    result = subprocess.run(command + [str(INSTALLER / "ScreenText.cs"), str(INSTALLER / "Bag.cs")], capture_output=True, text=True,
                            encoding="mbcs", errors="replace")
    if result.returncode:
        raise SystemExit(f"compile failed: ScreenText.cs\n{result.stdout}\n{result.stderr}")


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
    for path in sorted((ROOT / "src" / "atlas").glob("*.json")):
        yield path, f"app/src/atlas/{path.name}"
    for path in sorted((ROOT / "src" / "icons").glob("*.json")):
        yield path, f"app/src/icons/{path.name}"
    yield ROOT / "src" / "icons" / "app.ico", "app/src/icons/app.ico"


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


def file_hash(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def component_hash(files):
    digest = hashlib.sha256()
    for path, name in files:
        digest.update(f"{name} {file_hash(path)}\n".encode())
    return digest.hexdigest()


def component_lines(hashes, included):
    return "".join(f"{name} {value} {int(name in included)}\n" for name, value in hashes.items())


def previous_hashes(source):
    """Hashes of the latest release, or None when it was made before small updates existed."""
    if source:
        text = pathlib.Path(source).read_text(encoding="utf-8")
    else:
        try:
            with urllib.request.urlopen(PREVIOUS, timeout=30) as response:
                text = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise
    return {name: value for name, value, _ in (line.split() for line in text.splitlines())}


def write_package(stub, target, files, texts):
    temporary = target.with_name(target.name + ".tmp")
    shutil.copyfile(stub, temporary)
    with zipfile.ZipFile(temporary, "a", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path, name in files:
            archive.write(path, name)
        for name, text in texts.items():
            archive.writestr(name, text)
        names = archive.namelist()
    leaked = [name for name in names if name.lower().endswith(("settings.xml", "imgui.ini", "ui.json")) or "/builds/" in name.lower()]
    if leaked:
        temporary.unlink()
        raise SystemExit(f"personal files in payload: {leaked}")
    temporary.replace(target)
    print(f"{target.name}: {len(names)} files, {target.stat().st_size / 1048576:.1f} MB", flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", help="components.txt to compare with, instead of the one of the latest release")
    parser.add_argument("--only-update", action="store_true", help="skip the full installer")
    args = parser.parse_args()
    for copy in POB_COPIES:
        if not (ROOT / "vendor" / copy / "lua51.dll").is_file():
            raise SystemExit(f"vendor/{copy} is missing")
    for game in ("poe1", "poe2"):
        if not (ROOT / "vendor" / "i18n" / game / "stats.ndjson").is_file():
            raise SystemExit(f"vendor/i18n/{game} is missing")
    previous = previous_hashes(args.since)
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()
    DIST.mkdir(exist_ok=True)
    for name in (UPDATE_EXE, COMPONENTS):
        (DIST / name).unlink(missing_ok=True)
    icon = ROOT / "src" / "icons" / "app.ico"  # Drawn by tools/logo.py.
    app = BUILD / APP_EXE
    stub = BUILD / "setup_stub.exe"
    compile_exe(INSTALLER / "Launcher.cs", app, icon)
    compile_exe(INSTALLER / "Setup.cs", stub, icon)
    compile_exe(INSTALLER / "Overlay.cs", BUILD / OVERLAY_EXE, icon, "overlay.manifest")
    compile_screen_text(BUILD / "ScreenText.exe")
    print("compiled", flush=True)

    own = [(app, APP_EXE), (BUILD / OVERLAY_EXE, f"app/{OVERLAY_EXE}"), (BUILD / "ScreenText.exe", "app/ScreenText.exe"), *source_files(), *i18n_files()]
    parts = {"runtime": list(runtime_files()), **{copy: list(pob_copy_files(copy)) for copy in POB_COPIES}}
    hashes = {name: component_hash(files) for name, files in parts.items()}
    path_file = {"runtime/python314._pth": "Lib\r\nDLLs\r\n.\r\n"}

    if previous is None:
        changed = set()
        print("the latest release has no components.txt: no small package this time", flush=True)
    else:
        changed = {name for name in parts if previous.get(name) != hashes[name]}
        files = own + [entry for name in parts if name in changed for entry in parts[name]]
        write_package(stub, DIST / UPDATE_EXE, files,
                      {**(path_file if "runtime" in changed else {}), COMPONENTS: component_lines(hashes, changed)})
    (DIST / COMPONENTS).write_text(component_lines(hashes, changed), encoding="utf-8", newline="")
    if not args.only_update:
        write_package(stub, DIST / SETUP_EXE, own + [entry for files in parts.values() for entry in files],
                      {**path_file, COMPONENTS: component_lines(hashes, set(parts))})


if __name__ == "__main__":
    main()
