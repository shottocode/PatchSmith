"""The last step of an update (updater.py): with PatchSmith closed, the program's files are replaced and it reopens.

Windows does not let a program replace the files it is running, so this is a small program of its own: updater.launch
starts a copy of it (with a copy of the new portable Python) from FOLDER/run, next to the program:
  pythonw.exe -I update_swap.py <program folder> <process id of the PatchSmith that is closing>
It uses only the standard library and system.py, copied next to it.

The new version is already extracted in FOLDER/new and tested: here every piece (runtime, patchsmith, PatchSmith.exe...)
is only renamed, on the same disk: the old one goes to FOLDER/old and the new one takes its place, in a moment. If a
piece does not move (a file in use), those already moved go back and the previous version reopens. Only the pieces that
are in the new version are touched: profiles, translations, settings, logs and downloaded components stay where they
are, and what the user added inside the pieces (KEEP) goes into the new version too. How it went is written in
FOLDER/result.json, which PatchSmith reads when it opens. If the PC is turned off halfway, FOLDER still holds both what
was replaced and what was not: at the next opening the rest is put in place (updater.take_result; PatchSmith.exe does
it for its own Python and code, without which PatchSmith could not open).
"""
import errno
import json
import os
import shutil
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # (-I leaves it out)
    from system import processes_in
else:
    from .system import processes_in

FOLDER = "patchsmith-update"  # inside the program's folder (same disk: the files are renamed, not copied)
RESULT = "result.json"
# folders where the user may have added files (a language of the interface with its flag, notes...): they are kept. Not
# the code nor the Python: there a file that the new version no longer has must go away
KEEP = (os.path.join("patchsmith", "ui_language"), "data", "docs")
FIRST = ("runtime", "patchsmith")
VITAL = FIRST + ("PatchSmith.pyw",)  # without one of these PatchSmith does not open (see launcher.cs)
CLOSING = 60  # seconds for PatchSmith to close
PATIENCE = 20  # seconds for a file in use to be released (an antivirus reading the new files...)


class SwapError(Exception):
    """complete: the previous version is whole again (or was never touched)."""

    def __init__(self, message, complete=True):
        super().__init__(message)
        self.complete = complete


def pieces(new):
    """What is replaced: the files and folders of the new version, its Python and code first; of components/ only the
    single files (the rest are the downloaded components). In 'new' and 'old' it is what is left there."""
    if not os.path.isdir(new):
        return []
    names = sorted(os.listdir(new), key=lambda n: (FIRST.index(n) if n in FIRST else len(FIRST), n))
    found = [n for n in names if n != "components"]
    for root, _folders, files in os.walk(os.path.join(new, "components")):
        found += [os.path.relpath(os.path.join(root, n), new) for n in sorted(files)]
    return found


def _move(source, destination, patience):
    """Renames, trying again for a while if a file is in use. Never overwrites. A single file on another disk
    (components/ moved elsewhere, with a junction in its place) is copied."""
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    end = time.monotonic() + patience
    while True:
        try:
            if os.path.lexists(destination):  # (on Windows os.rename already refuses)
                raise FileExistsError(17, "already there", destination)
            try:
                os.rename(source, destination)
            except OSError as e:
                if e.errno != errno.EXDEV or not os.path.isfile(source):
                    raise
                _move_across(source, destination)
            return
        except FileExistsError:
            raise
        except OSError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.25)


def _move_across(source, destination):
    temporary = destination + ".tmp"
    try:
        shutil.copy2(source, temporary)
        os.replace(temporary, destination)
    except OSError:
        if os.path.exists(temporary):
            os.remove(temporary)
        raise
    try:
        os.remove(source)
    except OSError:
        os.remove(destination)
        raise


def _keep_added(program, new):
    """The files added by the user in the KEEP folders (those the new version does not have) go into it too."""
    for rel in KEEP:
        mine, theirs = os.path.join(program, rel), os.path.join(new, rel)
        if not (os.path.isdir(mine) and os.path.isdir(theirs)):
            continue
        for root, folders, files in os.walk(mine):
            folders[:] = [n for n in folders if n != "__pycache__"]
            where = os.path.join(theirs, os.path.relpath(root, mine))
            for name in files:
                if not os.path.lexists(os.path.join(where, name)):
                    os.makedirs(where, exist_ok=True)
                    shutil.copy2(os.path.join(root, name), os.path.join(where, name))


def swap(program, patience=PATIENCE):
    """Puts the new version (FOLDER/new) in place of the previous one, which goes to FOLDER/old. If something does not
    move, everything goes back as it was (SwapError). After a swap cut short it does what was left."""
    new, old = (os.path.join(program, FOLDER, n) for n in ("new", "old"))
    done = []  # the renames made, to undo them
    try:
        _keep_added(program, new)
        for piece in pieces(new):
            place = os.path.join(program, piece)
            if os.path.lexists(place):
                _move(place, os.path.join(old, piece), patience)
                done.append((place, os.path.join(old, piece)))
            _move(os.path.join(new, piece), place, patience)
            done.append((os.path.join(new, piece), place))
    except OSError as e:
        message = "%s (%s)" % (e.strerror or type(e).__name__, e.filename or "?")
        try:
            for source, destination in reversed(done):
                _move(destination, source, max(patience, 3 * patience))
        except OSError as e2:
            raise SwapError("%s; %s (%s)" % (message, e2.strerror or type(e2).__name__, e2.filename or "?"),
                            complete=False) from e
        raise SwapError(message) from e


def half_done(program):
    """True if a swap started and did not finish: some pieces are already replaced and others are still to do."""
    new, old = (os.path.join(program, FOLDER, n) for n in ("new", "old"))
    return bool(pieces(old) and pieces(new))


def wait_for_exit(pid, folder, seconds=CLOSING):
    """Waits until the process, whose program is in the folder, ends; False if it is still there."""
    end = time.monotonic() + seconds
    while any(p == pid for p, _path in processes_in(folder)):
        if time.monotonic() >= end:
            return False
        time.sleep(0.2)
    return True


def _open_again(program):
    """PatchSmith again: with its .exe, or with its Python if Windows does not start it."""
    for command in ([os.path.join(program, "PatchSmith.exe")],
                    [os.path.join(program, "runtime", "pythonw.exe"), "-I", os.path.join(program, "PatchSmith.pyw")]):
        try:
            subprocess.Popen(command, cwd=program, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True)
            return True
        except OSError:
            continue
    return False


def _tell_broken(detail):
    """The swap stopped halfway and could not be undone: PatchSmith may not open, so Windows says what to do."""
    import ctypes
    italian = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x10
    text = ("L'aggiornamento di PatchSmith si è fermato a metà. Scarica lo zip dalla pagina di PatchSmith su GitHub ed "
            "estrailo sopra questa cartella: traduzioni e impostazioni sono al sicuro." if italian else
            "The PatchSmith update stopped halfway. Download the zip from PatchSmith's page on GitHub and extract it "
            "over this folder: translations and settings are safe.")
    ctypes.windll.user32.MessageBoxW(None, "%s\n\n%s" % (text, detail), "PatchSmith", 0x30)


def main(program, pid):
    result = {"ok": False, "error": "", "detail": ""}
    complete = True
    try:
        runtime = os.path.join(program, "runtime")
        if not wait_for_exit(pid, runtime):
            result["error"] = "still_open"
        elif processes_in(runtime):  # a game opened now, with its translator (Windows would let them be renamed)
            result["error"] = "others_open"
        else:
            swap(program)
            result["ok"] = True
    except SwapError as e:
        complete = e.complete
        result.update(error="in_use" if complete else "broken", detail=str(e))
    except Exception as e:  # noqa: BLE001 - in any case PatchSmith must open again and say it
        result.update(error="unexpected", detail="%s: %s" % (type(e).__name__, e))
    try:
        with open(os.path.join(program, FOLDER, RESULT), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False)
    except OSError:
        pass
    if not complete:
        _tell_broken(result["detail"])
        return 1
    _open_again(program)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(os.path.abspath(sys.argv[1]), int(sys.argv[2])))
