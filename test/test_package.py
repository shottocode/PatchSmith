"""Package to publish (package.py): folder and zip with PatchSmith.exe and the portable Python.

Usage: python -I test/test_package.py <test_folder_that_does_not_exist>
- the package with the program, PatchSmith.exe and runtime/ (Python with Tkinter and the ._pth file), without the data
  of whoever uses PatchSmith, the tests and the downloaded components; the zip with only the PatchSmith folder, without
  __pycache__;
- the portable Python starts on its own (prepare already tests it) and runs smith.py;
- PatchSmith.exe chooses the portable Python even with an installed Python (here a test PatchSmith.pyw);
- "Update" for real, on a copy of the package in a folder with spaces and accents: a newer version is downloaded from
  this PC, PatchSmith closes, its files (portable Python included) are replaced and the new version opens; the user's
  data stays; a file in use leaves the previous version, which opens again;
- a used package (with data inside) is not deleted; the package does not go inside the program's folder.
"""
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import package, project, update_swap  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


# "Update" pressed in the installed PatchSmith, without the window: the same calls as gui._update and _close_to_update
PRESS_UPDATE = """import json, sys
sys.path.insert(0, sys.argv[1])
from patchsmith import github, updater
release = json.loads(sys.argv[2])
github.latest_release = lambda timeout=10: release
print(updater.possible(), updater.prepare(print), flush=True)
updater.launch()
"""
# the PatchSmith that opens after the update: says who it is and how the update went, and deletes the update's folder
OPENED = """import json, os, sys
folder = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, folder)
from patchsmith import __version__, updater
result = updater.take_result()
updater.clean(20)
with open(os.path.join(folder, "opened.tmp"), "w", encoding="utf-8") as f:
    json.dump([__version__, sys.executable, result, os.path.exists(updater.folder())], f)
os.replace(os.path.join(folder, "opened.tmp"), os.path.join(folder, "opened.json"))
"""


def _update(folder, release, keep_open=None):
    """Presses "Update" in the PatchSmith of the folder and waits for it to open again: (output, what it said)."""
    opened = os.path.join(folder, "opened.json")
    if os.path.exists(opened):
        os.remove(opened)
    r = subprocess.run([os.path.join(folder, "runtime", "python.exe"), "-I", "-c", PRESS_UPDATE, folder,
                        json.dumps(release)], capture_output=True, timeout=120, cwd=folder)
    output = r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")
    end = time.time() + 120
    while not os.path.exists(opened) and time.time() < end and r.returncode == 0:
        time.sleep(0.2)
        if keep_open and os.path.exists(os.path.join(folder, update_swap.FOLDER, update_swap.RESULT)):
            keep_open.close()  # (the swap is over: the previous version can delete the update's folder)
    if not os.path.exists(opened):
        return output, None
    with open(opened, encoding="utf-8") as f:
        return output, json.load(f)


def _wait_opened(folder, seconds):
    """What the PatchSmith of the folder said on opening; None if it did not open."""
    opened, end = os.path.join(folder, "opened.json"), time.time() + seconds
    while not os.path.exists(opened) and time.time() < end:
        time.sleep(0.2)
    if not os.path.exists(opened):
        return None
    with open(opened, encoding="utf-8") as f:
        return json.load(f)


def test_update(base, package_folder, archive):
    """The package updates itself to a newer one (the same, with another number)."""
    folder = os.path.join(base, "Program folder à è", "PatchSmith")
    shutil.copytree(package_folder, folder)
    with open(os.path.join(folder, "PatchSmith.pyw"), "w", encoding="utf-8") as f:
        f.write(OPENED)  # (also the previous version, for when the update does not succeed)
    user = {"settings.json": '{"folder": "C:/x"}', "profiles/game.json": "{}", "memory/game.it.json": '{"a": "b"}',
            "components/ollama/ollama.exe": "exe", "patchsmith/ui_language/xx.json": '{"name": "mine", "texts": {}}',
            "patchsmith/ui_language/xx.png": "its flag", "docs/my notes.txt": "mine"}
    for rel, text in user.items():
        path = os.path.join(folder, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def user_data():
        return {rel: open(os.path.join(folder, *rel.split("/")), encoding="utf-8").read() for rel in user}

    served = os.path.join(base, "served")
    os.makedirs(served)
    newer = os.path.join(served, "newer.zip")
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(newer, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == "PatchSmith/patchsmith/__init__.py":
                data = b'__version__ = "99.1.0"\n'
            elif info.filename == "PatchSmith/PatchSmith.pyw":
                data = OPENED.encode("utf-8")
            elif info.filename == "PatchSmith/patchsmith/update_swap.py":  # (a shorter wait for the file in use)
                data = data.replace(b"PATIENCE = 20 ", b"PATIENCE = 2 ")
            elif info.filename == "PatchSmith/runtime/LICENSE.txt":
                data = b"new runtime"
            z.writestr(info, data)

    class Server(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=served, **k)

        def log_message(self, *_a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with open(newer, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    release = {"version": "99.1.0", "url": "http://127.0.0.1:%d/newer.zip" % server.server_port,
               "size": os.path.getsize(newer), "sha256": digest}
    runtime = os.path.normcase(os.path.join(folder, "runtime", "pythonw.exe"))
    try:
        before = user_data()
        # a file of the program in use for the whole time: the previous version opens again, and says why
        in_use = open(os.path.join(folder, "docs", "TECHNICAL.md"), encoding="utf-8")
        output, opened = _update(folder, release, keep_open=in_use)
        in_use.close()
        check("Update with a file in use: the previous version opens again and says why (%s)" % (opened,),
              opened and opened[0] == package.__version__ and os.path.normcase(opened[1]) == runtime
              and opened[2]["error"] == "in_use" and not opened[3] and user_data() == before)
        start = time.time()
        output, opened = _update(folder, release)
        print(output)
        with open(os.path.join(folder, "runtime", "LICENSE.txt"), "rb") as f:
            new_runtime = f.read() == b"new runtime"
        check("Update: PatchSmith closes and opens again with the new version and its Python in %.0f s (%s)"
              % (time.time() - start, opened), opened and opened[0] == "99.1.0"
              and os.path.normcase(opened[1]) == runtime and opened[2]["ok"] and new_runtime)
        check("Update: the user's data is identical and the update's folder is deleted",
              opened and not opened[3] and user_data() == before)
        # the PC turned off exactly while the Python was being replaced (the previous one already moved, the new one
        # not yet): PatchSmith.exe puts it in place and opens, also if a file is in use for a few seconds
        update = os.path.join(folder, update_swap.FOLDER)
        shutil.copytree(os.path.join(folder, "runtime"), os.path.join(update, "new", "runtime"))
        # (the PatchSmith just opened may still be closing, and the antivirus reading its files)
        update_swap._move(os.path.join(folder, "runtime"), os.path.join(update, "old", "runtime"), 30)
        os.remove(os.path.join(folder, "opened.json"))
        in_use = open(os.path.join(update, "new", "runtime", "LICENSE.txt"), "rb")
        threading.Timer(3, in_use.close).start()
        subprocess.Popen([os.path.join(folder, "PatchSmith.exe")], cwd=folder)
        opened = _wait_opened(folder, 60)
        check("Update cut short without its Python: PatchSmith.exe puts it back in place and opens (%s)" % (opened,),
              opened and opened[0] == "99.1.0" and os.path.normcase(opened[1]) == runtime and not opened[3])
    finally:
        server.shutdown()


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not sys.platform.startswith("win"):
        print("Windows only: nothing to test.")
        return 0
    lines = []
    folder, archive = package.prepare(os.path.join(base, "release"), log=lines.append)
    print("\n".join(lines))
    runtime = os.path.join(folder, "runtime")
    expected_list = ["PatchSmith.exe", "PatchSmith.pyw", "smith.py", "LEGGIMI.md", "README.md", "LICENSE",
              "patchsmith/gui.py", "patchsmith/launcher.cs", "docs/TECNICO.md", "docs/TECHNICAL.md",
              "patchsmith/icon/16.png", "patchsmith/ui_language/it.json", "data/rules.ini",
              "components/plugin/PatchsmithServizio.cs", "components/plugin/PatchsmithWriting.cs",
              "components/plugin/PatchsmithShaping.cs", "components/plugin/PatchsmithTyping.cs",
              "runtime/pythonw.exe", "runtime/DLLs/_tkinter.pyd", "runtime/Lib/tkinter/__init__.py",
              "runtime/LICENSE.txt"]
    absent = [a for a in expected_list if not os.path.isfile(os.path.join(folder, *a.split("/")))]
    pth = [n for n in os.listdir(runtime) if n.endswith("._pth")]
    # the Tcl library: the tcl8.6 folder with init.tcl, or from Tcl 9 the libtcl9.x.zip zip
    tcl = [n for n in os.listdir(os.path.join(runtime, "tcl")) if n.startswith("libtcl") and n.endswith(".zip")
           or os.path.isfile(os.path.join(runtime, "tcl", n, "init.tcl"))]
    if not tcl:
        absent.append("runtime/tcl: Tcl library")
    check("package: program, PatchSmith.exe and portable Python with Tkinter and ._pth (missing: %s)" % absent,
              not absent and len(pth) == 1)
    unwanted = [n for n in project.USER_DATA + ("test", "_temporanei") if os.path.exists(os.path.join(folder, n))]
    components = [n for n in os.listdir(os.path.join(folder, "components")) if n != "plugin"] + \
        [n for n in os.listdir(os.path.join(folder, "components", "plugin")) if not n.endswith(".cs")]
    lib = [n for n in ("test", "site-packages", "idlelib") if os.path.exists(os.path.join(runtime, "Lib", n))]
    check("no user data, tests, downloaded components or unneeded parts of Python (%s)"
              % (unwanted + components + lib), not unwanted and not components and not lib)
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
    in_package = sum(len([f for f in file]) for r, c, file in os.walk(folder) if "__pycache__" not in r)
    check("zip: only the PatchSmith folder, without __pycache__, with all the package's files (%d)" % len(names),
              all(n.startswith("PatchSmith/") for n in names) and not any("__pycache__" in n for n in names)
              and len(names) == in_package and "PatchSmith/runtime/pythonw.exe" in names)
    r = subprocess.run([os.path.join(runtime, "python.exe"), "-I", os.path.join(folder, "smith.py"), "-h"],
                       capture_output=True, timeout=60, cwd=base)
    check("smith.py with the portable Python", r.returncode == 0 and b"pacchetto" in r.stdout)
    test_update(base, folder, archive)
    # PatchSmith.exe: with an installed Python it still chooses the package's one
    with open(os.path.join(folder, "PatchSmith.pyw"), "w", encoding="utf-8") as f:
        f.write("import os, sys\nopen(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'started.txt'), 'w')"
                ".write(sys.executable)\n")
    started_file = os.path.join(folder, "started.txt")
    subprocess.run([os.path.join(folder, "PatchSmith.exe")], timeout=30)
    for _ in range(60):
        if os.path.isfile(started_file):
            break
        time.sleep(0.25)
    used_path = open(started_file, encoding="utf-8").read() if os.path.isfile(started_file) else None
    check("PatchSmith.exe opens PatchSmith with the portable Python (%s)" % used_path,
              used_path and os.path.normcase(used_path) == os.path.normcase(os.path.join(runtime, "pythonw.exe")))
    # a package someone has worked in: its data stays
    os.makedirs(os.path.join(folder, "profiles"))
    try:
        package.prepare(os.path.join(base, "release"), log=lambda _r: None)
        was_refused = False
    except package.PackageError:
        was_refused = True
    try:
        package.prepare(os.path.join(package.PROGRAM, "release"), log=lambda _r: None)
        inside = False
    except package.PackageError:
        inside = True
    check("a package with data inside is not deleted; never inside the program's folder",
              was_refused and os.path.isdir(os.path.join(folder, "profiles")) and inside
              and not os.path.exists(os.path.join(package.PROGRAM, "release")))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
