"""A folder dropped on the window: a game chosen by dragging it from Explorer, as with "Browse...".

Tk has no way to receive files on Windows: this is Windows' own (OLE, IDropTarget), written with ctypes. Windows calls
the object only while something is being dragged over the window. Its functions never use tkinter, which cannot be used
while Tk is handling a message: they put the paths aside and the window takes them on its own (App._drain_queue).

A dropped shortcut or executable stands for its game's folder: see game_folder.
"""
import ctypes
import os
import re
import struct
import sys

_CF_HDROP, _CONTENT, _HGLOBAL = 15, 1, 1
_COPY, _LINK = 1, 4  # what the drag will do, only for the pointer's look: nothing is copied or moved
_S_OK, _E_NOINTERFACE = 0, -2147467262
_IUNKNOWN = b"\0\0\0\0\0\0\0\0\xc0\0\0\0\0\0\0F"
_IDROPTARGET = b"\x22\x01\0\0\0\0\0\0\xc0\0\0\0\0\0\0F"
_MAX_SHORTCUT = 1 << 20
_alive = []  # the objects given to Windows: never freed, so it cannot call one that is gone


class _Format(ctypes.Structure):  # FORMATETC
    _fields_ = [("format", ctypes.c_ushort), ("device", ctypes.c_void_p), ("aspect", ctypes.c_uint32),
                ("index", ctypes.c_int32), ("medium", ctypes.c_uint32)]


class _Medium(ctypes.Structure):  # STGMEDIUM
    _fields_ = [("medium", ctypes.c_uint32), ("handle", ctypes.c_void_p), ("release", ctypes.c_void_p)]


def _method(pointer, index, *types):
    """The function number 'index' of a COM object."""
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, *types)(table[index])


def _files_format():
    return _Format(_CF_HDROP, None, _CONTENT, -1, _HGLOBAL)


def _has_files(data):
    return _method(data, 5, ctypes.c_void_p)(data, ctypes.byref(_files_format())) == _S_OK  # QueryGetData


def _paths(data):
    """The paths of the files and folders in an IDataObject."""
    medium = _Medium()
    if _method(data, 3, ctypes.c_void_p, ctypes.c_void_p)(  # GetData
            data, ctypes.byref(_files_format()), ctypes.byref(medium)) != _S_OK:
        return []
    try:
        query = ctypes.WinDLL("shell32").DragQueryFileW
        query.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_uint32]
        found = []
        for i in range(query(medium.handle, 0xFFFFFFFF, None, 0)):
            buffer = ctypes.create_unicode_buffer(query(medium.handle, i, None, 0) + 1)
            query(medium.handle, i, buffer, len(buffer))
            found.append(buffer.value)
        return found
    finally:
        ctypes.WinDLL("ole32").ReleaseStgMedium(ctypes.byref(medium))


class Target:
    """Receives what is dropped on a window. 'free()' says whether a folder can be chosen now (without tkinter)."""

    def __init__(self, hwnd, free):
        self._hwnd, self._free, self._dropped, self._accepts = ctypes.c_void_p(hwnd), free, [], False
        integer, pointer = ctypes.c_uint32, ctypes.c_void_p
        point = ctypes.c_int64  # (POINTL: two numbers of 32 bits, passed as one)
        kinds = [(self._query, (pointer, pointer)), (self._count, ()), (self._count, ()),
                 (self._enter, (pointer, integer, point, pointer)), (self._over, (integer, point, pointer)),
                 (self._leave, ()), (self._drop, (pointer, integer, point, pointer))]
        self._functions = [ctypes.WINFUNCTYPE(ctypes.c_int32, pointer, *types)(f) for f, types in kinds]
        self._table = (pointer * len(kinds))(*[ctypes.cast(f, pointer).value for f in self._functions])
        self._object = pointer(ctypes.addressof(self._table))
        self.registered = False

    def register(self):
        _alive.append(self)
        ole = ctypes.WinDLL("ole32")
        ole.RegisterDragDrop.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.registered = ole.OleInitialize(None) in (0, 1) and \
            ole.RegisterDragDrop(self._hwnd, ctypes.byref(self._object)) == _S_OK
        return self.registered

    def revoke(self):
        if self.registered:
            self.registered = False
            ctypes.WinDLL("ole32").RevokeDragDrop(self._hwnd)

    def take(self):
        """The paths dropped since the last time."""
        dropped, self._dropped = self._dropped, []
        return dropped

    # --- called by Windows ---

    def _query(self, this, wanted, answer):
        known = ctypes.string_at(wanted, 16) in (_IUNKNOWN, _IDROPTARGET)
        ctypes.c_void_p.from_address(answer).value = this if known else None
        return _S_OK if known else _E_NOINTERFACE

    def _count(self, _this):
        return 1

    def _answer(self, effect):
        allowed = ctypes.c_uint32.from_address(effect)
        allowed.value = 0 if not self._accepts else _LINK if allowed.value & _LINK else allowed.value & _COPY
        return _S_OK

    def _enter(self, _this, data, _keys, _point, effect):
        try:
            self._accepts = bool(self._free() and _has_files(data))
        except Exception:  # noqa: BLE001 - whatever happens, Windows gets its answer
            self._accepts = False
        return self._answer(effect)

    def _over(self, _this, _keys, _point, effect):
        return self._answer(effect)

    def _leave(self, _this):
        self._accepts = False
        return _S_OK

    def _drop(self, _this, data, _keys, _point, effect):
        try:
            if self._accepts and self._free():
                self._dropped.extend(_paths(data))
        except Exception:  # noqa: BLE001 - as above
            self._accepts = False
        self._answer(effect)
        self._accepts = False
        return _S_OK


def attach(root, free):
    """The Target of a Tk window, or None where it cannot be done: "Browse..." is always there."""
    if sys.platform != "win32":
        return None
    try:
        target = Target(root.winfo_id(), free)
        if not target.register():
            return None
    except (OSError, AttributeError, ValueError):
        return None
    root.bind("<Destroy>", lambda e: target.revoke() if e.widget is root else None, add="+")
    return target


# --- from what was dropped to the game's folder -----------------------------------------------------------------------

def _shortcut_target(path):
    """The path that a Windows shortcut (.lnk) points to, or None."""
    if os.path.getsize(path) > _MAX_SHORTCUT:
        return None
    with open(path, "rb") as f:
        data = f.read()
    size, = struct.unpack_from("<I", data)
    flags, = struct.unpack_from("<I", data, 0x14)
    if size != 0x4C or not flags & 2:  # HasLinkInfo
        return None
    at = size + (2 + struct.unpack_from("<H", data, size)[0] if flags & 1 else 0)
    header, info, _volume, base, _network, rest = struct.unpack_from("<6I", data, at + 4)
    if not info & 1:  # VolumeIDAndLocalBasePath: a file on this computer
        return None
    if header >= 0x24:
        parts = [data[at + x:].decode("utf-16-le", "ignore").split("\0")[0]
                 for x in struct.unpack_from("<2I", data, at + 28)]
    else:
        parts = [data[at + x:].split(b"\0")[0].decode("mbcs", "replace") for x in (base, rest)]
    return "".join(parts) or None


def _address_target(path):
    """The folder of the game that an Internet shortcut (.url) starts: Steam's have the game's number, the other
    stores' have the game's program as their icon."""
    from . import steam
    if os.path.getsize(path) > _MAX_SHORTCUT:
        return None
    with open(path, "rb") as f:
        data = f.read()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:  # (written with the characters of this Windows)
        text = data.decode("mbcs", "replace")
    number = re.search(r"(?im)^URL=steam://(?:rungameid|run|launch)/(\d+)", text)
    if number:
        return next((g["folder"] for g in steam.installed_games() or () if g["appid"] == number.group(1)), None)
    icon = re.search(r"(?im)^IconFile=(.+\.exe)\s*$", text)
    return icon and icon.group(1)


def _too_general(folder):
    """True for the folders that hold everything (the Desktop, the downloads, a whole disk), not one game."""
    return os.path.dirname(folder) == folder or os.path.basename(folder).lower() in ("desktop", "downloads")


def game_folder(path):
    """The game's folder for a dropped path: a folder is itself; a program, and the shortcut to one, is the folder it
    is in; for Unreal, the one of the game (<Game>/<Project>/Binaries/Win64/x.exe, <Game>/Binaries/Win32/x.exe with the
    old ones). None for anything else."""
    try:
        extension = os.path.splitext(path)[1].lower()
        if not os.path.isdir(path) and extension in (".lnk", ".url"):
            path = (_shortcut_target if extension == ".lnk" else _address_target)(path)
        if not path:
            return None
        path = os.path.normpath(path)
        if os.path.isdir(path):
            return path
        if not path.lower().endswith(".exe") or not os.path.isfile(path):
            return None
    except (OSError, ValueError, struct.error):
        return None
    folder = os.path.dirname(path)
    inside = re.match(r"(?i)(.+)\\Binaries\\Win(?:64|32|GDK)$", folder)
    if inside:
        folder = inside.group(1)
        if os.path.isdir(os.path.join(folder, "Content")):  # a project, inside the game
            folder = os.path.dirname(folder)
    return None if _too_general(folder) else folder


def _has_program(folder):
    return any(n.lower().endswith(".exe") for n in os.listdir(folder))


def game_folders(paths):
    """The folders of the games dropped together: only if each path is a folder or a shortcut, and they are not the
    content of one game (its folders, next to its program; the folders of more games have a program each, also where
    there is an installer next to them). Empty otherwise."""
    if len(paths) < 2 or not all(os.path.isdir(p) or p.lower().endswith((".lnk", ".url")) for p in paths):
        return []
    try:
        folders = [os.path.normpath(p) for p in paths if os.path.isdir(p)]
        if not all(map(_has_program, folders)) and any(
                not _too_general(d) and _has_program(d) for d in set(map(os.path.dirname, folders))):
            return []
    except OSError:
        return []
    found = [f for f in map(game_folder, paths) if f and not _too_general(f)]
    return list({os.path.normcase(f): f for f in found}.values())
