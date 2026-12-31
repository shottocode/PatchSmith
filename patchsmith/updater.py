"""The "Update" button: downloads the latest version, checks it, and replaces the program's files.

Only on request, only for the package with its portable Python (whoever runs PatchSmith from the source code gets the
page instead), and only the program: profiles, translations, settings, logs and downloaded components stay as they are.
1. prepare: the zip of the latest release is downloaded from PatchSmith's page on GitHub into FOLDER, next to the
   program; its size and its SHA-256 must be the ones GitHub publishes for that release. It is extracted there, and the
   new version must start on this PC (its Python loads the whole interface). So far nothing of the program has changed:
   an error, or "Stop", only deletes that folder.
2. launch: PatchSmith closes and update_swap.py, on its own, puts the new version in place of the old one (or puts
   everything back if a file is in use) and opens PatchSmith again.
3. take_result / clean: PatchSmith, opened again, says how it went and deletes the folder.
"""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

from . import github, interruption, project, system, update_swap
from .update_swap import FOLDER, RESULT

PROGRAM = project.PROJECT_FOLDER
RUNTIME = "runtime"
MAX_EXTRACTED = 1024 ** 3
MAX_FILES = 20_000
NECESSARY = ("PatchSmith.exe", "PatchSmith.pyw", "patchsmith/__init__.py", "patchsmith/gui.py",
             "patchsmith/update_swap.py", "patchsmith/system.py", "runtime/python.exe", "runtime/pythonw.exe")
NO_WINDOW = 0x08000000
_lock = threading.Lock()  # one deletion of the folder at a time
_preparing = threading.Event()  # set by prepare: the deletion in the background on opening must stop


class UpdateError(RuntimeError):
    """With a message for the user; the program is still the previous one."""


def folder():
    return os.path.join(PROGRAM, FOLDER)


def possible():
    """True if this PatchSmith can update itself: Windows, the package's portable Python, not a copy of the source code
    (git), a program folder where files can be written, and the user's data (PATCHSMITH_DATA) not inside what is
    replaced."""
    if not sys.platform.startswith("win") or os.path.exists(os.path.join(PROGRAM, ".git")):
        return False
    if os.path.normcase(os.path.dirname(os.path.abspath(sys.executable))) != \
            os.path.normcase(os.path.join(PROGRAM, RUNTIME)):
        return False
    data = os.path.normcase(os.path.realpath(project.DATA_ROOT or PROGRAM)) + os.sep
    if any(data.startswith(os.path.normcase(os.path.realpath(os.path.join(PROGRAM, n))) + os.sep)
           for n in (RUNTIME, "patchsmith", "data", "docs")):
        return False
    probe = os.path.join(PROGRAM, "patchsmith-update.tmp")
    try:
        with open(probe, "w", encoding="utf-8"):
            pass
        os.remove(probe)
    except OSError:
        return False
    return True


def _others():
    """The other programs that use this PatchSmith's Python: another window, the translator of an open game."""
    return [pid for pid, _path in system.processes_in(os.path.join(PROGRAM, RUNTIME)) if pid != os.getpid()]


def _check_others():
    if _others():
        raise UpdateError("PatchSmith is also being used by another window or by a game open with its translator on: "
                          "close them and press \"Update\" again.")


def prepare(log=print):
    """Downloads, checks, extracts and tests the latest version: nothing of the program changes yet. Returns its
    number, or None if this one is already the latest."""
    release = github.latest_release()
    if not release:
        raise UpdateError("I couldn't ask GitHub for the new version: check the internet connection and try again.")
    if not github.is_newer(release["version"]):
        return None
    if not release.get("url"):
        raise UpdateError("The new version is on its page, but I can't download it on my own: open the page and "
                          "extract the zip over PatchSmith's folder.")
    _check_others()
    if shutil.disk_usage(PROGRAM).free < 5 * release["size"] + 200 * 1024 ** 2:
        raise UpdateError("There isn't enough free space on the disk to update.")
    _preparing.set()
    clean()
    if os.path.exists(folder()):
        raise UpdateError("A folder of a previous update is still in use: restart the PC and try again.")
    try:
        os.makedirs(folder())
        archive = os.path.join(folder(), "new.zip")
        _download(release, archive, log)
        new = os.path.join(folder(), "new")
        log("  Extracting…")
        _extract(archive, new)
        os.remove(archive)
        _check_version(new, release["version"])
        log("  Testing the new version…")
        _test(new, release["version"])
        # what replaces the files runs from here: its Python must not be one of the files to replace
        shutil.copytree(os.path.join(new, RUNTIME), os.path.join(folder(), "run", RUNTIME))
        for name in ("update_swap.py", "system.py"):
            shutil.copy2(os.path.join(new, "patchsmith", name), os.path.join(folder(), "run"))
        interruption.check()
        _check_others()  # (the download can take a while)
    except BaseException as e:  # also "Stop": no half-made updates
        clean()
        if isinstance(e, (OSError, zipfile.BadZipFile)) and not isinstance(e, UpdateError):
            raise UpdateError("The update didn't succeed (%s). PatchSmith hasn't changed: try again later." % e) from e
        raise
    return release["version"]


def _download(release, destination, log):
    size = release["size"]
    log("  Downloading PatchSmith %s (%.0f MB) from %s" % (release["version"], size / 1024 ** 2, release["url"]))
    request = urllib.request.Request(release["url"], headers={"User-Agent": "PatchSmith"})
    digest, read_items, next_mark = hashlib.sha256(), 0, 10
    with urllib.request.urlopen(request, timeout=60, context=system.https_context()) as r, \
            open(destination, "wb") as f:
        for block in iter(lambda: r.read(1 << 18), b""):
            interruption.check()
            read_items += len(block)
            if read_items > size:
                break
            f.write(block)
            digest.update(block)
            if 100 * read_items >= next_mark * size:
                log("    %.0f%%" % (100 * read_items / size))
                next_mark = 100 * read_items // size // 10 * 10 + 10
    if read_items != size or digest.hexdigest() != release["sha256"]:
        raise UpdateError("The downloaded file isn't the one published on GitHub (different size or SHA-256): I "
                          "discarded it. PatchSmith hasn't changed: try again later.")


def _destination(name):
    """The path inside the program's folder of a file of the zip ("PatchSmith/patchsmith/gui.py"), as a list of names;
    None if it has no business there (outside the folder, user data, downloaded components)."""
    parts = name.split("/")
    if parts[0] != "PatchSmith" or len(parts) < 2:
        return None
    parts = parts[1:]
    if any(p in ("", ".", "..") or p != p.strip(" .") or re.search(r'[\\:*?"<>|\x00-\x1f]', p) for p in parts):
        return None
    reserved = {n.lower() for n in project.USER_DATA + project.USER_DATA_BEFORE + (FOLDER, "componenti")}
    if parts[0].lower() in reserved:
        return None
    if parts[0].lower() == "components" and (len(parts) != 3 or parts[1] != "plugin" or not parts[2].endswith(".cs")):
        return None
    return parts


def _extract(archive, new):
    """Extracts the package's files into 'new', with their dates; an unexpected name stops everything."""
    with zipfile.ZipFile(archive) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        if len(files) > MAX_FILES or sum(i.file_size for i in files) > MAX_EXTRACTED:
            raise UpdateError("The downloaded zip isn't a PatchSmith package. PatchSmith hasn't changed.")
        for info in files:
            interruption.check()
            parts = _destination(info.filename)
            if parts is None:
                raise UpdateError("The downloaded zip isn't a PatchSmith package. PatchSmith hasn't changed.")
            path = os.path.join(new, *parts)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with z.open(info) as source, open(path, "wb") as f:
                shutil.copyfileobj(source, f, 1 << 20)
            moment = time.mktime(info.date_time + (0, 0, -1))  # (PatchSmith.exe must not be older than its sources)
            os.utime(path, (moment, moment))


def _check_version(new, version):
    missing = [n for n in NECESSARY if not os.path.isfile(os.path.join(new, *n.split("/")))]
    written = None
    if not missing:
        with open(os.path.join(new, "patchsmith", "__init__.py"), encoding="utf-8") as f:
            m = re.search(r"^__version__\s*=\s*[\"']([^\"']+)[\"']", f.read(), re.M)
        written = m.group(1) if m else None
    if missing or github.numbers(written) != github.numbers(version):
        raise UpdateError("The downloaded zip isn't a PatchSmith package. PatchSmith hasn't changed.")


def _environment():
    """The environment without what could change the portable Python."""
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "TCL_", "TK_"))}


def _test(new, version):
    """The new version starts on this PC: its Python loads the interface and Tcl/Tk."""
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import tkinter, patchsmith.gui, patchsmith; tkinter.Tcl(); "
            "print(patchsmith.__version__)")
    try:
        r = subprocess.run([os.path.join(new, RUNTIME, "python.exe"), "-I", "-B", "-c", code, new], timeout=120,
                           capture_output=True, env=_environment(), cwd=new, creationflags=NO_WINDOW)
        answer, error = r.stdout.decode("utf-8", "replace").strip(), r.stderr.decode("utf-8", "replace").strip()
    except subprocess.TimeoutExpired:
        answer, error = "", "timeout"
    if not answer or github.numbers(answer) != github.numbers(version):
        raise UpdateError("The new version doesn't start on this PC (%s). PatchSmith hasn't changed."
                          % (error.splitlines()[-1][:200] if error else "no answer"))


def launch():
    """Starts update_swap.py, which waits for this PatchSmith to close: from here it must close at once."""
    run = os.path.join(folder(), "run")
    subprocess.Popen([os.path.join(run, RUNTIME, "pythonw.exe"), "-I", os.path.join(run, "update_swap.py"), PROGRAM,
                      str(os.getpid())], cwd=PROGRAM, env=_environment(), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=NO_WINDOW)


def take_result():
    """On opening: how the last update went ({"ok", "error", "detail"}), or None. An update cut short (the PC turned
    off halfway) is finished here: the new version was already tested."""
    if not os.path.isdir(folder()):
        return None
    result = None
    path = os.path.join(folder(), RESULT)
    try:
        with open(path, encoding="utf-8") as f:
            read = json.load(f)
        os.remove(path)  # said once, even if the folder cannot be deleted right away
        result = read if isinstance(read, dict) else None
    except (OSError, ValueError):
        pass
    if update_swap.half_done(PROGRAM) and (result is not None or not _in_progress()):
        try:
            update_swap.swap(PROGRAM, patience=2)
        except update_swap.SwapError as e:
            return {"ok": False, "error": "broken", "detail": str(e)}
        return {"ok": True, "error": "", "detail": ""}
    return result


def _in_progress():
    """Another PatchSmith is downloading an update, or update_swap.py is at work."""
    return bool(_others() or [p for p, _ in system.processes_in(folder())])


def _delete(path):
    """Deletes the folder with what can be deleted, read-only files included."""
    def again(function, name, _error):
        try:
            os.chmod(name, stat.S_IWRITE)
            function(name)
        except OSError:
            pass  # (in use: it is tried again later)

    shutil.rmtree(path, **{"onexc" if sys.version_info >= (3, 12) else "onerror": again})


def clean(seconds=0):
    """Deletes the update's folder. seconds: in the background, on opening, it tries again for a while (update_swap.py
    may still be closing), until "Update" is pressed. Never while an update is in progress, nor if a half-made one is
    still to be finished or the folder holds the only copy of a piece of the program."""
    end = time.monotonic() + seconds
    while os.path.isdir(folder()):
        with _lock:
            if seconds and _preparing.is_set():
                return
            try:
                if not _in_progress():
                    old, new = (os.path.join(folder(), n) for n in ("old", "new"))
                    needed = update_swap.pieces(old) + [p for p in update_swap.pieces(new) if p in update_swap.VITAL]
                    if update_swap.half_done(PROGRAM) or any(not os.path.lexists(os.path.join(PROGRAM, p))
                                                             for p in needed):
                        return
                    _delete(folder())
            except (OSError, system.SysError):
                pass
        if time.monotonic() >= end:
            return
        time.sleep(0.5)

