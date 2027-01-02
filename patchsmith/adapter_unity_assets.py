"""Unity games with text tables of their own: JSON files (TextAsset) inside the game's data.

Many small Unity games keep their texts in a JSON of the project's "Resources" folder instead of using Unity
Localization. In the built game it is a TextAsset, in resources.assets or sharedassetsN.assets, loose or packed in
data.unity3d. This module recognizes three shapes, by their contents and never by the name of the game:
- a field for each language: {"key": "use", "ko": "사용", "en": "Use"}, also {"descriptionKo": ..., "descriptionEn": ...};
- a block for each language: {"languages": [{"code": "ko", ...}, {"code": "en", ...}]} or {"en": {...}, "ko": {...}};
- a file for each language: the TextAssets "en" and "ko", or "texts_en" and "texts_ko", or with the code inside.
At least two languages are needed: that is how a text is told from an identifier (in a block or a file, a string
that is the same in all the other languages is not for the player).

PatchSmith writes the translation in the place of the source language, so it works with every way of drawing the
texts (also IMGUI, which XUnity cannot translate in IL2CPP games) and without mods. Only the translated strings
change. If the new JSON is longer, first the spaces between its elements are removed; if that is not enough, the
object goes to the end of its file and only its position in the table of objects changes. In data.unity3d only the
blocks touched are rewritten (not compressed, Unity reads them all the same); the others are copied as they are.
"""
import bisect
import collections
import io
import json
import os
import re
import struct

from . import interruption, language, unityfs
from .adapter_unity_loc import _LANGUAGE_NAMES

TEXT_ASSET = 49  # Unity's class number
MAX_ASSET = 16 * 1024 * 1024  # a larger TextAsset is not a text table
MAX_FILE = 1536 * 1024 * 1024  # a larger file is not rewritten: it is held in memory
MAX_DEPTH = 40
BLOCK = 128 * 1024  # size of UnityFS blocks
MIN_TEXTS = 50  # fewer texts than this: not the game's texts, only a part (e.g. the achievements)
# from this many on, the tables are those of the whole game (see adapter_unity.whole_game_tables), unless the game's
# files have many sentences outside them (see auto._many_beside_tables)
WHOLE_GAME = 300
MAX_INNER_BLOCK = 64 * 1024 * 1024  # a larger compressed block is not kept in memory only to look for tables
_KNOWN_FLAGS = 0x3FF  # of UnityFS: others mean an archive encrypted by the developers

_ALIASES = {"jp": "ja", "kr": "ko", "cn": "zh-CN", "tw": "zh-TW", "ua": "uk", "cz": "cs", "zhcn": "zh-CN",
            "zhtw": "zh-TW", "zhhans": "zh-CN", "zhhant": "zh-TW", "zh-hans": "zh-CN", "zh-hant": "zh-TW",
            "chs": "zh-CN", "cht": "zh-TW", "ptbr": "pt-BR", "ptpt": "pt", "pt-pt": "pt", "enus": "en", "en-us": "en",
            "engb": "en", "en-gb": "en", "eng": "en", "jpn": "ja", "kor": "ko", "ger": "de", "fre": "fr", "spa": "es",
            "rus": "ru", "ita": "it", "chinese": "zh-CN", "simplifiedchinese": "zh-CN", "chinesesimplified": "zh-CN",
            "traditionalchinese": "zh-TW", "chinesetraditional": "zh-TW", "brazilian": "pt-BR",
            "portuguesebrazil": "pt-BR", "zh": "zh-CN"}
_CODES = dict({c.lower(): c for c in language.NAMES}, **{n: c for n, c in _LANGUAGE_NAMES.items() if len(n) > 3},
              **_ALIASES)
# codes that are also common words or names of fields ("id", "no", "it"): alone they do not prove a table of languages
_WEAK = {"id", "no", "is", "it", "he", "hi", "da", "my", "so", "am", "be", "et", "el", "to", "as", "or"}
_MARKERS = ("code", "language", "lang", "locale", "languagecode", "localecode", "culture")
_NOT_TEXT = {"key", "id", "guid", "uuid", "icon", "sprite", "image", "audio", "sound", "file", "path", "prefab",
             "color", "colour", "font", "nativename", "native_name", "scene", "tag", "type"}
_SPACE = re.compile(r"[ \t\r\n]*")
_SCALAR = re.compile(r"-?\d[\d.eE+-]*|true|false|null|NaN|-?Infinity")
_LONG_NAME = re.compile("(?i)(%s)$" % "|".join(sorted((re.escape(n) for n in _CODES if len(n) > 5 and n.isalpha()),
                                                      key=len, reverse=True)))


# --- JSON, with the position of each string --------------------------------------------------------------------

class _String:
    __slots__ = ("value", "start", "end")

    def __init__(self, value, start, end):
        self.value, self.start, self.end = value, start, end


def _parse(s, i, strings, depth=0):
    """The JSON element at position i: (_String, dict, list or None for numbers and constants, end). The strings that
    are values (not the names of the fields) also go into 'strings', in the order of the file."""
    if depth > MAX_DEPTH:
        raise ValueError("JSON too deep")
    i = _SPACE.match(s, i).end()
    c = s[i:i + 1]
    if c == '"':
        value, end = json.decoder.scanstring(s, i + 1, False)
        strings.append(_String(value, i, end))
        return strings[-1], end
    if c in ("{", "["):
        out, close, first = ({} if c == "{" else []), "}" if c == "{" else "]", True
        i += 1
        while True:
            i = _SPACE.match(s, i).end()
            if s[i:i + 1] == close:
                return out, i + 1
            if not first:
                if s[i:i + 1] != ",":
                    raise ValueError("invalid JSON at %d" % i)
                i = _SPACE.match(s, i + 1).end()
                if s[i:i + 1] == close:  # (a comma before the end: some readers accept it)
                    return out, i + 1
            first = False
            if c == "{":
                if s[i:i + 1] != '"':
                    raise ValueError("invalid JSON at %d" % i)
                name, i = json.decoder.scanstring(s, i + 1, False)
                i = _SPACE.match(s, i).end()
                if s[i:i + 1] != ":":
                    raise ValueError("invalid JSON at %d" % i)
                out[name], i = _parse(s, i + 1, strings, depth + 1)
            else:
                element, i = _parse(s, i, strings, depth + 1)
                out.append(element)
    m = _SCALAR.match(s, i)
    if not m:
        raise ValueError("invalid JSON at %d" % i)
    return None, m.end()


def _compact(s, spans):
    """The JSON without the spaces between its elements. spans: [(start, end)] of all its strings, also the names."""
    out, last = [], 0
    for a, b in spans:
        out += [re.sub(r"[ \t\r\n]+", "", s[last:a]), s[a:b]]
        last = b
    return "".join(out + [re.sub(r"[ \t\r\n]+", "", s[last:])])


def _all_strings(s):
    """[(start, end)] of all the strings of a valid JSON, names of the fields included."""
    spans, i = [], s.find('"')
    while i >= 0:
        _value, end = json.decoder.scanstring(s, i + 1, False)
        spans.append((i, end))
        i = s.find('"', end)
    return spans


# --- which strings are in which language -----------------------------------------------------------------------

def language_of(word):
    """The language code of a word ("en", "zhCN", "pt_BR", "English"), or None."""
    w = (word or "").strip().lower().replace("_", "-")
    return _CODES.get(w)


def _split(name):
    """("description", "en") for "descriptionEn", "description_en" or "DescriptionEnglish"; ("", "en") for "en"; None
    if the name does not end with a language."""
    whole = language_of(name)
    if whole:
        return "", whole
    m = _LONG_NAME.search(name)
    if m and m.start():
        return name[:m.start()].rstrip("_-. ("), language_of(m.group(1))
    for n in (7, 5, 4, 3, 2):
        stem, end = name[:-n], name[-n:]
        if stem and (stem[-1] in "_-. /" or (end[0].isupper() and stem[-1].islower())) and language_of(end):
            return stem.rstrip("_-. /"), language_of(end)
    return None


def _proven(codes):
    """True if these codes are really languages, and not fields that happen to be called like one."""
    return len(codes) > 2 or (len(codes) == 2 and any(c.lower() not in _WEAK and not language.same_language(c, "en")
                                                     for c in codes))


def _strings_in(node, name=""):
    """(name of the field, _String) of all the strings inside an element."""
    if isinstance(node, _String):
        yield name, node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from _strings_in(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _strings_in(v, name)


class _Finder:
    """The texts in the source language (units) and how many texts each language has (languages)."""

    def __init__(self, origin):
        self.origin, self.units, self.languages = origin, [], collections.Counter()

    def _is_text(self, s):
        return any(c.isalpha() for c in s.value) and not re.match(r"^(?:https?://|#[0-9A-Fa-f]{6,8}$)", s.value)

    def pack(self, versions):
        """versions: {code: element} with the same texts in several languages, in blocks or files."""
        values = {c: {s.value for _, s in _strings_in(v)} for c, v in versions.items()}
        mine = language.best(versions, self.origin)
        for code, element in versions.items():
            others = [v for c, v in values.items() if c != code]
            texts = [s for name, s in _strings_in(element) if name.lower() not in _NOT_TEXT
                     and name.lower() not in _MARKERS and self._is_text(s) and not all(s.value in v for v in others)]
            self.languages[code] += len(texts)
            if code == mine:
                self.units += texts

    def walk(self, node):
        if isinstance(node, list):
            blocks = {}
            for v in node:
                code = _marked(v)
                if code:
                    blocks.setdefault(code, v)
            if len(blocks) == len(node) and _proven(blocks):
                self.pack(blocks)
                return
            for v in node:
                self.walk(v)
        elif isinstance(node, dict):
            groups, taken = {}, set()
            for name, v in node.items():
                parts = _split(name) if isinstance(v, (_String, dict, list)) else None
                if parts:
                    groups.setdefault((parts[0], type(v)), {}).setdefault(parts[1], (name, v))
            for (_stem, kind), versions in groups.items():
                if not _proven(versions):
                    continue
                taken.update(name for name, _ in versions.values())
                if kind is not _String:
                    self.pack({c: v for c, (_, v) in versions.items()})
                    continue
                mine = language.best(versions, self.origin)
                for code, (_name, v) in versions.items():
                    if code in _WEAK and " " not in v.value:  # "id": "FORGE20": the name of the entry
                        continue
                    if self._is_text(v):
                        self.languages[code] += 1
                        if code == mine:
                            self.units.append(v)
            for name, v in node.items():
                if name not in taken:
                    self.walk(v)


def _marked(node):
    """The language a block says it is in ({"code": "ko", ...}), or None."""
    if isinstance(node, dict):
        for name, v in node.items():
            if name.lower() in _MARKERS and isinstance(v, _String):
                return language_of(v.value)
    return None


# --- the game's files --------------------------------------------------------------------------------------------

class _Asset:
    __slots__ = ("node", "table", "object", "name", "start", "size", "text", "strings", "root")


class AssetsFile:
    """The text tables in a file of the game: data.unity3d or a loose serialized file. texts() gives those in the
    source language, serialize(translations) the whole file with the translations. A position is (inner file, object,
    number of the string in its JSON): it stays the same in the rewritten file (see reread)."""

    def __init__(self, path_or_data, origin):
        self.source, self.origin, self.assets = path_or_data, origin, []
        with self._open() as f:
            self._read_nodes(f)
        finder = _Finder(origin)
        whole, by_name, by_mark = set(), {}, {}
        for a in self.assets:  # a file for each language: by its name or by the code it has inside
            code, parts = _marked(a.root), _split(a.name)
            if code:
                by_mark.setdefault(frozenset(a.root), {}).setdefault(code, a)
            elif parts:
                by_name.setdefault(parts[0], {}).setdefault(parts[1], a)
        for versions in list(by_mark.values()) + list(by_name.values()):
            if _proven(versions):
                finder.pack({c: a.root for c, a in versions.items()})
                whole.update(id(a) for a in versions.values())
        for a in self.assets:
            if id(a) not in whole:
                finder.walk(a.root)
        self.languages = finder.languages
        chosen = {id(s) for s in finder.units}
        self._units = [((a.node, a.object.path_id, k), s.value) for a in self.assets
                       for k, s in enumerate(a.strings) if id(s) in chosen]

    def _open(self):
        return io.BytesIO(self.source) if isinstance(self.source, (bytes, bytearray)) else open(self.source, "rb")

    def _read_nodes(self, f):
        """The TextAssets with a JSON inside, reading only the parts of the file that are needed."""
        f.seek(0, 2)
        self.size = f.tell()
        f.seek(0)
        self.index = None
        if f.read(8) == b"UnityFS\x00":
            self.index = unityfs.Index(f)
            if self.index.markers & ~_KNOWN_FLAGS:
                raise unityfs.UnityError("this data.unity3d is protected by the developers")
            if max((b[0] for b in self.index.blocks), default=0) > MAX_INNER_BLOCK:
                raise unityfs.UnityError("this data.unity3d is compressed in one piece")
            nodes = [(n, start, size) for n, start, size, _ in self.index.nodes
                     if not n.lower().endswith((".ress", ".resource"))]
        else:
            nodes = [("", 0, self.size)]
        blocks = _Blocks(self.index, f)
        for name, start, size in nodes:
            interruption.check()
            head = blocks.read(start, 64)
            if len(head) < 48:
                continue
            version, data_start = struct.unpack_from(">II", head, 8)
            if version >= 22:
                data_start = struct.unpack_from(">q", head, 32)[0]
            if not 17 <= version <= unityfs.MAX_SERIALIZED or not 0 < data_start <= size:
                continue
            try:
                table = unityfs.SerializedFile(blocks.read(start, data_start))
            except (unityfs.UnityError, struct.error, ValueError, IndexError):
                continue
            for o in table.objects:
                if table.kinds[o.kind]["class"] == TEXT_ASSET and o.size <= MAX_ASSET:
                    a = self._read_asset(blocks, start + table.data_start + o.start, o.size)
                    if a:
                        a.node, a.table, a.object = name, (start, size, table), o
                        self.assets.append(a)

    @staticmethod
    def _read_asset(blocks, position, size):
        """The TextAsset at this position if it holds a JSON (m_Name, then m_Script: length and bytes)."""
        head = blocks.read(position, min(size, 1024))
        try:
            n = struct.unpack_from("<i", head, 0)[0]
            p = 4 + n + (-n % 4)
            if not 0 <= n < 512 or p + 4 >= size:
                return None
            length = struct.unpack_from("<i", head, p)[0]
            if length < 2 or p + 4 + length > size or not re.match(rb"(?:\xef\xbb\xbf)?\s*[\[{]", head[p + 4:]):
                return None
            a = _Asset()
            a.name = head[4:4 + n].decode("utf-8")
            a.start, a.size = position + p + 4, length
            a.text, a.strings = blocks.read(a.start, length).decode("utf-8"), []
            a.root, end = _parse(a.text, 1 if a.text.startswith("\ufeff") else 0, a.strings)
            return a if not a.text[end:].strip(" \t\r\n\0") else None
        except (struct.error, ValueError, RecursionError):  # not a JSON, or not UTF-8
            return None

    def texts(self):
        """[(position, text)] of the texts in the source language."""
        return list(self._units)

    def reread(self, data):
        """The texts at the same positions in the rewritten file."""
        new = AssetsFile(data, self.origin)
        found = {(a.node, a.object.path_id): a.strings for a in new.assets}
        try:
            return [found[node, path_id][k].value for (node, path_id, k), _ in self._units]
        except (KeyError, IndexError):
            return []

    def serialize(self, translations):
        """The file with the translated texts ({position: text}); everything else stays as it is."""
        if self.size > MAX_FILE:
            raise unityfs.UnityError("file too large to rewrite (%d MB)" % (self.size >> 20))
        by_asset = {}
        for (node, path_id, k), text in translations.items():
            by_asset.setdefault((node, path_id), {})[k] = text
        edits, longer = [], {}
        for a in self.assets:
            new_items = by_asset.get((a.node, a.object.path_id))
            if not new_items:
                continue
            pieces, last = [], 0
            for k, text in sorted(new_items.items()):
                s = a.strings[k]
                pieces += [a.text[last:s.start], json.dumps(text, ensure_ascii=False)]
                last = s.end
            new = "".join(pieces + [a.text[last:]])
            raw = new.encode("utf-8")
            if len(raw) > a.size:
                raw = _compact(new, _all_strings(new)).encode("utf-8")
            if len(raw) <= a.size:
                edits.append((a.start, a.size, raw + b" " * (a.size - len(raw))))
            else:
                longer.setdefault(a.node, []).append((a, raw))
        with self._open() as f:
            if self.index:
                self.index = unityfs.Index(f)  # (on the file opened now)
            blocks = _Blocks(self.index, f)
            growth = {}
            for node, assets in longer.items():
                growth[node] = self._append(blocks, assets, edits)
            if self.index is None:
                f.seek(0)
                return _with_edits(f.read(), 0, edits)
            return self._bundle(f, blocks, edits, growth)

    @staticmethod
    def _append(blocks, assets, edits):
        """Puts these TextAssets at the end of their inner file and updates its table of objects. Returns how many
        bytes the inner file grows by."""
        start, size, table = assets[0][0].table
        end, added = start + size, bytearray()
        for a, raw in assets:
            o = a.object
            position = start + table.data_start + o.start
            old = blocks.read(position, o.size)
            p = a.start - position
            rest = old[p + a.size + (-a.size % 4):]
            new = old[:p - 4] + struct.pack("<i", len(raw)) + raw + b"\x00" * (-len(raw) % 4) + rest
            added += b"\x00" * (-(size - table.data_start + len(added)) % 16)
            where = size - table.data_start + len(added)
            added += new
            wide = table.version >= 22
            edits.append((start + o.pos_start, 8 if wide else 4, struct.pack("<q" if wide else "<I", where)))
            edits.append((start + o.pos_size, 4, struct.pack("<I", len(new))))
        added += b"\x00" * (-(size + len(added)) % 16)
        if table.version >= 22:
            edits.append((start + 24, 8, struct.pack(">q", size + len(added))))
        else:
            edits.append((start + 4, 4, struct.pack(">I", size + len(added))))
        edits.append((end, 0, bytes(added)))
        return len(added)

    def _bundle(self, f, blocks, edits, growth):
        idx = self.index
        out, table, pos_c, pos_u = [], [], idx.data_start, 0
        for decompressed, compressed, flags in idx.blocks:
            end = pos_u + decompressed
            mine = [e for e in edits if (e[0] < end and e[0] + e[1] > pos_u) or
                    (e[1] == 0 and (pos_u < e[0] <= end or e[0] == pos_u == 0))]
            if mine:
                data = _with_edits(blocks.read(pos_u, decompressed), pos_u, mine)
                step = max(decompressed, BLOCK)  # (a block that grows is split: Unity's own are not larger)
                for i in range(0, len(data), step):
                    out.append(data[i:i + step])
                    table.append((len(out[-1]), len(out[-1]), flags & ~0x3F))
            else:
                f.seek(pos_c)
                out.append(f.read(compressed))
                table.append((decompressed, compressed, flags))
            pos_c, pos_u = pos_c + compressed, end
        nodes, shift = [], {n: sum(g for m, g in growth.items() if self._start(m) < start)
                            for n, start, _, _ in idx.nodes}
        for name, start, size, flags in idx.nodes:
            nodes.append((name, start + shift[name], size + growth.get(name, 0), flags))
        return unityfs.archive_head(idx, table, nodes) + b"".join(out)

    def _start(self, node):
        return next(start for n, start, _, _ in self.index.nodes if n == node)


def _with_edits(data, base, edits):
    """data (which starts at position 'base') with the edits [(position, length replaced, new bytes)]. An edit can
    start before the data or go on after its end (a text across two blocks): then it has the same length."""
    out, last = [], 0
    for position, length, new in sorted(edits, key=lambda e: (e[0], e[1])):
        a, b = position - base, position - base + length
        if a < 0:
            new, a = new[-a:], 0
        if b > len(data):
            new, b = new[:len(new) - (b - len(data))], len(data)
        out += [data[last:a], new]
        last = b
    return b"".join(out + [data[last:]])


class _Blocks:
    """read(position, count) on the decompressed data of a bundle (or on a loose file: index None). The last blocks
    read are kept: the TextAssets are next to each other."""

    def __init__(self, index, f):
        self.index, self.f, self.kept = index, f, collections.OrderedDict()
        self.starts, u, c = [], 0, index.data_start if index else 0
        for decompressed, compressed, _flags in index.blocks if index else ():
            self.starts.append((u, c))
            u, c = u + decompressed, c + compressed

    def _block(self, i):
        if i not in self.kept:
            start = self.starts[i][0]
            self.kept[i] = b"".join(p for _, p in self.index.pieces(start, start + self.index.blocks[i][0],
                                                                  first=(i, *self.starts[i])))
            while len(self.kept) > 8:
                self.kept.popitem(last=False)
        self.kept.move_to_end(i)
        return self.kept[i]

    def read(self, position, count):
        if self.index is None:
            self.f.seek(position)
            return self.f.read(count)
        out, i = [], max(0, bisect.bisect_right(self.starts, (position, float("inf"))) - 1)
        while count > 0 and i < len(self.starts):
            a = position - self.starts[i][0]
            piece = self._block(i)[a:a + count]
            out.append(piece)
            position, count, i = position + len(piece), count - len(piece), i + 1
        return b"".join(out)


def _files(data):
    """The files of <game>_Data that can have TextAssets: data.unity3d or the loose ones."""
    packed = os.path.join(data, "data.unity3d")
    if os.path.isfile(packed):
        return [packed]
    try:
        names = sorted(n for n in os.listdir(data) if re.match(r"(?i)^(?:resources|sharedassets\d+)\.assets$", n))
    except OSError:
        return []
    return [os.path.join(data, n) for n in names]


def has_language(languages, dest_lang):
    """The code of the target language if the game has it in its tables, for at least half of the texts; or None."""
    code = language.best(languages, dest_lang)
    return code if code and languages[code] >= max(languages.values()) / 2 else None


def find(data, origin, original=None):
    """([(path, AssetsFile)] with texts in the source language, {language: number of texts}) of a <game>_Data
    folder. Read only; a file that cannot be read is skipped. original(path): the file to read in its place (the
    backup, if PatchSmith has already translated it: see project.untranslated)."""
    found, languages = [], collections.Counter()
    for path in _files(data) if data else ():
        try:
            if os.path.getsize(path) > MAX_FILE:
                continue
            f = AssetsFile(original(path) if original else path, origin)
        except (OSError, ValueError, struct.error, IndexError):
            continue
        languages.update(f.languages)
        if f.texts():
            found.append((path, f))
    return found, languages
