"""Test of the languages asked to Steam's store (steam_store.py), with a fake store on this PC: no network.

Usage: python -I test/test_steam_store.py <empty_temp_folder>
- the languages of a page, with the names PatchSmith uses for each of them;
- which game it is: only the page with exactly the same name, only games (no DLC, no demo), more games of the same name;
- the names tried: steam_appid.txt, the store that installed it, Unity's app.info, the program, the folder; never the
  user's own folders, and nothing about the user in the request;
- no connection, wrong answers, question turned off;
- the official language: when Steam's store is asked, and what counts more between the game's files and its page.
"""
import http.server
import json
import os
import shutil
import struct
import sys
import threading
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from patchsmith import (auto as automatic, language, names, official_language, project, steam,  # noqa: E402
                        steam_store as store, stores)

OUTCOMES = []
GAMES = {}  # number -> (name, type, text of the languages[, date of release]) of the fake store
BROKEN = {}  # "body", "status": what it answers when it does not work
REQUESTS = []  # (path, headers) received


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


class FakeStore(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - name required by http.server
        REQUESTS.append((self.path, dict(self.headers)))
        address = urllib.parse.urlsplit(self.path)
        asked = urllib.parse.parse_qs(address.query)
        if address.path == "/search":
            words = asked["term"][0].casefold().split()
            answer = {"items": [{"type": "app", "id": n, "name": g[0]} for n, g in GAMES.items()
                                if any(w in g[0].casefold() for w in words)]}
        else:
            number = asked["appids"][0]
            name, kind, languages, date = (GAMES.get(int(number), (None, None, None)) + ("Coming soon",))[:4]
            answer = {number: {"success": True, "data": {
                "type": kind, "name": name, "supported_languages": languages,
                "release_date": {"coming_soon": False, "date": date}}} if name else {"success": False}}
        body = BROKEN.get("body") or json.dumps(answer).encode("utf-8")
        self.send_response(BROKEN.get("status", 200))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_a):
        pass


def asked():
    """What was asked since the last time: the names searched and the numbers of the pages."""
    output = []
    for path, _ in REQUESTS:
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(path).query)
        output.append((q.get("term") or q.get("appids"))[0])
    del REQUESTS[:]
    store._ANSWERS.clear()
    return output


def game(base, name, files=()):
    folder = os.path.join(base, name)
    for rel, content in dict(files).items():
        path = os.path.join(folder, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(content)
    return folder


def test_languages():
    page = store._languages("English<strong>*</strong>, French, Italian<strong>*</strong>, Spanish - Spain, "
                            "Portuguese - Brazil<br><strong>*</strong>languages with full audio support")
    check("page: the languages, without the note on the audio",
          page == {"english", "french", "italian", "spanish", "brazilian"})
    every = ("English, French, Italian, German, Spanish - Spain, Spanish - Latin America, Portuguese - Portugal, "
             "Portuguese - Brazil, Russian, Polish, Japanese, Korean, Simplified Chinese, Traditional Chinese, Dutch, "
             "Swedish, Danish, Norwegian, Finnish, Czech, Hungarian, Romanian, Greek, Turkish, Ukrainian, Thai, "
             "Vietnamese, Arabic, Indonesian, Bulgarian, Malay")
    check("page: every language of steam.py has the same name here",
          store._languages(every) == set(steam.STEAM_NAMES.values()))
    check("page: nothing written, nothing known", store._languages("") is None and store._languages(None) is None)


def test_which_game(base):
    GAMES.clear()
    GAMES.update({1: ("Rogue Legacy 2", "game", "English, Italian"), 2: ("Lantern™ Keeper: Dawn", "game", "Italian"),
                  3: ("Lantern Keeper: Dawn", "dlc", "German"), 4: ("Twins", "game", "English, Italian"),
                  5: ("TWINS", "game", "English, French"), 6: ("Alone", "demo", "Italian"),
                  7: ("Salt & Sand", "game", "Italian"), 8: ("Quiet", "game", "")})
    setup = {"setup.exe": b"MZ"}
    program = {"zz.exe": b"MZ"}

    def find(name, files=program):
        found = store.find(game(base, name, files))
        return found and (found["appid"], sorted(found["languages"]))

    check("game: \"Rogue Legacy\" is not \"Rogue Legacy 2\"", find("Rogue Legacy") is None)
    check("game: capitals, dots, version and trademark signs do not count; a DLC is not a game",
          find("lantern.keeper.DAWN.v1.2-beta") == ("2", ["italian"]))
    check("game: with two games of the same name, only the languages of both", find("Twins") == ("4", ["english"]))
    check("game: a demo's page does not count", find("Alone") is None)
    check("game: \"and\" is \"&\"", find("Salt and Sand") == ("7", ["italian"]))
    check("game: a page without languages says nothing", find("Quiet") is None)
    asked()
    check("game: a folder without programs is not a game, and is not asked",
          find("Twins empty", {"a.txt": b""}) is None and find("Twins setup", setup) is None and not asked())
    check("game: the programs of RPG Maker have a name of no use: the folder's is asked",
          find("twins", {"Game.exe": b"MZ"}) == ("4", ["english"]))
    GAMES.update({40: ("Old Harbor", "game", "English, Italian", "24 Jan, 2019"),
                  41: ("Same", "game", "Italian"), 42: ("Same", "game", "Italian"), 43: ("Same", "game", "Italian"),
                  44: ("Same", "game", "Italian")})

    def made(year):  # (the header of a program compiled that year)
        return b"MZ".ljust(0x3C, b"\0") + struct.pack("<I4sHHI", 0x40, b"PE\0\0", 0x8664, 1,
                                                       int((year - 1970 + .5) * 31556952))

    check("game: a page much newer than the program is a remake, and does not count",
          find("old harbor", {"zz.exe": made(1998)}) is None and
          find("Old  Harbor", {"zz.exe": made(2017)}) == ("40", ["english", "italian"]))
    check("game: for a Unity game the program's year is the engine's",
          find("Old.Harbor", {"zz.exe": made(2012), "zz_Data/globalgamemanagers": b""}) is not None)
    check("game: too many games with the same name say nothing", find("same") is None)


def test_names(base):
    GAMES.clear()
    GAMES.update({10: ("Moon Bakery", "game", "Italian"), 11: ("Copy", "game", "German"),
                  12: ("Epic Name", "game", "French")})
    unity = {"MB.exe": b"MZ", "MB_Data/app.info": b"Tiny Oven\nMoon Bakery", "MB_Data/globalgamemanagers": b""}
    numbers = dict(unity, **{"steam_appid.txt": b"11\r\n"})
    asked()
    check("names: Unity's app.info comes before the folder", store.find(game(base, "copy mb", unity))["appid"] == "10"
          and asked() == ["Moon Bakery", "10"])
    check("names: the number of steam_appid.txt comes first", store.find(game(base, "copy 2", numbers))["appid"] ==
          "11" and asked() == ["11"])
    check("names: not the number of a game with another name (a mod keeps the one of the original)",
          store.find(game(base, "numbered", numbers))["appid"] == "10" and asked() == ["11", "Moon Bakery", "10"])
    check("names: not the number of Steam's example, nor two different ones",
          store.candidates(game(base, "example", dict(unity, **{"steam_appid.txt": b"480"})))[0] is None and
          store.candidates(game(base, "two", dict(numbers, **{"bin/x.exe": b"MZ", "bin/steam_appid.txt": b"12"})))[0]
          is None)
    folder, real = game(base, "MB_1_0", unity), stores.name_of
    stores.name_of = lambda f: "Epic Name" if f == folder else None
    try:
        check("names: the one of the store that installed it comes before the others",
              store.candidates(folder)[1][:2] == ["Epic Name", "Moon Bakery"])
    finally:
        stores.name_of = real
    product = names.exe_version(sys.executable).get("ProductName")
    folder = game(base, "the %s with program" % product)
    os.makedirs(folder)
    shutil.copyfile(sys.executable, os.path.join(folder, "moon.exe"))
    check("names: the one written in the program (%s), then the folder's" % product,
          product and store.candidates(folder)[1] == [product, os.path.basename(folder)])
    port = os.path.join(base, "Moon Bakery")
    shutil.copytree(folder, port)
    check("names: a folder that says something else than its program is not asked",
          store.candidates(port)[1] == [product])
    several = game(base, "my games", {"moon/zz.exe": b"MZ", "sun/zz.exe": b"MZ"})
    real = names.exe_version
    names.exe_version = lambda p: {"ProductName": "Moon Bakery" if "moon" in p else "Sun Bakery"}
    try:
        check("names: a folder with more games in it is not asked", store.candidates(several) == (None, []))
    finally:
        names.exe_version = real
    added = {"SpecialOrder-win32-ia32": "SpecialOrder", "ButterflySoup-2.20-pc": "ButterflySoup", "Twin": "Twin",
             "ToI SoF (Win) [0.50.1.25]": "ToI SoF", "Doom (2016)": "Doom (2016)",
             "colobot-0.2.2-alpha-win64": "colobot", "Born to Win": "Born to Win", "Broken Windows": "Broken Windows",
             "Cozy Time (Winter)": "Cozy Time (Winter)", "Night_Train_win32": "Night Train", "Fox (PC)": "Fox",
             "The.Devil.in.Me.v2023.02.14": "The Devil in Me", "PC Building Simulator": "PC Building Simulator"}
    wrong = {n: store._folder_name(os.path.join(base, n)) for n, t in added.items()
             if store._folder_name(os.path.join(base, n)) != t}
    check("names: without the version and the system in the folder's name (wrong: %r)" % wrong, not wrong)
    inside = game(base, "Night Train-1.0-pc", {"lib/windows-i686/Night Train.exe": b"MZ", "game/x.rpa": b""})
    check("names: not the folder of Ren'Py's programs (%r)" % (store.candidates(inside),),
          store.candidates(inside) == (None, ["Night Train"]))
    check("names: also when the programs do not say their names", store.candidates(several) == (None, []))
    shutil.rmtree(os.path.join(several, "sun"))
    check("names: a game in a folder of its folder: the name of the inner one",
          store.candidates(several) == (None, ["moon"]) and
          store.candidates(game(base, "Sun Bakery", {"bin/x64/zz.exe": b"MZ"})) == (None, ["Sun Bakery"]))
    real, names.exe_version = names.exe_version, lambda _p: {"ProductName": "Godot Engine"}
    try:
        check("names: not the engine's", store.candidates(folder)[1] == [os.path.basename(folder)])
    finally:
        names.exe_version = real
    home, before = os.path.join(base, "Users", "Maria Rossi"), os.environ.get("USERPROFILE")
    os.environ["USERPROFILE"] = home
    try:
        mine = [game(home, rel) for rel in ("", "Desktop", "Documents", "Downloads", "OneDrive - Rossi",
                                            "OneDrive/Desktop")]
        for f in mine:
            os.makedirs(f, exist_ok=True)
            shutil.copyfile(sys.executable, os.path.join(f, "moon.exe"))  # (a program with a name of its own)
        check("names: never the user's own folders, nor the names of the programs in them",
              all(store.candidates(f) == (None, []) for f in mine + [os.path.dirname(home), "C:\\"]))
        check("names: a folder with the user's name in it is not asked, with or without a game's program",
              store.candidates(game(home, "Desktop/Giochi di Maria Rossi", {"zz.exe": b"MZ"})) == (None, []) and
              store.candidates(game(base, "Maria Rossi", {"Moon/zz.exe": b"MZ"})) == (None, ["Moon"]))
        check("names: a game inside them, yes", store.candidates(
            game(home, "Desktop/Moon Bakery", {"zz.exe": b"MZ"})) == (None, ["Moon Bakery"]))
    finally:
        os.environ.pop("USERPROFILE") if before is None else os.environ.update(USERPROFILE=before)


def test_request(base):
    GAMES.clear()
    GAMES[20] = ("Paper Harbor", "game", "English, Italian")
    folder, log = game(base, "Paper Harbor", {"zz.exe": b"MZ"}), []
    asked()
    found = store.find(folder, log=log.append)
    again = store.find(folder)
    sent = [(p, h) for p, h in REQUESTS]
    check("request: only the game's name and number, once, and said in the log",
          found == again and [p for p, _ in sent] == ["/search?term=Paper%20Harbor", "/page?appids=20"] and
          log == ["  I'm asking Steam's store which languages the game has (Paper Harbor)..."])
    check("request: nothing about the user or the PC in it", all(
        h.get("User-Agent") == "PatchSmith" and set(k.lower() for k in h) <= {"user-agent", "host", "connection",
                                                                              "accept-encoding"} for _, h in sent))
    asked()
    log = []
    known = store.find(folder, {"appid": 20, "name": "Paper Harbor"}, log.append)
    check("request: a game that Steam knows is asked by its number, as the log says",
          known == found and asked() == ["20"] and "(Paper Harbor, 20)" in log[0])
    check("request: only by its number, also if its page is gone or the number is not known",
          store.find(folder, {"appid": 21, "name": "Paper Harbor"}) is None and asked() == ["21"] and
          store.find(folder, {"appid": None, "name": None}) is None and not asked())
    wrong = []
    for body, status in ((b"<html>", 200), (b"\xff\xfe", 200), (b"[1, 2]", 200), (b"null", 200), (b"{}", 429),
                         (b'{"items": 3}', 200), (b'{"items": [3, {"id": "a", "name": 1}]}', 200),
                         (b"[" * 100000, 200)):
        BROKEN.update(body=body, status=status)
        store._ANSWERS.clear()
        wrong.append(store.find(folder, log=silent))
    BROKEN.clear()
    check("request: a wrong answer says nothing", wrong == [None] * len(wrong))
    asked()
    real, store.SEARCH, log = store.SEARCH, "http://127.0.0.1:1/search?term=%s", []
    try:
        check("request: without a connection it goes on, and the log on disk says why",
              store.find(folder, log=log.append) is None and "did not answer" in log[-1])
    finally:
        store.SEARCH = real
    real, store.TOTAL = store.TOTAL, 0
    try:
        check("request: with no time left it goes on", store.find(folder) is None and not asked())
    finally:
        store.TOTAL = real
    os.environ["PATCHSMITH_ASK_STEAM"] = "0"
    off = store.find(folder)
    del os.environ["PATCHSMITH_ASK_STEAM"]
    settings = project.data_folder("settings.json")
    os.makedirs(os.path.dirname(settings), exist_ok=True)
    allowed = []
    for text in (b'{"ask_steam": true}', b"{}", b"[]", b"damaged", b'{"ask_steam": false}',
                 b'\xef\xbb\xbf{"ask_steam": false}', b'{"folder": "citt\xe0", "ask_steam": false,}',
                 b'{"ask_steam" : "false"}', '{"ask_steam": false}'.encode("utf-16")):
        with open(settings, "wb") as f:
            f.write(text)
        allowed.append(store.allowed())
    with open(settings, "w", encoding="utf-8") as f:
        f.write('{"ask_steam": false}')
    off_too = store.find(folder)
    os.remove(settings)
    check("request: turned off by the environment or by the settings, nothing is asked",
          off is None and off_too is None and not asked())
    check("request: a \"no\" in the settings holds also if the file is damaged or saved in another way",
          allowed == [True] * 4 + [False] * 5)


def silent(_message):
    pass


def test_official(base):
    GAMES.clear()
    GAMES.update({30: ("Glass Orchard", "game", "English, Italian, Portuguese - Portugal", "12 May, 2016"),
                  31: ("Tin Parade", "game", "English, German")})
    known, real = {}, official_language.languages_in_files
    official_language.languages_in_files = lambda *_a: known["files"]
    folder, other = (game(base, n, {"zz.exe": b"MZ"}) for n in ("Glass Orchard", "Tin Parade"))

    def detect(where, files, dest="it", **more):
        known["files"] = files
        return official_language.detect(where, dest, "Custom", **more)

    try:
        asked()
        found = detect(folder, (None, {}))
        check("official: the files say nothing, the page has the language",
              found["present"] is True and found["language"] == "it" and found["sources"] ==
              ["Steam's store (Glass Orchard, 2016): Italian (it) is one of the official languages"] and asked())
        lines = official_language.message(found, "it")
        check("official: the message says where it comes from and what to do", found["sources"][0] in lines[1] and
              lines[-1].startswith("To activate it: choose Italian (it) in the game options"))
        check("official: also with a single language in the files (it may be the engine's)",
              detect(folder, ({"en"}, {"found": False}))["present"] is True)
        check("official: the page does not have it", detect(other, (None, {}))["present"] is False)
        listed = detect(folder, ({"en", "de"}, {"found": False}))
        check("official: the files list the languages without it: it is translated, and the log says so",
              listed["present"] is False and "Glass Orchard" in listed["notes"][0] and not listed["sources"])
        variety = detect(folder, (None, {}), "pt-BR")
        check("official: the other Portuguese counts, with its name", variety["present"] and variety["language"] == "pt"
              and "you chose" in official_language.message(variety, "pt-BR")[0] and
              language.known_label("pt") in variety["sources"][0])
        above, sheet = game(base, "above", {"Tin Parade/zz.exe": b"MZ"}), {"found": False, "kind": "sheet"}
        real_data, info = official_language._steam_data, {"appid": 31, "name": "Tin Parade", "language": None}
        official_language._steam_data = lambda f, *_a, **_k: (info, None, "it", None) if f != above else (None,) * 4
        try:
            asked()
            outer = detect(above, (None, dict(sheet, root=os.path.join(above, "Tin Parade"))))
            check("official: the folder above a game that Steam knows: Steam's data counts, nothing is asked",
                  outer["present"] is True and len(outer["sources"]) == 1 and not asked())
        finally:
            official_language._steam_data = real_data
        asked()
        detect(folder, ({"en", "it"}, {"found": True}))
        detect(folder, (None, {}), ask=False)
        check("official: nothing is asked if the files have it, or for a game made for a console", not asked())
    finally:
        official_language.languages_in_files = real
    path, outcome = automatic.prepare(folder, "en", "it", "fake", silent)[:2]
    outcome = outcome["outcome"]
    check("official: a game PatchSmith cannot read, with the language on its page, is not \"not supported\"",
          path is None and outcome.code == "OFFICIAL" and "Glass Orchard" in " ".join(outcome.extra["lines"]))
    path, outcome = automatic.prepare(other, "en", "it", "fake", silent)[:2]
    check("official: without it, everything as before", path is None and outcome["outcome"].code != "OFFICIAL")


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    project.DATA_ROOT = os.path.join(base, "data")
    os.environ.pop("PATCHSMITH_ASK_STEAM", None)
    steam.steam_folder = lambda: None  # (a PC without Steam: only its store answers)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeStore)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    store.SEARCH = "http://127.0.0.1:%d/search?term=%%s" % server.server_port
    store.PAGE = "http://127.0.0.1:%d/page?appids=%%s" % server.server_port
    test_languages()
    for number, test in enumerate((test_which_game, test_names, test_request, test_official)):
        test(os.path.join(base, str(number)))
    server.shutdown()
    server.server_close()
    wrong = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(wrong), len(OUTCOMES)))
    return 1 if wrong else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
