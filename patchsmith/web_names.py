"""The names of a web game written in its JSON data: rooms, items, enemies that the game also looks up.

    {"start": "Dark Forest", "rooms": {"Dark Forest": {"exits": {"north": "Old Mill"}}, "Old Mill": {...}}}

Translated in the file, "Dark Forest" is no longer among the rooms and the game stops. So a value that is also the name
of an object in the data, an id, or a text between quotes in the game's code stays in the original in the file, and
goes into the dictionary of the page (see adapter_webui), which translates it only where it is shown.
The same for a name written in a data file that is not translated (Finder: a small list of recipes, a table), and for
one the game may build the name of a picture or of a sound with (of_files): "img/" + name + ".png".
The language files are not touched by this: there the key is often the English sentence itself.
"""
import collections
import os
import re
import unicodedata

from . import adapter_csv, adapter_gamemaker, adapter_ink, adapter_webjson, adapter_webui, archive, interruption
from .adapter_gamemaker import read_original
from .text import _CJK, DETAIL, is_readable_text

OWN_NAMES = 3  # from this many on, the data that name their own objects are not a language file
MAX_CODE_NAME = 60  # longer texts written in the code are sentences, not names
MAX_WORDS = 6  # a longer text is a sentence too
MAX_DATA = 20 * 1024 * 1024  # a larger file is not a list written by the author of the game
SAME_FIELD = 3  # from this many names of one field on, the files named like them are not there by chance
TABLES = (".csv", ".tsv", ".txt")
_SENTENCE = re.compile("[.!?\u2026\u3002\uff01\uff1f][\"'\u201d\u2019)]*\\s*$")
_ITEMS, _PIECES = re.compile(r"[,;|\t\n]+"), re.compile(r"[,;|:=/<>()\[\]{}\t\n]+")
_AMOUNT = re.compile(r"^\d+\s*[x\u00d7*]?\s+|(?<!\s)(?:\s+[x\u00d7*]|\s*[:=*\u00d7])?\s*\d+%?$",
                     re.I)  # "3 Wood", "Wood x3"
_CELL = re.compile(r'"(?:[^"]|"")*"|[^,;|\t]+')
_NOT_DATA = re.compile(r"^(?:package(?:-lock)?|[\w.-]*manifest|[tj]sconfig)\.json$|read.?me|licen[sc]e|credits|"
                       r"changelog|requirements|copying|notice", re.I)
_MEDIA = re.compile(r"(?:\.(?:png|jpe?g|webp|gif|svg|bmp|avif|ogg|oga|m4a|mp3|wav|flac|aac|opus|webm|mp4|ogv)_?|"
                    r"\.rpgmv[pmo])$", re.I)  # (also those that RPG Maker encrypts)
_RUN = re.compile(r"[^\W\d_]+|\d+")
MAX_RUNS = 12  # the pieces of the name of a file that are looked at
_KEY = re.compile(r"[{,]\s*([^\W\d][\w$]*)\s*:")  # {Sword: 5, Shield: 2}
_SCRIPT = re.compile(r"<script\b[^>]*>(.*?)</script\s*>", re.S | re.I)


def in_data(data):
    """The names in the data of a JSON file: the keys of its objects and the values of the technical ones (id, type,
    key...). A key whose value is the key itself ({"Start": "Start"}) is a text, not a name."""
    found = set()

    def visit(node, key):
        if isinstance(node, dict):
            for k, v in node.items():
                if v != k:
                    found.add(k)
                visit(v, k)
        elif isinstance(node, list):
            for v in node:
                visit(v, key)
        elif isinstance(node, str) and key is not None and adapter_webjson.technical_key(key):
            found.add(node)

    visit(data, None)
    return found


def names_its_objects(data):
    """True if the texts of the data are also the names of other objects in it, as the exits of a room are the names of
    other rooms: data of the game, even if they look like a language file ({"section": {"key": "text"}})."""
    objects, texts = set(), set()

    def visit(node, above):
        for k, v in node.items():
            if isinstance(v, dict):
                objects.add(k)
                visit(v, above | {k})
            elif isinstance(v, str) and v != k and v not in above:  # ({"Options": {"title": "Options"}} is a text)
                texts.add(v)

    if isinstance(data, dict):
        visit(data, frozenset())
    return len(objects & texts) >= OWN_NAMES


def in_code(root, candidates):
    """Those of the candidates that are written in the game's code, except where the code only shows them."""
    candidates, found = {c for c in candidates if len(c) <= MAX_CODE_NAME}, set()
    reader = adapter_webui.Reader(root)
    for path in adapter_webui.web_files(root) if candidates else ():
        interruption.check()
        try:
            data = adapter_webui.read(path)
        except OSError:
            continue
        if data is None:
            continue
        code = reader.text(path, data)
        if not path.lower().endswith((".js", ".mjs")):
            code = "\n;\n".join(_SCRIPT.findall(code))
        found.update(candidates.intersection(_KEY.findall(code)))
        for text, shown in adapter_webui.js_literals(code, context=True):
            if not shown and len(text) <= 2 * MAX_CODE_NAME:
                found.update(candidates & {text, adapter_webui._decode(text)})
    return found


class Finder:
    """Looks for some names in the data files that the game reads by itself: recipes, quests, prices. Something that is
    a whole value there ("Iron Axe", also in a list: "Iron Axe:1, Wood x3") or a key is looked up by name."""

    def __init__(self, candidates):
        self.candidates, self.found = {c for c in candidates if len(c) <= MAX_CODE_NAME}, set()
        self._lower = collections.defaultdict(set)  # with more than one word the capitals may differ
        for c in self.candidates:
            if " " in c:
                self._lower[c.lower()].add(c)

    def value(self, text):
        text = text.strip()
        pieces = {text, text.strip(" \"'`-")}
        if len(text) <= 300 and not _SENTENCE.search(text):
            for separator in (_ITEMS, _PIECES):
                for piece in separator.split(text):
                    piece = piece.strip(" \"'`-")
                    pieces |= {piece, _AMOUNT.sub("", piece).strip()}
        for piece in pieces:
            if piece in self.candidates:
                self.found.add(piece)
            self.found |= self._lower.get(piece.lower(), set())

    def data(self, node, opened=lambda node: node):
        """The values and the keys of the data of a JSON file. opened: says what to read in place of a value. A text
        next to its translations ({"en": "Iron Axe", "it": "Ascia di ferro"}) is not a name that is looked up."""
        node = opened(node)
        if isinstance(node, str):
            self.value(node)
        elif isinstance(node, list):
            for v in node:
                self.data(v, opened)
        elif isinstance(node, dict):
            languages = {k for k, v in node.items() if isinstance(v, str) and adapter_csv.column_language(k)} \
                if any(k.lower().startswith("en") and adapter_csv.column_language(k) for k in node) else ()
            for k, v in node.items():
                if k in self.candidates:
                    self.found.add(k)
                self.found |= self._lower.get(k.lower(), set())
                if len(languages) < 2 or k not in languages:
                    self.data(v, opened)

    def table(self, text):
        """The lines and the cells of a .csv, .tsv or .txt file."""
        for line in text.splitlines():
            self.value(line)
            for cell in _CELL.findall(line):
                self.value(cell.replace('""', '"'))


def table_text(path, name):
    """The text of a .csv, .tsv or .txt file ('path': the file, or its backup; name: the one it has in the game), or
    None if it cannot be read or is a table of translations, where a name next to its translation is a text."""
    if name.lower().endswith(adapter_csv.EXTENSIONS) and adapter_csv.table(path):
        return None
    try:
        if os.path.getsize(path) > MAX_DATA:
            return None
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    try:
        return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def translations(paths):
    """Those of the paths that are the same file in several languages (texts/en.json, texts/de.json)."""
    families = {}
    for p in paths:
        code = adapter_gamemaker.path_language(p)
        if code:
            families.setdefault(adapter_gamemaker.family(p), {})[p] = code
    return {p for group in families.values() if len(set(group.values())) > 1 for p in group}


def in_other_files(root, done, candidates):
    """Those of the candidates that are in the data files that PatchSmith does not translate. done: the files of the
    game profile (normalized paths)."""
    from . import scan
    finder, paths = Finder(candidates), []
    for folder, dirs, files in os.walk(root) if candidates else ():
        dirs[:] = sorted(d for d in dirs if d.lower() not in scan.EXCLUDED_FOLDERS)
        paths += [os.path.join(folder, f) for f in sorted(files) if f.lower().endswith((".json",) + TABLES) and
                  adapter_webjson.MARKER not in f and not _NOT_DATA.search(f)]
    texts = translations([os.path.relpath(p, root).replace(os.sep, "/") for p in paths])
    for path in paths:
        if os.path.normcase(os.path.abspath(path)) in done or \
                os.path.relpath(path, root).replace(os.sep, "/") in texts:
            continue
        interruption.check()
        try:
            if not path.lower().endswith(".json"):
                finder.table(read_original(path, lambda p: table_text(p, path)) or "")
            elif os.path.getsize(path) <= MAX_DATA:
                data = read_original(path, adapter_webjson.JSONFile).data
                if not scan.engine_data(data) and not adapter_ink.is_story(data):
                    finder.data(data)
        except (OSError, ValueError, RecursionError):
            continue
    return finder.found


# --- the names of the files ------------------------------------------------------------------------------------------

def media(root):
    """The paths (from 'root', with /) of the pictures, the sounds and the movies, also those left in the archive."""
    found = [n for n in archive.names_in(root) if _MEDIA.search(n) and
             not adapter_webui.EXCLUDED_FOLDERS.intersection(n.lower().split("/"))]
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in adapter_webui.EXCLUDED_FOLDERS)
        at = os.path.relpath(folder, root).replace(os.sep, "/")
        found += [f if at == "." else at + "/" + f for f in files if _MEDIA.search(f)]
    return found


def stem(path):
    """The name of a picture or of a sound without its folder and its extension."""
    return _MEDIA.sub("", re.split(r"[/\\]", path)[-1])


def plain(name):
    """A name without capitals, spaces and signs, as the game can write it in the name of a file: "Old Mill" and
    old_mill are the same."""
    return "".join(_RUN.findall(unicodedata.normalize("NFC", name).lower()))


def data_files(root):
    """The names of the data files of the game (see plain): "rooms/" + exit + ".json"."""
    found = set()
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in adapter_webui.EXCLUDED_FOLDERS)
        found.update(plain(os.path.splitext(f)[0]) for f in files if f.lower().endswith((".json",) + TABLES)
                     and adapter_webjson.MARKER not in f and not _NOT_DATA.search(f))
    return found


def several(name):
    """True for a name that a file does not have by chance: two words, or three Japanese or Chinese characters."""
    return sum(any(map(str.isalpha, w)) for w in name.split()) > 1 or len(_CJK.findall(name)) > 2


def of_files(fields, files, written=(), strict=False):
    """Those of the names that the game may build the name of a file with. They are compared without capitals, spaces
    and signs: "Cellar Rat" is cellar_rat.png and CellarRat.png. With something else before or after (card_cellar_rat)
    a name must have more than one word, or SAME_FIELD names of its field must have their file.
    fields: {field: its names}; files: [(name without the extension, True if a single word is enough)]; written: the
    other values of the data. A file that they name (its id, "cellar_rat.png") is opened with them, not with the name.
    strict: only what leaves no doubt, in a game where the names would not be translated on the screen either."""
    keys = collections.defaultdict(set)
    for name in set().union(*fields.values()):
        if len(name) <= MAX_CODE_NAME and len(name.split()) <= MAX_WORDS and not _SENTENCE.search(name):
            key = plain(name)
            if len(key) > 1:
                keys[key].add(name)
    named = {stem(v) for v in written if _MEDIA.search(v)} if keys else ()
    whole, part = set(), set()
    for file, single in files if keys else ():
        if file in named:
            continue
        file = unicodedata.normalize("NFC", file)
        runs = list(_RUN.finditer(file))
        for i, first in enumerate(runs[:MAX_RUNS]):
            key = ""
            for last in runs[i:MAX_RUNS]:
                key += last.group().lower()
                raw = file[first.start():last.end()]
                for name in keys.get(key, ()):
                    if (single or several(name)) and (raw == name or raw not in written):
                        (whole if not i and last is runs[-1] else part).add(name)
    found = {n for n in whole if not strict or several(n)} | {n for n in part if not strict and several(n)}
    for names in fields.values():
        same = names & (whole | part)
        if len(same) >= SAME_FIELD and (not strict or 2 * len(same) >= len(names)):
            found |= same
    return found


def protect(profile, place, names, log=print):
    """Writes in the game profile which texts of the JSON files stay as they are: "keep" in their entries, "names" in
    those of the pages. place: {path in the profile: path on the disk}; names: those found in the data. True if they
    stay in the original language on the screen too, because the game has no page that PatchSmith knows."""
    texts, fields, written = {}, {}, set(names)
    for entry in profile["file"]:
        if entry.get("format", "json") != "json" or entry.get("localization") or entry.get("ink"):
            continue
        entry.pop("keep", None)
        try:
            data = read_original(place(entry["path"]), adapter_webjson.JSONFile).data
        except (OSError, ValueError):
            continue
        include = set(entry["include"])
        texts[entry["path"]] = set()
        for path, pattern, text in adapter_webjson.leaves(data):
            if pattern in include and path[-1:] != (text,) and is_readable_text(text):
                texts[entry["path"]].add(text)
                fields.setdefault((entry["path"], pattern), set()).add(text)
            else:
                written.add(text)
    pages = [entry for entry in profile["file"] if entry.get("format") == "web-ui"]
    values = set().union(*texts.values())
    found = values & names
    starts = [entry["path"] for entry in pages] or {p[:p.index("!/") + 2] + "x" if "!/" in p else "x" for p in texts}
    for root in sorted({os.path.dirname(place(p)) for p in starts}):
        found |= in_code(root, values - found)
    done = {os.path.normcase(os.path.abspath(place(entry["path"]))) for entry in profile["file"]}
    files = []
    for root in sorted({os.path.dirname(place(p)) for p in ["x"] + [
            p[:p.index("!/") + 2] + "x" for p in texts if "!/" in p]}) if values else ():
        found |= in_other_files(root, done, values - found)
        files += [(stem(p), True) for p in media(root)]
        data = data_files(root)
        found |= {v for v in values if len(v) <= MAX_CODE_NAME and plain(v) in data and (pages or several(v))}
    found |= of_files(fields, files, written, strict=not pages)
    for entry in profile["file"]:
        keep = texts.get(entry["path"], set()) & found
        if keep:
            entry["keep"] = sorted(keep)
    for entry in pages:
        entry.pop("names", None)
        if found:
            entry["names"] = sorted(found)
    if found and pages:
        log(DETAIL + "  %d names that the game also uses in its code stay the same in its files: they are translated "
            "on the screen" % len(found))
    elif found:
        log("  Names that the game also uses in its code, which stay in the original language: %d" % len(found))
    return bool(found) and not pages


NO_TEXTS, ONLY_LETTERS = "no_texts", "only_letters"


def left_in(profile, place):
    """What the script in the page cannot translate (see auto.LEFT_IN), or None. NO_TEXTS or ONLY_LETTERS: there is
    nothing to translate in the game, or only what is drawn with pictures of the letters."""
    reports = []
    for entry in profile["file"]:
        if entry.get("format") == "web-ui":
            reports.append({})
            adapter_webui.extract_texts(os.path.dirname(place(entry["path"])), report=reports[-1])
    if reports and len(reports) == len(profile["file"]) and all(r["nothing"] for r in reports):
        return ONLY_LETTERS if any(r["letters"] for r in reports) else NO_TEXTS
    return next((key for r in reports for key in ("large", "files", "letters", "drawn") if r[key]), None)
