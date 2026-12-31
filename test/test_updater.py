"""The "Update" button (updater.py, update_swap.py), with fake versions and a fake GitHub on this PC.

Usage: python -I test/test_updater.py <test_folder_that_does_not_exist>
- prepare: downloads, checks (size, SHA-256, names inside the zip, version) and extracts next to the program without
  touching it; everything wrong is refused and leaves no trace, also "Stop" and a full disk;
- swap: the program's files are replaced, while the user's data, the downloaded components and the languages added by
  the user stay identical; with a file in use everything goes back as it was, byte for byte;
- an update cut short after any of its steps is finished at the next opening; the folder left by the last update, also
  with read-only files; components/ on another disk; the wait for PatchSmith to close, also through a junction.
The real thing (package, portable Python, PatchSmith that closes and opens again) is in test/test_package.py.
Writes only in the test folder; no network.
"""
import errno
import hashlib
import http.server
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import __version__, github, interruption, system, update_swap, updater  # noqa: E402

OUTCOMES = []
SERVED = {"body": b"", "slow": 0}  # the zip the fake GitHub gives
NEW = "99.1.0"
OLD_FILES = {  # the program before the update
    "PatchSmith.exe": "old exe", "PatchSmith.pyw": "old pyw", "smith.py": "old smith", "README.md": "old readme",
    "patchsmith/__init__.py": '__version__ = "%s"' % __version__, "patchsmith/gui.py": "old gui",
    "patchsmith/removed_module.py": "not in the new version", "patchsmith/ui_language/it.json": '{"old": 1}',
    "data/rules.ini": "old rules", "docs/TECHNICAL.md": "old docs", "runtime/python.exe": "old python",
    "runtime/pythonw.exe": "old pythonw", "runtime/Lib/json/__init__.py": "old lib",
    "components/plugin/PatchsmithServizio.cs": "old source"}
USER_FILES = {  # what the update must not touch
    "profiles/game.json": '{"name": "game"}', "memory/game.it.json": '{"Hello": "Ciao"}', "settings.json": "{}",
    "services.json": "{}", "logs/a.log": "log", "languages/x.json": "{}", "configurations/y.json": "{}",
    "save-backups/z.sav": "save", "components/ollama/ollama.exe": "ollama", "components/bepinex.zip": "zip",
    "components/plugin/Patchsmith.dll": "compiled", "components/oodle/oo2core_9_win64.dll": "oodle",
    "patchsmith/ui_language/xx.json": '{"mine": 1}', "patchsmith/ui_language/xx.png": "its flag",
    "docs/my notes.txt": "mine", "data/mine/rules.ini": "mine too", "notes of mine.txt": "hands off"}
NEW_FILES = {
    "PatchSmith.exe": "new exe", "PatchSmith.pyw": "new pyw", "smith.py": "new smith", "README.md": "new readme",
    "CHANGELOG.md": "not in the old version", "patchsmith/__init__.py": '# x\n__version__ = "%s"\n' % NEW,
    "patchsmith/gui.py": "new gui", "patchsmith/update_swap.py": "new swap", "patchsmith/system.py": "new system",
    "patchsmith/ui_language/it.json": "{}",
    "data/rules.ini": "new rules", "docs/TECHNICAL.md": "new docs", "runtime/python.exe": "new python",
    "runtime/pythonw.exe": "new pythonw", "runtime/Lib/json/__init__.py": "new lib",
    "components/plugin/PatchsmithServizio.cs": "new source", "components/plugin/Another.cs": "new too"}


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


class FakeGitHub(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - name required by http.server
        self.send_response(200)
        self.end_headers()
        try:
            for i in range(0, len(SERVED["body"]), 1 << 16):
                self.wfile.write(SERVED["body"][i:i + (1 << 16)])
                time.sleep(SERVED["slow"])
        except OSError:
            pass  # (the updater stopped reading)

    def log_message(self, *_a):
        pass


def write(folder, files):
    for rel, text in files.items():
        path = os.path.join(folder, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)


def read(folder):
    """{relative path: text} of all the files in the folder, without those of the update."""
    found = {}
    for root, folders, files in os.walk(folder):
        if root == folder and update_swap.FOLDER in folders:
            folders.remove(update_swap.FOLDER)
        for name in files:
            path = os.path.join(root, name)
            with open(path, encoding="utf-8") as f:
                found[os.path.relpath(path, folder).replace(os.sep, "/")] = f.read()
    return found


def program(base, name):
    """A fake program folder with the user's data inside."""
    folder = os.path.join(base, name, "PatchSmith")
    write(folder, dict(OLD_FILES, **USER_FILES))
    updater.PROGRAM = folder
    return folder


def package(files=None, extra=(), prefix="PatchSmith/"):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, text in (NEW_FILES if files is None else files).items():
            z.writestr(prefix + rel, text)
        for name in extra:
            z.writestr(name, "intruder")
    return data.getvalue()


def serve(body, **changes):
    """The release the fake GitHub announces (with 'changes' it does not match the zip it gives)."""
    SERVED["body"] = body
    release = {"version": NEW, "url": SERVED["address"], "size": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    release.update(changes)
    github.latest_release = lambda timeout=10: release


def error_of(log=None):
    """The message with which prepare refuses (None if it succeeds)."""
    try:
        updater.prepare(log or (lambda _r: None))
    except updater.UpdateError as e:
        return str(e)
    return None


def test_prepare(base):
    folder = program(base, "prepare")
    before = read(folder)
    lines, tried = [], []
    updater._test = lambda new, version: tried.append((os.path.relpath(new, folder), version))
    serve(package())
    version = updater.prepare(lines.append)
    new = os.path.join(updater.folder(), "new")
    check("prepare: new version downloaded, extracted and tested next to the program, which has not changed",
          version == NEW and read(new) == NEW_FILES and tried == [(os.path.join(update_swap.FOLDER, "new"), NEW)]
          and read(folder) == before and any("100%" in r for r in lines))
    check("prepare: the program that replaces the files has its own Python, and the zip is no longer there",
          sorted(os.listdir(updater.folder())) == ["new", "run"]
          and sorted(os.listdir(os.path.join(updater.folder(), "run"))) == ["runtime", "system.py", "update_swap.py"])
    wrong = {}
    cases = {
        "SHA-256": (package(), {"sha256": "0" * 64}), "shorter": (package(), {"size": len(package()) + 5}),
        "longer": (package(), {"size": len(package()) - 5}), "not a zip": (b"<html>not found</html>" * 50, {}),
        "outside": (package(extra=["PatchSmith/../../evil.txt"]), {}),
        "another folder": (package(extra=["Other/evil.txt"]), {}), "absolute": (package(extra=["C:/evil.txt"]), {}),
        "drive": (package(extra=["PatchSmith/C:evil.txt"]), {}),
        "user data": (package(extra=["PatchSmith/settings.json"]), {}),
        "translations": (package(extra=["PatchSmith/Memory/game.it.json"]), {}),
        "components": (package(extra=["PatchSmith/components/ollama/ollama.exe"]), {}),
        "plugin": (package(extra=["PatchSmith/components/plugin/evil.dll"]), {}),
        "itself": (package(extra=["PatchSmith/patchsmith-update/new/x"]), {}),
        "incomplete": (package({k: v for k, v in NEW_FILES.items() if k != "runtime/pythonw.exe"}), {}),
        "other version": (package(dict(NEW_FILES, **{"patchsmith/__init__.py": '__version__ = "98.0"'})), {})}
    for name, (body, changes) in cases.items():
        serve(body, **changes)
        message = error_of()
        if not message or "hasn't changed" not in message or read(folder) != before or os.path.exists(
                updater.folder()) or os.path.exists(os.path.join(base, "evil.txt")):
            wrong[name] = message
    check("prepare: whatever does not match is refused, says so and leaves no trace (%d cases; wrong: %s)"
          % (len(cases), wrong), not wrong)

    def broken_test(_new, _version):
        raise updater.UpdateError("The new version doesn't start on this PC (x). PatchSmith hasn't changed.")

    serve(package())
    updater._test = broken_test
    message = error_of()
    check("prepare: a new version that does not start on this PC is not installed",
          "doesn't start" in (message or "") and not os.path.exists(updater.folder()) and read(folder) == before)
    updater._test = lambda new, version: None
    # Stop, while it downloads
    serve(package(dict(NEW_FILES, **{"data/big.bin": os.urandom(300_000).hex()})))
    SERVED["slow"] = 0.05
    interruption.reset()
    threading.Timer(0.15, interruption.request_stop).start()
    try:
        updater.prepare(lambda _r: None)
        stopped = False
    except interruption.Interrupted:
        stopped = True
    finally:
        interruption.reset()
        SERVED["slow"] = 0
    check("prepare: 'Stop' during the download leaves everything as it was",
          stopped and not os.path.exists(updater.folder()) and read(folder) == before)
    serve(package(), version=__version__)
    same = updater.prepare(lambda _r: None)
    github.latest_release = lambda timeout=10: None
    offline = error_of()
    serve(package(), url=None)
    no_zip = error_of()
    check("prepare: already the latest one, no connection, release without a zip: nothing is downloaded",
          same is None and "internet" in offline and "page" in no_zip and not os.path.exists(updater.folder()))
    serve(package())
    real_disk, real_processes = updater.shutil.disk_usage, system.processes_in
    updater.shutil.disk_usage = lambda _p: type("Disk", (), {"free": 10 ** 6})
    try:
        full = error_of()
    finally:
        updater.shutil.disk_usage = real_disk
    system.processes_in = lambda where: [(os.getpid(), "me"), (1234, "another")] if where.endswith("runtime") else []
    try:
        busy = error_of()
    finally:
        system.processes_in = real_processes
    check("prepare: full disk, or PatchSmith also used by a game or another window: it says so and does not start",
          "space" in full and "translator" in busy and not os.path.exists(updater.folder())
          and read(folder) == before)


def ready(base, name):
    """A program folder with the new version ready to take its place."""
    folder = program(base, name)
    write(os.path.join(folder, update_swap.FOLDER, "new"), NEW_FILES)
    return folder


def test_swap(base):
    folder = ready(base, "swap")
    update_swap.swap(folder, patience=10)
    expected = dict(USER_FILES, **NEW_FILES)
    now = read(folder)
    check("swap: the new program in place, the user's data and the downloaded components identical (different: %s)"
          % sorted(k for k in set(now) | set(expected) if now.get(k) != expected.get(k)), now == expected)
    check("swap: the previous version is kept until PatchSmith opens again",
          read(os.path.join(folder, update_swap.FOLDER, "old")).get("patchsmith/gui.py") == "old gui")
    # a file in use, in the first piece and in a later one: everything back
    for used in ("runtime/Lib/json/__init__.py", "docs/TECHNICAL.md", "smith.py"):
        folder = ready(base, "in-use-" + used.split("/")[0])
        before = read(folder)
        with open(os.path.join(folder, *used.split("/")), encoding="utf-8"):
            try:
                update_swap.swap(folder, patience=0.3)
                error = None
            except update_swap.SwapError as e:
                error = e
        check("swap: with %s in use nothing changes (%s)" % (used, error),
              error is not None and error.complete and read(folder) == before)
    # released after a moment: the swap waits
    folder = ready(base, "released")
    f = open(os.path.join(folder, "patchsmith", "gui.py"), encoding="utf-8")
    threading.Timer(0.6, f.close).start()
    update_swap.swap(folder, patience=10)
    check("swap: a file in use for a moment is waited for", read(folder) == expected)


    # components/ moved to another disk: its files cannot be renamed, they are copied
    real = os.rename

    def another_disk(source, destination):
        if ("components" in source) and "ollama" not in source:
            raise OSError(errno.EXDEV, "another disk", source)
        real(source, destination)

    folder = ready(base, "another-disk")
    os.rename = another_disk
    try:
        update_swap.swap(folder, patience=10)
    finally:
        os.rename = real
    check("swap: also with components/ on another disk", read(folder) == expected)


class TurnedOff(BaseException):
    """The PC turned off: nothing is undone."""


def cut_short(folder, moves):
    """The swap, with the PC turned off after some of its renames; False if it ended before."""
    real, left = update_swap._move, [moves]

    def move(*a):
        if not left[0]:
            raise TurnedOff
        left[0] -= 1
        real(*a)

    update_swap._move = move
    try:
        update_swap.swap(folder, patience=10)
        return False
    except TurnedOff:
        return True
    finally:
        update_swap._move = real


def test_after(base):
    expected, wrong, moves = dict(USER_FILES, **NEW_FILES), [], 1
    while True:
        folder = ready(base, "cut-short-%d" % moves)
        if not cut_short(folder, moves):
            break
        updater.clean()  # (it must not delete what is still needed)
        result = updater.take_result()
        updater.clean()
        if not (result and result["ok"]) or read(folder) != expected or os.path.exists(updater.folder()):
            wrong.append(moves)
        moves += 1
    check("update cut short after any of its %d steps: finished at the next opening, user's data included (wrong: %s)"
          % (moves - 1, wrong), moves > 10 and not wrong)
    folder = ready(base, "only-in-the-new")
    piece = os.path.join(folder, "patchsmith")
    shutil.rmtree(os.path.join(updater.folder(), "new", "patchsmith"))
    os.rename(piece, os.path.join(updater.folder(), "new", "patchsmith"))
    updater.clean()
    check("the program's code is only in the update's folder: it is not deleted", os.path.isfile(os.path.join(
        updater.folder(), "new", "patchsmith", "__init__.py")))
    os.rename(os.path.join(updater.folder(), "new", "patchsmith"), piece)
    folder = ready(base, "cut-short-in-use")
    cut_short(folder, 5)
    with open(os.path.join(folder, "docs", "TECHNICAL.md"), encoding="utf-8"):
        real_swap = update_swap.swap
        update_swap.swap = lambda program_, patience: real_swap(program_, 0)
        try:
            result = updater.take_result()
        finally:
            update_swap.swap = real_swap
        updater.clean()
    kept = os.path.isdir(updater.folder())
    again = updater.take_result()
    updater.clean()
    check("update cut short, with a file still in use: it says so, keeps the files and finishes the next time",
          result["error"] == "broken" and kept and again["ok"] and read(folder) == expected
          and not os.path.exists(updater.folder()))
    folder = ready(base, "read-only")
    os.chmod(os.path.join(folder, "docs", "TECHNICAL.md"), stat.S_IREAD)
    update_swap.swap(folder, patience=10)
    updater.clean()
    check("the previous version is deleted also with read-only files", not os.path.exists(updater.folder())
          and read(folder) == expected)
    folder = ready(base, "background")
    updater._preparing.set()
    updater.clean(5)
    check("the deletion in the background stops when 'Update' is pressed", os.path.isdir(updater.folder()))
    folder = ready(base, "result")
    path = os.path.join(updater.folder(), update_swap.RESULT)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"ok": True, "error": "", "detail": ""}, f)
    first, second = updater.take_result(), updater.take_result()
    updater.clean()
    check("result: said once, then the update's folder is deleted", first and first["ok"] and second is None
          and not os.path.exists(updater.folder()))
    check("no update: nothing to say", updater.take_result() is None)


def test_helper(base):
    """update_swap.main: what it writes for PatchSmith, which it always opens again."""
    real = update_swap.processes_in, update_swap._open_again, update_swap._tell_broken, update_swap._move
    opened, told = [], []
    update_swap._open_again, update_swap._tell_broken = opened.append, told.append

    def run(name, processes=(), move=None):
        folder = ready(base, name)
        opened.clear()
        told.clear()
        update_swap.processes_in = lambda _where: list(processes)
        update_swap._move = move or real[3]
        code = update_swap.main(folder, 4321)
        with open(os.path.join(updater.folder(), update_swap.RESULT), encoding="utf-8") as f:
            return folder, code, json.load(f)

    try:
        folder, code, result = run("helper")
        good = code == 0 and result["ok"] and opened == [folder] and read(folder) == dict(USER_FILES, **NEW_FILES)
        before = dict(OLD_FILES, **USER_FILES)
        folder, code, result = run("helper-others", [(1234, "a game's translator")])
        others = code == 1 and result["error"] == "others_open" and opened == [folder] and read(folder) == before
        calls = []

        def stuck(source, destination, patience):  # the third rename does not succeed, nor the way back
            calls.append(source)
            if len(calls) > 2:
                raise PermissionError(13, "in use", source)
            real[3](source, destination, 10)

        folder, code, result = run("helper-broken", move=stuck)
        broken = code == 1 and result["error"] == "broken" and opened == [] and len(told) == 1
        update_swap._move, update_swap.processes_in = real[3], real[0]
        repaired = updater.take_result()
        updater.clean()
        repaired = repaired["ok"] and read(folder) == dict(USER_FILES, **NEW_FILES)
    finally:
        update_swap.processes_in, update_swap._open_again, update_swap._tell_broken, update_swap._move = real
    check("the program that replaces the files: done, and PatchSmith opens again", good)
    check("a game or another window opened in the meantime: nothing is touched, and it says so", others)
    check("the way back does not succeed either: Windows says what to do, and the next opening finishes the update",
          broken and repaired)


def test_wait(base):
    p = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"], creationflags=0x08000000)
    here, link = os.path.dirname(sys.executable), os.path.join(base, "junction")
    _winapi.CreateJunction(here, link)
    try:
        through = (update_swap.wait_for_exit(p.pid, link, seconds=0.3),
                   p.pid in [pid for pid, _path in system.processes_in(link)])
        still = update_swap.wait_for_exit(p.pid, here, seconds=0.3)
        elsewhere = update_swap.wait_for_exit(p.pid, base, seconds=0.3)
        found = [pid for pid, _path in system.processes_in(here)]
    finally:
        os.rmdir(link)  # (only the junction)
        p.kill()
        p.wait()
    check("wait for PatchSmith to close: open, closed, and another program with the same number",
          still is False and elsewhere is True and update_swap.wait_for_exit(p.pid, here, seconds=0.3) is True)
    check("programs open in a folder: with their number", p.pid in found)
    check("the same with the folder opened through a junction", through == (False, True))


def test_possible(base):
    real = sys.executable
    folder = program(base, "possible")
    source = updater.possible()
    sys.executable = os.path.join(folder, "runtime", "pythonw.exe")
    try:
        package_ = updater.possible()
        real_data, updater.project.DATA_ROOT = updater.project.DATA_ROOT, os.path.join(folder, "data", "mine")
        inside = updater.possible()
        updater.project.DATA_ROOT = real_data
        os.makedirs(os.path.join(folder, ".git"))
        git = updater.possible()
    finally:
        sys.executable = real
    check("'Update' only for the package with its Python, not for the source code, nor with the user's data moved "
          "inside what is replaced", (source, package_, inside, git) == (False, True, False, False))


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    if not sys.platform.startswith("win"):
        print("Windows only: nothing to test.")
        return 0
    global _winapi
    import _winapi
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeGitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    SERVED["address"] = "http://127.0.0.1:%d/new.zip" % server.server_port
    real = updater.PROGRAM, updater._test, github.latest_release
    try:
        test_prepare(base)
        test_swap(base)
        test_after(base)
        test_helper(base)
        test_wait(base)
        test_possible(base)
    finally:
        updater.PROGRAM, updater._test, github.latest_release = real
        server.shutdown()
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d of %d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
