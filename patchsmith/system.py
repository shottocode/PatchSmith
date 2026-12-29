"""Common system functions: running processes (so as not to touch the files of an open game), the HTTPS connections, the
PC kept awake during a long work."""
import contextlib
import ctypes
import functools
import os
import ssl
import sys


class SysError(Exception):
    pass


@functools.lru_cache(maxsize=None)
def https_context():
    """The SSL context of PatchSmith's HTTPS connections (downloads, online translators): Python's default one, with the
    Windows certificates, that also accepts a chain as soon as it reaches one of them, as Python does from 3.13
    (VERIFY_X509_PARTIAL_CHAIN). With an older Python (OpenSSL 1.1.1) a cross-signed copy of a root among the
    Windows intermediate certificates (USERTrust ECC signed by AAA Certificate Services, which was not installed)
    made github.com fail with "unable to get issuer certificate"."""
    context = ssl.create_default_context()
    context.verify_flags |= getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)
    return context


def _keep_awake(active):
    """Asks Windows not to go to sleep by itself (or takes the request back). It is of the thread that makes it."""
    if sys.platform.startswith("win"):
        continuous, system_required = 0x80000000, 0x00000001  # ES_CONTINUOUS, ES_SYSTEM_REQUIRED
        try:
            ctypes.WinDLL("kernel32").SetThreadExecutionState(
                ctypes.c_uint32(continuous | (system_required if active else 0)))
        except (OSError, AttributeError):  # (not essential: the work goes on all the same)
            pass


@contextlib.contextmanager
def stay_awake():
    """While it lasts, the PC does not go to sleep for lack of activity: a translation or a download can take hours
    with nobody touching the mouse. The screen can still turn off, and who chooses "Sleep" or closes the lid is
    obeyed: the work resumes from the saved translations."""
    _keep_awake(True)
    try:
        yield
    finally:
        _keep_awake(False)


def _running():
    """[(process id, full path)] of the running executables (Windows, Unicode)."""
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    ids = (wintypes.DWORD * 4096)()
    used = wintypes.DWORD()
    if not psapi.EnumProcesses(ctypes.byref(ids), ctypes.sizeof(ids), ctypes.byref(used)):
        raise OSError("EnumProcesses failed")
    k32.OpenProcess.restype = wintypes.HANDLE
    found = []
    for pid in ids[: used.value // ctypes.sizeof(wintypes.DWORD)]:
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            continue
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buffer))
            if k32.QueryFullProcessImageNameW(h, 0, buffer, ctypes.byref(size)):
                found.append((pid, buffer.value))
        finally:
            k32.CloseHandle(h)
    return found


def windows_processes():
    """Full paths of the running executables."""
    return [path for _pid, path in _running()]


def _inside(path, folder):
    """True if the running executable is in the folder; also with the folder reached through a junction or a "subst"
    drive (Windows gives the real path of the executables)."""
    roots = {os.path.normcase(f).rstrip("\\/") + os.sep for f in (os.path.abspath(folder), os.path.realpath(folder))}
    return os.path.normcase(path).startswith(tuple(roots))


def processes_in(folder):
    """[(process id, path)] of the running executables inside the folder. SysError if they cannot be read."""
    if not sys.platform.startswith("win"):
        return []
    try:
        found = _running()
    except (OSError, AttributeError) as e:
        raise SysError("I'm having trouble checking which programs are open (%s): try again." % e) from e
    return [(pid, path) for pid, path in found if _inside(path, folder)]


def game_open(folder):
    """True if any executable inside the game's folder is running.
    When in doubt (check impossible) raises SysError: better to stop than to take the risk."""
    if not sys.platform.startswith("win"):
        return False
    try:
        paths = windows_processes()
    except (OSError, AttributeError) as e:
        raise SysError("I'm having trouble checking if the game is open (%s): close it and try again." % e) from e
    return any(_inside(p, folder) for p in paths)
