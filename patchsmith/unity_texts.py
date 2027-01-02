"""The texts of a Unity game read from its files (read only: see unity_objects), and their languages.

A game with several languages often has them all in the same files. So:
- the sentences say which languages are there: also whether the player's one already is;
- the translation starts from English, if the game has it, not from the language with the most frequent words;
- the texts too short to recognize ("Settings", "Einstellungen") have the language of what is around them: the object
  they are in, if it is all in one language, or their place in the row of the translations of a text.
The files are read once for all these questions: read() keeps the last game, forget() leaves it.
"""
import collections
import os
import re
import struct

from . import adapter_unity_assets, adapter_unity_loc, interruption, language, unity_objects
from .project import untranslated
from .text import DETAIL, is_readable_text

MAX_TEXTS = 20000
MAX_CHARS = 600_000
MAX_MB_ASSEMBLY = 64  # a larger DLL is read only up to here
MAX_MB_BUNDLE = 400  # maximum MB (decompressed) read from the bundles: data.unity3d and those in StreamingAssets
MAX_BUNDLE_SECONDS = 60  # maximum seconds to read the bundles (the other texts are translated live)
MAX_LINES = 300_000  # lines of the long documents (tables, stories) whose language is looked at
MIN_SENTENCES = 50  # fewer sentences say nothing about the languages of the game
MIN_TRANSLATION = 150  # fewer could be only those of an online service (its login, its terms of use)
_NEAR = 30  # strings around a short one that can say its language
_ENOUGH = 10  # times two languages are at the same distance, for it to be a rule

_NON_LATIN = re.compile("[\u0370-\u03ff\u0400-\u04ff\u0590-\u06ff\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
_ACCENTED_LETTERS = re.compile("[àáâãäçèéêëìíîïñòóôõöùúûüßœ]")
_SKIPPED_EXTENSIONS = (".resS", ".resource", ".json", ".config", ".info", ".bank", ".txt", ".dll", ".exe")
_BUNDLE_EXTENSIONS = (".bundle", ".unity3d", ".assetbundle")
# bundles that usually have texts (read first) and those with images, sounds and models (last)
_BUNDLE_WITH_TEXTS = re.compile(r"(?i)local|lang|text|string|dialog|quest|item|menu|ui[-_]|data|config|scriptable")
_BUNDLE_WITHOUT_TEXTS = re.compile(r"(?i)texture|sprite|atlas|audio|sound|music|sfx|shader|font|mesh|model|anim|vfx|"
                                 r"material|video|terrain|lightmap")
_IDENTIFIER = re.compile(r"[A-Za-z0-9]+(?:[_/.-]+[A-Za-z0-9]+)+$")  # MENU_QUIT, ui/menu/quit
_LINES = re.compile(r'[\r\n\t]+|"\s*[,;:]\s*"')  # the texts of a document: lines, cells of a table, values


def dotnet_strings(data):
    """String literals of .NET code: reads the #US heap of the metadata (no random reads)."""
    root = data.find(b"BSJB")
    if root < 0:
        return []
    try:
        version_length = struct.unpack_from("<I", data, root + 12)[0]
        p = root + 16 + version_length
        streams = struct.unpack_from("<H", data, p + 2)[0]
        p += 4
        heap = None
        for _ in range(streams):
            offset, size = struct.unpack_from("<II", data, p)
            name_end = data.index(b"\x00", p + 8)
            name = data[p + 8:name_end]
            p = p + 8 + ((name_end - (p + 8)) // 4 + 1) * 4
            if name == b"#US":
                heap = (root + offset, root + offset + size)
        if not heap:
            return []
        strings, i, end = [], heap[0] + 1, heap[1]
        while i < end:
            b0 = data[i]
            if b0 & 0x80 == 0:
                n, i = b0, i + 1
            elif b0 & 0xC0 == 0x80:
                n, i = ((b0 & 0x3F) << 8) | data[i + 1], i + 2
            else:
                n, i = ((b0 & 0x1F) << 24) | (data[i + 1] << 16) | (data[i + 2] << 8) | data[i + 3], i + 4
            if n > 1:
                strings.append(data[i:i + n - 1].decode("utf-16-le", "replace"))
            i += n
        return strings
    except (struct.error, ValueError, IndexError):
        return []


# --- which strings are texts for the player -------------------------------------------------------------------------

def _is_for_the_player(t):
    """Not an object's name or an identifier."""
    from .adapter_webui import is_ui_text
    if not is_ui_text(t):
        return False
    s = t.strip()
    if re.search(r"\(\d+\)\s*$", s):  # objects duplicated in the editor: "Paper (17)"
        return False
    if re.search(r"\w_\w|[A-Za-z]\.[A-Za-z]{2}|[a-z][A-Z]", s):  # internal names: Level_Grass, Base Layer.Run
        return False
    return not s.isascii() or any(c.isupper() for c in s) or not re.search(r"\d", s)  # "joystick 4 analog 1"


def _latin(origin):
    return origin.split("-")[0] not in ("ja", "zh", "ko", "ru", "uk", "el", "ar", "he", "th", "hi")


def _could_be_in(t, origin):
    """False if the text is clearly in another language than 'origin' (the official translations in the game)."""
    s = t.strip()
    if not _latin(origin):
        return bool(_NON_LATIN.search(s))
    if _NON_LATIN.search(s) or origin == "en" and _ACCENTED_LETTERS.search(s.lower()):
        return False
    words = re.findall(r"[^\W\d_]+", s.lower())
    if len(words) >= 4:
        periods = {l: sum(1 for p in words if p in item_set) for l, item_set in language._WORDS.items()}
        best = max(periods, key=periods.get)
        if best != origin and periods[best] >= 2 and periods[best] > periods.get(origin, 0):
            return False
    return True


def _is_table_text(t):
    """Text of a Unity Localization text table: it is already a text for the player (even a long one)."""
    return len(t) <= 2500 and is_readable_text(t)


# --- the language of the short texts --------------------------------------------------------------------------------

def _rows(languages):
    """{(language, distance): language of the string at that distance}: how the translations of a text follow each
    other in an object that has them in rows. Empty if they don't."""
    places = [i for i, code in enumerate(languages) if code]
    counts = collections.defaultdict(collections.Counter)
    for k, i in enumerate(places[:6_000]):
        for j in places[k + 1:]:
            if j - i > _NEAR:
                break
            counts[languages[i], j - i][languages[j]] += 1
            counts[languages[j], i - j][languages[i]] += 1
    rows = {}
    for key, found in counts.items():
        code, times = found.most_common(1)[0]
        if times >= _ENOUGH and times > 0.6 * sum(found.values()):
            rows[key] = code
    return rows


def _columns(strings, languages):
    """[language] of the strings by their place between two identifiers (MENU_QUIT, "Quit", "Esci", "Beenden"...,
    MENU_BACK...), None where it doesn't say it. Only rows of the same length are compared: those with a note for the
    translators before the texts, or without some translation, have the languages in other places."""
    found = [None] * len(strings)
    marks = [i for i, t in enumerate(strings) if _IDENTIFIER.match(t)]
    by_length = collections.defaultdict(list)
    for start, end in zip(marks, marks[1:] + [len(strings)]):
        if 3 <= end - start <= _NEAR * 2:
            by_length[end - start].append(start)
    for length, starts in by_length.items():
        for place in range(1, length):
            counts = collections.Counter(filter(None, (languages[s + place] for s in starts)))
            code, times = counts.most_common(1)[0] if counts else (None, 0)
            if times >= _ENOUGH // 2 and times > 0.9 * sum(counts.values()):
                for s in starts:
                    found[s + place] = code
    return found


def _from_the_row(i, languages, rows):
    """The language of the string i from those around it, None if they don't agree."""
    votes = collections.Counter()
    for d in range(1, _NEAR + 1):
        for j in (i - d, i + d):
            if 0 <= j < len(languages) and languages[j]:
                code = rows.get((languages[j], i - j))
                if code:
                    votes[code] += 1 / d
        if d >= 6 and votes:
            break
    if not votes:
        return None
    code, weight = votes.most_common(1)[0]
    return code if weight > 0.6 * sum(votes.values()) else None


# --- the game ---------------------------------------------------------------------------------------------------------

def _streaming_bundles(folder):
    """[(path, size)] of the bundles in StreamingAssets (also in subfolders)."""
    found, stack = [], [folder]
    while stack:
        d = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            try:
                if e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
                elif e.name.lower().endswith(_BUNDLE_EXTENSIONS) and ".patchsmith-" not in e.name:
                    found.append((e.path, e.stat().st_size))  # on Windows the size is already in the listing
            except OSError:
                continue
    return found


class Game:
    """The strings of a Unity game: those of the files of <game>_Data and of the game's code, and, when they are
    needed, those of its bundles (data.unity3d and StreamingAssets, within MAX_MB_BUNDLE and MAX_BUNDLE_SECONDS). Files
    translated by PatchSmith are read from their backup."""

    def __init__(self, data, code_files, log=print):
        self.data, self.streaming = data, os.path.join(data, "StreamingAssets")
        self._languages, self._lines, self._pool = {}, {}, {}  # {string: language}, those of the documents' lines
        self._rejected = set()
        self.tables = {}
        if os.path.isdir(self.streaming):
            try:
                self.tables = adapter_unity_loc.table_bundles(self.streaming)
            except (OSError, ValueError):
                pass
        paths = sorted(p for p in (os.path.join(data, n) for n in os.listdir(data))
                       if os.path.isfile(p) and not p.endswith(_SKIPPED_EXTENSIONS) and ".patchsmith-" not in p
                       and os.path.basename(p).lower() != "data.unity3d")
        log(DETAIL + "  Reading text from game files (%d files, read-only)..." % len(paths))
        self.files = []
        for path in paths:
            try:
                self._take(unity_objects.of_file, self.files, untranslated(path))
            except (OSError, ValueError) as e:  # (ValueError: a damaged file, with positions beyond any file)
                log("  ! %s not read (%s)" % (os.path.basename(path), e))
        self.code = []
        for path in code_files:
            interruption.check()
            try:
                with open(path, "rb") as f:
                    self.code.append((path, dotnet_strings(f.read(MAX_MB_ASSEMBLY * 1024 * 1024))))
            except OSError:
                continue
        self._bundles = None

    def _take(self, reader, objects, *arguments):
        """The strings of a file, object by object, into 'objects'; of its documents only the lines' language."""
        documents = []
        for found in reader(*arguments, documents):
            strings = [self._pool.setdefault(t, t) for t in found]
            if strings:
                objects.append(strings)
            for text in documents:
                interruption.check()
                for line in _LINES.split(text):
                    if len(self._lines) >= MAX_LINES:
                        break
                    if 12 <= len(line) <= 400 and line not in self._lines:
                        self._lines[line] = language.of_sentence(line)
            documents.clear()

    def bundles(self):
        """The objects of the bundles: data.unity3d first, then those in StreamingAssets that usually have texts;
        never the text tables (read by adapter_unity_loc)."""
        if self._bundles is not None:
            return self._bundles
        self._bundles, paths = [], []
        unity3d = os.path.join(self.data, "data.unity3d")
        if os.path.isfile(unity3d):
            paths.append(unity3d)
        tables = {os.path.normcase(os.path.join(self.streaming, *rel.split("/")))
                  for found in self.tables.values() for rel in found}
        others = [x for x in (_streaming_bundles(self.streaming) if os.path.isdir(self.streaming) else [])
                  if os.path.normcase(x[0]) not in tables]
        others.sort(key=lambda x: (0 if _BUNDLE_WITH_TEXTS.search(os.path.basename(x[0])) else
                                   2 if _BUNDLE_WITHOUT_TEXTS.search(os.path.basename(x[0])) else 1, x[1]))
        paths += [p for p, _ in others]
        limit, count, self.not_read = unity_objects.Limit(MAX_MB_BUNDLE, MAX_BUNDLE_SECONDS), 0, None
        for path in paths:
            if limit.finished():
                break
            interruption.check()
            try:
                self._take(unity_objects.of_bundle, self._bundles, untranslated(path), limit)
                count += 1
            except (OSError, ValueError) as e:  # bundle not UnityFS, damaged or in an old format: skipped
                if path == unity3d:
                    self.not_read = e
        self.bundles_read = count, len(paths), limit.read_items // (1024 * 1024)
        return self._bundles

    # --- languages ---------------------------------------------------------------------------------------------------

    def _language(self, t):
        if t not in self._languages:
            self._languages[t] = language.of_sentence(t)
        return self._languages[t]

    def sentences(self, bundles=False):
        """{language: how many different sentences of the game are in it}; bundles: also those of the bundles."""
        for strings in self.files + (self.bundles() if bundles else []):
            interruption.check()
            for t in strings:
                self._language(t)
        counts = collections.Counter(self._languages.values())
        counts.update(code for t, code in self._lines.items() if t not in self._languages)
        del counts[None]
        return counts

    @staticmethod
    def _translations(counts):
        """The languages of 'counts' the game is really in: not the few sentences of an online service, and not
        those taken for a language that looks like theirs."""
        english = counts.get("en", 0)
        most = max((n for code, n in counts.items() if code != "en"), default=0)
        return {code for code, n in counts.items() if n >= MIN_SENTENCES and n >= 0.2 * most and n >= 0.05 * english}

    def has(self, dest_lang):
        """The code of the language in which the game already has the translation wanted by who plays in 'dest_lang',
        None if it doesn't. A game in one language only has no translations: that is its own language."""
        for bundles in (False, True):  # (reading the bundles takes time: only if the files don't say it)
            counts = self.sentences(bundles)
            present = self._translations(counts)
            found = language.best(present, dest_lang)
            if found and len(present) > 1 and counts[found] >= MIN_TRANSLATION:
                return found
        return None

    def source(self):
        """(language to translate from, how it was recognized)."""
        if len(self.tables) > 1 and language.best(self.tables, "en"):
            return "en", "%d languages, English is one of them" % len(self.tables)
        for bundles in (False, True):
            counts = self.sentences(bundles)
            if counts and max(counts.values()) >= MIN_SENTENCES:
                break
        else:
            return language.detect(self._sample())
        code, most = counts.most_common(1)[0]
        present, english = self._translations(counts), counts["en"]
        if code != "en" and "en" in present and english >= (0.2 if len(present) > 2 else 0.5) * most:
            return "en", "%d languages, English is one of them" % len(present)
        return code, "%d sentences" % most

    def _sample(self):
        """A game with very few sentences in its files. Of the code only Assembly-CSharp counts: the game's other
        modules often have only technical messages in English, which would make even a Japanese game look English.
        IL2CPP games have no Assembly-CSharp (their code is all in the metadata, engine included): only the files
        count."""
        texts = [t for path, strings in self.code if os.path.basename(path) == "Assembly-CSharp.dll" for t in strings
                 if is_readable_text(t)]
        return texts + [t for strings in self.files + self.bundles() for t in strings if len(t) >= 6 and
                        is_readable_text(t) and (" " in t.strip() or any(ord(c) > 0x2E7F for c in t))]

    # --- texts -------------------------------------------------------------------------------------------------------

    def _add(self, strings, origin, texts):
        """Adds to 'texts' those of an object that are for the player and in the language 'origin'."""
        interruption.check()
        languages = [self._language(t) for t in strings]
        counts = collections.Counter(filter(None, languages))
        same = {code for code in counts if language.same_language(code, origin)} | {origin}
        total, main, rows, columns = sum(counts.values()), None, None, None
        if total >= 5:
            code, times = counts.most_common(1)[0]
            if times > 0.85 * total:
                main = code
            else:
                rows, columns = _rows(languages), _columns(strings, languages)
        for i, t in enumerate(strings):
            if i % 2000 == 1999:
                interruption.check()
            code = languages[i] or main
            if code and code not in same or t in texts or t in self._rejected:
                continue
            if not _is_for_the_player(t):
                self._rejected.add(t)
                continue
            if code is None and not _could_be_in(t, origin):
                continue
            if code is None and rows:
                code = columns[i] or _from_the_row(i, languages, rows)
            if code is None or code in same and (not _latin(origin) or not _NON_LATIN.search(t)):
                texts[t] = None

    def texts(self, origin, log=print):
        """The game's texts in the language 'origin', in this order:
        1. the Unity Localization text tables, and the game's own ones (adapter_unity_assets);
        2. the strings of the files in <game>_Data;
        3. those of the game's code. Not for IL2CPP games: their metadata (global-metadata.dat) mixes them with
           thousands of technical messages of the engine; they are translated while playing;
        4. the strings of the bundles."""
        texts = {}
        game_tables = [p for c in self.tables if language.same_language(c, origin)
                       for p in adapter_unity_loc.bundles_of(self.tables, c)]
        for rel, code in game_tables:
            interruption.check()
            try:
                table = adapter_unity_loc.TablesFile(untranslated(os.path.join(self.streaming, *rel.split("/"))), code)
                texts.update((t, None) for _pos, t in table.texts() if _is_table_text(t))
            except (OSError, ValueError, IndexError, struct.error) as e:
                log("  ! Text table %s not read (%s)" % (rel.split("/")[-1], e))
        if game_tables:
            log(DETAIL + "  Unity Localization text tables: %d texts" % len(texts))
        before = len(texts)
        for _path, f in adapter_unity_assets.find(self.data, origin, untranslated)[0]:
            texts.update((t, None) for _pos, t in f.texts() if _is_table_text(t) and t not in texts)
        if len(texts) > before:
            log(DETAIL + "  Text tables of the game's own: %d texts" % (len(texts) - before))
        for strings in self.files:
            self._add(strings, origin, texts)
        for _path, strings in self.code:
            interruption.check()
            texts.update((t, None) for t in strings
                         if t not in texts and _is_for_the_player(t) and _could_be_in(t, origin))
        if len(self.code) > 2:
            names = [os.path.basename(p) for p, _ in self.code]
            log(DETAIL + "  Game code: %d files (%s)" % (len(names), ", ".join(names[:6]) + (
                ", ..." if len(names) > 6 else "")))
        before = len(texts)
        for strings in self.bundles():
            self._add(strings, origin, texts)
        count, total, mb = self.bundles_read
        if self.not_read:
            log("  ! data.unity3d not read (%s)" % self.not_read)
        if total:
            log(DETAIL + "  Game bundles: read %d of %d (%d MB), %d more texts%s" % (
                count, total, mb, len(texts) - before,
                "; the others are left to the live translation" if count < total else ""))
        items, chars = [], 0
        for t in texts:
            if len(items) >= MAX_TEXTS or chars + len(t) > MAX_CHARS:
                log("  ! Too many texts: pre-translating %d of %d (the others will be translated live)"
                    % (len(items), len(texts)))
                break
            items.append(t)
            chars += len(t)
        return items


_last = {}  # {what tells the game and its version: Game}, only one


def read(data, code_files, log=print):
    """The Game of the folder <game>_Data. The last one stays in memory until its files change (see forget)."""
    files = sorted((e.name, e.stat().st_size, e.stat().st_mtime_ns) for e in os.scandir(data) if e.is_file())
    files += [(os.path.basename(p), os.path.getsize(p), os.stat(p).st_mtime_ns) for p in code_files]
    key = tuple(os.path.normcase(os.path.abspath(p)) for p in [data, *code_files]), tuple(files)
    if key not in _last:
        _last.clear()
        _last[key] = Game(data, code_files, log)
    return _last[key]


def forget():
    """At the end of an operation: the strings of a big game take a few hundred MB."""
    _last.clear()
