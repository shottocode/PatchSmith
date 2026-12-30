"""Tests of the folder dropped on the window (patchsmith/drop.py).

Usage: python -I test/test_drop.py <empty_temp_folder>
- the shortcuts: .lnk files written by Windows itself, .url of Steam (with a fake list of installed games) and of the
  other stores; what is not a game (a document, the Desktop, a whole disk) is refused;
- the drop: Windows' own data object for real files, given to the object that Windows has for the PatchSmith window
  (the one it would call with a real mouse): the folder goes in the field; not while PatchSmith is working, with a
  dialog open, or with something that is not a file.
It does not move the mouse. Writes only in the temporary folder (PatchSmith's data included); no network.
"""
import ctypes
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ["PATCHSMITH_UPDATES"] = "0"  # no network: the window does not ask for a newer version

import tkinter as tk  # noqa: E402

from patchsmith import drop, gui, steam, theme  # noqa: E402

OUTCOMES = []
P, INT, LONG = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int64


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def _id(number):
    """Windows' identifier 0000xxxx-0000-0000-C000-000000000046."""
    return ctypes.create_string_buffer(number.to_bytes(4, "little") + b"\0\0\0\0\xc0\0\0\0\0\0\0F", 16)


def write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


def shortcuts(pairs):
    """Shortcuts made by Windows (IShellLinkW, IPersistFile): [(path of the .lnk, what it points to)]."""
    ole = ctypes.WinDLL("ole32")
    ole.OleInitialize(None)
    for path, target in pairs:
        link, file = P(), P()
        made = ole.CoCreateInstance(_id(0x21401), None, 1, _id(0x214F9), ctypes.byref(link))
        assert made == 0, "CoCreateInstance: %#x" % (made & 0xFFFFFFFF)
        assert drop._method(link.value, 20, ctypes.c_wchar_p)(link.value, target) == 0  # SetPath
        assert drop._method(link.value, 0, P, P)(link.value, _id(0x10B), ctypes.byref(file)) == 0
        assert drop._method(file.value, 6, ctypes.c_wchar_p, ctypes.c_int)(file.value, path, 1) == 0  # Save
        drop._method(file.value, 2)(file.value)
        drop._method(link.value, 2)(link.value)


def trial_folders(base):
    game = os.path.join(base, "games", "Caff\u00e8 \u6708")
    exe = write(os.path.join(game, "Game.exe"))
    inner = write(os.path.join(game, "Project", "Binaries", "Win64", "Project-Win64-Shipping.exe"))
    os.makedirs(os.path.join(game, "Project", "Content"))
    old = os.path.join(base, "games", "Old Unreal")
    old_exe = write(os.path.join(old, "Binaries", "Win32", "Old.exe"))
    links = os.path.join(base, "links")
    os.makedirs(links)
    to_exe, to_folder, to_text, gone = (os.path.join(links, n + ".lnk") for n in ("exe", "folder", "text", "gone"))
    text = write(os.path.join(game, "readme.txt"))
    shortcuts([(to_exe, exe), (to_folder, game), (to_text, text), (gone, os.path.join(base, "nowhere", "a.exe"))])
    for name, path, expected in (
            ("a folder", game, game), ("its program", exe, game), ("Unreal's inner program", inner, game),
            ("the program of an old Unreal, without a project", old_exe, old),
            ("a shortcut to the program", to_exe, game), ("a shortcut to the folder", to_folder, game),
            ("a document", text, None), ("a shortcut to a document", to_text, None),
            ("a shortcut to nothing", gone, None), ("a path that does not exist", os.path.join(base, "no.exe"), None),
            ("a damaged shortcut", write(os.path.join(links, "bad.lnk"), b"L\0\0\0" + b"\xff" * 90), None),
            ("an empty shortcut", write(os.path.join(links, "empty.lnk"), b""), None),
            ("a program on the Desktop", write(os.path.join(base, "Desktop", "setup.exe")), None),
            ("a program among the downloads", write(os.path.join(base, "Downloads", "setup.exe")), None)):
        found = drop.game_folder(path)
        check("%s: %s" % (name, "its game's folder" if expected else "refused"), found == expected)
    real = steam.installed_games
    steam.installed_games = lambda: [{"appid": "77", "name": "Other", "folder": base},
                                     {"appid": "770", "name": "Game", "folder": game}]
    try:
        def address(name, text_):
            return drop.game_folder(write(os.path.join(links, name + ".url"), text_.encode("utf-8")))
        check("Steam's shortcut: the game with that number",
              address("steam", "[InternetShortcut]\r\nURL=steam://rungameid/770\r\nIconFile=C:\\x\\y.ico\r\n") == game)
        check("Steam's shortcut to a game that is not installed: refused",
              address("other", "[InternetShortcut]\r\nURL=steam://rungameid/7\r\n") is None)
        check("the shortcut of another store: from the program of its icon", address(
            "epic", "[InternetShortcut]\r\nIconIndex=0\r\nURL=com.epicgames.launcher://apps/a?action=launch\r\n"
                    "IconFile=%s\r\n" % exe) == game)
        accented = os.path.join(base, "games", "Caff\u00e8")
        check("a shortcut written with the characters of Windows", os.path.isfile(write(
            os.path.join(accented, "Game.exe"))) and drop.game_folder(write(os.path.join(links, "ansi.url"), (
                "[InternetShortcut]\r\nURL=x://y\r\nIconFile=%s\\Game.exe\r\n" % accented).encode("mbcs"))) == accented)
        check("a web page: refused", address("web", "[InternetShortcut]\r\nURL=https://example.com/\r\n") is None)
    finally:
        steam.installed_games = real
    return game


def data_object(path):
    """Windows' data object for a real file or folder: the one Explorer gives when it is dragged."""
    shell = ctypes.WinDLL("shell32")
    shell.ILCreateFromPathW.argtypes, shell.ILCreateFromPathW.restype = [ctypes.c_wchar_p], P
    shell.SHBindToParent.argtypes = [P] * 4
    parent, item, made = P(), P(), P()
    result = shell.SHBindToParent(shell.ILCreateFromPathW(path), _id(0x214E6), ctypes.byref(parent), ctypes.byref(item))
    assert result == 0, "SHBindToParent: %#x" % (result & 0xFFFFFFFF)
    result = drop._method(parent.value, 10, P, ctypes.c_uint, P, P, P, P)(  # GetUIObjectOf
        parent.value, None, 1, ctypes.byref(item), _id(0x10E), None, ctypes.byref(made))
    assert result == 0 and made.value, "GetUIObjectOf: %#x" % (result & 0xFFFFFFFF)
    return made.value


def registered(root):
    """The object that Windows keeps for the window: what it calls when something is dragged over it."""
    user = ctypes.WinDLL("user32")
    user.GetPropW.argtypes, user.GetPropW.restype = [P, ctypes.c_wchar_p], P
    return user.GetPropW(root.winfo_id(), "OleDropTargetInterface")


def drag(target, data, allowed=7):
    """What Windows does during a drag that ends on the window. Returns the effects: entering, moving, dropping."""
    effects = []
    for index, first in ((3, [data]), (4, []), (6, [data])):
        effect = INT(allowed)
        types = [P] * len(first) + [INT, LONG, P]
        drop._method(target, index, *types)(target, *first, 1, 0, ctypes.byref(effect))
        effects.append(effect.value)
    return effects


def pump(root, seconds=0.35):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.01)


def trial_window(base, game):
    warned = []
    theme.warn = lambda _r, _c, title, text: warned.append(title)
    root = tk.Tk()
    app = gui.App(root)
    pump(root)
    target = registered(root)
    check("Windows has the window's drop target", app._drop and app._drop.registered and target)
    answer = P()
    for index, expected in ((drop._IDROPTARGET, 0), (b"\1" * 16, drop._E_NOINTERFACE)):
        result = drop._method(target, 0, P, P)(target, ctypes.create_string_buffer(index, 16), ctypes.byref(answer))
        check("the object says which interfaces it has (%d)" % expected,
              result == expected and bool(answer.value) == (expected == 0))

    app.folder.set("")
    effects = drag(target, data_object(game))
    check("a folder over the window: accepted, and never moved (%s)" % effects, effects == [4, 4, 4])
    pump(root)
    check("a folder dropped: it goes in the field", app.folder.get() == game and not warned)
    check("dropped from a program that only copies: accepted as a copy", drag(target, data_object(game), 1) == [1] * 3)
    check("... or that only moves: refused", drag(target, data_object(game), 2) == [0] * 3)
    pump(root)

    app.folder.set("")
    drag(target, data_object(os.path.join(game, "readme.txt")))
    pump(root)
    check("a document dropped: the usual message, no folder", warned == ["Missing folder"] and not app.folder.get())

    app._busy = lambda: True
    check("while PatchSmith works: refused", drag(target, data_object(game)) == [0] * 3)
    del app._busy
    dialog = tk.Toplevel(root)
    pump(root, 0.1)
    dialog.grab_set()
    drag(target, data_object(game))
    pump(root)
    check("with a dialog open: the folder does not change", not app.folder.get() and len(warned) == 1)
    dialog.destroy()

    root.clipboard_clear()
    root.clipboard_append("only text")
    root.update()
    data = P()
    ctypes.WinDLL("ole32").OleGetClipboard(ctypes.byref(data))
    check("something that is not a file: refused", data.value and drag(target, data.value) == [0] * 3)
    pump(root)
    drop._method(target, 5)(target)  # DragLeave
    app._close()
    check("window closed: Windows no longer calls it", not app._drop.registered)


def main(base):
    os.makedirs(base, exist_ok=True)
    os.environ["PATCHSMITH_DATA"] = os.path.join(base, "data")
    trial_window(base, trial_folders(base))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\n%d checks, %d errors" % (len(OUTCOMES), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(os.path.abspath(sys.argv[1])))
