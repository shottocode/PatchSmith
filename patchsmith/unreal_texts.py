"""Unreal games without .locres files (or with empty or small ones): their texts are in the cooked assets, and they
are translated without changing any asset.

Every text of Unreal has a namespace and a key, and while playing the engine looks for its translation in the .locres
of the folders listed in the game's configuration (LocalizationPaths: Unreal itself lists
<Project>/Content/Localization/Game for every game, also for those that never made that folder). So:
1. the assets of the paks and of the IoStore containers are read (unreal_assets, unreal_iostore) and give
   (namespace, key, source text);
2. adapter_unreal gets them as if the game had a .locres with its original texts (Assets), and puts the translated one
   in its patch pak, with the .locmeta that the game lacks. If the only folder already has a small .locres, the new
   one takes its place with the texts of both.

Left in the original language, and counted when possible: the texts without a key or fixed on purpose by the developer
(Unreal never looks them up), the names of the enumerations (a Blueprint can compare them as strings: translated they
could break the game), what looks like an identifier or a note of the developers, the texts of the engine and of its
plugins, those written in the game's program (.exe), and those that the game keeps as plain strings.

Reading a big game takes a while, so what was found is saved (memory/unreal/) and used again as long as the archives of
the game stay the same.
"""
import hashlib
import json
import os
import re
import struct
import threading
import time
import zlib

from . import interruption, language, oodle, unreal_assets, unreal_iostore
from .adapter_unreal import (_NON_LATIN_LANGS, MAGIC_LOCMETA, MAGIC_LOCRES, PAK_PREFIX, Pak, UnrealError, _paks,
                             _write_fstring, full_name, game_root, priority, read_locres, same_language_culture)
from .project import data_folder
from .text import protect

FORMAT = 2  # of the saved texts: to be increased when the reading rules change
MIN_TEXTS = 15  # fewer than these: the words of the game are surely elsewhere
MIN_SENTENCES = 5
MIN_PLAIN = 30  # sentences written as plain strings
REASON_NO_TEXTS = ("The game has no text files (.locres), and its data contains no texts that Unreal can translate, or "
                   "too few: the game keeps its texts in a format of its own.")
REASON_PLAIN = ("The game has no text files (.locres) and keeps most of its texts as plain strings inside its data: "
                "Unreal doesn't look up a translation for those, so PatchSmith can't translate them.")
REASON_NO_PATH = ("The game has no text files (.locres) and its settings leave no folder for them: Unreal would not "
                  "load a translation.")
REASONS = (REASON_NO_TEXTS, REASON_PLAIN, REASON_NO_PATH)
REASON_FROM_ASSETS = ("This game has no text files: the texts come from its data. Those written in the game's program, "
                      "or in a way that Unreal can't translate, stay in the original language.")
REASON_FROM_ASSETS_LEFT = ("This game has no text files: the texts come from its data. Those written in the game's "
                           "program, or in a way that Unreal can't translate (%d found), stay in the original "
                           "language.")

_L10N = re.compile(r"/Content/L10N/([^/]+)/", re.I)
_DEVELOPER_FOLDER = re.compile(r"/(?:developers|debug\w*|tests?|testing|whitebox\w*|gr[ae]ybox\w*|editor)/", re.I)
_DEVELOPER_NOTE = re.compile(r"\b(?:lorem ipsum|debug|placeholder|todo|dummy text|do not (?:set|use|translate))\b",
                             re.I)
_SAMPLE_WORDS = frozenset(("text block", "text", "test", "test text", "sample text", "default text", "some text",
                           "label", "button", "title", "description", "name", "none", "null", "new text", "input text",
                           "string"))
_GAME_FOLDER_WORDS = re.compile(r"^%GAMEDIR%/?", re.I)  # in the settings: the folder of the project
_LETTERS = re.compile(r"[^\W\d_]{2}|[\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
_IDENTIFIER = re.compile(r"[_@\\=|/]|\d|[a-z][A-Z]")
_ENGINE_NAMESPACES = ("umg", "slate", "engine", "inputkeys")


def is_text(source, sure=False):
    """True if a source text is probably shown to the player. sure: it comes from a string table, made for texts."""
    plain = re.sub(r"\[\[\d+\]\]", " ", protect(source)[0]).strip()
    if not _LETTERS.search(plain) or "://" in plain:
        return False
    words = plain.split()
    if sure:
        return len(words) > 1 or "_" not in plain
    if plain.lower() in _SAMPLE_WORDS or _DEVELOPER_NOTE.search(plain):
        return False
    if len(words) > 1 or not plain.isascii():
        return "_" not in plain or len(words) > 3
    word = plain.strip("!?.,:;()\"'")
    if _IDENTIFIER.search(word) or not word:
        return False
    return word.isupper() or word[0].isupper() or plain[-1] in "!?."


# --- .locres and .locmeta ---------------------------------------------------------------------------------------------

def source_hash(text):
    """The hash of a source text in a .locres: the CRC-32 of its UTF-16 units, each one taken as 4 bytes. Unreal shows
    a translation only if this is the hash of the text that the game has."""
    units = text.encode("utf-16-le", "surrogatepass")
    wide = bytearray(2 * len(units))
    wide[::4], wide[1::4] = units[::2], units[1::2]
    return zlib.crc32(wide)


def build_locres(entries):
    """A .locres (version 1, which every Unreal since 4.14 reads) with [(namespace, key, source)], every text being its
    own translation. An entry taken from another .locres has a fourth element: the hash of its source text there."""
    strings, namespaces = {}, {}
    for namespace, key, source, *known in entries:
        namespaces.setdefault(namespace, []).append((key, known[0] if known else source_hash(source),
                                                     strings.setdefault(source, len(strings))))
    body = struct.pack("<I", len(namespaces))
    parts = [body]
    for namespace, keys in namespaces.items():
        parts.append(_write_fstring(namespace) + struct.pack("<I", len(keys)))
        parts += [_write_fstring(key) + struct.pack("<Ii", hash_, i) for key, hash_, i in keys]
    body = b"".join(parts)
    return b"".join([MAGIC_LOCRES, b"\x01", struct.pack("<q", 25 + len(body)), body, struct.pack("<i", len(strings))] +
                    [_write_fstring(s) for s in strings])


def build_locmeta(culture, target, version):
    """The .locmeta that says which is the native culture; from version 1 also the cultures present."""
    data = MAGIC_LOCMETA + bytes((min(version, 1),)) + _write_fstring(culture)
    data += _write_fstring("%s/%s.locres" % (culture, target))
    return data + (struct.pack("<i", 1) + _write_fstring(culture) if version else b"")


# --- the archives of the game -----------------------------------------------------------------------------------------

def _containers(folder):
    """The .utoc files of the game (not those of the engine's programs), like _paks."""
    found = []
    for root, dirs, files in os.walk(folder):
        if "Engine" in os.path.relpath(root, folder).split(os.sep):
            dirs[:] = []
            continue
        found += [os.path.join(root, f) for f in files if f.lower().endswith(".utoc") and not f.startswith(PAK_PREFIX)]
    return sorted(found, key=priority)


def fingerprint(folder):
    """Changes when the archives of the game change: made with their sizes and with their indexes (the end of a .pak
    holds the hash of its index, a .utoc the hash of every file), so it takes an instant also on a big game."""
    h = hashlib.sha1()
    for path in _paks(folder) + _containers(folder):
        h.update(("%s:%d\n" % (os.path.basename(path), os.path.getsize(path))).encode("utf-8"))
        with open(path, "rb") as f:
            if path.lower().endswith(".pak"):
                f.seek(max(0, os.path.getsize(path) - 1024))
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    return h.hexdigest()


class _PakAssets:
    """The assets of a pak, in the order in which they are written."""

    def __init__(self, path):
        self.pak = Pak(path)
        entries = self.pak.entries
        self.names = sorted((n for n in entries if n.endswith((".uasset", ".umap"))), key=lambda n: entries[n].offset)
        self._files, self._local = [], threading.local()

    def full(self, name):
        return full_name(self.pak.mount, name)

    def read(self, name):
        """(classes of the asset, its data or None if it has no texts)."""
        file = getattr(self._local, "file", None)
        if file is None:  # (one for each thread: see oodle.together)
            file = self._local.file = open(self.pak.path, "rb")
            self._files.append(file)
        head = self.pak.read_file(name, file)
        classes = unreal_assets.uasset_classes(head)
        if not unreal_assets.may_have_texts(classes, name):
            return classes, None
        described = b"Property\x00" in head  # the properties have their names (always in Unreal 4)
        if described and classes is not None and b"TextProperty\x00" not in head and "StringTable" not in classes \
                and not any(c.endswith("GeneratedClass") for c in classes):
            return classes, None
        body = name.rsplit(".", 1)[0] + ".uexp"  # (before Unreal 4.16 everything is in the .uasset)
        return classes, self.pak.read_file(body, file) if body in self.pak.entries else head

    def close(self):
        for file in self._files:
            file.close()
        self._files, self._local = [], threading.local()


class _ContainerAssets:
    def __init__(self, path, objects):
        self.container, self.objects = unreal_iostore.Container(path), objects
        if self.container.count > 1 and not self.container.names:
            raise unreal_iostore.IoStoreError("%s has no list of its files" % os.path.basename(path))
        self.names = sorted((n for n in self.container.names if n.endswith((".uasset", ".umap"))),
                            key=self.container.position)

    def full(self, name):
        return name

    def read(self, name):
        chunk = self.container.names[name]
        head = self.container.read_chunk(chunk, unreal_iostore.HEAD)
        classes = unreal_iostore.package_classes(head, self.objects)
        if not unreal_assets.may_have_texts(classes, name):
            return classes, None
        return classes, head if len(head) < unreal_iostore.HEAD else self.container.read_chunk(chunk)

    def close(self):
        self.container.close()


def _archives(folder, skipped):
    """The readable archives of the game, those with a lower priority first. The others (encrypted, damaged) go into
    'skipped' as 'name: reason'."""
    found, objects, containers = [], {}, _containers(folder)
    for path in _paks(folder) + containers:
        try:
            if path in containers and os.path.basename(path).lower() == "global.utoc":
                container = unreal_iostore.Container(path)
                try:
                    objects = unreal_iostore.script_objects(container)
                finally:
                    container.close()
        except (unreal_iostore.IoStoreError, OSError) as e:
            skipped.append("%s: %s" % (os.path.basename(path), e))
    for path in _paks(folder) + containers:
        if path in containers and os.path.basename(path).lower() == "global.utoc":
            continue
        try:
            found.append(_ContainerAssets(path, objects) if path in containers else _PakAssets(path))
        except (UnrealError, unreal_iostore.IoStoreError, OSError, struct.error, ValueError) as e:
            skipped.append("%s: %s" % (os.path.basename(path), e))
    return found


# --- where Unreal looks for the translations --------------------------------------------------------------------------

def _project(folder):
    """The name of the project: the folder that contains Content/Paks."""
    for path in _paks(folder) + _containers(folder):
        root = game_root(path)
        rel = os.path.relpath(path, root).replace(os.sep, "/").split("/")
        if len(rel) > 2 and rel[1].lower() == "content":
            return rel[0]
    return None


def localization_paths(texts, project):
    """The folders of the game's texts according to the contents of its Game.ini files, in the order in which Unreal
    reads them (+ adds, - removes, ! empties); those of the engine are left out. Without files, the one of Unreal's
    own BaseGame.ini."""
    if not texts:
        return ["%s/Content/Localization/Game" % project]
    paths = []
    for text in texts:
        section = ""
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("["):
                section = line.strip("[]").lower()
            m = re.match(r"([+.!-]?)LocalizationPaths\s*(?:=\s*(.*))?$", line, re.I)
            if section != "internationalization" or not m:
                continue
            path = (m.group(2) or "").strip().strip('"').replace("\\", "/").rstrip("/")
            path = _GAME_FOLDER_WORDS.sub(project + "/", path)
            while path.startswith("../"):
                path = path[3:]
            if m.group(1) == "!":
                paths = []
            elif m.group(1) == "-":
                paths = [p for p in paths if p != path]
            elif path.lower().startswith(project.lower() + "/") and path not in paths:
                paths.append(path)
    return paths


def _settings(folder, project):
    """(the texts of the game's Game.ini files, the version of the .locmeta files of its Unreal, the .locmeta and
    .locres files of the game)."""
    wanted = ["engine/config/basegame.ini", "%s/config/defaultgame.ini" % project.lower(),
              "%s/config/windows/windowsgame.ini" % project.lower()]
    texts, version, own = {}, 0, set()
    for path in _paks(folder):
        try:
            pak = Pak(path)
        except (UnrealError, OSError, struct.error, ValueError):
            continue
        for name in pak.entries:
            full = full_name(pak.mount, name)
            try:
                if full.lower() in wanted:
                    texts[full.lower()] = pak.read_file(name).decode("utf-8-sig", "replace")
                elif full == "Engine/Content/Localization/Engine/Engine.locmeta":
                    version = max(version, pak.read_file(name)[16])
                elif full.endswith((".locmeta", ".locres")):
                    own.add(full)
            except (UnrealError, OSError, zlib.error, IndexError):
                continue
    return [texts[w] for w in wanted if w in texts], version, own


def _locmeta(name):
    """The name of the .locmeta of a .locres: <folder of the target>/<target>.locmeta."""
    return "%s/%s.locmeta" % (name.rsplit("/", 2)[0], name.rsplit("/", 1)[1][:-7])


# --- reading ----------------------------------------------------------------------------------------------------------

class Assets:
    """The texts of the game's assets in place of the .locres that it does not have: what adapter_unreal uses of a Pak
    (read_file gives the .locres with the original texts), plus the files to be added to the translation pak. own: the
    small .locres of the game (see find_locres) that has the same name, whose texts stay in the new one."""

    def __init__(self, pak, data, own=None):
        self.path, self.version, self.mount = pak.path, pak.version, pak.mount
        self.compression_slots, self.method_width = pak.compression_slots, pak.method_width
        self.data, self.name = data, data["name"]
        self.fingerprint = data["fingerprint"]
        self.own = []
        if own:
            info = read_locres(own[0].read_file(own[1]))
            self.own = [(namespace, key, info["strings"][i][0], hash_)
                        for (namespace, key, i), hash_ in zip(info["keys"], info["hashes"])]
        self.own_keys = [k[:2] for k in self.own]
        self.count = len(data["texts"])
        self.extra = {}
        if data["locmeta"] is not None:
            target = data["name"].rsplit("/", 1)[1][:-7]
            self.extra[_locmeta(data["name"])] = build_locmeta(data["culture"], target, data["locmeta"])
        self._locres = None

    def read_file(self, name):
        if name != self.name:
            raise KeyError(name)
        if self._locres is None:
            self._locres = build_locres(self.own + self.data["texts"])
        return self._locres


def _saved(folder):
    key = hashlib.sha1(os.path.normcase(os.path.abspath(folder)).encode("utf-8", "surrogatepass")).hexdigest()[:16]
    return data_folder("memory", "unreal", key + ".json")


def _read_saved(folder, now):
    try:
        with open(_saved(folder), encoding="utf-8") as f:
            data = json.load(f)
        if data["format"] == FORMAT and data["fingerprint"] == now and all(len(x) == 3 for x in data["texts"]):
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def _save(folder, data):
    path = _saved(folder)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError:  # only to save time: the next time the game is read again
        pass


def scan(folder, culture, log=print, skipped=None):
    """({(namespace, key): source}, {why: how many}) of the texts in the game's assets that can be translated, for the
    game played in 'culture'. The reasons: "fixed" (no key, or fixed by the developer), "names" (of an enumeration),
    "plain" (sentences that are plain strings)."""
    skipped = [] if skipped is None else skipped
    archives = _archives(folder, skipped)
    total, done, told = sum(len(a.names) for a in archives) or 1, 0, time.monotonic()
    shown = set()
    found, localized, left, unreadable = {}, {}, {"fixed": set(), "names": set(), "plain": set()}, 0

    def wanted(archive):
        nonlocal done
        for name in archive.names:
            done += 1
            full = archive.full(name)
            own = _L10N.search(full)
            if not (full.startswith("Engine/") or _DEVELOPER_FOLDER.search(full) or
                    own and not language.same_language(own.group(1), culture)):
                yield name

    with oodle.together() as read:
        for archive in archives:
            for name, result in read(archive.read, wanted(archive)):
                interruption.check()
                if time.monotonic() - told > 10:
                    told = time.monotonic()
                    log("  Reading the game's data: %d%%" % (100 * done // total))
                if getattr(result, "code", None):  # a compression that is not supported: the game is refused
                    raise UnrealError(str(result), result.code) from result
                if isinstance(result, (UnrealError, unreal_iostore.IoStoreError, OSError, struct.error, zlib.error,
                                       IndexError, KeyError)):
                    unreadable += 1
                    continue
                if isinstance(result, Exception):
                    raise result
                classes, data = result
                if data is None:
                    continue
                own = _L10N.search(archive.full(name))
                table = classes is not None and "StringTable" in classes
                texts, fixed = (unreal_assets.string_table(data), []) if table else unreal_assets.texts(data)
                if classes is not None and unreal_assets.ENUM in classes:
                    left["names"].update(s for _, _, s in texts)
                    continue
                left["fixed"].update(s for s in fixed if is_text(s))
                left["plain"].update(unreal_assets.sentences(data))
                shown.update(s for _, _, s in texts)
                for namespace, key, source in texts:
                    if namespace.lower() not in _ENGINE_NAMESPACES and is_text(source, table):
                        # (the version of an asset made for the language being played is the one that is loaded, and
                        # that of a patch pak, which comes later, takes the place of the older one)
                        (localized if own else found)[(namespace, key)] = source
            archive.close()
    if unreadable:
        log("  ! %d files of the game's data could not be read (skipped)" % unreadable)
    found.update(localized)
    left["plain"] -= shown
    return found, {k: len(v) for k, v in left.items()}


def _localized_cultures(folder):
    """The languages that have their own version of some assets (Content/L10N/<language>/)."""
    return {m.group(1) for archive in _archives(folder, [])
            for m in (_L10N.search(archive.full(n)) for n in archive.names) if m}


def _latin(text):
    """False if the text is mostly written in another alphabet."""
    systems = [x for x in map(language._writing_system, text) if x]
    return systems.count("latin") * 2 >= len(systems)


def _read(folder, project, present, log, skipped):
    """What sources() saves: the texts of the assets and the .locres in which they go: an empty one, or else a new one
    in a folder that has none (never in the place of an official translation), or else the one of the game that already
    has a few texts. None if there is no folder for it."""
    settings, version, own = _settings(folder, project)
    empty = [x for x in present if not _has_texts(x)]
    if empty:
        name, culture = empty[0][1], empty[0][3]
    else:
        culture = present[0][3] if present else same_language_culture("en", _localized_cultures(folder)) or "en"
        names = ["%s/%s/%s.locres" % (p, culture, p.rsplit("/", 1)[1]) for p in localization_paths(settings, project)]
        name = next((n for n in names if n not in own), None) or \
            next((n for n in names if n in {x[1] for x in present}), None)
        if name is None and not present:
            raise UnrealError(REASON_NO_PATH, "NOT_SUPPORTED")
    found, left = scan(folder, culture, log, skipped)
    known = {k[:2] for pak, n, _, _ in present for k in read_locres(pak.read_file(n))["keys"]}
    texts = [[n, k, s] for (n, k), s in found.items() if (n, k) not in known]
    detected, _reason = language.detect(sorted({s for _, _, s in texts}))
    if detected.split("-")[0] not in _NON_LATIN_LANGS:
        texts = [x for x in texts if _latin(x[2])]  # (the others are notes of the developers, or of another version)
    return {"format": FORMAT, "name": name, "culture": culture, "language": detected, "texts": texts, "left": left,
            "locmeta": None if empty or name is None or _locmeta(name) in own else version, "skipped": skipped}


def _has_texts(source):
    return any(any(c.isalpha() for c in s) for s, _ in read_locres(source[0].read_file(source[1]))["strings"])


def sources(folder, present=(), count=0, log=print, skipped=None):
    """The texts of the game's assets in the form of adapter_unreal.find_locres: [(Assets, name of the .locres to add,
    target, original language)], after the .locres of the game that do hold some texts. present: all those found in the
    game, with 'count' different texts. UnrealError with the reason if nothing can be translated this way."""
    paks = [p for p in _paks(folder) if _readable(p)]
    project = _project(folder)
    if not paks or not project:
        raise UnrealError(REASON_NO_TEXTS, "NOT_SUPPORTED")
    now = fingerprint(folder)
    data = _read_saved(folder, now)
    if data is None or present and data["culture"] not in {x[3] for x in present}:  # (now for another language)
        log("  The game has no text files (.locres), or almost empty ones: I'm looking for the texts in its data (on a "
            "big game it takes a few minutes)...")
        data = _read(folder, project, present, log, [])
        data["fingerprint"] = now
        _save(folder, data)
    if skipped is not None:
        skipped += [x for x in data.get("skipped", ()) if x not in skipped]
    unique, left = {s for _, _, s in data["texts"]}, data["left"]
    if left["plain"] >= MIN_PLAIN and left["plain"] > 2 * _sentences(unique):
        # (in a game with more texts of its own they are just notes)
        raise UnrealError(REASON_PLAIN if left["plain"] > count else REASON_NO_TEXTS, "NOT_SUPPORTED")
    if len(unique) < max(MIN_TEXTS, 2 * count) or \
            sum(1 for s in unique if len(s.split()) > 2 or not s.isascii()) < MIN_SENTENCES:
        raise UnrealError(REASON_NO_TEXTS, "NOT_SUPPORTED")
    if data["name"] is None:
        raise UnrealError(REASON_NO_PATH, "NOT_SUPPORTED")
    log("  Texts found in the game's data: %d (%d that Unreal can't translate and %d names of lists of values stay as "
        "they are)" % (len(unique), left["fixed"] + left["plain"], left["names"]))
    assets = Assets(Pak(next((p for p in paks if "global" not in os.path.basename(p).lower()), paks[0])), data,
                    next((x for x in present if x[1] == data["name"] and _has_texts(x)), None))
    return [x for x in present if x[1] != data["name"] and _has_texts(x)] + \
        [(assets, data["name"], data["name"].rsplit("/", 1)[1][:-7], data["language"])]


def _sentences(texts):
    return sum(1 for s in texts if s.count(" ") >= 3 and s.rstrip('"')[-1:] in ".!?")


def mostly_plain(found):
    """True if the assets ('found': see sources) hold more sentences as plain strings than those translated."""
    data = next((x[0].data for x in found if isinstance(x[0], Assets)), None)
    return data is not None and data["left"]["plain"] >= MIN_PLAIN \
        and data["left"]["plain"] > _sentences({s for _, _, s in data["texts"]})


def reason(found):
    """What to tell the player after translating the texts of the assets ('found': see sources), "" for the others."""
    left = next((x[0].data["left"] for x in found if isinstance(x[0], Assets)), None)
    if left is None:
        return ""
    n = left["fixed"] + left["plain"]
    return REASON_FROM_ASSETS_LEFT % n if n else REASON_FROM_ASSETS


def _readable(path):
    try:
        Pak(path)
        return True
    except (UnrealError, OSError, struct.error, ValueError):
        return False
