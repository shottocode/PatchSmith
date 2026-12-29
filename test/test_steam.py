"""Steam's files (steam.py): the cache of the games' information in both its layouts, and the list of installed games.

Usage: python -I test/test_steam.py <empty_temp_folder>
Everything is built here, in the temporary folder: a fake Steam with invented games, never the real one. Covers:
- the cache in one file (appcache/appinfo.vdf) and in 256 files (appcache/appinfo/appinfo_00.vdf ... appinfo_ff.vdf):
  official languages, only the requested game's file read, read again only when it changes, both layouts together;
- a cache damaged, or that Steam is writing while it is read; nothing is ever written in Steam's folder;
- the line in the log on disk when the languages are not known;
- a game outside Steam recognized from its executables with the 256 files;
- the list of the installed games, without Steam's tools and without what is not completely installed.
"""
import hashlib
import json
import os
import struct
import sys
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import official_language, steam  # noqa: E402
from patchsmith.text import DETAIL  # noqa: E402
from test_official_language import appinfo  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


# --- a fake Steam -------------------------------------------------------------------------------------------

def shard_number(appid):
    """Written on its own (not taken from steam.py): the end of MurmurHash3, lowest byte."""
    h = appid
    for shift, factor in ((16, 0x85EBCA6B), (13, 0xC2B2AE35)):
        h = ((h ^ (h >> shift)) * factor) % 2 ** 32
    return (h ^ (h >> 16)) & 255


def _key_values(tree, keys):
    out = bytearray()
    for name, v in tree.items():
        if name not in keys:
            keys.append(name)
        key = struct.pack("<i", keys.index(name))
        if isinstance(v, dict):
            out += b"\x00" + key + _key_values(v, keys) + b"\x08"
        elif isinstance(v, int):
            out += b"\x02" + key + struct.pack("<i", v)
        else:
            out += b"\x01" + key + str(v).encode() + b"\x00"
    return bytes(out)


def shard(number, apps):
    """One of the 256 files. apps: {appid: tree of dictionaries}; without games only the header remains."""
    keys, index, body = [], b"", b""
    for appid, tree in apps.items():
        data = _key_values({"appinfo": tree}, keys) + b"\x08"
        data = hashlib.sha1(data).digest() + data
        # the summary: change number, date, token, no information yet, SHA-1 of the text, type, parent, exfgls,
        # additional content (as many appids as the game has), three release states, inverse, countries
        extra = tree.get("extended", {}).get("additionalcontentforapps", {})
        summary = struct.pack("<IIQB20sIIBI", 1, 1700000000, 0, 0, b"\x11" * 20, 1, 0, 0, len(extra))
        summary += b"".join(struct.pack("<I", int(x)) for x in extra) + struct.pack("<iiiB", 4, 0, 0, 0) + b"IT DE\x00"
        index += struct.pack("<IIII", appid, len(body), len(data), len(summary)) + summary
        body += data
    table = b"".join(k.encode() + b"\x00" for k in keys)
    head = struct.pack("<10I", 0x0756442A, 1, number, 256, len(apps), len(index), len(keys), len(table), len(body),
                       zlib.crc32(index + table))
    return head + struct.pack("<I", zlib.crc32(head)) + index + table + body


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def shard_path(root, appid):
    return os.path.join(root, "appcache", "appinfo", "appinfo_%02x.vdf" % shard_number(appid))


def write_shards(root, apps):
    for number in range(256):
        write(os.path.join(root, "appcache", "appinfo", "appinfo_%02x.vdf" % number),
              shard(number, {a: t for a, t in apps.items() if shard_number(a) == number}))


def manifest(library, appid, name, folder, flags=4, create=True):
    steamapps = os.path.join(library, "steamapps")
    write(os.path.join(steamapps, "appmanifest_%d.acf" % appid), (
        '"AppState"\n{\n\t"appid"\t\t"%d"\n%s%s\t"installdir"\t\t"%s"\n\t"UserConfig"\n\t{\n'
        '\t\t"language"\t\t"english"\n\t}\n}\n' % (
            appid, '\t"name"\t\t"%s"\n' % name if name else "",
            '\t"StateFlags"\t\t"%s"\n' % flags if flags is not None else "", folder)).encode("utf-8"))
    path = os.path.join(steamapps, "common", folder)
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def libraries_file(root, *libraries):
    write(os.path.join(root, "steamapps", "libraryfolders.vdf"), ('"libraryfolders"\n{\n%s}\n' % "".join(
        '\t"%d"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n' % (i, p.replace("\\", "\\\\"))
        for i, p in enumerate((root,) + libraries))).encode("utf-8"))


def game(name, languages=("english",), executable=None, kind="Game", **more):
    tree = {"appid": 1, "common": {"name": name, "type": kind,
                                   "supported_languages": {x: {"supported": "true"} for x in languages}}}
    if executable:
        tree["config"] = {"launch": {"0": {"executable": executable}}, "installdir": name}
    tree.update(more)
    return tree


def fingerprints(root):
    output = {}
    for folder, _, files in os.walk(root):
        for f in files:
            p = os.path.join(folder, f)
            with open(p, "rb") as stream:
                output[p] = (os.stat(p).st_mtime_ns, hashlib.sha1(stream.read()).hexdigest())
    return output


class Opened:
    """The names of the files that steam.py opens; before: function called before each one (e.g. an error)."""

    def __init__(self, before=None):
        self.names, self.before = [], before

    def __enter__(self):
        def spy(path, *a, **k):
            self.names.append(os.path.basename(path))
            if self.before:
                self.before(path, len(self.names))
            return open(path, *a, **k)
        steam.open = spy
        return self

    def __exit__(self, *_):
        del steam.open


def error_of(func):
    try:
        func()
    except steam.SteamError as e:
        return e
    return None


# --- the cache ----------------------------------------------------------------------------------------------

LANTERN, HARBOR, FERRY = 648801, 90210, 777000  # appids of invented games


def test_new_layout(base):
    root = os.path.join(base, "New Steam")
    many = {str(5000 + i): 1 for i in range(40)}  # (its record in the index is longer than the others)
    apps = {LANTERN: game("Lantern Keeper", ("english", "italian"), depots={"baselanguages": "english,italian"}),
            HARBOR: game("Azure Harbor", extended={"additionalcontentforapps": many}),
            FERRY: game("Ghost Ferry", ())}
    # other games in the same file as the first one, before and after it
    near = [a for a in range(1000, 9000) if shard_number(a) == shard_number(LANTERN)][:2]
    apps = dict([(near[0], game("First Neighbor", extended={"additionalcontentforapps": many}))] + list(apps.items())
                + [(near[1], game("Second Neighbor", ("french",)))])
    write_shards(root, apps)
    before = fingerprints(root)
    # (numbers of the real files that hold these appids)
    check("256 files: the appid says in which file the game is",
          [steam._shard_number(a) for a in (450130, 271840, 318411, 648800)] == [0x00, 0x01, 0x04, 0x70])
    with Opened() as opened:
        languages = steam.official_languages(LANTERN, root)
        selectable = steam.selectable_languages(str(LANTERN), root)
    check("256 files: official and selectable languages; only the game's file is read, once (%s)" % opened.names,
          languages == {"english": {"supported": True}, "italian": {"supported": True}}
          and selectable == {"english", "italian"} and opened.names == [os.path.basename(shard_path(root, LANTERN))])
    check("256 files: the other games of the same file, a record longer than the others, no languages listed",
          steam.official_languages(near[1], root) == {"french": {"supported": True}}
          and steam.app_info(near[0], root)["common"]["name"] == "First Neighbor"
          and steam.official_languages(HARBOR, root) == {"english": {"supported": True}}
          and steam.official_languages(FERRY, root) is None)
    check("256 files: a game that Steam does not know, or something that is not an appid -> nothing",
          steam.app_info(LANTERN + 1, root) is None and steam.app_info(None, root) is None)
    check("Steam's folder: nothing written, nothing added", fingerprints(root) == before)

    # Steam updates the file: it is read again
    path = shard_path(root, LANTERN)
    write(path, shard(shard_number(LANTERN), {LANTERN: game("Lantern Keeper", ("english", "italian", "german"))}))
    check("256 files: rewritten by Steam -> the new data",
          "german" in (steam.official_languages(LANTERN, root) or {}))
    return root


def test_while_steam_writes(root):
    """Steam writes the file while it is read: it is read again, and what does not add up is never used."""
    path = shard_path(root, LANTERN)
    with open(path, "rb") as f:
        whole = f.read()
    other = whole.replace(b"Lantern Keeper", b"Lantern Kelper")  # same size and same index: only the SHA-1 says it
    turns, locked = [], []

    def meanwhile(_seconds):  # between a reading and the next one Steam goes on
        locked[:] = []
        write(path, turns.pop(0))

    def opening(p, times):
        if locked:
            raise PermissionError(13, "in use", p)
        if times == 3:  # changed just while it is being read
            write(p, whole + b"more")
    real_sleep, steam.time.sleep = steam.time.sleep, meanwhile
    try:
        write(path, whole[:len(whole) // 2])
        turns[:] = [other, whole, whole]
        steam._CACHE.clear()
        with Opened(opening) as opened:
            info = steam.app_info(LANTERN, root)
        check("while Steam writes: half a file, data without its fingerprint, a file that changes, then the right one "
              "(%d readings)" % len(opened.names), info["common"]["name"] == "Lantern Keeper"
              and len(opened.names) == 4 and not turns)
        turns[:], locked[:] = [whole], [True]
        steam._CACHE.clear()
        with Opened(opening) as opened:
            languages = steam.official_languages(LANTERN, root)
        check("while Steam writes: a file that cannot be opened for a moment", "italian" in (languages or {})
              and len(opened.names) == 2)
    finally:
        steam.time.sleep = real_sleep

    steam.READ_PAUSE = 0.01
    damaged = {"truncated": whole[:60], "empty": b"", "with a wrong index": whole[:50] + b"\xff" + whole[51:],
               "with wrong data": other, "of a future version": struct.pack("<I", 0x0756442B) + whole[4:],
               "not of Steam": b"<html>" * 50}
    wrong = []
    for name, data in damaged.items():
        write(path, data)
        steam._CACHE.clear()
        log = []
        error = error_of(lambda: steam.app_info(LANTERN, root))
        steam.steam_folder = lambda: root
        said = steam_says(manifest(root, LANTERN, "Lantern Keeper", "Lantern Keeper"), log.append)
        if error is None or said is not None or not any("Failed to read Steam data" in x for x in log):
            wrong.append(name)
    check("damaged file: SteamError, no language made up, said in the log (wrong: %s)" % (wrong or "none"), not wrong)
    write(path, whole)


def steam_says(folder, log):
    """What Steam says about Italian for the game in 'folder': True, False, or None if it is not known."""
    said = [s for s in official_language.detect(folder, "it", log=log)["sources"] if s.startswith("Steam: ")]
    return "is one of" in said[0] if said else None


def test_both_layouts(base):
    root = os.path.join(base, "Both")
    single = os.path.join(root, "appcache", "appinfo.vdf")
    write(single, appinfo({LANTERN: game("Lantern Keeper", ("english", "italian"))}))
    check("one file: official languages, as before", "italian" in steam.official_languages(LANTERN, root)
          and steam.app_info(HARBOR, root) is None)
    write_shards(root, {LANTERN: game("Lantern Keeper"), HARBOR: game("Azure Harbor", ("english", "french"))})
    check("both layouts: appinfo.vdf first (Steam deletes it once it has moved it), then the 256 files",
          "italian" in steam.official_languages(LANTERN, root) and "french" in steam.official_languages(HARBOR, root))
    write(single, b"damaged")
    check("both layouts, appinfo.vdf damaged: the 256 files",
          list(steam.official_languages(LANTERN, root)) == ["english"])
    os.remove(single)
    check("appinfo.vdf deleted by Steam while PatchSmith is open: the 256 files",
          list(steam.official_languages(LANTERN, root)) == ["english"])


def test_log(base):
    """The languages cannot be known: a line in the log on disk (DETAIL), not silence."""
    root = os.path.join(base, "Log")
    folder = manifest(root, LANTERN, "Lantern Keeper", "Lantern Keeper")
    outside = os.path.join(base, "Outside", "Some Game")
    write(os.path.join(outside, "SomeGame.exe"), b"MZ")

    def lines(game_folder, steam_root=root):
        steam.steam_folder = lambda: steam_root
        log = []
        return steam_says(game_folder, log.append), log
    says, log = lines(folder)
    _, log_outside = lines(outside)
    check("log: Steam's data not found, also for a game outside Steam (%s)" % log[:1],
          says is None and len(log) == 1 and log[0].startswith(DETAIL) and "was not found" in log[0]
          and log_outside == log)
    write_shards(root, {HARBOR: game("Azure Harbor")})
    _, log = lines(folder)
    check("log: a game that Steam's data does not have (%s)" % log[:1],
          len(log) == 1 and log[0].startswith(DETAIL) and str(LANTERN) in log[0])
    write_shards(root, {LANTERN: game("Lantern Keeper", ())})
    _, log = lines(folder)
    check("log: a game without a list of languages (%s)" % log[:1],
          len(log) == 1 and log[0].startswith(DETAIL) and "does not list" in log[0])
    write_shards(root, {LANTERN: game("Lantern Keeper")})
    says, log = lines(folder)
    check("log: languages known, a game outside Steam or a PC without Steam -> no line",
          says is False and not log and not lines(outside)[1] and not lines(folder, None)[1])
    write_shards(root, {LANTERN: game("Lantern Keeper", ("english", "italian"),
                                      depots={"baselanguages": "english,italian"})})
    steam.steam_folder = lambda: root
    r = official_language.detect(folder, "it")
    check("256 files: the game that already has Italian is recognized, with Steam's Language menu",
          r["present"] is True and r["steam_selectable"] is True and r["steam_language"] == "english")


def test_executables(base):
    root = os.path.join(base, "Executables")
    write_shards(root, {LANTERN: game("Lantern Keeper", ("italian",), "Bin\\Lantern.exe"),
                        HARBOR: game("Azure Harbor", executable="Shared.exe"),
                        FERRY: game("Ghost Ferry", executable="Shared.exe")})
    lantern, shared = os.path.join(base, "Lantern Keeper copy"), os.path.join(base, "Shared")
    write(os.path.join(lantern, "bin", "lantern.exe"), b"MZ")
    write(os.path.join(shared, "shared.exe"), b"MZ")
    known = steam.identify_from_executables(lantern, root)
    check("256 files: game outside Steam recognized from its executable; launched by two games (in two files) -> none",
          known and known["appid"] == str(LANTERN) and known["similar_folder"]
          and steam.identify_from_executables(shared, root) is None)
    write(shard_path(root, HARBOR), b"damaged")
    steam._CACHE.clear()
    known = steam.identify_from_executables(lantern, root)
    check("256 files: a damaged one does not stop the others", known and known["appid"] == str(LANTERN))


# --- installed games ----------------------------------------------------------------------------------------

def test_installed_games(base):
    root, library = os.path.join(base, "Steam"), os.path.join(base, "Second disk", "Library")
    libraries_file(root, library, os.path.join(base, "Disk that is not there"))
    check("no games installed: an empty list; without Steam: None",
          steam.installed_games(root) == [] and _without_steam() is None)
    lantern = manifest(library, 1, "lantern Keeper", "LanternKeeper")
    harbor = manifest(root, 2, "Azure Harbor", "Azure Harbor", flags=6)  # an update is waiting
    zeppelin = manifest(library, 3, "Zeppelin Days\u2122", "Zeppelin")
    unnamed = manifest(library, 4, "", "Moonlit")
    manifest(library, 5, "Half Downloaded", "Half", flags=1026)
    manifest(library, 6, "Only Queued", "Queued", flags=2)
    manifest(library, 7, "Folder Deleted", "Deleted", create=False)
    for i, tool in enumerate(("Steamworks Common Redistributables", "Proton 9.0 (Beta)", "Proton Experimental",
                              "Proton EasyAntiCheat Runtime", "Steam Linux Runtime 3.0 (sniper)", "SteamVR",
                              "Azure Harbor Dedicated Server")):
        manifest(root, 100 + i, tool, "Tool %d" % i)
    proton = manifest(root, 8, "Proton Pals", "Proton Pals")  # a game: only its name looks like a tool's
    editor = manifest(root, 9, "Azure Harbor Level Editor", "Editor")
    write(os.path.join(library, "steamapps", "appmanifest_10.acf"), b'"AppState"\n{\n\t"appid"')
    write(os.path.join(library, "steamapps", "appmanifest_11.acf"), b"\xff\x00 } }")
    games = steam.installed_games(root)
    check("installed games: of all the libraries, by name, without tools, unfinished downloads, missing folders and "
          "damaged files (%s)" % [g["name"] for g in games],
          [(g["name"], g["folder"]) for g in games] == [
              ("Azure Harbor", harbor), ("Azure Harbor Level Editor", editor), ("lantern Keeper", lantern),
              ("Moonlit", unnamed), ("Proton Pals", proton), ("Zeppelin Days\u2122", zeppelin)])
    write_shards(root, {9: game("Azure Harbor Level Editor", kind="Tool"), 1: game("Lantern Keeper")})
    before = fingerprints(root)
    names = [g["name"] for g in steam.installed_games(root)]
    check("installed games: a tool is hidden also when only Steam's data says it is one",
          "Azure Harbor Level Editor" not in names and "Azure Harbor" in names and len(names) == 5)
    check("installed games: nothing written in Steam's folder", fingerprints(root) == before)
    for path in list(before):
        if "appinfo_" in path:
            write(path, b"damaged")
    steam._CACHE.clear()
    start = time.time()
    check("installed games: with a damaged cache the list is there all the same, without waiting",
          len(steam.installed_games(root)) == 6 and time.time() - start < 5)


def _without_steam():
    steam.steam_folder = lambda: None
    return steam.installed_games()


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    steam.steam_folder = lambda: None  # never the real Steam
    root = test_new_layout(base)
    test_while_steam_writes(root)
    test_both_layouts(base)
    test_log(base)
    test_executables(base)
    test_installed_games(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    if failed:
        print(json.dumps(failed, indent=1))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
