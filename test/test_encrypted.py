"""Games whose texts PatchSmith cannot reach: encrypted files (GemShell), web games packed in one archive (app.asar,
package.nw, NW.js executable), TyranoScript stories (.ks), games made for a console; and Steam emulator folders. It
says so, does not touch them and never calls them translated, even with other readable files next to the texts.

Usage: python -I test/test_encrypted.py <test_folder_that_does_not_exist>
"""
import hashlib
import io
import json
import os
import struct
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import (auto as automatic, outcome as outcomes, project, detection,  # noqa: E402
                        scan)
import fake_web_game  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def fingerprints(folder):
    output = {}
    for root, _, files in os.walk(folder):
        for n in files:
            p = os.path.join(root, n)
            with open(p, "rb") as f:
                output[os.path.relpath(p, folder)] = hashlib.sha256(f.read()).hexdigest()
    return output


def asar(files):
    """Electron archive: the tree of the files as JSON after four sizes, then the files one after the other."""
    tree, blob = {"files": {}}, b""
    for name, data in files.items():
        *folders, last = name.split("/")
        node = tree
        for x in folders:
            node = node["files"].setdefault(x, {"files": {}})
        node["files"][last] = {"size": len(data), "offset": str(len(blob))}
        blob += data
    head = json.dumps(tree).encode()
    pad = -len(head) % 4
    return struct.pack("<IIII", 4, len(head) + pad + 8, len(head) + pad + 4, len(head)) + head + bytes(pad) + blob


def zipped(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


def inside(folder, files):
    return {folder + "/" + name: data for name, data in files.items()}


ELECTRON = {"chrome_100_percent.pak": b"pak", "v8_context_snapshot.bin": b"v8", "Game.exe": b"MZ" + bytes(200)}
NWJS = {"nw.dll": b"MZ", "nw_100_percent.pak": b"pak", "Game.exe": b"MZ" + bytes(200)}
TEXTS = json.dumps(fake_web_game.TEXTS).encode()
WEB = {"package.json": b'{"name": "lantern", "main": "main.js"}', "main.js": b"const {app} = require('electron')",
       "index.html": fake_web_game.PAGE.encode(), "game.js": fake_web_game.CODE.encode(), "data/texts.json": TEXTS}
# TyranoScript: the engine is in tyrano/, the story in data/scenario/*.ks
TYRANO = {"package.json": WEB["package.json"], "main.js": WEB["main.js"], "tyrano/libs.js": b"/* libraries */",
          "index.html": b'<!DOCTYPE html><html><head><title>Loading TyranoScript</title><script src="./tyrano/lang.js">'
                        b'</script><script src="./tyrano/tyrano.js"></script></head><body></body></html>',
          "tyrano/lang.js": b'tyrano_lang = {word: {go_title: "Do you want to return to the title screen?"}}',
          "tyrano/tyrano.js": b"(function () {})()", "data/system/Config.tjs": b";System.title=The lantern\n",
          "data/scenario/first.ks": b"*start\n[cm]\n#Keeper\nWelcome back, keeper.[l][r]\nThe lanterns fade.[p]\n"}
# the same sentences in a file that is not the game: the launcher next to it
LAUNCHER = {"launcher/tips.json": TEXTS}


def fuses(count):
    """What Electron's executable contains from version 12: 6 switches from version 15, fewer before."""
    return b"MZ" + bytes(64) + b"dL7pKGdnNz796PbbjQWNKmHXBZaB9tsX" + bytes([1, count]) + b"101100"[:count] + bytes(64)


def translate(folder, files, **options):
    """Creates the fake game and translates it: (outcome, text of the final window, files of the game changed)."""
    if files:
        for name, data in files.items():
            write(os.path.join(folder, *name.split("/")), data)
    before = fingerprints(folder)
    _, _, d = automatic.analyze_and_translate(folder, "auto", "it", "fake", lambda _m: None, **options)
    after = fingerprints(folder)
    e = d["outcome"]
    window = outcomes.window(e, "translate")
    return e, window["title"] + "\n" + window["text"], {n for n in before if after.get(n) != before[n]}


def test_packed(base):
    def refused(name, files, archive, other_files):
        e, window, changed = translate(os.path.join(base, name, "Game " + name), files)
        expected = "the game's files are packed in one archive (%s), which PatchSmith cannot open yet." % archive
        if e.code != "NOT_SUPPORTED" or expected not in window or changed or e.written \
                or ("experimental" in e.actions) != other_files:
            print("     ", name, e.code, e.actions, changed, window)
            return False
        return True

    check("packed web games: not supported with the name of the archive in the final window, nothing touched "
          "(app.asar, package.nw, NW.js executable with the game appended)",
          refused("asar", {**ELECTRON, "resources/app.asar": asar(WEB)}, "app.asar", False)
          and refused("nw", {**NWJS, "package.nw": zipped(WEB)}, "package.nw", False)
          and refused("nw-exe", {**NWJS, "Game.exe": b"MZ" + bytes(200) + zipped(WEB)}, "Game.exe", False))
    check("...also with a launcher or a manual next to it: the launcher only on request, never 'translated'",
          refused("asar-launcher", {**ELECTRON, **LAUNCHER, "resources/app.asar": asar(WEB)}, "app.asar", True)
          and refused("asar-manual", {**ELECTRON, "manual/index.html": WEB["index.html"],
                                      "resources/app.asar": asar(WEB)}, "app.asar", False)
          and refused("nw-launcher", {**NWJS, **LAUNCHER, "package.nw": zipped(WEB)}, "package.nw", True)
          and refused("nw-exe-launcher", {**NWJS, **LAUNCHER, "Game.exe": b"MZ" + bytes(200) + zipped(WEB)},
                      "Game.exe", True))
    check("...and with an archive that cannot be read", refused(
        "asar-broken", {**ELECTRON, **LAUNCHER, "resources/app.asar": os.urandom(4096)}, "app.asar", True))
    check("Electron 15 and later start app.asar even with the resources/app folder: packed", refused(
        "asar-and-app", {**ELECTRON, **inside("resources/app", WEB), "Game.exe": fuses(6),
                         "resources/app.asar": asar(WEB)}, "app.asar", True))

    games = {
        "loose": {**ELECTRON, **inside("resources/app", WEB)},
        "nw-loose": {**NWJS, **WEB},
        "nw-loose-first": {**NWJS, **WEB, "package.nw": zipped(WEB)},  # NW.js looks for package.json first
        "old-electron": {**ELECTRON, **inside("resources/app", WEB), "Game.exe": fuses(2),  # app before app.asar
                         "resources/app.asar": asar(WEB)},
        # the archive has only the program that opens the window, the pages and the texts are outside it
        "asar-shell": {**ELECTRON, **inside("resources/www", {n: WEB[n] for n in WEB if n != "main.js"}),
                       "resources/app.asar": asar({n: WEB[n] for n in ("package.json", "main.js")})},
    }
    wrong = []
    for name, files in games.items():
        e, window, changed = translate(os.path.join(base, name, "Game " + name), files)
        if e.code != "OK" or "Translation installed" not in window or not any("texts.json" in n for n in changed):
            wrong.append((name, e.code, e.reason, changed))
    check("web games with readable files translated as before, also next to an archive that is not used or holds no "
          "page (%s)" % wrong, not wrong)

    other = os.path.join(base, "unity-tool", "Game")
    for name, data in {"Game.exe": b"MZ", "UnityPlayer.dll": b"MZ", "Game_Data/Managed/Assembly-CSharp.dll": b"MZ",
                       "Game_Data/globalgamemanagers": bytes(64), "tools/editor/resources/app.asar": asar(WEB)}.items():
        write(os.path.join(other, *name.split("/")), data)
    d = detection.detect(other)
    check("archive of a tool next to a Unity game: not a packed game",
          d["packed"] is None and detection.ADVICE["Unity"] in d["advice"])


def test_experimental(base):
    """The files next to an archive translated on request: partial, and it is said what stays in the original."""
    folder = os.path.join(base, "asar-launcher", "Game asar-launcher")
    e, window, changed = translate(folder, None, force=True)
    check("launcher of a packed game translated on request: partial, with what stays in the original",
          e.code == "PARTIAL" and e.written and changed == {os.path.join("launcher", "tips.json")}
          and "app.asar" in e.reason and "stay in the original language" in window
          and "partially" in window and "The game texts are translated" not in window)
    d = {}
    automatic.reapply(folder, lambda _m: None, test=True, outcome=d)
    e = d["outcome"]
    check("...'Reapply' says the same", e.code == "PARTIAL" and "app.asar" in e.reason
          and "The game texts are translated" not in outcomes.window(e, "reapply")["text"])
    e, window, changed = translate(folder, None)
    check("...and 'Analyze and translate' without the request proposes 'Restore originals'",
          e.code == "NOT_SUPPORTED" and "restore" in e.actions and not changed)
    automatic.restore(folder, lambda _m: None)


def test_tyrano(base):
    wrong = []
    for name, files in {"electron": {**ELECTRON, **inside("resources/app", TYRANO)}, "nw": {**NWJS, **TYRANO},
                        "page": TYRANO}.items():
        e, window, changed = translate(os.path.join(base, "tyrano-" + name, "Game " + name), files)
        if e.code != "NOT_SUPPORTED" or "(.ks)" not in window or changed or e.written or "experimental" in e.actions:
            wrong.append((name, e.code, e.reason, changed))
    check("TyranoScript (Electron, NW.js, web page): not supported because the story is in .ks files, nothing touched "
          "(%s)" % wrong, not wrong)
    e, window, changed = translate(os.path.join(base, "tyrano-asar", "Game"),
                                   {**ELECTRON, "resources/app.asar": asar(TYRANO)})
    check("TyranoScript packed in app.asar: not supported because of the archive",
          e.code == "NOT_SUPPORTED" and "(app.asar)" in window and not changed)
    folder = os.path.join(base, "tyrano-extra", "Game")
    files = {**ELECTRON, **inside("resources/app", TYRANO), "resources/app/data/others/items.json": TEXTS}
    e, window, changed = translate(folder, files)
    check("TyranoScript with a JSON file of texts: the file only on request",
          e.code == "NOT_SUPPORTED" and "experimental" in e.actions and not changed)
    e, window, changed = translate(folder, None, force=True)
    check("...and then partial: the story stays in the original", e.code == "PARTIAL" and e.written
          and "the story stays in the original language" in window and not any(n.endswith(".ks") for n in changed))
    lines = []
    detection.print_summary(detection.detect(folder), lines.append)
    check("TyranoScript: the 'detect' command does not call it supported",
          any(".ks" in r for r in lines) and not any("Supported now" in r for r in lines))


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    achievements = json.dumps([{"name": "a1", "displayName": "Defeat the dragon",
                             "description": "Beat the first dragon of the game"}]).encode()

    # Electron game with files encrypted by GemShell (like "Now That's a Big Dragon")
    game = os.path.join(base, "Dragon", "game")
    for name, data in {"chrome_100_percent.pak": b"pak", "v8_context_snapshot.bin": b"v8", "dragon.exe": b"MZ",
                       "resources/app/main.js": b"require('./gemshell-native.node')",
                       "resources/app/package.json": b'{"main": "main.js"}',
                       "resources/app/gemshell-assets": b"GS02\x16\x00drago" + os.urandom(64),
                       "steam_settings/achievements.json": achievements}.items():
        write(os.path.join(game, *name.split("/")), data)
    outcome = detection.detect(game)
    check("Electron recognized even without LICENSE.electron.txt; GemShell as an encrypted archive",
              outcome["main_engine"] == "Electron" and detection.encrypted_container(outcome) == "GemShell")
    before = fingerprints(game)
    lines = []
    path, outcome = automatic.prepare(game, "auto", "it", "fake", lines.append)
    e = outcome.get("outcome")
    check("encrypted files: not supported, explained (no experimental translation), no profile",
              path is None and e is not None and e.code == "NOT_SUPPORTED" and "encrypted" in e.reason
              and "experimental" not in (e.actions or []))
    check("encrypted files: no game file changed (not even the Steam emulator's)",
              fingerprints(game) == before)

    # ordinary web game with a Steam emulator folder next to it: only the game is translated
    web = os.path.join(base, "Web")
    write(os.path.join(web, "data", "texts.json"), json.dumps({"title": "Start the adventure now",
                                                                "quit": "Quit to the main menu"}).encode())
    write(os.path.join(web, "steam_settings", "achievements.json"), achievements)
    candidates, others = scan.scan_folder(web, lambda _m: None)
    paths = [c["path"] for c in candidates] + [a if isinstance(a, str) else a.get("path", "") for a in others]
    check("Steam emulator folder (steam_settings) never scanned",
              not any("steam_settings" in p for p in paths) and any("texts.json" in p for p in paths))

    # Xbox game run on the PC by a port (like the Oogie's Revenge package): the port's readable files are not the game's
    xbox = os.path.join(base, "Xbox port")
    for name, data in {"Port/port.exe": b"MZ", "Port/SDL2.dll": b"MZ", "Port/game/default.xbe": b"XBEH" + bytes(60),
                       "Port/game/data/msg_00.lz": os.urandom(64),
                       "Port/game/XACT_data/BGM.xwb": b"WBND" + bytes(28),
                       "Port/config.json": json.dumps({"title": "Choose the controller layout you prefer",
                                                       "help": "Press any key to open the settings menu"}).encode()
                       }.items():
        write(os.path.join(xbox, *name.split("/")), data)
    outcome = detection.detect(xbox)
    lines = []
    detection.print_summary(outcome, lines.append)
    check("console: the Xbox executable (.xbe) makes it an Xbox game, said in the detection summary",
              detection.console(outcome) == "Xbox" and any("made for a console: Xbox" in r for r in lines))
    before = fingerprints(xbox)
    lines = []
    path, outcome = automatic.prepare(xbox, "auto", "it", "fake", lines.append)
    e = outcome.get("outcome")
    check("console: not supported with the reason (Xbox, emulator or port), no experimental translation, no profile, "
          "no text search", path is None and e is not None and e.code == "NOT_SUPPORTED" and "Xbox" in e.reason
          and "emulator" in e.reason and "experimental" not in (e.actions or [])
          and not any("Searching for texts" in r for r in lines))
    check("console: no file changed", fingerprints(xbox) == before)

    ps2 = os.path.join(base, "PS2")
    for name in ("SYSTEM.CNF", "SLES_531.92", "DATA/MSG.BIN"):
        write(os.path.join(ps2, *name.split("/")), b"BOOT2 = cdrom0:\\SLES_531.92;1\r\n")
    check("console: SYSTEM.CNF and the disc's serial (SLES_531.92) make it a PlayStation game",
              detection.console(detection.detect(ps2)) == "PlayStation or PlayStation 2")

    # a PC game with console games inside (a collection made with Unity): translated as a PC game
    collection = os.path.join(base, "Collection")
    for name, data in {"Collection.exe": b"MZ", "UnityPlayer.dll": b"MZ",
                       "Collection_Data/Managed/Assembly-CSharp.dll": b"MZ",
                       "Collection_Data/StreamingAssets/roms/game1.sfc": bytes(64)}.items():
        write(os.path.join(collection, *name.split("/")), data)
    outcome = detection.detect(collection)
    check("console: a Unity game with ROMs inside stays a Unity game",
              outcome["main_engine"] == "Unity" and detection.console(outcome) is None
              and any(r["section"] == "Console" for r in outcome["results"]))

    test_packed(base)
    test_experimental(base)
    test_tyrano(base)

    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
