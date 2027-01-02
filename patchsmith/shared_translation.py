"""A game's translation in one small file (<game>.<language>.patchsmith), to give to whoever has the same game.

The file never holds the game's own texts: next to each translation there is only a fingerprint of the original
(SHA-256 with a salt of that file, see fingerprint), which recognizes the text in a copy of the game but does not give
it back. It is a gzip of JSON lines: first a line about the file (format, program version, name, engine and Steam appid
of the game, languages, number of texts, salt), then a line for each text, [fingerprint, translation], or
[fingerprint] alone if the text stays as it is. No paths, no names of other games; the translations with the user's name
in them, an address or a path are left out (_personal).

Using a file (receive, from "Analyze and translate" with that file): its translations go to
memory/<game>.<language>.received.json and replace the machine translations already saved (never the ones fixed by
hand). Then, for every engine, Project.translate_texts looks there first (take): the texts found are saved like any
other translation, the others are translated as usual. The entries not met yet stay there: they are used when a text
appears (an update of the game, or a game translated while it is played: xunity_service looks there, too).
memory/<game>.<language>.from-shared.json remembers which translations came from the file and what was there before:
"Fix translations" lists them and takes them out again (remove). They count as machine translations of this game, and
they never go into the translation memory of all the games.

The file comes from strangers: nothing in it is run or used as a path, sizes and counts have limits while it is
unpacked, each value has its type checked, and a translation is used only if it passes the checks of the saved
translations and has exactly the codes of the original (Checks): no tag, placeholder, command or link of its own.
"""
import collections
import contextlib
import getpass
import gzip
import hashlib
import json
import os
import re
import secrets
import socket
import unicodedata
import zlib

from . import __version__, language, legacy, shared_file
from .adapter_webjson import write_atomic
from .backend import BackendError, clean, create_backend
from .outcome import NOTHING_COVERED
from .project import Project, entry_problems, memory_path, protected_pattern
from .text import protect

EXTENSION = ".patchsmith"
FORMAT = 1
RECEIVED, FROM_SHARED = ".received.json", ".from-shared.json"  # next to the game's translation memory
MAX_FILE = 32 << 20  # bytes of the file...
MAX_UNPACKED = 128 << 20  # ...and of its content (a game of 100,000 texts has about 15 MB)
MAX_TEXTS = 500_000
MAX_TRANSLATION = 20_000  # characters of one translation
MAX_LINE = 12 * MAX_TRANSLATION + 200  # bytes of a line (a character is at most 12 bytes, written as \uXXXX\uXXXX)
MAX_FIELD = 120  # characters of the texts about the file (name of the game...)
_FINGERPRINT = re.compile(r"[0-9a-f]{32}")
LANGUAGE_WORDS = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})?")
# engines whose texts are (also) met while playing: a file without any of the texts of the game's files can be right
WHILE_PLAYING = ("unity", "web-live", "godot")

NOT_OURS = "This file is not a translation shared with PatchSmith, or it's damaged."
TOO_BIG = "This file is too big to be the translation of a game: I'm not using it."
NEWER = "This file was made with a newer version of PatchSmith (%s): update PatchSmith to use it."
OTHER_LANGUAGE = ('This file translates the game into %s, while in "To:" you chose %s. To use it, choose %s in "To:" '
                  "and try again.")
NOTHING_TO_EXPORT = "There are no saved translations of this game to export."
WITHOUT_TRANSLATOR = ("The texts that the shared translation doesn't have stay in the original language, because the "
                      "chosen translator isn't ready.")


class SharedError(ValueError):
    """A file that cannot be used (or a translation that cannot be exported); the message is for the user."""


Shared = collections.namedtuple("Shared", "header texts")  # texts: {fingerprint: translation, None = as it is}


# --- fingerprints ------------------------------------------------------------------------------------------------

_BREAK = re.compile("\r\n|\r|\n")


def _normalized(text):
    return unicodedata.normalize("NFC", _BREAK.sub("\n", text)).strip()


def fingerprint(text, salt):
    """128 bits of the SHA-256 of the text (without the spaces around it): two texts of a game never have the same one
    by chance. The salt is different in each file: a list of fingerprints of known texts cannot be made in advance."""
    return hashlib.sha256(salt + _normalized(text).encode("utf-8", "surrogatepass")).hexdigest()[:32]


def _same(original, translated):
    """The translation is the original (at most with other capitals or spaces, which would give the original away)."""
    return " ".join(original.split()).casefold() == " ".join(translated.split()).casefold()


def _like(original, translated):
    """The translation with the spaces around it, and the line breaks (Windows' or not), of the original."""
    core = original.strip()
    start = original.index(core)
    breaks = _BREAK.findall(core)
    if "\r" in core:
        if len(breaks) != translated.count("\n"):  # (refused later, unless the engine does not mind)
            breaks = [max(set(breaks), key=breaks.count)] * translated.count("\n")
        translated = "".join(p + b for p, b in zip(translated.split("\n"), breaks + [""]))
    return original[:start] + translated + original[start + len(core):]


# --- checks of each translation ----------------------------------------------------------------------------------

# (a line break written as text, "\\nNice to meet you", is a code without the word after it)
_MARKS = re.compile(r"<[^<>]*>|\{[^{}]*\}|\\[nrt](?![A-Za-z]*[\[<])|\\[A-Za-z]+|&#?\w+;|%[A-Za-z(]")
_SQUARE = re.compile(r"\[[^\[\]]*\]")
# [Press any key], [0/10,000]: words or numbers, not a command
_PLAIN_SQUARE = re.compile(r"\[(?:[^\W_]+(?:[\s'’.,!?-]+[^\W_]+)*[\s.!?]*|[\d\s/.,:+-]+)\]")
_LINK = re.compile(r"\w://|\bwww\.|(?<![\w.+-])[\w.+-]+@[\w-]+\.\w|(?<![\w-])[\w-]+\.(?:com|net|org|info|biz|io|gg|"
                   r"ru|cn|xyz|top|app|online|shop|club)\b", re.I)
# Unicode's categories: the icons in a game's fonts; the control codes and the halves of a character
PRIVATE_WORDS = "Co"
CONTROL_WORDS = ("Cc", "Cs")
# characters that turn the direction of the text around, and the two that some readers take for the end of the line
_DIRECTION = re.compile("[\u2028-\u202e\u2066-\u2069]")


class Checks:
    """Whether a translation written by someone else can go into the game in place of a text: the checks of the saved
    translations (project.entry_problems) and the codes, which must be exactly those of the original. In some games
    (Ren'Py, web pages) a code added to a text could even run something."""

    def __init__(self, project, texts=()):
        self.dest = project.profile["target_language"]
        self.renpy = project.profile.get("engine") == "renpy"
        self.protected = tuple(sorted(set(project.codes) | set(project.active_names(texts))))
        self.pattern, self.project = protected_pattern(self.protected), project

    def problems(self, original, translated):
        """Empty: the translation can be used."""
        typed = tuple(self.project.typed_in(original))
        found = entry_problems(original, translated, self.dest, self.project.pattern_of(original, self.pattern))
        if original == translated or found:
            return found
        # (a value at the start with its sign, "+25% damage", is a code only there: the numbers are already compared)
        theirs, ours = (collections.Counter(c for c in protect(t, self.protected + typed)[1] if c[0] not in "+-\u2212")
                        for t in (original, translated))
        if theirs != ours or self._added(original, translated):
            found.append("placeholders")
        return found

    def _added(self, original, translated):
        """True if the translation has a tag, a placeholder, a command or a link that the original does not have."""
        def codes(text):
            return collections.Counter(_MARKS.findall(text) + [
                s for s in _SQUARE.findall(text) if self.renpy or not _PLAIN_SQUARE.fullmatch(s)])
        return bool(codes(translated) - codes(original)
                    or any(translated.count(c) > original.count(c) for c in "<>{}[]\\")
                    or any(c not in original for c in _DIRECTION.findall(translated))
                    or any(unicodedata.category(c) == PRIVATE_WORDS and c not in original for c in set(translated))
                    or _LINK.search(translated) and not _LINK.search(original))


def _clean_translation(v):
    """A translation read from a file, or None if it has characters that a text never has (control codes, halves of a
    character) or is too long."""
    if not isinstance(v, str) or not v.strip() or len(v) > MAX_TRANSLATION:
        return None
    v = clean(_BREAK.sub("\n", v)).strip()
    if any(unicodedata.category(c) in CONTROL_WORDS and c not in "\n\t" for c in set(v)):
        return None
    return v or None


# --- export ------------------------------------------------------------------------------------------------------

# names of a Windows user, of a PC or of an account that say nothing about who uses it (and are words of the games)
_COMMON_WORDS = {"user", "users", "utente", "admin", "administrator", "amministratore", "owner", "player", "gamer",
                 "home", "guest", "public", "default", "pc", "desktop", "laptop", "windows", "steam", "casa", "game",
                 "max", "boss", "hero", "king", "master", "shadow", "ghost", "dragon", "wolf", "star", "test"}
_ADDRESS = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+\.\w|(?<!\w)[A-Za-z]:[\\/]\w|\\\\\w+\\|"
                      r"[\\/](?:Users|home)[\\/]\w", re.I)


def _user_names():
    """The expression that finds the user's names in a text: those of the Windows account, of the PC and of the Steam
    accounts on it. None if there are none."""
    names = {os.path.basename(os.path.expanduser("~")), os.environ.get("USERNAME") or ""}
    try:
        names |= {getpass.getuser(), socket.gethostname()}
    except (OSError, ImportError, KeyError):
        pass
    from . import steam
    try:
        with open(os.path.join(steam.steam_folder() or "", "config", "loginusers.vdf"), encoding="utf-8",
                  errors="replace") as f:
            users = steam._get_ignore_case(steam.read_vdf(f.read()), "users") or {}
        for user in users.values():
            names |= {str(steam._get_ignore_case(user, k) or "") for k in ("AccountName", "PersonaName")}
    except (OSError, ValueError, AttributeError):  # no Steam, or its file is damaged
        pass
    names = {n.strip() for n in names if len(n.strip()) >= 3 and n.strip().lower() not in _COMMON_WORDS}
    names = "|".join(re.escape(n) for n in sorted(names))
    return re.compile(r"(?<!\w)(?:%s)(?!\w)" % names, re.I) if names else None


def _personal(original, translated, names, playing):
    """True if a translation must stay out of the file: an e-mail address, a path, or one of the user's names. A name in
    the original too is a word of the game's own files, unless the texts were (also) met while playing."""
    if _ADDRESS.search(original) or _ADDRESS.search(translated):
        return True
    where = [bool(names and names.search(t)) for t in (original, translated)]
    return any(where) if playing else where == [False, True]


def game_name(folder):
    """The game's name for people: the one of its store, of Unity, otherwise of its folder."""
    from . import auto, stores
    try:
        name = stores.name_of(folder)
    except Exception:  # noqa: BLE001 - the stores are not needed: the folder has a name
        name = None
    return name or (auto.identity(folder, steam=False).get("unity") or "").split("/")[-1] or auto.game_title(folder)


def _plain(text):
    """A short text about the file, on one line, without control characters."""
    text = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in str(text or ""))
    return " ".join(text.split())[:MAX_FIELD]


def file_name(profile):
    """The name proposed for the file."""
    name = re.sub(r'[\\/:*?"<>|]+', " ", _plain(game_name(profile.get("game_folder") or ""))).strip(" .")
    return "%s.%s%s" % (name or "PatchSmith", profile.get("target_language") or "it", EXTENSION)


def export(profile_path, path, log=print, test=False):
    """Writes the game's saved translations in 'path' (see the top of this file). For Unity also the lines of the XUnity
    cache that the memory does not have. Only the translations that whoever receives them could use (Checks). Returns
    {path, texts, same, left_out (they do not pass the checks), personal (with the user's data)}."""
    from .corrections import _game_cache
    p = Project(profile_path, log, test=test)
    entries = {t: v for t, v in p.memory.items() if isinstance(v, str) and v.strip() and any(c.isalpha() for c in t)}
    if p.profile.get("engine") == "unity" and not test:
        entries.update((t, v) for t, v in _game_cache(p.profile).items() if t not in entries and v.strip())
    checks, names, salt = Checks(p, list(entries)), _user_names(), secrets.token_bytes(16)
    playing = p.profile.get("engine") in WHILE_PLAYING
    noted = set((p.profile.get("renpy") or {}).get("seen") or ())  # (the other texts are in the game's files)
    texts, counts = {}, dict.fromkeys(("same", "left_out", "personal"), 0)
    for t, v in entries.items():
        if _personal(t, v, names, playing or t in noted):
            counts["personal"] += 1
            continue
        v = t if _same(t, v) else _clean_translation(v)
        if v is None or checks.problems(t, v):
            counts["left_out"] += 1
            continue
        if texts.setdefault(fingerprint(t, salt), None if v == t else v) is None:
            counts["same"] += 1
    if not texts:
        raise SharedError(NOTHING_TO_EXPORT)
    from .auto import identity
    folder = p.profile.get("game_folder") or ""
    name = _plain(game_name(folder)) if folder else ""
    header = {"patchsmith": FORMAT, "program": __version__, "game": "" if names and names.search(name) else name,
              "engine": p.profile.get("engine") or "", "steam": identity(folder).get("steam") or "" if folder else "",
              "from": p.source_language(), "to": p.profile["target_language"], "texts": len(texts), "salt": salt.hex()}
    temp_file = "%s.%d.tmp" % (path, os.getpid())
    try:
        with open(temp_file, "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as f:
                f.write(_line(header))
                for key in sorted(texts):  # (not in the order of the game: it would say something about its texts)
                    f.write(_line([key] if texts[key] is None else [key, texts[key]]))
        again = read(temp_file)
        if again.texts != texts or again.header["texts"] != len(texts):
            raise SharedError("The exported file isn't readable: I'm not keeping it.")
        os.replace(temp_file, path)
    finally:
        if os.path.exists(temp_file):
            os.remove(temp_file)
    log("Translation exported: %d texts (%d that stay as they are) in %s" % (len(texts), counts["same"], path))
    if counts["left_out"]:
        log("  Left out because they don't pass the checks: %d" % counts["left_out"])
    if counts["personal"]:
        log("  Left out because they contain your user name, an address or a path: %d" % counts["personal"])
    return dict(counts, path=path, texts=len(texts))


def _line(value_):
    return (json.dumps(value_, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


# --- reading a file ----------------------------------------------------------------------------------------------

def _values(path):
    """The JSON value of each line, one at a time: a file that unpacks into something huge is left at once."""
    total = 0
    try:
        with open(path, "rb") as raw:
            if os.fstat(raw.fileno()).st_size > MAX_FILE:
                raise SharedError(TOO_BIG)
            with gzip.GzipFile(fileobj=raw) as f:
                while True:
                    line = f.readline(MAX_LINE + 1)
                    if not line:
                        return
                    total += len(line)
                    if len(line) > MAX_LINE or total > MAX_UNPACKED:
                        raise SharedError(TOO_BIG)
                    yield json.loads(line.decode("utf-8"))
    except SharedError:
        raise
    except (EOFError, gzip.BadGzipFile, zlib.error, ValueError, RecursionError) as e:  # (ValueError: JSON, UTF-8)
        raise SharedError(NOT_OURS) from e


def _header(value_):
    """The line about the file, checked and with only the fields known here."""
    if not isinstance(value_, dict) or type(value_.get("patchsmith")) is not int:
        raise SharedError(NOT_OURS)
    text = {k: value_.get(k) if isinstance(value_.get(k), str) else "" for k in ("program", "game", "engine", "steam",
                                                                                 "from", "to", "salt")}
    if value_["patchsmith"] != FORMAT:
        raise SharedError(NEWER % (_plain(text["program"]) or "?"))
    codes = [language.code(text[k]) for k in ("from", "to")]
    texts = value_.get("texts")
    if not re.fullmatch(r"(?:[0-9a-f]{2}){8,64}", text["salt"]) or type(texts) is not int or texts < 1 or \
            any(c not in language.NAMES and not LANGUAGE_WORDS.fullmatch(c) for c in codes):
        raise SharedError(NOT_OURS)
    if texts > MAX_TEXTS:
        raise SharedError(TOO_BIG)
    return {"program": _plain(text["program"]), "game": _plain(text["game"]), "engine": _plain(text["engine"]),
            "steam": text["steam"] if re.fullmatch(r"\d{1,10}", text["steam"]) else "", "from": codes[0],
            "to": codes[1], "texts": texts, "salt": text["salt"]}


def read_header(path):
    """Only what the file says of itself (for the question before using it)."""
    with contextlib.closing(_values(path)) as values:
        return _header(next(values, None))


def read(path):
    """The whole file (Shared). The translations that a text can never have are left out; a file that is not whole, or
    not made of these lines, is refused (SharedError)."""
    texts, count = {}, 0
    with contextlib.closing(_values(path)) as values:
        header = _header(next(values, None))
        for value_ in values:
            count += 1
            if count > header["texts"] or not isinstance(value_, list) or len(value_) not in (1, 2) or \
                    not isinstance(value_[0], str) or not _FINGERPRINT.fullmatch(value_[0]):
                raise SharedError(NOT_OURS)
            v = _clean_translation(value_[1]) if len(value_) == 2 else None
            if v is not None or len(value_) == 1:
                texts.setdefault(value_[0], v)
    if count != header["texts"]:
        raise SharedError(NOT_OURS)
    return Shared(header, texts)


def is_for(header, folder):
    """(True if the file is for the game in the folder, the name of the game in the folder)."""
    from . import auto, steam
    own = auto.identity(folder)
    name = game_name(folder)
    if header["steam"] and own.get("steam"):
        return header["steam"] == own["steam"], name
    names = (name, (own.get("unity") or "").split("/")[-1], auto.game_title(folder))
    return any(steam.similar_names(header["game"], n) for n in names), name


def check_language(header, dest):
    """SharedError if the file is not for the chosen language."""
    if not language.same_variety(header["to"], dest):
        raise SharedError(OTHER_LANGUAGE % (language.label(header["to"]), language.label(dest),
                                            language.label(header["to"])))


# --- the translations received for a game ------------------------------------------------------------------------

def _path(profile, test, tail):
    return memory_path(profile, test)[:-len(".json")] + tail


def paths(profile, test=False):
    """The files of a game's shared translation, next to its translation memory."""
    return [_path(profile, test, tail) for tail in (RECEIVED, FROM_SHARED)]


class Store:
    """memory/<game>.<language>.received.json: {"info": the file's header (with 'new' until the first translation with
    it is over, and 'replaced'), "texts": {fingerprint: translation or None}}."""

    def __init__(self, path, info, texts):
        self.path, self.info, self.texts = path, info, texts
        self.salt = bytes.fromhex(info["salt"])

    def find(self, text):
        """The translation of a text of the game (not checked yet), or None if the file does not have it."""
        key = fingerprint(text, self.salt)
        if key not in self.texts:
            return None
        v = self.texts[key]
        return text if v is None else _like(text, v)

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        write_atomic(self.path, json.dumps({"info": self.info, "texts": self.texts}, ensure_ascii=False,
                                           separators=(",", ":")).encode("utf-8"))


def _store(project):
    """The game's Store, or None; read again only if its file changed."""
    path = _path(project.profile, project.test, RECEIVED)
    try:
        stat = os.stat(path)
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None
    known = getattr(project, "_received_store", None)
    if known is None or known[0] != stamp:
        try:
            data = shared_file.read_json(path)
            store = Store(path, dict(data["info"]), dict(data["texts"]))
        except (OSError, ValueError, KeyError, TypeError) as e:  # damaged: as without it
            project.log("  ! I can't read the shared translation saved for this game (%s): continuing without" % e)
            store = None
        project._received_store = known = (stamp, store)
    return known[1]


def _save(project, new):
    """Puts the received translations {text: {value, before}} in the game's memory: first the note of where they come
    from, so that none of them is ever left without it."""
    if not new:
        return
    path = _path(project.profile, project.test, FROM_SHARED)
    notes = _notes(project.profile, project.test)
    shared_file.save_merging(path, dict(notes, **new), notes)
    machine = project._read_machine()
    problems = False
    for t, note in new.items():
        project.memory[t] = machine[t] = note["value"]
        problems = project._problems.pop(t, None) is not None or problems
    if not project.test:
        project._machine_file.save(machine)
    project._save_memory()
    if problems:
        project._save_problems()


def _notes(profile, test=False):
    try:
        data = shared_file.read_json(_path(profile, test, FROM_SHARED))
    except (OSError, ValueError):
        return {}
    return {t: n for t, n in data.items() if isinstance(n, dict) and isinstance(n.get("value"), str)} \
        if isinstance(data, dict) else {}


def still_there(profile, memory, test=False):
    """{text: note} of the saved translations that came from a shared translation and were not changed since."""
    return {t: n for t, n in _notes(profile, test).items() if memory.get(t) == n["value"]}


def receive(profile_path, path, log=print, backend=None):
    """The translations of the file become the received ones of the game (whose profile is ready, see
    automatic.analyze_and_translate); those of the texts already translated by machine replace them at once. Returns the
    translator to use for the other texts: the chosen one, or "none" if it is not ready."""
    shared = read(path)
    p = Project(profile_path, log, test=backend == "fake")
    check_language(shared.header, p.profile["target_language"])
    store = Store(_path(p.profile, p.test, RECEIVED), dict(shared.header, new=True), shared.texts)
    checks, new, by_hand, unknown = Checks(p, list(p.memory)), {}, 0, 0
    machine, notes = p._read_machine(), still_there(p.profile, p.memory, p.test)
    for t, old in p.memory.items():
        v = store.find(t)
        if v is None or v == old or not isinstance(old, str):
            continue
        if not p.test and machine.get(t) != old:  # fixed by hand, or saved by a version that did not note which ones
            by_hand, unknown = by_hand + (t in machine), unknown + (t not in machine)
        elif not checks.problems(t, v):
            # (from a previous shared translation: what was there before that one)
            new[t] = {"value": v, "before": notes[t].get("before") if t in notes else old}
    store.info["replaced"] = len(new)
    store.save()
    if new and p.profile.get("engine") == "unity" and not p.test:  # the lines in XUnity's cache change with them
        from . import corrections
        cache, excluded = corrections._game_cache(p.profile), p.profile.get("missing_chars")
        corrections.mark_to_write(p.profile, {t: (cache[t], n["value"]) for t, n in new.items()
                                              if cache.get(t) in _written_as(p.memory[t], excluded, p)})
    _save(p, new)
    log("Shared translation: %d texts in the file" % shared.header["texts"])
    if new:
        log("  Automatic translations already saved, replaced by it: %d" % len(new))
    if by_hand:
        log("  Your own corrections stay: %d" % by_hand)
    if unknown:
        log("  Translations saved by an old version of PatchSmith, which didn't remember the ones you corrected: %d; "
            "they stay" % unknown)
    if backend in (None, "fake"):
        return backend
    try:
        create_backend(backend, lambda _m: None)
    except BackendError as e:
        if e.code != "TRANSLATOR_MISSING":
            raise
        return "none"  # (said when there is something left to translate: NoTranslator.pause)
    return backend


def _written_as(v, excluded, project):
    """A translation as it can be in XUnity's cache: also without the letters that the game's fonts lack."""
    from .characters import adapt_without
    return (v, adapt_without(v, set(excluded), project.profile["target_language"], partly=True)) if excluded and v \
        else (v,)


def take(project, texts, redo=None):
    """Called by Project.translate_texts before translating: the texts not translated yet (or whose saved translation is
    to be redone: they leave 'redo') that the received file has, if their translation passes the checks. In
    project.received the counts for the outcome."""
    store = _store(project)
    if store is None:
        return 0
    redo = {} if redo is None else redo
    checks, new, covered, refused = None, {}, 0, 0
    for t in texts:
        v = store.find(t)
        if v is None:
            continue
        covered += 1
        old = project.memory.get(t)
        if isinstance(old, str) and (t not in redo or v == old):
            continue
        checks = checks or Checks(project, texts)  # (it reads the user's glossary too, which comes first)
        if project._glossary.exact(t) not in (None, v):
            continue
        if checks.problems(t, v):
            refused += 1
            continue
        new[t] = {"value": v, "before": None}
        redo.pop(t, None)
    _save(project, new)
    if not project.recovery:  # (the live translator: one text at a time, no counts)
        return len(new)
    first, taken = store.info.get("new"), len(new) + (store.info.get("replaced") or 0)
    if getattr(project, "received", None) is None and (first or new):
        project.received = {"covered": covered, "texts": len(texts), "taken": taken, "refused": refused}
        project.log("  Shared translation: it has %d of the game's %d texts" % (covered, len(texts)))
        if refused:
            project.log("  %d of its translations aren't used: they don't pass the checks" % refused)
    if first:
        if not covered:
            project.log("  ! " + NOTHING_COVERED)
        if not covered and not taken and project.profile.get("engine") not in WHILE_PLAYING:
            os.remove(store.path)  # the file of another game: nothing of it is kept
        else:
            store.info.update(new=False, replaced=0)
            store.save()
    return len(new)


def offered(project, texts):
    """The texts for which the received file has a translation."""
    store = _store(project)
    return {t for t in texts if store.find(t) is not None} if store else set()


def present(project):
    """True if the game has a shared translation to look into."""
    return _store(project) is not None


def translation_while_playing(project, text):
    """For the translator started by the game (xunity_service): the received translation of a text met now, which goes
    into the game's memory, or None."""
    if not take(project, [text]) and text not in project.memory:
        own = project._glossary.exact(text)  # (not taken because it is a term of the user's glossary)
        if own is not None:
            project.memory[text] = project._read_machine()[text] = own
            project._save_memory()
    v = project.memory.get(text)
    return v if isinstance(v, str) and v else None


# --- taking it out again -----------------------------------------------------------------------------------------

def remove(profile_path, log=print, test=False):
    """Takes out the game's shared translation: the translations that came from it (not the ones changed since) go back
    to what they were before, or become texts to translate; nothing of the file is kept. For Unity also in XUnity's
    cache (with the game closed). Returns how many."""
    p = Project(profile_path, log, test=test)
    notes = still_there(p.profile, p.memory, test)
    machine = p._read_machine()
    if p.profile.get("engine") == "unity" and not test:
        _undo_cache(p, notes)
    for t, note in notes.items():
        if isinstance(note.get("before"), str):
            p.memory[t] = machine[t] = note["before"]
        else:
            del p.memory[t]
            machine.pop(t, None)
        p._problems.pop(t, None)
    p._save_memory()
    if not test:
        p._machine_file.save(machine)
    p._save_problems()
    for path in paths(p.profile, test):  # last: until here it can be repeated
        if os.path.exists(path):
            os.remove(path)
    log("Shared translation removed: %d texts" % len(notes))
    return len(notes)


def _undo_cache(project, notes):
    """The lines of XUnity's cache (the game's and the one saved by "Restore originals") written with a shared
    translation: the previous translation again, or no line (the text is translated again when it appears)."""
    from . import adapter_unity, corrections
    profile = project.profile
    folder, a, excluded = profile["game_folder"], profile["target_language"], profile.get("missing_chars")
    waiting = corrections.to_write(profile)  # (not in the cache yet)
    corrections.written_texts(profile, [t for t, n in notes.items() if waiting.get(t, {}).get("value") == n["value"]])
    for path in (adapter_unity._cache_path(folder, a), adapter_unity.saved_cache_path(profile["name"], a)):
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError:
            continue
        output = []
        for line in raw.split(b"\n"):
            pair = adapter_unity._xunity_line(line.decode("utf-8-sig", "replace").rstrip("\r"))
            note = notes.get(pair[0]) if pair else None
            if note and pair[1] in _written_as(note["value"], excluded, project):
                before = note.get("before")
                if not isinstance(before, str):
                    continue
                before = _written_as(before, excluded, project)[-1] or before
                end = b"\r" if line.endswith(b"\r") else b""
                line = ("%s=%s" % tuple(map(adapter_unity._encode_xunity, (pair[0], before)))).encode("utf-8") + end
            output.append(line)
        data = b"\n".join(output)
        if raw.startswith(b"\xef\xbb\xbf") and not data.startswith(b"\xef\xbb\xbf"):  # (it was on a line changed now)
            data = b"\xef\xbb\xbf" + data
        if data != raw:
            write_atomic(path, data)


def remove_from_game(folder, log=print, test=False, outcome=None):
    """"Remove the shared translation": out of the saved translations (remove), then the game is written again
    without it ("Reapply"). True if everything is fine, as automatic.reapply."""
    from . import auto
    path = auto.find_profile(folder)
    if path:
        remove(path, log, test)
        p = Project(path, log, test=test)
        # no translation left, except perhaps the words that are always ready (see Project._ready_words): some engines
        # would have nothing to write, and the removed one would stay in the game
        ready = {t for t in p.with_ready_words("en") if p.is_machine(t)}
        if p.profile.get("engine") not in WHILE_PLAYING and not any(
                isinstance(v, str) and t not in ready for t, v in p.memory.items()):
            for t in ready:  # (the next translation puts them back)
                del p.memory[t]
            p._save_memory()
            restored = {}
            if not auto.restore(folder, log, restored) and restored["outcome"].code != "ALREADY_ORIGINAL":
                if outcome is not None:
                    outcome.update(restored)
                return False
    return auto.reapply(folder, log, test=test, outcome=outcome)


def profile_of(folder):
    """The profile's path of the game in the folder, or None (no translation yet)."""
    from . import auto
    try:
        path = auto.find_profile(folder)
        if path:
            with open(path, encoding="utf-8") as f:
                legacy.load(f)["target_language"]
        return path
    except (OSError, ValueError, KeyError, TypeError):
        return None
