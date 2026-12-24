"""Checks the small update: which package fits, the download check and the installation. Uses only temporary folders."""
import hashlib
import http.server
import json
import pathlib
import subprocess
import sys
import tempfile
import threading
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "installer"))
import build_installer as build  # noqa: E402

HARNESS = """
using System;
using System.IO;
static class Harness
{
    static int Main(string[] a)
    {
        try
        {
            if (a[0] == "read")
            {
                UpdateOffer offer = Updater.Read(File.ReadAllText(a[1]), File.ReadAllText(a[2]), a[3], "https://good/", delegate(string url) { return File.ReadAllText(a[4]); });
                Console.Write(offer == null ? "none" : offer.Latest + " " + (offer.Url ?? "page"));
            }
            if (a[0] == "download")
                Updater.Download(new UpdateOffer { Url = a[1], Sha256 = a[2], Size = long.Parse(a[3]) }, a[4], delegate(int p) { });
            if (a[0] == "install") Installer.Install(a[1], a[2], delegate(int p) { });
            return 0;
        }
        catch (Exception error) { Console.Write(error.GetType().Name); return 1; }
    }
}
"""
checks = []


def check(name, condition, detail=""):
    checks.append(bool(condition))
    print(f"[{'PASS' if condition else 'FAIL'}] {name}" + ("" if condition else f": {detail}"))


def package(path, files, components):
    with zipfile.ZipFile(path, "w") as archive:
        for name, text in {**files, "components.txt": components}.items():
            archive.writestr(name, text)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        (folder / "h.cs").write_text(HARNESS, encoding="utf-8")
        exe = folder / "h.exe"
        sources = [folder / "h.cs", *(build.INSTALLER / f"{n}.cs" for n in ("Setup", "Update", "Lang", "Version"))]
        result = subprocess.run(
            [str(build.CSC), "/nologo", "/target:exe", "/main:Harness", "/codepage:65001", f"/out:{exe}", "/r:Microsoft.CSharp.dll",
             "/r:System.Web.Extensions.dll", "/r:System.Core.dll", "/r:System.Drawing.dll", "/r:System.Windows.Forms.dll",
             f"/r:{build.FRAMEWORK / 'System.IO.Compression.dll'}", *map(str, sources)], capture_output=True, text=True)
        check("compiles", result.returncode == 0, result.stdout)

        def run(*arguments):
            done = subprocess.run([str(exe), *map(str, arguments)], capture_output=True, text=True, timeout=30)
            return done.returncode, done.stdout

        def release(tag="v2.0.0", base="https://good/", digest="sha256:" + "a" * 64):
            names = ("PoE.Item.Compare.Update.exe", "components.txt")
            return {"tag_name": tag, "assets": [{"name": n, "size": 5, "digest": digest, "browser_download_url": base + n} for n in names]}

        def offered(data, installed="runtime a 1\npob b 1\n", wanted="runtime a 0\npob b 0\n"):
            for name, text in (("r", json.dumps(data)), ("i", installed), ("w", wanted)):
                (folder / name).write_text(text)
            return run("read", folder / "r", folder / "i", "1.0.0", folder / "w")[1]

        small, page = "2.0.0 https://good/PoE.Item.Compare.Update.exe", "2.0.0 page"
        check("unchanged parts: small update", offered(release()) == small)
        check("changed part inside the package: small update", offered(release(), wanted="runtime z 1\npob b 0\n") == small)
        check("changed part not inside: full installer", offered(release(), wanted="runtime z 0\npob b 0\n") == page)
        check("older installation without hashes: full installer", offered(release(), installed="") == page)
        check("empty list of parts: full installer", offered(release(), wanted="") == page)
        check("link to another site is not used", offered(release(base="https://bad/")) == page)
        check("no checksum: full installer", offered(release(digest=None)) == page)
        check("same version: nothing offered", offered(release(tag="v1.0.0")) == "1.0.0 page")
        check("no files in the release", offered({"tag_name": "v2.0.0"}) == page)

        body = bytes(range(256)) * 2000
        (folder / "web").mkdir()
        (folder / "web" / "file").write_bytes(body)

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *arguments):
                super().__init__(*arguments, directory=str(folder / "web"))

            def log_message(self, *arguments):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url, sha = f"http://127.0.0.1:{server.server_port}/file", hashlib.sha256(body).hexdigest()
        target = folder / "new" / "file"
        check("good file is saved", run("download", url, sha, len(body), target)[0] == 0 and target.read_bytes() == body)
        for name, arguments in (("wrong checksum", ("0" * 64, len(body))), ("longer than promised", (sha, 1000)),
                                ("shorter than promised", (sha, len(body) + 1))):
            check(f"{name}: refused and deleted", run("download", url, *arguments, target)[0] == 1 and not target.exists())
        server.shutdown()

        app = folder / "app folder"
        full = {build.APP_EXE: "v1", "app/src/old.py": "1", "app/vendor/pob/x.lua": "pob", "runtime/python.exe": "py"}
        package(folder / "full.zip", full, "runtime a 1\npob b 1\n")
        check("full installation", run("install", folder / "full.zip", app)[0] == 0)
        (app / "app" / ".pob-user").mkdir()
        (app / "app" / ".pob-user" / "ui.json").write_text("mine")
        (app / "app" / "vendor" / "pob" / "Builds").mkdir()
        (app / "app" / "vendor" / "pob" / "Builds" / "me.xml").write_text("mine")

        new = {build.APP_EXE: "v2", "app/src/new.py": "2"}
        package(folder / "bad.zip", new, "runtime z 0\npob b 0\n")
        code, text = run("install", folder / "bad.zip", app)
        check("package that does not fit changes nothing", code == 1 and text == "InvalidOperationException"
              and (app / build.APP_EXE).read_text() == "v1" and (app / "app/src/old.py").exists())
        check("small package alone is refused", run("install", folder / "bad.zip", folder / "empty")[0] == 1
              and not (folder / "empty").exists())
        package(folder / "small.zip", new, "runtime a 0\npob b 0\n")
        check("small update", run("install", folder / "small.zip", app)[0] == 0 and (app / build.APP_EXE).read_text() == "v2"
              and (app / "app/src/new.py").exists() and not (app / "app/src/old.py").exists())
        check("other parts and personal files stay", (app / "runtime/python.exe").read_text() == "py"
              and (app / "app/vendor/pob/x.lua").exists() and (app / "app/vendor/pob/Builds/me.xml").read_text() == "mine"
              and (app / "app/.pob-user/ui.json").read_text() == "mine")
        check("next small update fits too", run("install", folder / "small.zip", app)[0] == 0)
        package(folder / "runtime.zip", {**new, "runtime/python.exe": "py2"}, "runtime c 1\npob b 0\n")
        check("update with a new part", run("install", folder / "runtime.zip", app)[0] == 0
              and (app / "runtime/python.exe").read_text() == "py2" and "runtime c" in (app / "components.txt").read_text())
        light = folder / "light"
        package(folder / "light.zip", {**full, "app/vendor/pob2/x.lua": "2"}, "runtime a 1\npob none 1\n")
        check("PoE 2 installation", run("install", folder / "light.zip", light)[0] == 0)
        check("small update of a PoE 2 installation", run("install", folder / "small.zip", light)[0] == 0
              and "pob none" in (light / "components.txt").read_text())
        check("PoE 2 installation is offered the small update", offered(release(), (light / "components.txt").read_text()) == small)
        package(folder / "all.zip", full, "runtime a 1\npob b 1\n")
        check("full installer brings the missing part", run("install", folder / "all.zip", light)[0] == 0
              and "pob b" in (light / "components.txt").read_text())
        check("PoE 2 installer over a full one keeps PoE 1", run("install", folder / "light.zip", light)[0] == 0
              and "pob b" in (light / "components.txt").read_text())
        tree = "app/vendor/pob/TreeData/{}/tree.lua"
        package(folder / "trees.zip", {**full, tree.format("old"): "x" * 9000, tree.format("other"): "stub 1"}, "runtime a 1\npob b 1\n")
        package(folder / "stubs.zip", {**full, tree.format("old"): "stub 2", tree.format("other"): "stub 2"}, "runtime a 1\npob b 1\n")
        run("install", folder / "trees.zip", light)
        check("a full passive tree is not replaced by its download script", run("install", folder / "stubs.zip", light)[0] == 0
              and len((light / tree.format("old")).read_text()) == 9000 and (light / tree.format("other")).read_text() == "stub 2")
        package(folder / "evil.zip", {**new, "../evil.txt": "x"}, "runtime c 0\npob b 0\n")
        check("file outside the folder is refused", run("install", folder / "evil.zip", app)[0] == 1
              and not (folder / "evil.txt").exists() and not (app / "components.txt").exists())
    failed = checks.count(False)
    print(f"\nfailed: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
