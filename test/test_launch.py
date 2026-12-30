"""The "Start the game" button at the end of a translation (launch.py, outcome.window): when it is there, what it opens.

Usage: python -I test/test_launch.py <empty_temp_folder>
Only fake games created here: nothing is started.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import test_unity  # noqa: E402
from patchsmith import launch, outcome, steam  # noqa: E402

CHECKS = []


def check(name, condition):
    CHECKS.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def folder_with(base, name, *files):
    folder = os.path.join(base, name)
    os.makedirs(folder)
    for f in files:
        open(os.path.join(folder, f), "wb").write(b"MZ")
    return folder


def test_way(base):
    steam.game_installed = lambda *_a, **_k: None

    def name(*files):
        way = launch.way(folder_with(base, "game " + " ".join(files), *files))
        return way and os.path.basename(way)
    check("one executable: that one", name("Boats.exe", "readme.txt") == "Boats.exe")
    check("not the uninstaller, the crash reporter or the redistributables",
          name("Boats.exe", "unins000.exe", "UnityCrashHandler64.exe", "vc_redist.x64.exe") == "Boats.exe")
    check("Game.exe (RPG Maker) is the game", name("Game.exe", "notification_helper.exe") == "Game.exe")
    check("Ren'Py: not the executable for old PCs", name("Boats.exe", "Boats-32.exe") == "Boats.exe")
    check("two executables: not known, no button", name("Boats.exe", "Islands.exe") is None)
    check("no executable, only a launcher, no folder: no button",
          name("index.html") is None and name("Launcher.exe") is None
          and launch.way(os.path.join(base, "missing")) is None and launch.way(None) is None)
    check("never an uninstaller, a settings program or an editor",
          [name(*f) for f in (("uninst.exe",), ("Uninstal.exe",), ("Settings.exe",), ("Boats Config.exe",),
                              ("Launcher.exe", "uninst.exe"), ("Launcher.exe", "Config.exe"))] == [None] * 6)
    check("with a launcher it is not known what starts the game", name("Boats Launcher.exe", "Boats.exe") is None)
    check("the settings program next to the game: the game",
          name("Boats.exe", "Config.exe", "Editor.exe") == "Boats.exe")
    unity = os.path.join(base, "outer", "inner")
    test_unity.create_game(unity)
    open(os.path.join(unity, "Tool.exe"), "wb").write(b"MZ")
    check("Unity: the executable with its _Data folder, also from the folder above",
          launch.way(os.path.dirname(unity)) == os.path.join(unity, "Game.exe") == launch.way(unity))
    steam.game_installed = lambda *_a, **_k: {"appid": "480"}
    check("installed by Steam: Steam starts it", launch.way(unity) == "steam://rungameid/480")
    steam.game_installed = lambda *_a, **_k: {"appid": "480/../x"}
    check("a strange Steam number is not used", launch.way(unity) == os.path.join(unity, "Game.exe"))

    def broken(*_a, **_k):
        raise steam.SteamError("damaged")
    steam.game_installed = broken
    check("Steam's data can't be read: the executable", launch.way(unity) == os.path.join(unity, "Game.exe"))


def test_start(base):
    opened, real = [], getattr(os, "startfile", None)
    os.startfile = lambda path, **options: opened.append((path, options))
    try:
        launch.start("steam://rungameid/480")
        launch.start(os.path.join(base, "Boats.exe"))
    finally:
        if real:
            os.startfile = real
        else:
            del os.startfile
    check("the executable starts from its own folder", opened == [
        ("steam://rungameid/480", {}), (os.path.join(base, "Boats.exe"), {"cwd": base})])


def test_button():
    def buttons(code="OK", operation="translate", written=True, can_start=True, **fields):
        e = outcome.Outcome(code, "", written=written, **fields)
        return [a for _, a in outcome.window(e, operation, can_start=can_start)["buttons"]]
    check("after Analyze and translate and Reapply: the button after OK",
          buttons()[:2] == [None, "start_game"] == buttons(operation="reapply")[:2] == buttons("PARTIAL")[:2])
    check("with texts left to fix it is there with the others",
          buttons("PARTIAL", remaining=1, remaining_examples=["Quit"]) == [None, "start_game", "show_remaining", "fix"])
    others = [buttons(can_start=False), buttons(written=False), buttons("GAME_OPEN"), buttons("ERROR"),
              buttons("OFFICIAL", written=False), buttons(operation="restore"), buttons(operation="check"),
              buttons("TRANSLATOR_BLOCKED")]
    check("not if it isn't known how, nothing was written, the game is open, after a restore...",
          not any("start_game" in b for b in others))


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    test_way(base)
    test_start(base)
    test_button()
    done = sum(1 for _, ok in CHECKS if ok)
    print("\nRESULT: %d/%d checks passed" % (done, len(CHECKS)))
    return 0 if done == len(CHECKS) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
