"""Reading of Steam (read-only, standard library): libraries, installed games, official languages.

- libraryfolders.vdf and appmanifest_<appid>.acf are "KeyValues" text files (VDF);
- appcache/appinfo.vdf is the binary cache of the games' information: it also contains the supported
  languages (common/supported_languages), so we know offline whether a game has official Italian. Since the end of
  2026 Steam splits it into 256 files, appcache/appinfo/appinfo_00.vdf ... appinfo_ff.vdf: both layouts are read.
The language a Steam game uses is the one chosen for that game (Properties > General > Language), saved
in the appmanifest (UserConfig/language): the game asks Steam for it at startup.
"""
import bisect
import hashlib
import os
import re
import struct
import sys
import time
import zlib

# PatchSmith codes -> language names in the Steam API
STEAM_NAMES = {
    "it": "italian", "en": "english", "fr": "french", "de": "german", "es": "spanish", "pt": "portuguese",
    "pt-BR": "brazilian", "ru": "russian", "pl": "polish", "ja": "japanese", "ko": "koreana", "zh-CN": "schinese",
    "zh-TW": "tchinese", "nl": "dutch", "sv": "swedish", "da": "danish", "no": "norwegian", "fi": "finnish",
    "cs": "czech", "hu": "hungarian", "ro": "romanian", "el": "greek", "tr": "turkish", "uk": "ukrainian",
    "th": "thai", "vi": "vietnamese", "ar": "arabic", "id": "indonesian", "es-419": "latam", "bg": "bulgarian",
    "ms": "malay",
}


class SteamError(ValueError):
    pass


# --- text KeyValues (VDF) ------------------------------------------------------------------------

def _token(text):
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end < 0 else end + 1
        elif c in "{}":
            yield c
            i += 1
        elif c == '"':
            j, pieces = i + 1, []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    pieces.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"'}.get(text[j + 1], text[j + 1]))
                    j += 2
                else:
                    pieces.append(text[j])
                    j += 1
            yield ("s", "".join(pieces))
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '{}"':
                j += 1
            yield ("s", text[i:j])
            i = j


def read_vdf(text):
    """Text KeyValues -> nested dictionaries (the keys stay as they are written)."""
    stack = [{}]
    key = None
    for t in _token(text):
        if t == "{":
            if key is None:
                raise SteamError("Invalid VDF: '{' without key")
            new = {}
            stack[-1][key] = new
            stack.append(new)
            key = None
        elif t == "}":
            if len(stack) == 1:
                raise SteamError("Invalid VDF: extra '}'")
            stack.pop()
        elif key is None:
            key = t[1]
        else:
            stack[-1][key] = t[1]
            key = None
    return stack[0]


def _get_ignore_case(d, key):
    for k, v in d.items():
        if k.lower() == key.lower():
            return v
    return None


# --- installation and libraries -----------------------------------------------------------------

def steam_folder():
    """Steam's folder (from the registry, then the usual paths) or None."""
    if sys.platform.startswith("win"):
        try:
            import winreg
            for root, key, name in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                         (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
                try:
                    with winreg.OpenKey(root, key) as k:
                        value_ = winreg.QueryValueEx(k, name)[0]
                    if value_ and os.path.isdir(value_):
                        return os.path.normpath(value_)
                except OSError:
                    continue
        except ImportError:
            pass
    for p in (r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"):
        if os.path.isdir(p):
            return p
    return None


def libraries(steam=None):
    """Folders of the Steam libraries (with 'steamapps')."""
    steam = steam or steam_folder()
    if not steam:
        return []
    output = [steam]
    try:
        with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
            data = read_vdf(f.read())
        folders = _get_ignore_case(data, "libraryfolders") or {}
        for v in folders.values():
            path = v.get("path") if isinstance(v, dict) else v
            if isinstance(path, str) and os.path.isdir(path):
                output.append(os.path.normpath(path))
    except (OSError, SteamError):
        pass
    seen, distinct = set(), []
    for p in output:
        key = os.path.normcase(os.path.abspath(p))
        if key not in seen:
            seen.add(key)
            distinct.append(os.path.normpath(p))
    return distinct


def _path_keys(p):
    """The comparable forms of a path: as written and resolved (junctions, links, 8.3 short names)."""
    variants = {os.path.normcase(os.path.abspath(p)).rstrip("\\/")}
    try:
        variants.add(os.path.normcase(os.path.realpath(p)).rstrip("\\/"))
    except (OSError, ValueError):
        pass
    return variants


def _manifests(steam=None):
    """(manifest path, its AppState, game folder) of every game in the libraries' appmanifest files."""
    for library in libraries(steam):
        app = os.path.join(library, "steamapps")
        try:
            names = os.listdir(app)
        except OSError:
            continue
        for name in names:
            if not (name.startswith("appmanifest_") and name.endswith(".acf")):
                continue
            path = os.path.join(app, name)
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    state = _get_ignore_case(read_vdf(f.read()), "AppState") or {}
            except (OSError, SteamError):
                continue
            installdir = state.get("installdir") if isinstance(state, dict) else None
            if not isinstance(installdir, str) or not installdir:
                continue
            yield path, state, os.path.join(app, "common", installdir)


def game_installed(game_folder, steam=None):
    """If the folder is a game installed by Steam: {'appid', 'name', 'manifest', 'language'}; otherwise None."""
    game = _path_keys(game_folder)
    for path, state, folder in _manifests(steam):
        if any(g == d or g.startswith(d + os.sep) for g in game for d in _path_keys(folder)):
            user = state.get("UserConfig") or {}
            mounted_config = state.get("MountedConfig") or {}
            return {"appid": state.get("appid"), "name": state.get("name"), "manifest": path,
                    "folder": os.path.normcase(os.path.abspath(folder)),
                    "language": user.get("language") or mounted_config.get("language")}
    return None


_FULLY_INSTALLED = 4  # bit of StateFlags in the appmanifest (it stays while an update is waiting)
# what Steam installs next to the games: recognized by name if Steam's cache does not say its type
_TOOL_NAMES = re.compile(
    r"^(proton( \d.*| experimental| hotfix| next)?|proton (easyanticheat|battleye) runtime|steam linux runtime.*|"
    r"steamworks (common|sdk|shared).*|source sdk base.*|steamvr|.*\b(redistributables?|dedicated server))$", re.I)


def installed_games(steam=None):
    """The games installed by Steam in all its libraries: [{'appid', 'name', 'folder'}] sorted by name; None if Steam
    is not there. Without Steam's tools (Proton, redistributables, dedicated servers...), the games not fully
    installed and those whose folder is missing."""
    steam = steam or steam_folder()
    if not steam:
        return None
    output, seen, ask_types = [], set(), True
    for _, state, folder in _manifests(steam):
        appid = str(state.get("appid") or "")
        name = str(state.get("name") or "").strip() or os.path.basename(folder)
        flags = str(state.get("StateFlags") or "")
        if flags.isdecimal() and not int(flags) & _FULLY_INSTALLED or _TOOL_NAMES.match(name):
            continue
        key = (appid, os.path.normcase(os.path.abspath(folder)))
        if key in seen or not os.path.isdir(folder):
            continue
        seen.add(key)
        if ask_types:
            try:
                info = _find_info(appid, steam)
                shared = info.get("common") if isinstance(info, dict) else None
                if isinstance(shared, dict) and str(shared.get("type", "")).lower() in ("tool", "config"):
                    continue
            except SteamError:  # Steam's cache is unreadable: the names are enough
                ask_types = False
        output.append({"appid": appid, "name": name, "folder": os.path.normpath(folder)})
    return sorted(output, key=lambda g: (g["name"].casefold(), g["folder"].casefold()))


def is_running():
    """True if Steam is open (steam.exe), None if it cannot be known."""
    try:
        from .system import windows_processes
        return any(os.path.basename(p).lower() == "steam.exe" for p in windows_processes())
    except (OSError, AttributeError, ImportError):
        return None


# --- the cache of the games' information (binary) -------------------------------------------------
# One file (appinfo.vdf, up to version 41 = 0x...29) or, from version 42 (0x...2A), 256 files: a game is in the one
# chosen by its appid (_shard_number). If both are there appinfo.vdf counts first: a Steam that uses the 256 files
# reads it, moves its content into them and deletes it, so it is there only if it is the newer one.

_V27, _V28, _V29, _V2A = 0x07564427, 0x07564428, 0x07564429, 0x0756442A
_SHARDS = 256
_CACHE = {}  # {path of a file: ((date, size), (bytes, keys, records, already read))}: read again only if it changes
READ_ATTEMPTS = 4  # Steam may be rewriting its cache while we read it: a file that does not add up is read again
READ_PAUSE = 0.15  # seconds between two attempts


def _binary_kv(data, pos, keys, depth=0):
    """Binary KeyValues: type (0 section, 1 string, 2 int32, 3 float, 7 uint64, 8/11 end)."""
    if depth > 64:
        raise SteamError("KeyValues nested too deeply")
    output = {}
    while True:
        kind = data[pos]
        pos += 1
        if kind in (8, 11):
            return output, pos
        if keys is not None:
            idx = struct.unpack_from("<i", data, pos)[0]
            if not 0 <= idx < len(keys):
                raise SteamError("KeyValues key outside the table: %d" % idx)
            name = keys[idx]
            pos += 4
        else:
            end = data.index(b"\x00", pos)
            name = data[pos:end].decode("utf-8", "replace")
            pos = end + 1
        if kind == 0:
            output[name], pos = _binary_kv(data, pos, keys, depth + 1)
        elif kind == 1:
            end = data.index(b"\x00", pos)
            output[name] = data[pos:end].decode("utf-8", "replace")
            pos = end + 1
        elif kind in (2, 4, 6):
            output[name] = struct.unpack_from("<i", data, pos)[0]
            pos += 4
        elif kind == 3:
            output[name] = struct.unpack_from("<f", data, pos)[0]
            pos += 4
        elif kind == 7:
            output[name] = struct.unpack_from("<Q", data, pos)[0]
            pos += 8
        elif kind == 10:
            output[name] = struct.unpack_from("<q", data, pos)[0]
            pos += 8
        else:
            raise SteamError("unknown KeyValues type: %d" % kind)


def _build_index(data):
    """(keys of the table or None, {appid: (start of the KeyValues, end of the record)}) of a file of the cache."""
    if len(data) < 16:
        raise SteamError("appinfo.vdf is too short")
    magic = struct.unpack_from("<I", data, 0)[0]
    if magic == _V2A:
        return _build_shard_index(data)
    if magic not in (_V27, _V28, _V29):
        raise SteamError("unknown appinfo.vdf format (0x%08x)" % magic)
    pos, keys, limit = 8, None, len(data)
    if magic >= _V29:
        table = struct.unpack_from("<q", data, 8)[0]
        if not 16 <= table <= len(data) - 4:
            raise SteamError("appinfo.vdf: key table outside the file")
        pos, limit = 16, table
        n = struct.unpack_from("<I", data, table)[0]
        keys, q = [], table + 4
        for _ in range(n):
            end = data.index(b"\x00", q)
            keys.append(data[q:end].decode("utf-8", "replace"))
            q = end + 1
    # after appid and size: info_state, last_updated, token, sha1, change_number, (from v28) binary sha1
    head = 4 + 4 + 8 + 20 + 4 + (20 if magic >= _V28 else 0)
    record = {}
    while pos + 8 <= limit:
        app, size = struct.unpack_from("<II", data, pos)
        if app == 0:
            break
        end = pos + 8 + size
        if end > limit or size <= head:
            raise SteamError("appinfo.vdf: record %d truncated" % app)
        record[app] = (pos + 8 + head, end)
        pos = end
    return keys, record


def _shard_number(app):
    """Which of the 256 files holds a game: the lowest byte of its appid mixed as at the end of MurmurHash3."""
    h = app & 0xFFFFFFFF
    h = (h ^ h >> 16) * 0x85EBCA6B & 0xFFFFFFFF
    h = (h ^ h >> 13) * 0xC2B2AE35 & 0xFFFFFFFF
    return (h ^ h >> 16) % _SHARDS


def _build_shard_index(data):
    """As _build_index, for one of the 256 files: header of 11 numbers, index of the games, keys, KeyValues. The
    checksums in the header are verified: a file half rewritten is not used."""
    if len(data) < 44:
        raise SteamError("appinfo.vdf is too short")
    magic, _, _, shards, n, index_size, n_keys, keys_size, body_size, index_crc, header_crc = \
        struct.unpack_from("<11I", data, 0)
    if shards != _SHARDS:
        raise SteamError("unknown appinfo.vdf format (0x%08x)" % magic)
    body = 44 + index_size + keys_size
    if body + body_size != len(data) or zlib.crc32(data[:40]) != header_crc or zlib.crc32(data[44:body]) != index_crc:
        raise SteamError("appinfo.vdf: the checksums do not match")
    keys = data[44 + index_size:body].decode("utf-8", "replace").split("\x00")[:-1]
    if len(keys) != n_keys:
        raise SteamError("appinfo.vdf: key table outside the file")
    record, pos = {}, 44
    for _ in range(n):  # appid, position and size of its data, size of the rest (a summary of them: not needed)
        app, start, size, summary = struct.unpack_from("<4I", data, pos)
        pos += 16 + summary
        # (the data starts with the SHA-1 of the KeyValues)
        if pos > 44 + index_size or size <= 20 or start + size > body_size:
            raise SteamError("appinfo.vdf: record %d truncated" % app)
        record[app] = (body + start + 20, body + start + size)
    return keys, record


def _cache_file(path):
    """(bytes, keys, records, already read) of a file of the cache; None if it is missing. SteamError if it is
    unreadable, also because Steam is writing it."""
    def date_and_size():
        st = os.stat(path)
        return st.st_mtime_ns, st.st_size
    try:
        before, known = date_and_size(), _CACHE.get(path)
        if known is not None and known[0] == before:
            return known[1]
        with open(path, "rb") as f:
            data = f.read()
        if date_and_size() != before or len(data) != before[1]:
            raise SteamError("appinfo.vdf changed while it was being read")
    except FileNotFoundError:
        _CACHE.pop(path, None)
        return None
    except OSError as e:
        raise SteamError("appinfo.vdf is unreadable (%s)" % (e.strerror or e)) from e
    try:
        keys, record = _build_index(data)
    except SteamError:
        raise
    except (struct.error, IndexError, ValueError, OverflowError) as e:
        raise SteamError("appinfo.vdf is unreadable (%s)" % e) from e
    cache = (data, keys, record, {})
    _CACHE[path] = (before, cache)
    return cache


def _single_file(steam):
    return os.path.join(steam, "appcache", "appinfo.vdf")


def _shard_file(steam, app):
    return os.path.join(steam, "appcache", "appinfo", "appinfo_%02x.vdf" % _shard_number(app))


def _shard_files(steam):
    folder = os.path.join(steam, "appcache", "appinfo")
    try:
        return [os.path.join(folder, n) for n in os.listdir(folder) if re.match(r"appinfo_[0-9a-f]{2}\.vdf$", n)]
    except OSError:
        return []


def _again(read):
    """The result of read(); on a SteamError it tries again shortly after (Steam may be writing its cache)."""
    for attempt in range(READ_ATTEMPTS):
        try:
            return read()
        except SteamError:
            if attempt == READ_ATTEMPTS - 1:
                raise
            time.sleep(READ_PAUSE)


def _record_info(cache, app):
    data, keys, record, read_items = cache
    if app not in read_items:
        start, end = record[app]
        if struct.unpack_from("<I", data, 0)[0] == _V2A and \
                hashlib.sha1(data[start:end]).digest() != data[start - 20:start]:
            raise SteamError("appinfo.vdf: the checksums do not match")
        try:
            kv, _ = _binary_kv(data[start:end], 0, keys)
        except SteamError:
            raise
        except (struct.error, IndexError, ValueError, RecursionError) as e:
            raise SteamError("appinfo.vdf: game %d unreadable (%s)" % (app, e)) from e
        read_items[app] = kv.get("appinfo", kv)
    return read_items[app]


def _find_info(appid, steam=None):
    """As app_info, with only one attempt."""
    steam = steam or steam_folder()
    try:
        app = int(appid)
    except (TypeError, ValueError):
        return None
    if not steam:
        return None
    error = None
    for path in (_single_file(steam), _shard_file(steam, app)):  # only the game's file, among the 256
        try:
            cache = _cache_file(path)
            if cache is not None and app in cache[2]:
                return _record_info(cache, app)
        except SteamError as e:
            _CACHE.pop(path, None)  # (also if only this game's data is wrong: the file is read again)
            error = error or e
    if error is not None:
        raise error
    return None


def app_info(appid, steam=None):
    """Information about a game from the Steam cache, or None. Raises SteamError if the cache is unreadable."""
    return _again(lambda: _find_info(appid, steam))


def has_cache(steam=None):
    """True if Steam's cache is there, in one of the two known layouts."""
    steam = steam or steam_folder()
    return bool(steam) and (os.path.isfile(_single_file(steam)) or bool(_shard_files(steam)))


def _whole_cache(steam=None):
    """The cache of all the games, as a list of (bytes, keys, records, already read): only appinfo.vdf if it is there,
    otherwise the 256 files, without the unreadable ones (SteamError if there is nothing else)."""
    steam = steam or steam_folder()
    if not steam:
        return []
    output, error = [], None
    for paths in ([_single_file(steam)], _shard_files(steam)):
        for attempt in range(READ_ATTEMPTS):
            waiting = []
            for path in paths:
                try:
                    cache = _cache_file(path)
                    if cache is not None:
                        output.append(cache)
                except SteamError as e:
                    waiting.append(path)
                    error = e
            paths = waiting
            if not paths or attempt == READ_ATTEMPTS - 1:
                break
            time.sleep(READ_PAUSE)
        if output:
            return output
    if error is not None:
        raise error
    return []


# --- game outside Steam recognized from its executables -----------------------------------------

# executables that do not identify a game: component installers, generic launchers, anti-cheat, crash reporters
_GENERIC_EXECUTABLES = re.compile(
    r"^(vc_?redist.*|visualcppredist.*|dotnetfx.*|ndp\d.*|dxsetup|dxwebsetup|oalinst|physx.*|.*prereq.*|"
    r".*redist.*|.*setup.*|.*install.*|unins\d*|.*crashhandler.*|.*crashreport.*|.*crashpad.*|"
    r"start_protected_game|launcher|game|play|start|run|main|app|client|bootstrap|easyanticheat.*|battleye.*|"
    r"be_service.*|eac_?launcher|notification_helper|.*webhelper.*|cefprocess|dowser|.*updater.*)\.exe$", re.I)
_NON_GAME_FOLDERS = {"_redist", "_commonredist", "redist", "redistributables", "directx", "vcredist", "support",
                       "install", "__installer", "installer", "installers", "prereqs", "prerequisites",
                       "easyanticheat", "battleye", "commonredist"}
_NOT_GAME = re.compile(r"\b(demo|prologue|playtest|trial|benchmark|dedicated server|sdk)\b", re.I)


def _folder_executables(folder):
    """{lowercase relative path with '/'} of the executables up to two subfolders deep (without installers)."""
    output = set()
    for root, dirs, files in os.walk(folder):
        rel = os.path.relpath(root, folder)
        level = 0 if rel == "." else rel.count(os.sep) + 1
        dirs[:] = [] if level >= 2 else [d for d in dirs if d.lower() not in _NON_GAME_FOLDERS]
        for f in files:
            if f.lower().endswith(".exe") and not _GENERIC_EXECUTABLES.match(f):
                output.add((f if rel == "." else os.path.join(rel, f)).replace(os.sep, "/").lower())
    return output


def _launch_path(value_):
    p = str(value_ or "").strip().strip('"').replace("\\", "/").lower()
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def _simplify(text):
    return re.sub(r"[^0-9a-z]", "", str(text or "").lower())


def similar_names(a, b):
    """True if two folder/game names look alike (equal or one inside the other, letters and digits only)."""
    a, b = _simplify(a), _simplify(b)
    if not a or not b:
        return False
    if min(len(a), len(b)) < 4:
        return a == b
    return a == b or a in b or b in a


def identify_from_executables(game_folder, steam=None):
    """Game NOT installed by Steam but known to Steam: compares the folder's executables with the launch paths
    of the games in the Steam cache (config/launch/*/executable), ignoring case.
    Cautious: no installers or generic names, an executable launched by several games does not count, no
    winner on a tie. {'appid', 'name', 'executable', 'installdir', 'similar_folder'} or None."""
    executables = _folder_executables(game_folder)
    if not executables:
        return None
    names = {e.rsplit("/", 1)[-1] for e in executables}
    candidates, repeats = {}, dict.fromkeys(names, 0)  # {appid: its file of the cache}
    for cache in _whole_cache(steam):
        data, _, record, _ = cache
        ordered = sorted((start, end, app) for app, (start, end) in record.items())
        starts = [x[0] for x in ordered]
        low = data.lower()
        for name in names:
            needle = name.encode("utf-8") + b"\x00"
            i = low.find(needle)
            while i >= 0 and repeats[name] <= 200:
                repeats[name] += 1
                k = bisect.bisect_right(starts, i) - 1
                if k >= 0 and i < ordered[k][1]:
                    candidates[ordered[k][2]] = cache
                i = low.find(needle, i + 1)
        del low
    names = {n for n in names if repeats[n] <= 200}
    launched_by = {}        # executable name -> {appids of the games that launch it}
    matches = {}  # appid -> {launch paths that exist in the folder}
    descriptions = {}
    base = os.path.basename(os.path.normpath(os.path.abspath(game_folder))).lower()
    deeper = {e.split("/", 1)[1] for e in executables if "/" in e}  # chosen folder = the one above the game
    for app, cache in candidates.items():
        try:
            info = _record_info(cache, app)
        except SteamError:
            continue
        shared = info.get("common") or {}
        if not isinstance(shared, dict):
            continue
        kind = str(shared.get("type", "")).lower()
        app_name = str(shared.get("name", ""))
        if kind not in ("game", "") or _NOT_GAME.search(app_name):
            continue
        config = info.get("config") or {}
        launches = config.get("launch") if isinstance(config, dict) else None
        if not isinstance(launches, dict):
            continue
        for entry in launches.values():
            path = _launch_path(entry.get("executable") if isinstance(entry, dict) else None)
            name = path.rsplit("/", 1)[-1]
            if not path.endswith(".exe") or name not in names:
                continue
            launched_by.setdefault(name, set()).add(app)
            if (path in executables or path in deeper or
                    (path.startswith(base + "/") and path[len(base) + 1:] in executables)):
                matches.setdefault(app, set()).add(path)
                descriptions[app] = (app_name, config.get("installdir"))
    valid_spots = {}
    for app, paths in matches.items():
        unique = {p for p in paths if len(launched_by.get(p.rsplit("/", 1)[-1], ())) == 1}
        if unique:
            valid_spots[app] = unique
    if not valid_spots:
        return None
    ranking = sorted(valid_spots.items(), key=lambda x: len(x[1]), reverse=True)
    if len(ranking) > 1 and len(ranking[0][1]) == len(ranking[1][1]):
        return None  # tie: better not to guess
    app, paths = ranking[0]
    app_name, installdir = descriptions[app]
    return {"appid": str(app), "name": app_name or None, "executable": sorted(paths)[0],
            "installdir": installdir if isinstance(installdir, str) else None,
            "similar_folder": similar_names(base, installdir) or similar_names(base, app_name)}


# --- languages ------------------------------------------------------------------------------------

def selectable_from_info(info):
    """Languages that can be chosen in Steam (Properties > General > Language): the depots' 'baselanguages' plus
    the languages of the per-language depots. The other official languages are chosen in the game."""
    depots = info.get("depots") or {}
    if not isinstance(depots, dict):
        return set()
    base = depots.get("baselanguages")
    languages = {x.strip().lower() for x in str(base).split(",") if x.strip()} if base else set()
    for depot in depots.values():
        if isinstance(depot, dict):
            config = depot.get("config")
            depot_language = config.get("language") if isinstance(config, dict) else None
            if depot_language:
                languages.add(str(depot_language).lower())
    return languages


def official_from_info(info):
    """{'italian': {'supported': True, 'subtitles': ..., 'full_audio': ...}, ...} or None if unknown."""
    shared = info.get("common") or {}
    if not isinstance(shared, dict):
        return None
    supported = shared.get("supported_languages")
    if isinstance(supported, dict) and supported:
        output = {}
        for name, details in supported.items():
            if isinstance(details, dict):
                output[name.lower()] = {k: str(v).lower() in ("1", "true") for k, v in details.items()}
        return output
    items = shared.get("languages")
    if isinstance(items, dict) and items:
        return {name.lower(): {"supported": str(v) == "1"} for name, v in items.items()}
    return None


def selectable_languages(appid, steam=None):
    info = app_info(appid, steam)
    return selectable_from_info(info) if info else None


def official_languages(appid, steam=None):
    info = app_info(appid, steam)
    return official_from_info(info) if info else None
