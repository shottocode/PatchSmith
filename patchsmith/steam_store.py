"""The official languages of a game from Steam's store, for the games that Steam's data on this PC (steam.py) does not
cover: those of Epic Games, GOG and the other stores, and those in a folder of their own.

One search and one page of store.steampowered.com, the public ones that any browser opens: no account and no key. Only
the game's name (or its Steam number) is sent, nothing about the user or the PC. Without a connection PatchSmith goes
on as before. It is turned off with "ask_steam": false in settings.json, or with the environment variable
PATCHSMITH_ASK_STEAM=0 (as in the tests).

Which game it is (candidates): the number in the steam_appid.txt that some games keep next to their program, if its page
has a name like the game's; otherwise the name of the store that installed it, of Unity's app.info, of the version
information of its main program, of its folder. Nothing is asked for the user's own folders, nor for a folder with more
games in it. The name must be exactly the one of the page, apart from capitals, spaces and punctuation: "Rogue Legacy"
is not "Rogue Legacy 2". With more games of the same name, a language counts only if they all have it; a page much
newer than the program is a remake ("Resident Evil 2" of 1998 and of 2019), and does not count.
"""
import datetime
import json
import os
import re
import struct
import time
import unicodedata
import urllib.parse
import urllib.request

from . import interruption
from .system import https_context
from .text import DETAIL

SEARCH = "https://store.steampowered.com/api/storesearch/?term=%s&cc=us&l=english"
PAGE = "https://store.steampowered.com/api/appdetails?appids=%s&l=english&filters=basic,release_date"
TIMEOUT, TOTAL = 6, 12  # seconds, for each answer and for all of them
MAX_BYTES = 4 << 20
MAX_SAME = 3  # games with the same name
REMAKE_YEARS = 6  # a page this much newer than the program is another game
TEST_APP = "480"  # Steam's own example, left in the steam_appid.txt of many games
# the store's names of the languages that are not the ones of Steam's data (steam.STEAM_NAMES)
_LANGUAGE_WORDS = {
    "spanish - spain": "spanish", "spanish - latin america": "latam", "portuguese - portugal": "portuguese",
    "portuguese - brazil": "brazilian", "korean": "koreana", "simplified chinese": "schinese",
    "traditional chinese": "tchinese"}
# product names that are the engine's or a tool's, besides those of names.py
_NOT_THE_GAME = re.compile("godotengine|rpgmaker(mv|mz|vxace)|rgssplayer|adobeair|java|electron|nwjs|renpy|unityplayer|"
                           "unrealengine|steam|launcher|setup|ealink|.*(bootstrap|configurationtool|redistributable).*")
_OWN_FOLDERS = {"desktop", "documents", "downloads", "music", "pictures", "videos"}  # (their names on disk)
# folders of a program, which are not the game's name (the last ones are Ren'Py's), and what is added to that name
_TECHNICAL_FOLDERS = re.compile(r"bin|binaries|win32|win64|x64|x86|lib|(?:py\d-)?windows-(?:i686|x86_64)", re.I)
# ("Born to Win" and "Broken Windows" are names)
_ADDED = re.compile(r"(?i)\s*[\[(](?:win(?:32|64|dows)?|pc|\d+(?:\.\d+)+)[\])]|-\d+(?:\.\d+)+(?:-(?:alpha|beta))?$|"
                    r"(?:[ ._-]+win(?:32|64)|[_-]+(?:win(?:dows)?|pc))(?:[ ._-]+(?:ia32|x64|x86|arm64))?$")
_ANSWERS = {}  # address -> answer, until PatchSmith closes: a trial and then the translation ask only once


def wanted(settings=None):
    """False if settings.json says "ask_steam": false (or anything but true), even if the rest of the file is damaged: a
    "no" of the user must not be lost because of a comma."""
    from . import project
    try:
        with open(settings or project.data_folder("settings.json"), "rb") as f:
            said = re.search(rb'"ask_steam"\s*:\s*("?\w*)', f.read().replace(b"\0", b""))
    except OSError:
        return True
    return not said or said.group(1) == b"true"


def allowed():
    """False if the user, or the environment, does not want the question."""
    return os.environ.get("PATCHSMITH_ASK_STEAM") != "0" and wanted()


def _key(name):
    """What is compared of a name: letters and digits, without capitals, accents and trademark signs."""
    name = re.sub("[\u2122\u00ae\u00a9]", "", name).replace("&", " and ")
    return "".join(c for c in unicodedata.normalize("NFKD", name).casefold() if c.isalnum())


def _words(name):
    return set(re.findall(r"\w+", name.casefold()))


def _is_own(folder):
    """True for the folders that are the user's and not a game's: a disk, the user's folder and those above it, the
    Desktop, the downloads, OneDrive."""
    folder, home = (os.path.normcase(os.path.realpath(p)) for p in (folder, os.path.expanduser("~")))
    name = os.path.basename(folder)
    return not name or (home + os.sep).startswith(folder + os.sep) or name in _OWN_FOLDERS or \
        name.startswith("onedrive")


def _folder_name(folder):
    """"The.Devil.in.Me.v2023.02.14" -> "The Devil in Me". None if the user's name is in it: it stays on the PC."""
    name = os.path.basename(os.path.realpath(folder))
    users = {_key(os.path.basename(os.path.expanduser("~"))), _key(os.environ.get("USERNAME") or "")}
    if _is_own(folder) or any(u and u in _key(name) for u in users):
        return None
    name = re.sub(r"(?i)[ ._-]+v\d.*$", "", name)
    return " ".join(re.sub(r"[._]", " ", _ADDED.sub("", _ADDED.sub("", name)) or name).split())


def _programs(folder):
    """The game's programs, relative to the folder, the largest first."""
    from . import names, steam
    try:
        return sorted(steam._folder_executables(folder),
                      key=lambda p: -os.path.getsize(os.path.join(folder, p)))[:names.MAX_EXECUTABLES]
    except OSError:
        return []


def _main_folder(folder, programs):
    """The folder of the main program, which is the game's: the one chosen, or one inside it. None if there is no
    program, or if they are in different subfolders: it is a folder with more games."""
    if not programs:  # (the programs of RPG Maker and NW.js have the same name in every game)
        return folder if any(os.path.isfile(os.path.join(folder, n)) for n in ("Game.exe", "nw.exe")) else None
    first = [p.rpartition("/")[0].partition("/")[0] for p in programs]
    if first[0] and len(set(first) - {"", "engine"}) > 1:
        return None
    parts = programs[0].split("/")[:-1]
    while parts and _TECHNICAL_FOLDERS.fullmatch(parts[-1]):
        parts.pop()
    return os.path.join(folder, *parts)


def _usable(name):
    from . import names
    name = names._good(name)
    return name if name and _key(name) and not _NOT_THE_GAME.fullmatch(_key(name)) else None


def _read(function):
    """The name that a function reads, or None: a name that cannot be read is not a reason to stop."""
    try:
        return _usable(function())
    except Exception:  # noqa: BLE001 - (as above)
        return None


def candidates(folder):
    """(Steam number or None, [names]) of the game in the folder, the surest first. Raises no errors."""
    from . import language_unity, names, stores
    programs = _programs(folder)
    main = _main_folder(folder, programs)
    if _is_own(folder) or main is None:
        return None, []
    numbers = set()
    for place in dict.fromkeys([""] + [os.path.dirname(p) for p in programs]):
        try:
            with open(os.path.join(folder, place, "steam_appid.txt"), encoding="ascii", errors="replace") as f:
                numbers.add(f.read(40).strip())
        except OSError:
            continue
    numbers = {n for n in numbers if re.fullmatch(r"[1-9]\d{0,9}", n)} - {TEST_APP}
    products = (_read(lambda: names.exe_version(os.path.join(folder, p)).get("ProductName")) for p in programs)
    found = [_read(lambda: stores.name_of(folder)),
             _read(lambda: language_unity.company_product(language_unity.data_folder(folder) or "")[1]),
             next((n for n in products if n), None)]
    found = [n for n in found if n]
    # the folder's name, only if it does not say something else than the names above ("Doom" with GZDoom in it is not
    # the "DOOM" of 2016)
    name = _read(lambda: _folder_name(main))
    if name and all(_words(n) <= _words(name) for n in found):
        found.append(name)
    return numbers.pop() if len(numbers) == 1 else None, list({_key(n): n for n in reversed(found)}.values())[::-1]


def _program_year(folder):
    """The year of the newest of the game's programs, written in them by the compiler; None if it is not known, or for a
    Unity game (its program is the engine's, often years older than the game)."""
    from . import language_unity
    years = []
    for program in _programs(folder):
        try:
            with open(os.path.join(folder, program), "rb") as f:
                f.seek(0x3C)
                f.seek(struct.unpack("<I", f.read(4))[0])
                signature, _, seconds = struct.unpack("<4sII", f.read(12))
            if signature == b"PE\0\0":
                years.append(1970 + seconds // 31556952)
        except (OSError, struct.error):
            continue
    years = [y for y in years if 1994 <= y <= datetime.date.today().year]  # (others are not dates)
    return max(years) if years and not language_unity.data_folder(folder) else None


def _is_like(name, folder, names):
    """True if the page's name looks like one of the game's: its names, its folder's, those of its programs."""
    from . import steam
    local = [os.path.splitext(os.path.basename(p))[0] for p in _programs(folder)]
    return any(steam.similar_names(name, n) for n in names + [_folder_name(folder) or ""] + local)


def _ask(address, limit):
    """The JSON of an answer. OSError or ValueError if there is none; limit: when to give up (time.monotonic)."""
    if address not in _ANSWERS:
        interruption.check()
        left = limit - time.monotonic()
        if left <= 0:
            raise TimeoutError("%d s" % TOTAL)
        request = urllib.request.Request(address, headers={"User-Agent": "PatchSmith"})
        with urllib.request.urlopen(request, timeout=min(TIMEOUT, left), context=https_context()) as r:
            _ANSWERS[address] = json.loads(r.read(MAX_BYTES).decode("utf-8"))
    return _ANSWERS[address]


def _languages(text):
    """{"italian", ...} (Steam's names) from "English<strong>*</strong>, Italian<br>...", or None if it says nothing."""
    if not isinstance(text, str):
        return None
    names = re.sub(r"<[^>]*>", "", re.split(r"<br\s*/?>", text)[0]).replace("*", "").split(",")
    return {_LANGUAGE_WORDS.get(n, n) for n in (" ".join(x.split()).lower() for x in names) if n} or None


def _game(number, limit):
    """{"appid", "name", "year", "languages"} of a game's page; None if it is not a game, or says no languages."""
    answer = _ask(PAGE % number, limit)
    entry = answer.get(str(number)) if isinstance(answer, dict) else None
    data = entry.get("data") if isinstance(entry, dict) and entry.get("success") else None
    if not isinstance(data, dict) or data.get("type") != "game" or not isinstance(data.get("name"), str):
        return None
    languages, released = _languages(data.get("supported_languages")), data.get("release_date")
    year = re.search(r"\b(?:19|20)\d\d\b", str(released.get("date"))) if isinstance(released, dict) else None
    return {"appid": str(number), "name": data["name"], "year": int(year.group()) if year else None,
            "languages": languages} if languages else None


def _by_name(name, year, limit):
    """As _game, for the games of the store with exactly that name; year: the one of the game's program, or None."""
    answer = _ask(SEARCH % urllib.parse.quote(name), limit)
    items = answer.get("items") if isinstance(answer, dict) else None
    same = [i["id"] for i in (items if isinstance(items, list) else ()) if isinstance(i, dict)
            and isinstance(i.get("id"), int) and isinstance(i.get("name"), str) and _key(i["name"]) == _key(name)]
    if len(same) > MAX_SAME:
        return None
    games = [g for g in (_game(n, limit) for n in same)
             if g and not (year and g["year"] and g["year"] - year >= REMAKE_YEARS)]
    if not games:
        return None
    return dict(games[0], languages=set.intersection(*(g["languages"] for g in games)))


def find(folder, known=None, log=None):
    """{"appid", "name", "year", "languages": {"italian", ...}} of the game's page, or None: not on Steam, not
    recognized, no connection, question turned off. known: {"appid", "name"} of the game, if Steam's data on the PC
    recognizes it."""
    if not allowed():
        return None
    limit = time.monotonic() + TOTAL

    def tell(what):  # everything that is sent is in the log
        if log:
            log("  I'm asking Steam's store which languages the game has (%s)..." % what)

    try:
        if known:
            if not known.get("appid"):
                return None
            tell("%s, %s" % (known["name"], known["appid"]) if known.get("name") else known["appid"])
            return _game(known["appid"], limit)
        number, names = candidates(folder)
        if number:
            tell(number)
            game = _game(number, limit)
            if game and _is_like(game["name"], folder, names):  # (a mod may keep the number of the original game)
                return game
        year = _program_year(folder) if names else None
        for name in names:
            tell(name)
            game = _by_name(name, year, limit)
            if game:
                return game
    except Exception as e:  # noqa: BLE001 - no connection, an odd answer: the translation goes on without it
        if log:
            log(DETAIL + "  Steam's store did not answer (%s: %s): I go on without it." % (type(e).__name__, e))
    return None
