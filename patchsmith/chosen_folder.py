"""The folder the player chose, when it is not the one of a game: it holds several games (games), it is inside a game
(above), or there is no game in it (without_game).

Only the names of files and folders are looked at, and never those of a whole disk. Whenever it is not clear, the
folder is taken as it is: a game can have more programs than one (a launcher, a server, the 32 and 64-bit versions).
"""
import os
import re

from . import (adapter_godot, adapter_renpy, adapter_rgss, adapter_rpgmaker, detection, gamemaker, launch, steam,
               stores)

SEVERAL = "The folder contains %d games: choose the folder of just one."
NO_GAME = "There is no game in this folder: choose the one with the game's .exe."
ONLY_ARCHIVE = "There is no game in this folder: extract the archive first, then choose the extracted folder."
ONLY_INSTALLER = "There is no game in this folder: install the game first, then choose its folder."
MAX_LISTED = 1000  # folders to look at in games()
MAX_PROGRAMS = 10  # programs of a folder opened to see if they hold a game (Godot)
# what there is next to a game, in a folder of its own (.app: its copy for macOS)
_BESIDE = re.compile(
    r"(?:^|[\W_])(?:mods?|tools?|ost|sdk|kit|dlcs?|support|engine|crack|patch|update|(?:online)?fix)(?:$|[\W_])|"
    r"demo$|demo[\W_]|server|editor|modding|modkit|soundtrack|launcher|redist|benchmark|artbook|bonus|extras|bepinex|"
    r"install|prereq|directx|dotnet|crash[\W_]?(?:report|handler|pad)|^[._$]|\.app$")
# what tells apart two copies of the same game: the PC they are for and the version
_COPY = re.compile(
    r"(?:win(?:dows)?|x|ia|i[36]|amd|arm)?[ ._-]*(?:32|64|86)(?:[ ._-]*bits?)?(?!\d)|\bv?\d+(?:\.\d+)+\b|\bv\d+\b|"
    r"(?:^|(?<=[\W_\d]))(?:win(?:dows)?|linux|mac(?:os)?|osx|pc|vr|dx\d+|vulkan|vk|opengl|"
    r"release|debug|copy|copia|backup)(?=$|[\W_])")
# what a single game keeps next to its folders, also without a program there
_OF_ONE_GAME = re.compile(r"(?:\.dll|\.bat|\.cmd|steam_appid\.txt|goggame-\d+\.(?:info|ico|hashdb))$|^\.egstore$")
_UNITY_DATA = ("globalgamemanagers", "data.unity3d", "mainData", "app.info")  # (a crack has X_Data too, without these)
_XNA = ("fna.dll", "monogame.framework.dll", "microsoft.xna.framework.dll", "microsoft.xna.framework.game.dll")
_STEAM_GAMES = os.sep + os.path.join("steamapps", "common")
# the folders inside a game, by engine
_INSIDE = {"Unity": r"[^/]+_data", "Unreal": r"(?:[^/]+/)?(?:content|binaries)", "RenPy": "game|renpy|lib",
           "RPGMaker": "www|data|js|img|audio|graphics|fonts"}
_PROGRAMS = (".bat", ".cmd", ".com", ".jar", ".swf")
_ARCHIVE = re.compile(r"\.(?:zip|rar|7z|r\d\d|(?:zip|7z)\.\d{3}|tar|t?gz|t?xz)$")


def _list(folder):
    """(the files, the folders) in it: {name in lowercase: name}."""
    files, folders = {}, {}
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                (folders if entry.is_dir() else files)[entry.name.lower()] = entry.name
    except OSError:
        pass
    return files, folders


def _is_program(name):
    """True for the .exe of a game, or of its launcher; not for installers, crash reporters and the like."""
    return name.endswith(".exe") and bool(launch._ALREADY_GAME.match(name) or launch._LAUNCHER.search(name)
                                          or not steam._GENERIC_EXECUTABLES.match(name))


def _unity_programs(folder, files, folders):
    return [f for f in files if f.endswith(".exe") and f[:-4] + "_data" in folders and any(
        os.path.exists(os.path.join(folder, f[:-4] + "_data", n)) for n in _UNITY_DATA)]


def _engine(folder, files, folders):
    """The engine of the game that is in this very folder (files, folders: see _list), or None."""
    def here(*path):
        return os.path.exists(os.path.join(folder, *path))
    programs = [f for f in files if f.endswith(".exe")]
    if _unity_programs(folder, files, folders):
        return "Unity"
    if "renpy" in folders and adapter_renpy._is_game(folder):
        return "RenPy"
    if (programs or "engine" in folders) and any(here(d, "Content", "Paks") for d in folders):
        return "Unreal"
    if any(here(*place, "js", core) for place in ((), ("www",)) for core in adapter_rpgmaker.CORES) or \
            any(f.endswith(adapter_rgss.ARCHIVES) for f in files) or \
            any(here("data", "system" + extension) for extension in adapter_rpgmaker.RUBY_DATA):
        return "RPGMaker"
    if any(f in files for f in gamemaker.DATA_NAMES):
        return "GameMaker"
    if "nw.dll" in files or "package.nw" in files or here("resources", "app.asar") or here("resources", "app"):
        return "Web"
    if any(f in files for f in _XNA):
        return "XNA"
    if programs and any(f.endswith(".pck") for f in files) or \
            any(adapter_godot.has_package(os.path.join(folder, f)) for f in programs[:MAX_PROGRAMS]):
        return "Godot"
    return None


def _parts(path, folder):
    """The names of the folders from 'folder' to 'path', or None if it is not inside it."""
    path, folder = (os.path.normcase(os.path.abspath(p)) for p in (path, folder))
    return [p for p in path[len(folder):].split(os.sep) if p] if (path + os.sep).startswith(
        folder.rstrip(os.sep) + os.sep) else None


def games(folder):
    """The folders of the games inside the chosen one; [] if it is itself the folder of a game, and whenever it is not
    sure. The copies of one game for different PCs count as one."""
    folder = os.path.abspath(folder)
    files, folders = _list(folder)
    for library in (folder, os.path.join(folder, "common"), os.path.join(folder, "steamapps", "common")):
        if os.path.normcase(library).endswith(_STEAM_GAMES) and os.path.isdir(library):  # (each folder is a game)
            return [os.path.join(library, name) for d, name in sorted(_list(library)[1].items())
                    if not _BESIDE.search(d) and not steam._TOOL_NAMES.match(d)]
    if any(_is_program(f) or _OF_ONE_GAME.search(f) for f in [*files, *folders]) or \
            os.path.normcase(os.path.dirname(folder)).endswith(_STEAM_GAMES) or _engine(folder, files, folders):
        return []
    left = [MAX_LISTED]

    def game_in(place, depth):
        """The folder of the first game in 'place', or a few folders below it."""
        if not left[0]:
            return None
        left[0] -= 1
        files, folders = _list(place)
        if _engine(place, files, folders):
            return place
        return next(filter(None, (game_in(os.path.join(place, name), depth - 1) for d, name in sorted(folders.items())
                                  if not _BESIDE.search(d))), None) if depth else None

    installed = {}
    for game in stores.installed_games() if folders else ():
        if _parts(folder, game["folder"]) is not None:
            return []  # (what a store installed is one game, whatever it has inside)
        installed.update({p[0]: game["folder"] for p in [_parts(game["folder"], folder)] if p})
    found = {}
    for d, name in sorted(folders.items()):
        game = installed.get(d) or (None if _BESIDE.search(d) else game_in(os.path.join(folder, name), 2))
        if game:
            found.setdefault(re.sub(r"[\W_]+", "", _COPY.sub("", d)), game)
    return list(found.values())


def above(folder):
    """The folder of the game that the chosen one is a part of (X_Data, Content, game/, www/data...), or None."""
    folder = place = os.path.abspath(folder)
    if not os.path.isdir(folder) or _engine(folder, *_list(folder)):
        return None
    game = None
    for _ in range(3):
        place = os.path.dirname(place)
        files, folders = _list(place)
        engine = _engine(place, files, folders)
        inside = "/".join(_parts(folder, place))
        if engine not in _INSIDE or not re.match(r"(?:%s)(?:/|$)" % _INSIDE[engine], inside):
            continue
        if engine == "Unreal":  # (another game next to this one can have a folder Content, too)
            project = re.match(r"(?:([^/]+)/)?(?:content|binaries)(?:/|$)", inside).group(1) or ""
            if project != "engine" and not os.path.isdir(os.path.join(place, project, "Content", "Paks")):
                continue
        if engine == "Unity" and _unity_programs(place, files, folders) != [inside.split("/")[0][:-5] + ".exe"]:
            return None  # (more games next to each other)
        game = place  # (also above it: www/ is inside the game's folder)
    return game


def without_game(folder):
    """Why there is no game in a folder whose engine is not recognized, for the player; None if there may be one."""
    items, truncated = detection.list_files(folder)
    files = [p.lower() for p in items if not p.endswith("/")]
    if truncated or any(_is_program(p.rsplit("/", 1)[-1]) or p.endswith(_PROGRAMS) for p in files) or \
            any(p.endswith((".html", ".htm")) and p.count("/") < 3 for p in files):  # (see detection.twine_page)
        return None
    near = [p for p in files if p.count("/") < 2]
    if any(p.endswith((".exe", ".msi")) for p in near):
        return ONLY_INSTALLER
    return ONLY_ARCHIVE if any(_ARCHIVE.search(p) for p in near) else NO_GAME
