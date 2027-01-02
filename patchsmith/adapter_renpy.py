"""Ren'Py adapter: the translation is added as new script files, with the engine's own "translate ... strings" blocks.

The game is not touched. PatchSmith reads the texts from the game's scripts (.rpyc, or .rpy, loose or inside standard
.rpa archives) and from the engine's menus (renpy/common), and adds the folder <game>/game/patchsmith with:
- patchsmith_texts_01.rpy, 02...: "translate patchsmith_it strings:" with the pairs old -> new. Ren'Py looks for every
  text it is about to show (dialogues, choices, menus) among these pairs, in every version from 6.18 on;
- patchsmith_start.rpy: at startup it shows those pairs in place of the game's original language. The language saved by
  the player and the game's language menu are not touched: the other languages stay as they are, and choosing the
  original one shows the translation.
Everything is listed with its fingerprint in patchsmith-renpy.json; "Restore originals" removes the files, and the
.rpyc files Ren'Py compiles from them at the first start.

How the files are read:
- a .rpyc and the index of a .rpa are Python "pickles": data that, read the ordinary way, can run any program. Here they
  go through a restricted reader that knows only the names of Ren'Py's own classes, replaces them with empty containers
  and refuses everything else;
- a .rpyc is the exact script the game runs, so it is preferred to the .rpy when it was made from it (fingerprint at the
  end of the file) or when there is no .rpy; a .rpy changed afterwards is read directly, as Ren'Py does;
- archives with a format of their own and encrypted scripts are a protection chosen by the developers: they are not
  opened.
"""
import ast
import collections
import copy
import datetime
import glob
import hashlib
import io
import json
import os
import pickle
import re
import string
import struct
import warnings
import zlib

from . import language, legacy, names as game_names, renpy_code, typed_words
from .adapter_csv import column_language
from .adapter_godot import SEEN
from .adapter_webjson import write_atomic
from .characters import Filter, adapt_chars, undrawable
from .font_unity import ttf_chars, unpack_woff
from .text import DETAIL

MANIFEST = "patchsmith-renpy.json"  # in the game's folder, next to the executable
FOLDER = "patchsmith"  # inside the scripts' folder (not in tl/: see config.defer_tl_scripts, off by default)
START_FILE = "patchsmith_start.rpy"
TEXTS_FILE = "patchsmith_texts_%02d.rpy"
HEADER = '# Added by PatchSmith: "Restore originals" in PatchSmith removes this folder.'
MIN_VERSION = (6, 18)  # the oldest engine whose source was checked for "translate ... strings"
MAX_SCRIPT = 64 * 1024 * 1024  # a script, compressed or not
MAX_INDEX = 64 * 1024 * 1024  # the index of an archive
MAX_FONT = 64 * 1024 * 1024
MAX_OBJECTS = 4_000_000  # objects in a single script (a real one has about one every 30 bytes)
MAX_COPIED = 64 * 1024 * 1024  # elements copied while the containers of a pickle are built again
MAX_NAMES = 20_000  # different class names in a single pickle
MAX_LINE = 60_000  # Ren'Py refuses logical lines over 65536 characters
PAIRS_PER_FILE = 1500
MAX_SEEN = 3000  # texts noted while playing (in SEEN, see START_SEEN_WORDS)
OFFICIAL_SHARE = 0.25  # a language is an official translation from this share of the dialogues on


class RenpyError(Exception):
    """A script or an archive that cannot be read. The message is for the player."""


class ProtectedError(RenpyError):
    """An archive or a script in a format of its own (modified engine, encryption): it is not opened."""


UNEXPECTED = "unexpected data"
TOO_MUCH = "too much data"
OWN_ARCHIVE = "archive in a format of its own"
OWN_SCRIPT = "encrypted or damaged script"
BAD_CODES = "a variable, a value or a tag of the original ([name], {b}) is missing or out of place"
NOT_READABLE = "The translation file would not be readable by the game: I haven't added anything."


# --- pickle: restricted reader ---------------------------------------------------------------------------------------

class _Stub:
    """An empty container in place of one of Ren'Py's objects: it keeps what the file says about it and does nothing.
    'module' and 'name' tell which class it stands for."""
    __slots__ = ("args", "state", "content")
    module = name = ""
    registry = None  # the objects of this file, in the order they were created (the order of the script)

    def __new__(cls, *args, **_kwargs):
        o = object.__new__(cls)
        o.args, o.state, o.content = args, None, None
        cls.registry.append(o)
        if len(cls.registry) > MAX_OBJECTS:
            raise pickle.UnpicklingError(TOO_MUCH)
        return o

    def __init__(self, *_args, **_kwargs):
        pass

    def __setstate__(self, state):
        self.state = state

    def _more(self, value):
        if self.content is None:
            self.content = []
        self.content.append(value)

    append = add = _more

    def extend(self, values):
        self._more(list(values))

    def __setitem__(self, key, value):
        self._more((key, value))


class _Text:
    """In place of str/unicode as a class (the base of Ren'Py's PyExpr in the oldest pickles)."""
    __slots__ = ()

    def __new__(cls, value="", *_args):
        if not isinstance(value, str):
            raise pickle.UnpicklingError(UNEXPECTED)
        return value

    def __setstate__(self, state):
        raise pickle.UnpicklingError(UNEXPECTED)


class _Encode(_Text):
    """In place of _codecs.encode: how Python 3 writes bytes in a protocol 2 pickle."""
    __slots__ = ()

    def __new__(cls, value="", encoding="latin1", *_args):
        if not isinstance(value, str) or encoding not in ("latin1", "latin-1", "utf-8"):
            raise pickle.UnpicklingError(UNEXPECTED)
        return value.encode(encoding)


class _Bytes(_Text):
    """In place of bytes: how Python 3 writes the empty ones in a protocol 2 pickle (with a number it would make as many
    zeros)."""
    __slots__ = ()

    def __new__(cls, *args):
        if args:
            raise pickle.UnpicklingError(UNEXPECTED)
        return b""


class _Rebuild(_Text):
    """In place of copy_reg._reconstructor: how old pickles create the objects."""
    __slots__ = ()

    def __new__(cls, kind=None, _base=None, state=None, *_args):
        if not (isinstance(kind, type) and issubclass(kind, _Stub)):
            raise pickle.UnpicklingError(UNEXPECTED)
        return kind() if state is None else kind(state)


# the only names, besides Ren'Py's own, that its scripts and archives need: containers without side effects
_ALLOWED = {
    "set": set, "frozenset": frozenset, "object": object, "list": list, "dict": dict, "tuple": tuple,
    "str": _Text, "unicode": _Text, "bytes": _Bytes,
}
_ALLOWED_NAMES = {(m, n): v for m in ("__builtin__", "builtins") for n, v in _ALLOWED.items()}
_ALLOWED_NAMES.update({
    ("collections", "OrderedDict"): collections.OrderedDict,
    ("collections", "defaultdict"): collections.defaultdict,
    ("_codecs", "encode"): _Encode,
    ("copy_reg", "_reconstructor"): _Rebuild, ("copyreg", "_reconstructor"): _Rebuild,
})


# the operations of a pickle: those with a fixed length, many at a time ("r" and "p" only with a number under 16
# millions: they make a list as long as it), those followed by lines, and those that say how long they are
_SHORT = re.compile(rb"(?:[()012NQRabdelostu}\]\x81\x85-\x89\x8f-\x94\x97\x98]|[Khq\x80\x82].|[M\x83]..|[Jj\x84].{4}"
                    rb"|r...\0|[G\x95].{8}|p\d{1,7}\n){1,500}", re.S)
_LINES = {b"F": 1, b"I": 1, b"L": 1, b"P": 1, b"S": 1, b"V": 1, b"g": 1, b"c": 2, b"i": 2}
_SIZED = {b"C": 1, b"U": 1, b"\x8a": 1, b"\x8c": 1, b"B": 4, b"T": 4, b"X": 4, b"\x8b": 4, b"\x8d": 8, b"\x8e": 8,
          b"\x96": 8}
_MAKERS = b"()]}dlotR\x81\x85\x86\x87\x8f\x91\x92"  # the operations that create an object


def _look_over(data):
    """RenpyError if a pickle would take far more memory than its size: ten bytes are enough to ask for 32 GB, and the
    ordinary reader takes them before saying anything. Nothing is read here: only the operations are counted."""
    pos = made = 0
    while True:
        m = _SHORT.match(data, pos)
        if m:
            made += len(m.group(0)) - len(m.group(0).translate(None, _MAKERS))
            if made > MAX_OBJECTS:
                raise RenpyError(TOO_MUCH)
            pos = m.end()
            continue
        operation = data[pos:pos + 1]
        if operation == b".":  # the end: what follows is never read
            return
        if operation in _SIZED:
            digits = _SIZED[operation]
            pos += 1 + digits + int.from_bytes(data[pos + 1:pos + 1 + digits], "little")
            if pos > len(data):
                raise RenpyError(UNEXPECTED)
        elif operation in _LINES:
            for _ in range(_LINES[operation]):
                pos = data.find(b"\n", pos + 1)
                if pos < 0:
                    raise RenpyError(UNEXPECTED)
            pos += 1
        else:
            raise RenpyError(UNEXPECTED)


class _Unpickler(pickle.Unpickler):
    """Never the plain pickle.load: no name of the file becomes a real function or class of the computer."""

    def __init__(self, data, encoding, scripts):
        super().__init__(io.BytesIO(data), fix_imports=False, encoding=encoding,
                         errors="surrogateescape" if encoding == "utf-8" else "strict")
        self.scripts, self.objects, self.classes, self.copied = scripts, [], {}, 0

    def _counted(self, kind):
        """In place of set, list...: the same container, but the elements copied into all of them have a limit (a few
        bytes can ask for another copy of a long list)."""
        def make(_cls, *args):
            self.copied += sum(len(a) for a in args if hasattr(a, "__len__"))
            if self.copied > MAX_COPIED:
                raise pickle.UnpicklingError(TOO_MUCH)
            return kind(*args)
        return type("_Counted", (_Text,), {"__slots__": (), "__new__": make})

    def find_class(self, module, name):
        if (module, name) in _ALLOWED_NAMES:
            kind = _ALLOWED_NAMES[module, name]
            if issubclass(kind, _Text) or kind is object:
                return kind
            if kind not in self.classes:
                self.classes[kind] = self._counted(kind)
            return self.classes[kind]
        # Ren'Py's classes, and those a game defines in its scripts ("store"): only as empty containers
        if self.scripts and module.split(".")[0] in ("renpy", "store", "_ast"):
            kind = self.classes.get((module, name))
            if kind is None:
                if len(self.classes) >= MAX_NAMES:
                    raise pickle.UnpicklingError(TOO_MUCH)
                kind = type("_Stub", (_Stub,), {"__slots__": (), "module": module, "name": name,
                                               "registry": self.objects})
                self.classes[module, name] = kind
            return kind
        raise pickle.UnpicklingError("%s.%s" % (module[:60], name[:60]))

    def persistent_load(self, pid):
        raise pickle.UnpicklingError(UNEXPECTED)


def safe_load(data, scripts=True, encoding="utf-8"):
    """(content, objects in order) of a pickle, read by the restricted reader. RenpyError if it holds anything else
    than data and Ren'Py's own classes. scripts=False: only plain data (the index of an archive)."""
    _look_over(data)
    reader = _Unpickler(data, encoding, scripts)
    try:
        return reader.load(), reader.objects
    except (pickle.PickleError, ArithmeticError, AttributeError, EOFError, ImportError, LookupError, MemoryError,
            RecursionError, TypeError, ValueError, struct.error) as e:
        raise RenpyError("%s (%s)" % (UNEXPECTED, str(e)[:120] or type(e).__name__)) from None


def _inflate(data, limit):
    """zlib.decompress with a limit on the result."""
    d = zlib.decompressobj()
    try:
        output = d.decompress(data, limit + 1)
    except zlib.error as e:
        raise RenpyError("%s (%s)" % (UNEXPECTED, e)) from None
    if len(output) > limit:
        raise RenpyError(TOO_MUCH)
    if not d.eof:
        raise RenpyError(UNEXPECTED)
    return output


def _fields(o):
    """The attributes of an object: its state is a dictionary, or (dictionary or None, dictionary of the slots)."""
    state = o.state
    if isinstance(state, dict):
        return state
    if isinstance(state, tuple) and len(state) == 2 and all(x is None or isinstance(x, dict) for x in state):
        if state[0] and state[1]:
            return dict(state[0], **{k: v for k, v in state[1].items() if isinstance(k, str)})
        return state[1] or state[0] or {}
    return {}


# --- archives (.rpa) -------------------------------------------------------------------------------------------------

class Archive:
    """An .rpa archive in one of the two formats written by Ren'Py. In 3.0 the numbers of the index are combined with
    a key written in clear in the header: every Ren'Py game reads it this way. Anything else is refused."""

    def __init__(self, path):
        self.path, self.index = path, {}
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(40)
            m = re.match(rb"RPA-3\.0 ([0-9a-fA-F]{16}) ([0-9a-fA-F]{8})\s", head)
            old = re.match(rb"RPA-2\.0 ([0-9a-fA-F]{16})\s", head)
            if not m and not old:
                raise ProtectedError(OWN_ARCHIVE)
            offset, key = int((m or old).group(1), 16), int(m.group(2), 16) if m else 0
            if not 0 < offset < size or size - offset > MAX_INDEX:
                raise ProtectedError(OWN_ARCHIVE)
            f.seek(offset)
            data = f.read(MAX_INDEX + 1)
        try:
            index, _ = safe_load(_inflate(data, MAX_INDEX), scripts=False, encoding="latin-1")
        except RenpyError as e:
            raise ProtectedError(OWN_ARCHIVE) from e
        if not isinstance(index, dict):
            raise ProtectedError(OWN_ARCHIVE)
        for name, pieces in index.items():
            output = []
            for p in pieces if isinstance(pieces, list) else [None]:
                if not isinstance(p, tuple) or len(p) not in (2, 3) or not all(type(n) is int for n in p[:2]):
                    raise ProtectedError(OWN_ARCHIVE)
                start = p[2] if len(p) == 3 and p[2] else b""
                start = start.encode("latin-1", "replace") if isinstance(start, str) else start
                a, n = p[0] ^ key, p[1] ^ key
                if not isinstance(start, bytes) or a < 0 or n < 0 or a + n > size:
                    raise ProtectedError(OWN_ARCHIVE)
                output.append((a, n, start))
            if isinstance(name, bytes):
                name = name.decode("utf-8", "replace")
            if isinstance(name, str):
                self.index[name.replace("\\", "/")] = output

    def read(self, name, limit=MAX_SCRIPT):
        output = []
        with open(self.path, "rb") as f:
            for offset, size, start in self.index[name]:
                limit -= size + len(start)
                if limit < 0:
                    raise RenpyError(TOO_MUCH)
                f.seek(offset)
                output.append(start + f.read(size))
        return b"".join(output)


# --- the game --------------------------------------------------------------------------------------------------------

def _script_folder(root):
    """The folder with the game's scripts (usually "game"), searched like the engine: from the executable's name."""
    names = []
    for exe in sorted(glob.glob(os.path.join(glob.escape(root), "*.exe"))):
        base = re.sub(r"-32$", "", os.path.splitext(os.path.basename(exe))[0])
        names += [base] + [base[m.end():] for m in re.finditer(r"[ _]", base)]
    for name in list(dict.fromkeys(n for n in names if n)) + ["game", "data"]:
        path = os.path.join(root, name)
        if name.lower() not in ("renpy", "lib") and os.path.isdir(path) and _has_scripts(path):
            return path
    return None


def _has_scripts(folder):
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and not (root == folder and d == FOLDER)]
        if any(f.lower().endswith((".rpy", ".rpyc", ".rpa")) for f in files):
            return True
    return False


def _is_game(folder):
    return os.path.isdir(os.path.join(folder, "renpy", "common")) and _script_folder(folder) is not None


def find_games(folder):
    """The Ren'Py games of the folder: the folders with the executable, "renpy" and the scripts' folder next to each
    other. Also from inside the game (game/), and from up to two folders above. The copy for macOS (*.app) does not
    count."""
    folder = os.path.abspath(folder)
    if _is_game(folder):
        return [folder]
    above = os.path.dirname(folder)
    if above != folder and _is_game(above) and (
            os.path.normcase(_script_folder(above)) == os.path.normcase(folder)
            or os.path.basename(folder).lower() == "renpy"):
        return [above]
    output, level = [], [folder]
    for _ in range(2):
        below = []
        for d in level:
            try:
                names = sorted(os.listdir(d))
            except OSError:
                continue
            below += [os.path.join(d, n) for n in names if not n.startswith(".") and not n.lower().endswith(".app")
                      and n.lower() not in ("lib", "renpy") and os.path.isdir(os.path.join(d, n))]
        output += [d for d in below if _is_game(d)]
        level = [d for d in below if d not in output]
    return output


def _read_text(path, limit=200_000):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def engine_version(root, scripts=None):
    """The version of the game's Ren'Py as a tuple (8, 3, 7), or None if no file says it."""
    engine = os.path.join(root, "renpy")
    m = re.search(r"^version\s*=\s*u?['\"](\d+)\.(\d+)(?:\.(\d+))?", _read_text(os.path.join(engine, "vc_version.py")),
                  re.M)
    if not m:  # (7.5 and 8.0 have both numbers in the same file, for the two versions of Python)
        found = list(re.finditer(r"^\s*version_tuple\s*=\s*\w*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)",
                                 _read_text(os.path.join(engine, "__init__.py")), re.M))
        python3 = glob.glob(os.path.join(glob.escape(root), "lib", "py3-*"))
        m = found[-1 if python3 else 0] if found else None
    if not m and scripts:
        m = re.match(r"\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", _read_text(os.path.join(scripts, "script_version.txt")))
    if not m:  # written by the engine itself the last time the game was started
        m = re.search(r"^Ren'Py (\d+)\.(\d+)\.(\d+)", _read_text(os.path.join(root, "log.txt")), re.M)
    return tuple(int(n or 0) for n in m.groups()) if m else None


def _loose_files(scripts):
    """{path relative to the scripts' folder: whole path} of the files the engine sees there, without PatchSmith's."""
    output = {}
    for base, dirs, files in os.walk(scripts):
        rel = os.path.relpath(base, scripts).replace(os.sep, "/")
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (
            rel == "." and d.lower() in (FOLDER, "cache", "saves")))
        for f in files:
            if not f.startswith("."):
                output[f if rel == "." else rel + "/" + f] = os.path.join(base, f)
    return output


def _sources(loose):
    """{file: size} of the scripts and archives the game runs: they change when the game is updated. The .rpyc that has
    its .rpy is not there (the engine makes it again by itself)."""
    names, output = {n.lower() for n in loose}, {}
    for name, path in loose.items():
        low = name.lower()
        if low.endswith((".rpa", ".rpy", ".rpym", "_ren.py")) or (
                low.endswith((".rpyc", ".rpymc")) and low[:-1] not in names and low[:-5] + "_ren.py" not in names):
            try:
                output[name] = os.path.getsize(path)
            except OSError:
                continue
    return output


class Game:
    """A Ren'Py game: its folder, its scripts (loose and in the archives) and what could not be read."""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.scripts = _script_folder(self.root)
        if self.scripts is None:
            raise RenpyError("There are no Ren'Py scripts in this folder.")
        self.version = engine_version(self.root, self.scripts)
        self.loose = _loose_files(self.scripts)
        self.archives, self.refused = [], []  # refused: [(name, reason)]
        for name in sorted(n for n in self.loose if "/" not in n and n.lower().endswith((".rpa", ".rpi"))):
            if name.lower().endswith(".rpi"):  # the index of the archives of 2009 (version 1)
                self.refused.append((name, OWN_ARCHIVE))
                continue
            try:
                self.archives.append(Archive(self.loose[name]))
            except ProtectedError as e:
                self.refused.append((name, str(e)))
        # like the engine: a loose file comes before the archives, and the last archive before the others
        self.packed = {}
        for a in self.archives:
            for name in a.index:
                self.packed[name] = a
        self._lower = {}
        for name in list(self.packed) + list(self.loose):
            self._lower[name.lower()] = name

    def has(self, name):
        return name.replace("\\", "/").lower() in self._lower

    def read(self, name, limit=MAX_SCRIPT):
        """The bytes of a file of the game (as the engine sees it), None if missing."""
        name = self._lower.get(name.replace("\\", "/").lower())
        if name is None:
            return None
        if name in self.loose:
            if os.path.getsize(self.loose[name]) > limit:
                raise RenpyError(TOO_MUCH)
            with open(self.loose[name], "rb") as f:
                return f.read()
        return self.packed[name].read(name, limit)

    def languages(self):
        """{folder of tl/: language code or None} of the translations inside the game, without the empty ones."""
        output = {}
        for name in list(self.packed) + list(self.loose):
            m = re.match(r"tl/([^/]+)/.+\.rpym?c?$", name, re.I)
            if m and m.group(1).lower() != "none" and not m.group(1).lower().startswith("patchsmith"):
                output[m.group(1)] = column_language(m.group(1))
        return output

    def sources(self):
        return _sources(self.loose)


# --- strings and lines of a script -----------------------------------------------------------------------------------

_MARK = re.compile(r"(?<![\w.])_([_p]?)[ \t]*\(")
_BLANK = re.compile(r"(?:\s|\\\n)*")


def _python_strings(source, pos=0):
    """(text, position after it) of one or more adjacent Python strings starting at pos, or (None, pos)."""
    pieces = []
    while True:
        start = _BLANK.match(source, pos).end()
        m = renpy_code.PYTHON_STRING.match(source, start)
        if not m:
            break
        prefix = m.group(0)[:3].split(m.group(0)[-1])[0].lower()
        if "f" in prefix or "b" in prefix:
            return None, pos
        try:
            pieces.append(ast.literal_eval(m.group(0)))
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            return None, pos
        pos = m.end()
    return ("".join(pieces), pos) if pieces else (None, pos)


def _paragraphs(text):
    """What Ren'Py's _p() makes of a text: the lines of a paragraph become one, a blank line separates paragraphs."""
    lines = [r.strip() for r in text.split("\n")]
    if lines and not lines[0]:
        lines.pop(0)
    if lines and not lines[-1]:
        lines.pop()
    output, paragraph = "", []
    for r in lines:
        if not r:
            output += " ".join(paragraph) + "\n\n"
            paragraph = []
        else:
            paragraph.append(r)
            if re.search(r"\{p[^}]*\}$", r):
                output += " ".join(paragraph)
                paragraph = []
    return output + " ".join(paragraph)


def marked_strings(source):
    """The texts marked for translation in a piece of Python code: _("..."), __("...") and _p(\"\"\"...\"\"\")."""
    output = []
    if "_" not in source:
        return output
    for m in _MARK.finditer(source):
        text, end = _python_strings(source, m.end())
        if text is not None and source[_BLANK.match(source, end).end():][:1] == ")":
            output.append(_paragraphs(text) if m.group(1) == "p" else text)
    return output


def literal(expression):
    """The text of an expression that is only a string ("Start"), or None."""
    text, end = _python_strings(expression)
    return text if text is not None and not expression[end:].strip() else None


_ESCAPES = {"{": "{{", "[": "[[", "%": "%%", "n": "\n"}
_SCRIPT_STRING = {q: re.compile(r"r?%s([^\\%s]*(?:\\.[^\\%s]*)*)%s" % (q, q, q, q), re.S) for q in "\"'`"}
_SCRIPT_TRIPLE = {q: re.compile(r"r?%s([^\\%s]*(?:(?:\\.|%s(?!%s))[^\\%s]*)*)%s" % (q * 3, q, q, q * 2, q, q * 3), re.S)
                  for q in "\"'`"}


def _dequote(text):
    def one(m):
        c = m.group(1)
        if c[0] == "u":
            return chr(int(m.group(2), 16)) if m.group(2) else ""
        return _ESCAPES.get(c, c)
    return re.sub(r"\\(u([0-9a-fA-F]{1,4})|.)", one, text, flags=re.S)


def script_string(text, pos=0):
    """(texts, position after it) of a string of a Ren'Py statement (say, menu), with the engine's rules: spaces and
    line breaks collapsed, then \\n, \\", \\[, \\{ and \\%. A string in triple quotes is split into paragraphs, each
    one a dialogue of its own. (None, pos) if there is no string."""
    pos = _BLANK.match(text, pos).end()
    q = text[pos:pos + 1]
    raw = q == "r"
    if raw:
        q = text[pos + 1:pos + 2]
    if q not in _SCRIPT_STRING or not q:
        return None, pos
    triple = text.startswith(q * 3, pos + raw)
    m = (_SCRIPT_TRIPLE if triple else _SCRIPT_STRING)[q].match(text, pos)
    if not m:
        return None, pos
    body = m.group(1)
    if raw:
        return [body], m.end()
    if not triple:
        return [_dequote(re.sub(r"[ \n]+", " ", body))], m.end()
    pieces = re.sub(r" *\n *", "\n", body).split("\n\n")
    return [_dequote(re.sub(r"[ \n]+", " ", p.strip())) for p in pieces if p.strip()], m.end()


_PLAIN = re.compile(r"[^\n\t\\()\[\]{}#\"'`]+")


def logical_lines(text):
    """[(line number, indentation, text)] of a script, split like the engine does: a line goes on inside brackets and
    strings; comments and blank lines are left out. RenpyError where Ren'Py would refuse the file."""
    data = text.lstrip("\ufeff").replace("\r", "") + "\n\n"
    output, pos, number, end = [], 0, 1, len(data)
    while pos < end:
        start, start_pos, depth, line = number, pos, 0, []
        while True:
            m = _PLAIN.match(data, pos)
            if m:
                line.append(m.group(0))
                pos = m.end()
            if pos >= end:
                raise RenpyError("line %d is not valid for Ren'Py" % start)
            c = data[pos]
            if c == "\t":
                raise RenpyError("line %d is not valid for Ren'Py" % number)
            if c == "\n":
                number += 1
                pos += 1
                if not depth:
                    break
                line.append(c)
            elif c == "\\":
                following = data[pos:pos + 2]
                number += following == "\\\n"
                line.append(following if following == "\\\n" else c)
                pos += len(line[-1])
            elif c in "([{":
                depth += 1
                line.append(c)
                pos += 1
            elif c in ")]}":
                depth = max(0, depth - 1)
                line.append(c)
                pos += 1
            elif c == "#":
                pos = data.index("\n", pos)
            else:  # a string
                m = (_SCRIPT_TRIPLE if data.startswith(c * 3, pos) else _SCRIPT_STRING)[c].match(data, pos)
                if not m:
                    raise RenpyError("line %d is not valid for Ren'Py" % number)
                line.append(m.group(0))
                number += m.group(0).count("\n")
                pos = m.end()
        if pos - start_pos > 65536:
            raise RenpyError("line %d is not valid for Ren'Py" % start)
        joined = "".join(line)
        if joined.strip():
            output.append((start, len(joined) - len(joined.lstrip(" ")), joined.strip()))
    return output


def blocks(lines):
    """The lines as a tree, by indentation: [(line number, text, [lines below])]."""
    root = []
    stack = [(-1, root)]
    for number, indent, text in lines:
        while stack[-1][0] >= indent:
            stack.pop()
        node = (number, text, [])
        stack[-1][1].append(node)
        stack.append((indent, node[2]))
    return root


# --- texts of a script ------------------------------------------------------------------------------------------------

_FONT_FILE = re.compile(r"[\"']([^\"'\n]+\.(?:ttf|otf|ttc))[\"']", re.I)
_FONT_SET = re.compile(r"(?<![\w.])((?:gui|style)\.[\w.]*font)\s*=(?!=)\s*([^\n]+)")
_TITLE = re.compile(r"(?<![\w.])config\.(?:name|window_title)\s*=(?!=)\s*([^\n]+)")


# the language the game starts in; the signs of a language menu
_START_LANGUAGE = re.compile(r"(?<![\w.])config\.(?:default_)?language\s*=(?!=)\s*[\"'](\w+)[\"']")
_LANGUAGE_MENU = re.compile(
    r"(?<![\w.])(?:Language\s*\(|(?:renpy\.)?(?:change_language|known_languages)\b|_preferences\.language\s*=(?!=)"
    r"|\w+\s*\(\s*_preferences\s*,\s*[\"']language[\"']|config\.(?:default_)?language\s*=(?!=)\s*(?!None\b)[A-Za-z_(])")


# define e = Character("Eileen", color="#fff"), $ e = DynamicCharacter("player_name"), Character(None, kind=nvl)
_CHARACTER = re.compile(r"(?<![\w.])([A-Za-z_]\w*(?:\.\w+)*)\s*=\s*(?:\w+\.)*\w*Character\s*\(\s*"
                        r"(?:name\s*=\s*)?(_*p?\(\s*)?")
# the characters of the engine, who are nobody
_NOBODY = {"narrator", "centered", "vcentered", "nvl", "adv", "extend", "nvl_narrator", "name_only", "bubble"}


_ASSIGNED = re.compile(r"^[ \t]*(?:\$[ \t]*)?([A-Za-z_]\w*(?:\.\w+)*)[ \t]*=[ \t]*(?:_+\([ \t]*)?(?=[\"'])", re.M)


# the pieces of a call to look at, to find an argument by its name
_CALL = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|[(\[{]|[)\]}]|"
                   r"(?<![\w.])(name|kind)\s*=(?!=)\s*(?:_+p?\(\s*)?", re.S)
_VARIABLE = re.compile(r"([A-Za-z_]\w*(?:\.\w+)*)\s*[,)]")


def _named_arguments(source, pos):
    """{"name", "kind": where its value is} of the call whose arguments start at pos."""
    output, depth = {}, 0
    for m in _CALL.finditer(source, pos):
        if m.group(1):
            if not depth:
                output.setdefault(m.group(1), m.end())
            depth += m.group().count("(")
        elif m.group() in "([{":
            depth += 1
        elif m.group() in ")]}":
            depth -= 1
            if depth < 0:
                break
    return output


def _character_name(source, m):
    """The name of a character from its definition (m: _CHARACTER); None if it has none, (variable,) if it is in a
    variable (DynamicCharacter("eileen_name"), Character(eileen_name)), ("", variable) if it is that of the character
    it is made from (Character(kind=e)), the character's own if it is not known."""
    start = m.end()
    if re.compile(r"[A-Za-z_]\w*\s*=(?!=)").match(source, start):  # (the name is not the first argument)
        named = _named_arguments(source, start)
        if "name" not in named:
            kind = _VARIABLE.match(source, named["kind"]) if "kind" in named else None
            return ("", kind.group(1)) if kind else None
        start = named["name"]
    name, end = _python_strings(source, start)
    rest = source[_BLANK.match(source, end).end():]
    if name is not None and rest[:1] in (")", ","):
        dynamic = "dynamic" in m.group().lower() or re.match(r"[^)]*?\bdynamic\s*=\s*True", rest)
        return (name.strip(),) if dynamic else name
    if name is None and re.compile(r"None\b|[)*]").match(source, start):
        return None
    variable = _VARIABLE.match(source, start)
    return (variable.group(1),) if variable else m.group(1)


def speaker_name(expression, characters, strings):
    """The name of who says a line ('e', '"Eileen"', 'e.friend'), or None. characters, strings: those of the whole game
    (see Texts)."""
    expression = (expression or "").strip()
    if not expression or expression in _NOBODY:
        return None
    made = _CHARACTER.match("_ = " + expression)
    if made:  # Character("Old man") "Hello"
        name = _character_name(made.string, made)
        name = expression if name == "_" else name
    else:
        name = _python_value(expression)
        name = name if name is not None else characters.get(expression, expression)
    for _ in range(9):  # made from another character, which can be made from another one
        if isinstance(name, tuple) and len(name) == 2:
            name = None if name[1] in _NOBODY else characters.get(name[1])
    return strings.get(name[0], expression) if isinstance(name, tuple) else name


class Texts:
    """What the scripts say, in order: 'events' are ("say", continues the previous one, text), ("menu", captions,
    choices) and ("string", text); 'default' the pairs of "translate None strings"; 'foreign' {language: (dialogues,
    {old: new})} of the translations inside the game (only of the wanted languages); 'fonts' {setting: [files]}; 'start'
    the translation of the game it starts in, if it says so; 'language_menu' True if the player can change it;
    'speakers' the expression of who says each "say" event (None: nobody), 'characters' {variable: name, None if it is
    one without a name, a tuple if the name is elsewhere: see _character_name}, 'strings' {variable: its first text};
    'unmarked' what the code shows without marking it (see renpy_code)."""

    def __init__(self, wanted=lambda name: False, styles=False):
        self.wanted, self.styles = wanted, styles  # styles: the fonts of the translations count too
        self.start, self.language_menu = None, False
        self.events, self.default, self.foreign, self.fonts, self.titles = [], {}, {}, {}, set()
        self.speakers, self.characters, self.strings = {}, {}, {}  # speakers: {place in 'events': expression}
        self.unmarked = renpy_code.Collector()

    def say(self, who, what):
        if isinstance(what, str) and what:
            self.speakers[len(self.events)] = who
            self.events.append(("say", who == "extend", what))

    def menu(self, captions, choices):
        self.events.append(("menu", [c for c in captions if c], [c for c in choices if c]))

    def string(self, text):
        if text:
            self.events.append(("string", text))

    def code(self, source, expression=False):
        """A piece of Python code: the marked texts, the fonts and the game's title (for the others: 'unmarked').
        expression: only a value of a statement."""
        for text in marked_strings(source):
            self.string(text)
        self.unmarked.code(source, expression)
        for m in _CHARACTER.finditer(source) if "Character" in source else ():
            self.characters[m.group(1)] = _character_name(source, m)
        for m in _ASSIGNED.finditer(source) if "=" in source else ():
            text = _python_strings(source, m.end())[0]
            if text and text.strip("? "):  # ("???" until the player meets them)
                self.strings.setdefault(m.group(1), text)
        if "font" in source:
            for m in _FONT_SET.finditer(source):
                self.fonts[m.group(1)] = _FONT_FILE.findall(m.group(2))
        for m in _TITLE.finditer(source) if "config" in source else ():
            self.titles.update(marked_strings(m.group(1)) or [t for t in [literal(m.group(1))] if t])
        if "anguage" in source:
            m = _START_LANGUAGE.search(source)
            self.start = m.group(1) if m else self.start
            self.language_menu = self.language_menu or bool(_LANGUAGE_MENU.search(source))

    def define(self, name, source):
        self.code("%s = %s" % (name, source))

    def screen(self, element, expression):
        """The text of a screen (text, textbutton, label, tooltip): translated by the engine even if not marked."""
        text = literal(expression)
        if text:
            self.string(text)
        else:
            self.unmarked.screen(expression)

    def language(self, name):
        return self.foreign.setdefault(name, ([], {})) if self.wanted(name) else None

    def pair(self, name, old, new):
        if not isinstance(old, str) or not isinstance(new, str):
            return
        if name is None:
            self.default[old] = new
        elif self.wanted(name):
            self.language(name)[1][old] = new


def _expression(value):
    """The text of an expression: Ren'Py's PyExpr (a string with its position) or a plain string."""
    if isinstance(value, _Stub):
        value = value.args[0] if value.args else None
    return value if isinstance(value, str) else None


def _parameter_names(value):
    """The names of the parameters of a screen or label: a Signature {name: Parameter}, before 8.2 a list of pairs."""
    value = _fields(value).get("parameters") if isinstance(value, _Stub) else None
    names = list(value) if isinstance(value, dict) else [
        v[0] for v in value if isinstance(v, tuple) and v] if isinstance(value, (list, tuple)) else []
    return [n for n in names if isinstance(n, str)]


def _reachable(start):
    """The Ren'Py objects inside another one (the statements of a block), itself included."""
    seen, output, todo = set(), [], [start]
    while todo:
        o = todo.pop()
        if isinstance(o, _Stub):
            if id(o) in seen:
                continue
            seen.add(id(o))
            output.append(o)
            todo += [v for k, v in _fields(o).items() if k != "next"]
        elif isinstance(o, dict):
            if id(o) not in seen:
                seen.add(id(o))
                todo += list(o.values())
        elif isinstance(o, (list, tuple, set, frozenset)):
            if id(o) not in seen:
                seen.add(id(o))
                todo += list(o)
    return output


_SCREEN_TEXT = {("renpy.text.text", "Text"), ("renpy.ui", "_textbutton"), ("renpy.ui", "_label")}


def _statements(data):
    """The pickle with the statements inside a .rpyc. In the format of today: header, table (number, start, length) and
    zlib pieces; number 1 has the statements as written, 2 the same ones prepared for the game. The oldest files are
    a single zlib piece."""
    if not data.startswith(b"RENPY RPC2"):
        if data[:1] != b"\x78":
            raise ProtectedError(OWN_SCRIPT)
        return _inflate(data, MAX_SCRIPT)
    pieces, pos = {}, 10
    while True:
        if pos + 12 > len(data) or len(pieces) > 100:
            raise ProtectedError(OWN_SCRIPT)
        number, start, size = struct.unpack_from("<III", data, pos)
        pos += 12
        if not number:
            break
        pieces[number] = data[start:start + size]
    piece = pieces.get(1) or pieces.get(2)
    if not piece:
        raise ProtectedError(OWN_SCRIPT)
    try:
        return _inflate(piece, MAX_SCRIPT)
    except RenpyError as e:
        raise ProtectedError(OWN_SCRIPT) from e


def read_compiled(data, texts):
    """The texts of a .rpyc into 'texts'."""
    content, objects = safe_load(_statements(data))
    if not (isinstance(content, tuple) and len(content) == 2 and isinstance(content[1], (list, _Stub))):
        raise RenpyError(UNEXPECTED)
    skipped = set()
    for o in objects:  # first the translations of the other languages: nothing inside them belongs to the original
        kind = o.name.lower()
        if kind not in ("translate", "translatesay", "translateblock", "translateearlyblock", "translatestring"):
            continue
        f = _fields(o)
        name = f.get("language")
        if kind == "translatestring":
            texts.pair(name, f.get("old"), f.get("new"))
        elif name is not None:
            inside = _reachable(o)
            skipped.update(id(x) for x in inside if not texts.styles)
            found = texts.language(name)
            if found is not None:
                found[0].extend(w for w in (_fields(x).get("what") for x in inside
                                            if x.name.lower() in ("say", "translatesay")) if isinstance(w, str))
    for o in objects:
        if id(o) in skipped:
            continue
        kind = o.name.lower()
        if kind == "pyexpr":
            source = _expression(o)
            if source:
                texts.code(source, expression=True)
        elif kind == "pycode":
            source = o.state[1] if isinstance(o.state, tuple) and len(o.state) > 1 else None
            if isinstance(source, str):  # (a PyExpr is already in the list on its own)
                texts.code(source)
        elif kind in ("say", "translatesay"):
            f = _fields(o)
            texts.say(_expression(f.get("who")), f.get("what"))
        elif kind == "menu":
            items = _fields(o).get("items")
            items = [i for i in items if isinstance(i, (tuple, list)) and len(i) == 3 and isinstance(i[0], str)] \
                if isinstance(items, list) else []
            texts.menu([i[0] for i in items if i[2] is None], [i[0] for i in items if i[2] is not None])
        elif kind in ("define", "default"):
            f = _fields(o)
            store, code = f.get("store"), f.get("code")
            source = code.state[1] if isinstance(code, _Stub) and isinstance(code.state, tuple) \
                and len(code.state) > 1 else None
            if isinstance(f.get("varname"), str) and _expression(source):
                name = ("%s.%s" % (store, f["varname"]) if isinstance(store, str) else f["varname"])
                texts.define(re.sub(r"^store\.", "", name), _expression(source))
        elif kind == "style":
            f = _fields(o)
            properties = f.get("properties")
            font = _expression(properties.get("font")) if isinstance(properties, dict) else None
            if font and isinstance(f.get("style_name"), str):
                texts.fonts["style.%s.font" % f["style_name"]] = _FONT_FILE.findall(font)
        elif kind == "sldisplayable":
            f = _fields(o)
            shown = f.get("displayable")
            shown = (shown.module, shown.name) if isinstance(shown, type) and issubclass(shown, _Stub) else None
            positional, keyword = f.get("positional"), f.get("keyword")
            if (shown in _SCREEN_TEXT or f.get("name") in ("text", "textbutton", "label")) and \
                    isinstance(positional, list) and positional:
                texts.screen(f.get("name"), _expression(positional[0]) or "")
            for k in keyword if isinstance(keyword, list) else ():
                if isinstance(k, tuple) and len(k) == 2 and k[0] == "tooltip":
                    texts.screen("tooltip", _expression(k[1]) or "")
        elif kind in ("slscreen", "label"):  # screen popup(title, text)
            f = _fields(o)
            parameters = _parameter_names(f.get("parameters"))
            if parameters and isinstance(f.get("name"), str):
                texts.unmarked.parameters[f["name"]] = parameters
        elif kind == "slfor":  # for quest in journal: ... text quest.title
            f = _fields(o)
            if isinstance(f.get("variable"), str) and _expression(f.get("expression")):
                texts.unmarked.loop(f["variable"], _expression(f["expression"]))
        elif kind in ("show", "scene"):
            image = _fields(o).get("imspec")
            image = image[0] if isinstance(image, tuple) and image else None
            if isinstance(image, tuple) and len(image) > 1 and image[0] == "text" and _expression(image[1]):
                texts.screen("text", _expression(image[1]))  # show text "The next morning"
        elif kind == "argumentinfo":  # call screen popup("You win!", button="Go on")
            values = _fields(o).get("arguments")
            values = [(v[0], _expression(v[1])) for v in values if isinstance(v, tuple) and len(v) == 2] \
                if isinstance(values, list) else []
            texts.unmarked.code("(%s)" % ", ".join("%s=%s" % v if isinstance(v[0], str) else v[1]
                                                   for v in values if v[1]))
        elif kind == "userstatement":
            line = _fields(o).get("line")
            if isinstance(line, str):
                texts.code(line)
        elif kind == "parameter":  # screen message(title=_("Warning")): since 8.2 each one is an object
            name, value = _fields(o).get("name"), _fields(o).get("default")
            if isinstance(value, str):
                texts.code("%s = %s" % (name, value) if isinstance(name, str) else value)
        elif kind == "parameterinfo":  # ... and before a list of (name, default)
            values = _fields(o).get("parameters")
            for v in values if isinstance(values, list) else ():
                if isinstance(v, tuple) and len(v) == 2 and isinstance(v[1], str):
                    texts.code("%s = %s" % v if isinstance(v[0], str) else v[1])


# statements of a script that are never a dialogue (their texts count only if marked)
_NOT_SAY = set(("$|python|define|default|image|transform|style|show|scene|hide|with|play|queue|stop|voice|jump|call|"
                "return|pass|pause|window|nvl|on|camera|rpy|testcase|layeredimage|init|translate|menu|label|screen|"
                "if|elif|else|while|for|one_line_python|old|new|IF|ELIF|ELSE").split("|"))
_SAY = re.compile(r"([A-Za-z_]\w*(?:\.\w+|\[[^\]\"'`]*\]|\([^()\"'`]*\))*)((?:\s+(?:[-@]\s*)?\w+)*?)\s*(?=r?[\"'`])")
# a character written on the spot: Character("???", color="#fff") "Who is there?", chars["mara"] "Hi."
_SAYING = re.compile(r"[A-Za-z_]\w*(?:\.\w+)*")
_IN_CALL = re.compile(r"\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|[(\[{]|[)\]}]|[^\"'`()\[\]{}]+", re.S)
_AFTER_CALL = re.compile(r"(?:\s+(?:[-@]\s*)?\w+)*?\s*(?=r?[\"'`])")
_AFTER_SAY = re.compile(r"\s*(?:$|\(|nointeract\b|with\b|id\b)")


def _speaking(text):
    """Where the one who says a line ends, if it is a name with brackets that contain strings, or None."""
    m = _SAYING.match(text)
    if not m or m.group() in _NOT_SAY:
        return None
    pos, closing = m.end(), []
    while closing or text[pos:pos + 1] in ("(", "["):
        m = _IN_CALL.match(text, pos)
        if not m:
            return None
        pos = m.end()
        if m.group() in ("(", "[", "{"):
            closing.append({"(": ")", "[": "]", "{": "}"}[m.group()])
        elif m.group() in (")", "]", "}") and m.group() != closing.pop():
            return None
        if not closing:
            pos = re.compile(r"(?:\.\w+)*").match(text, pos).end()
    return pos


def _say_parts(text):
    """(who, [texts], position after them) of a dialogue line, or None."""
    said, end = script_string(text)
    if said is not None:
        second, end2 = script_string(text, end)
        if second is not None:  # "Eileen" "Hello": a name written on the spot
            return text[:end].strip(), second, end2
        return None, said, end
    m = _SAY.match(text)
    if m:
        who, end = m.group(1), m.end()
    else:
        end = _speaking(text) if "(" in text or "[" in text else None
        m = _AFTER_CALL.match(text, end) if end else None
        if not m:
            return None
        who, end = text[:end], m.end()
    if who in _NOT_SAY:
        return None
    said, end = script_string(text, end)
    return (who, said, end) if said is not None else None


def _say(said, texts):
    """A dialogue read by _say_parts."""
    for t in said[1]:
        texts.say(said[0], t)
    if said[0] and said[0][-1] in ")]":  # _("Old man") "Hello"
        texts.code(said[0], expression=True)


def _subtree(node):
    """The text of a line and of the lines below it."""
    output, todo = [], [node]
    while todo:
        _, text, below = todo.pop()
        output.append(text)
        todo += reversed(below)
    return "\n".join(output)


def _screen_lines(nodes, texts):
    for _, text, below in nodes:
        m = re.match(r"(text|textbutton|label)\s+(?=[^\s:])", text)
        if m:
            said, _ = _python_strings(text, m.end())
            if said:
                texts.string(said)
            else:
                texts.unmarked.screen(renpy_code.simple_expression(text, m.end()))
        for m in re.finditer(r"(?<![\w.\"'])tooltip\s+(?=[\"'uUrR])", text):
            said, _ = _python_strings(text, m.end())
            if said:
                texts.string(said)
        texts.code(text)
        _screen_lines(below, texts)


def _python_value(expression):
    """The text of an 'old' or 'new' line: a string, or a marked one."""
    text = literal(expression)
    if text is None:
        found = marked_strings(expression)
        text = found[0] if len(found) == 1 else None
    return text


def _script_lines(nodes, texts):
    for _, text, below in nodes:
        m = re.match(r"init\b\s*(?:-?\s*\d+)?\s*(.*)$", text, re.S)
        if m and not m.group(1).startswith("offset"):
            text = m.group(1)
            if text in (":", ""):
                _script_lines(below, texts)
                continue
        word = re.match(r"\$|\w*", text).group(0)
        if word in ("python", "$"):
            texts.code(_subtree((0, text, below)))
        elif word == "translate":
            _translate_lines(text, below, texts)
        elif word in ("show", "scene") and re.match(r"\w+\s+text\s+[^\s:]", text):
            texts.screen("text", renpy_code.simple_expression(text, re.match(r"\w+\s+text\s+", text).end()))
        elif word == "screen":
            texts.code(text)
            _screen_lines(below, texts)
        elif word == "menu" and text.endswith(":"):
            _menu_lines(below, texts)
        elif word in ("label", "if", "elif", "else", "while") and text.endswith(":"):
            texts.code(text)
            _script_lines(below, texts)
        elif word in ("define", "default"):
            m = re.match(r"\w+\s+(?:-?\d+\s+)?([\w.]+)\s*[+|]?=\s*(.*)$", text, re.S)
            if m:
                texts.define(m.group(1), m.group(2))
            else:
                texts.code(text)
        elif word == "style":
            whole = _subtree((0, text, below))
            texts.code(whole)
            m = re.match(r"style\s+(\w+)", text)
            font = re.search(r"(?<![\w.])font\s+([^\n]+)", whole)
            if m and font:
                texts.fonts["style.%s.font" % m.group(1)] = _FONT_FILE.findall(font.group(1))
        else:
            said = None if word in _NOT_SAY and word else _say_parts(text)
            if said and not below and _AFTER_SAY.match(text, said[2]):
                _say(said, texts)
                texts.code(text[said[2]:])
            elif below and word and word not in _NOT_SAY and text.endswith(":"):
                texts.code(text)  # a statement made by the developer, with others inside
                _script_lines(below, texts)
            else:
                texts.code(_subtree((0, text, below)))


def _menu_lines(nodes, texts):
    captions, choices, chosen = [], [], []
    for _, text, below in nodes:
        first, end = script_string(text)
        if first is None or script_string(text, end)[0] is not None:
            said = None if re.match(r"(?:with|set)\b", text) else _say_parts(text)
            if said:  # the question asked by a character
                _say(said, texts)
        elif text[end:].strip():
            choices += first[:1]
            texts.code(text[end:])
            chosen.append(below)
        else:
            captions += first[:1]
    texts.menu(captions, choices)
    for below in chosen:
        _script_lines(below, texts)


def _translate_lines(text, below, texts):
    m = re.match(r"translate\s+(\w+)\s+(\w+)", text)
    if not m:
        return
    name, what = m.group(1), m.group(2)
    name = None if name.lower() == "none" else name
    if what == "strings":
        old = None
        for _, line, _ in below:
            if re.match(r"old\b", line):
                old = _python_value(line[3:])
            elif re.match(r"new\b", line):
                texts.pair(name, old, _python_value(line[3:]))
                old = None
    elif name is None or texts.styles:
        if what == "style" and texts.styles:
            _script_lines([(0, text.split(None, 2)[2], below)], texts)
        elif what in ("python", "style", "early"):
            texts.code(_subtree((0, "", below)))
        elif name is None:
            _script_lines(below, texts)
    elif what not in ("python", "style", "early") and texts.wanted(name):
        inside = Texts()
        _script_lines(below, inside)
        texts.language(name)[0].extend(e[2] for e in inside.events if e[0] == "say")


def read_script(text, texts, python=False):
    """The texts of a .rpy into 'texts' (python=True: a Python file of the game, *_ren.py)."""
    found = Texts(texts.wanted, texts.styles)
    if python:
        found.code(text)
    else:
        _script_lines(blocks(logical_lines(text)), found)
    # names that begin with two underscores belong to one file: the engine changes them while it reads the .rpy, so the
    # text shown is not the one written here
    private = re.compile(r"\b__\w")
    for n, e in enumerate(found.events):
        if not any(private.search(t) for t in ([e[-1]] if isinstance(e[-1], str) else e[1] + e[2])):
            if n in found.speakers:
                texts.speakers[len(texts.events)] = found.speakers[n]
            texts.events.append(e)
    found.unmarked.pieces = [p for p in found.unmarked.pieces if not private.search(p.text)]
    texts.unmarked.extend(found.unmarked)
    texts.characters.update(found.characters)
    texts.strings.update((k, v) for k, v in found.strings.items() if k not in texts.strings)
    texts.default.update(found.default)
    texts.fonts.update(found.fonts)
    texts.titles |= found.titles
    texts.start = found.start or texts.start
    texts.language_menu = texts.language_menu or found.language_menu
    for name, (says, pairs) in found.foreign.items():
        texts.language(name)[0].extend(says)
        texts.language(name)[1].update(pairs)


def _same_source(compiled, source, mark=b""):
    """True if the .rpyc was made from this .rpy: the fingerprint of the .rpy is in its last 16 bytes (Python 2 took it
    from the text with \\n line breaks; for 'mark' see fingerprint_mark)."""
    return compiled[-16:] in (hashlib.md5(source + mark).digest(), hashlib.md5(source).digest(),
                              hashlib.md5(source.replace(b"\r\n", b"\n").replace(b"\r", b"\n")).digest())


def fingerprint_mark(root):
    """What the game's engine adds to a .rpy before taking its fingerprint (b"" in the versions before 8.4)."""
    m = re.search(r"^RPYC_MAGIC\s*=\s*b['\"]([A-Za-z0-9_.\-]{1,40})['\"]",
                  _read_text(os.path.join(root, "renpy", "script.py")), re.M)
    return m.group(1).encode("ascii") if m else b""


def read_file(compiled, source, texts, python=False, mark=b""):
    """A script of the game into 'texts': 'compiled' and 'source' are the bytes of the .rpyc and of the .rpy, or None.
    The .rpyc is the script the game really runs: it is used if there is no .rpy, or if it was made from it."""
    ways = []
    if source is not None:
        ways.append(lambda: read_script(source.decode("utf-8"), texts, python))
    if compiled is not None:
        ways.insert(0 if source is None or _same_source(compiled, source, mark) else 1,
                    lambda: read_compiled(compiled, texts))
    error = RenpyError(UNEXPECTED)
    for way in ways:
        try:
            return way()
        except RenpyError as e:
            error = e
        except UnicodeDecodeError:
            error = RenpyError("text that is not UTF-8")
        except (MemoryError, RecursionError) as e:  # blocks inside blocks, thousands of times
            error = RenpyError("%s (%s)" % (UNEXPECTED, type(e).__name__))
    raise error


# --- the texts to translate -------------------------------------------------------------------------------------------

# files of the engine whose texts a player never sees: development tools, updates of the program, old interfaces
_COMMON_SKIPPED = re.compile(
    r"^(?:_compat|_layout|_developer|_theme\w*|_roundrect|_outline)/|^(?:00(?:layout|console|gamepad|gltest|updater|"
    r"iap|director|build|performance)|_errorhandling)\.", re.I)
# parts of an entry: as it is, to translate, to translate with % written %%, already in the chosen language
LITERAL, TRANSLATE, PERCENT, READY = 0, 1, 2, 3


def _shown_only(text):
    """The text without codes: variables, tags and dates (%d %B)."""
    text = re.sub(r"\{\{|\[\[", "", text)
    return re.sub(r"\{[^{}]*\}|\[[^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*\]|%\([^)]*\)[a-z]|%[-+ 0#]?\d*\w", "", text)


# a file of the game: the developers mark it for the images and voices of each language (__("images/title.png")), and
# with its name changed the game would stop because it does not find it
_FILE_NAME = re.compile(r"(?:\S+|[^\n]*/[^\n]*)\.(?:png|jpe?g|webp|avif|gif|bmp|svg|ttf|otf|ttc|ogg|opus|mp[234]|m4a|"
                        r"wav|flac|webm|mkv|avi|ogv|rpyc?|json|txt|html?|pdf)$", re.I)


def _worth(text):
    """True if there is something to translate: letters, and not a web address, the name of a file or of a language."""
    shown = _shown_only(text).strip()
    return any(c.isalpha() for c in shown) and not re.match(r"(?:https?://|www\.)\S+$", shown) and \
        not _FILE_NAME.match(shown) and shown not in language.ENDONYMS


# The labels of the screens that Ren'Py puts in every new game: alone, "Escape" is also a flight and "Mouse" an animal.
# What is printed on the keys stays; the others reach the local translator with what they are (see Found.hints).
PRINTED_WORDS = {"Enter": "Enter", "Escape": "Esc", "Tab": "Tab"}
KEY_WORDS = {"Space": "keyboard key", "Arrow Keys": "keyboard key", "Page Up": "keyboard key",
             "Page Down": "keyboard key", "Keyboard": "input device: keyboard", "Mouse": "input device: mouse"}
BUTTON_WORDS = {"Q.Save": "quick save button", "Q.Load": "quick load button", "History": "dialogue history button"}
HELP_WORDS = {"Arrow Keys", "Page Up", "Escape"}  # a game with these has the standard help


class Found:
    """The texts of a game: 'entries' {text looked up by the engine: [(source text, kind)]}, 'dialogues' (to detect the
    language), 'default' (what the original language shows in place of a text), 'foreign' (translations inside the
    game), 'fonts', 'unread' [(file, reason)], 'variable' dialogues with the old %(name)s, whose text is known only
    while playing; 'start' and 'language_menu' as in Texts (the menu also when some script could not be read); 'typed'
    the words that the player has to type (typed_words.profile_entry). For the texts noted while playing (with_seen):
    'together' those that the code puts together, as they are written there, 'names' the characters' names, 'typed_in'
    the variables with what the player typed."""

    def __init__(self):
        self.entries, self.dialogues, self.foreign, self.fonts, self.default = {}, [], {}, {}, {}
        self.unread, self.titles, self.variable, self.protected = [], set(), 0, False
        self.own = 0  # how many entries are of the game: the others are of the engine's menus
        self.labels, self.story = set(), set()  # texts of the screens; of the dialogues and choices
        self.start, self.language_menu = None, False
        self.said = []  # [(source text, name of who says it)]
        self.values, self.built = set(), 0  # the variables whose value is translated; texts put together while playing
        self.typed = None
        self.together, self.names, self.typed_in = [], set(), []

    def sources(self):
        """The texts to translate, once each and in order."""
        return list(dict.fromkeys(t for parts in self.entries.values() for t, kind in parts
                                  if kind not in (LITERAL, READY)))

    def hints(self):
        """{text: context} for the local translator: what the labels of Ren'Py's standard screens are. Not those that
        are also a dialogue or a choice, nor the keys of a game without the standard help, nor the buttons of one
        without the quick menu ("History" may be a subject at school)."""
        known = dict(BUTTON_WORDS if "Q.Save" in self.labels else {}, **(
            KEY_WORDS if HELP_WORDS <= self.labels else {}))
        return {t: {"key": hint, "references": {}, "space": None, "own": True} for t, hint in known.items()
                if t in self.labels and t not in self.story}

    def official(self, dest_lang):
        """The name of the game's own translation in the language, if it is a real one: a good share of the dialogues.
        (The launcher creates it with only the menus translated, or with empty texts.)"""
        originals = set(self.dialogues)
        total = len({t for t in originals if _worth(t)})
        # the same variety of the language first ("brazilian" for who wants pt-BR, then "portuguese")
        for name, (says, pairs) in sorted(self.foreign.items(), key=lambda x: not language.same_variety(
                column_language(x[0]) or "", dest_lang)):
            if not language.same_language(column_language(name) or "", dest_lang):
                continue
            done = {t for t in says if _worth(t) and t not in originals}
            done |= {old for old, new in pairs.items() if new.strip() and new != old}
            if len(done) >= max(1, OFFICIAL_SHARE * total) and (total or len(done) >= 20):
                return name
        return None


def _entries(texts, found, common=False, calendar=None, characters=None, strings=None):
    """Adds the texts of a script to the entries, with the keys the engine will look for. calendar: the names of days
    and months in the chosen language (the dates of the saves: "{#weekday_short}Sun"). characters, strings: those of
    the whole game (see Texts)."""
    default, calendar = found.default, calendar or {}

    def add(key, parts):
        if key and key not in found.entries and any(kind != LITERAL for _, kind in parts):
            found.entries[key] = parts

    def part(key, kind=TRANSLATE):
        shown = default.get(key, key)
        return (shown, kind if _worth(shown) else LITERAL)

    def spoken(raw):
        """(key, part) of a dialogue or choice: before looking for it, the engine turns %% into % ..."""
        key = raw.replace("%%", "%")
        return key, part(key)

    def both(raw):
        if "%(" in raw.replace("%%", ""):  # ... and replaces %(name)s: the text is known only while playing
            found.variable += 1
            return
        key, p = spoken(raw)
        add(key, [p])
        if key != raw:  # (with config.old_substitutions turned off the text stays as it is written)
            add(raw, [(p[0], PERCENT if p[1] else LITERAL)])

    previous, speaker = [], None
    for n, e in enumerate(texts.events):
        if e[0] == "string":
            date = re.match(r"\{#(?:weekday|month)(?:_short)?\}(\w+)$", e[1])
            if date and date.group(1) in calendar:
                add(e[1], [(calendar[date.group(1)], READY)])
                continue
            text = re.sub(r"\{#.*?\}", "", default.get(e[1], default.get(re.sub(r"\{#.*?\}", "", e[1]), e[1])))
            add(e[1], [(text, TRANSLATE if _worth(text) else LITERAL)])
            found.labels.add(text)
        elif common:
            continue
        elif e[0] == "say":
            found.dialogues.append(e[2])
            found.story.add(e[2])
            both(e[2])
            speaker = speaker if e[1] else speaker_name(texts.speakers.get(n), characters or {}, strings or {})
            if speaker:
                found.said.append((spoken(e[2])[1][0], speaker))
            # "extend" shows the previous line again with the new piece: that whole text is the one looked for
            previous = previous + [e[2]] if e[1] and previous else [] if e[1] else [e[2]]
            # (two of them may be the two ways of an "if": then the second one comes right after the line)
            for chain in (previous, previous[:1] + previous[-1:]) if e[1] and len(previous) > 1 else ():
                if any("%(" in t.replace("%%", "") for t in chain):
                    continue
                pieces = [spoken(t) for t in chain]
                parts = []
                for n, (_, p) in enumerate(pieces):
                    parts += ([("{fast}", LITERAL)] if n else []) + [p]
                add("{fast}".join(k for k, _ in pieces), parts)
        else:
            found.story.update(e[1] + e[2])
            for t in e[1] + e[2]:
                both(t)
            if len(e[1]) > 1 and not any("%(" in t.replace("%%", "") for t in e[1]):  # shown as a single text
                pieces = [spoken(t) for t in e[1]]
                parts = []
                for n, (_, p) in enumerate(pieces):
                    parts += ([("\n", LITERAL)] if n else []) + [p]
                add("\n".join(k for k, _ in pieces), parts)


def _pairs_of_files(names):
    """{script without extension: {".rpy": name, ".rpyc": name, "_ren.py": name}}."""
    output = {}
    for name in names:
        low = name.lower()
        for ext, kind in (("_ren.py", "source_py"), (".rpymc", "compiled"), (".rpyc", "compiled"), (".rpym", "source"),
                          (".rpy", "source")):
            if low.endswith(ext):
                module = "m" if ext.startswith(".rpym") else ""
                output.setdefault(low[:-len(ext)] + "." + module, {})[kind] = name
                break
    return output


def _modified(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return 0


_LAST = {}  # the texts of the last game read (the same scripts are asked for by the analysis and by the translation)


def read_texts(game, dest_lang, log=None, check=None):
    """The Found of a game. 'check': called now and then (stop requested by the player)."""
    key = (os.path.normcase(game.root), dest_lang, json.dumps(sorted(
        (n, size, _modified(game.loose[n])) for n, size in game.sources().items())))
    if key in _LAST:
        return _LAST[key]
    found, own, mark = Found(), [], fingerprint_mark(game.root)

    def wanted(name):
        return isinstance(name, str) and language.same_language(column_language(name) or "", dest_lang)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # Python complains about the unknown escapes in the strings of the games
        names = {n for n in game.loose} | {n for n in game.packed if n.lower().endswith((".rpyc", ".rpymc"))}
        for base, kinds in sorted(_pairs_of_files(names).items()):
            if check:
                check()
            m = re.match(r"tl/([^/]+)/(.*)", base)
            if m and m.group(1) != "none" and not wanted(m.group(1)):
                continue  # another language of the game
            texts = Texts(wanted)
            source = kinds.get("source") or kinds.get("source_py")
            try:
                read_file(game.read(kinds["compiled"]) if "compiled" in kinds else None,
                          game.read(source) if source else None, texts, python="source_py" in kinds, mark=mark)
            except (RenpyError, OSError) as e:
                found.unread.append((kinds.get("compiled") or source, str(e)))
                found.protected = found.protected or isinstance(e, ProtectedError)
                continue
            if m and m.group(1) != "none" and re.match(r"common\.", m.group(2)):
                continue  # the engine's menus, which come translated with Ren'Py: not a translation of this game
            found.default.update(texts.default)
            for name, (says, pairs) in texts.foreign.items():
                mine = found.foreign.setdefault(name, ([], {}))
                mine[0].extend(says)
                mine[1].update(pairs)
            if m:  # tl/None: only what the original language shows in place of the texts
                continue
            found.fonts.update(texts.fonts)
            found.titles |= texts.titles
            found.start = texts.start or found.start
            found.language_menu = found.language_menu or texts.language_menu
            own.append(texts)
        for name, files in _start_fonts(game, names, found.start, mark).items():
            found.fonts["%s (%s)" % (name, found.start)] = files
        common = list(_common_texts(game, check))
    found.language_menu = found.language_menu or bool(found.unread)
    calendar = language.calendar_names(dest_lang)
    characters = {name: shown for texts in own for name, shown in texts.characters.items()}
    strings = {name: text for texts in reversed(own) for name, text in texts.strings.items()}
    for texts in own:
        _entries(texts, found, calendar=calendar, characters=characters, strings=strings)
    _unmarked(own, found, characters)
    found.titles = {t for t in found.titles if t.strip()}
    for t in found.titles:  # the game's name stays as it is
        found.entries.pop(t, None)
    found.own = len(found.entries)
    for texts in common:
        _entries(texts, found, common=True, calendar=calendar)
    for t, printed in PRINTED_WORDS.items() if HELP_WORDS <= found.labels else ():
        if t not in found.story and found.entries.get(t) == [(t, TRANSLATE)]:  # ("Escape" may also be a choice)
            found.entries[t] = [(printed, READY)]
    if log and len(found.unread) == 1:
        log("  ! One script can't be read (%s: %s)" % found.unread[0])
    elif log and found.unread:
        log("  ! %d scripts can't be read (e.g. %s: %s)" % ((len(found.unread),) + found.unread[0]))
    _LAST.clear()
    _LAST[key] = found
    return found


def _unmarked(own, found, characters):
    """Adds the texts that the game shows without having marked them for translation (see renpy_code). own: the Texts of
    its scripts."""
    code, output = renpy_code.Collector(), Texts()
    for texts in own:
        code.extend(texts.unmarked)
    speakers = {who for texts in own for who in texts.speakers.values() if who}
    speaking = sorted(filter(None, map(literal, speakers)))
    shown = [t for texts in own for e in texts.events for t in ([e[-1]] if e[0] != "menu" else e[1] + e[2])]
    more, found.values, found.built = renpy_code.settle(
        code, characters, speaking, shown, game_names.common_words(found.dialogues) | game_names.roles(found.dialogues))
    found.together = [p.text for p in code.pieces if p.level == renpy_code.BUILT]
    found.names = {t for t in [*characters.values(), *speaking] if isinstance(t, str)}
    # (with the whole name too: "player.name", whose value is not in a variable called "name")
    found.typed_in = sorted(code.typed | {name for name, value in code.given if value[0] == "input"})
    for t in more:
        output.string(t)
    _entries(output, found)
    words, compared = renpy_code.answers(code, characters, speaking, shown + more, speakers)
    found.values -= compared  # ("[password]" shown in a sentence: it is the word to type)
    spoken = [found.default.get(k, k) for k in (t.replace("%%", "%") for t in found.dialogues)]
    found.typed = typed_words.profile_entry(words, spoken + found.dialogues, found.sources())
    # a text that is only a variable ("[quest.title]") has nothing to translate, but its value has
    for t in shown + more:
        if t not in found.entries and renpy_code.inside(t) & found.values:
            found.entries[t] = [(t, LITERAL)]


# a code of the engine ({b}, [name], "[[" written as such) and a number, in a text seen while playing
_SEEN_CODE = r"\{[^{}]*\}|\[\[?[^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*\]"
_SEEN_NUMBER = r"\d+(?:[.,:]\d+)*"
_ENGINE_WORDS = re.compile(r"Image '.*' not found\.$", re.S)  # a message of the engine, for who makes the game
_TOGETHER_LETTERS = 8  # that the code must write in a text it puts together: fewer would recognize any other one


def read_seen(folder):
    """The texts that the game showed and that were not known (see START_SEEN_WORDS)."""
    try:
        with open(os.path.join(folder, SEEN), encoding="utf-8") as f:
            texts = json.load(f)
    except (OSError, ValueError, RecursionError):
        return []
    # (half of an emoji, in a text cut by the game, can't be written in any file)
    return [t for t in dict.fromkeys(t for t in texts[:MAX_SEEN + 1] if isinstance(t, str))
            if t.strip() and len(t) <= 2000 and not re.search("[\ud800-\udfff]", t)] if isinstance(texts, list) else []


def new_seen(folder, entry):
    """The texts of read_seen that did not go through with_seen yet (entry: profile["renpy"])."""
    already = set(entry.get("seen") or [])
    return [t for t in read_seen(folder) if t not in already]


def _numbered(text):
    """A text with [0], [1]... in place of its numbers, as the script in the game notes it."""
    parts, n = re.split("(%s|%s)" % (_SEEN_CODE, _SEEN_NUMBER), text), 0
    for i in range(1, len(parts), 2):
        if parts[i][0] not in "{[":
            parts[i], n = "[%d]" % n, n + 1
    return "".join(parts)


def _pieces(text):
    """The pieces written in the code that puts a text together: "You gave the {item.name} to {name}" ->
    ["You gave the ", " to ", ""]."""
    percent = any(f != "%%" for f in _FORMAT.findall(text))
    fixed = re.split(r"%(?:\([^)]*\))?[-+0#]*\d*(?:\.\d+)?[sdifxXcr]" if percent else r"(?<!\{)\{[^{}]+\}|\{\}",
                     text)
    return [p.replace("%%", "%") if percent else p.replace("{{", "{").replace("}}", "}") for p in fixed]


def _recognizable(pieces):
    """False if these pieces are too few to recognize the text."""
    return len(pieces) > 1 and all(pieces[1:-1]) and _letters(pieces) >= _TOGETHER_LETTERS


def _letters(pieces):
    return sum(c.isalpha() for p in pieces for c in p)


def _values(pieces, text):
    """The values that a text has between these pieces, None if it is another text. (An expression with many of them
    could take forever. The start script has the same function.)"""
    if not (text.startswith(pieces[0]) and text.endswith(pieces[-1])):
        return None
    values, start, end = (), len(pieces[0]), len(text) - len(pieces[-1])
    for piece in pieces[1:-1]:
        i = text.find(piece, start + 1, end)
        if i < 0:
            return None
        values, start = values + (text[start:i],), i + len(piece)
    return values + (text[start:end],) if end > start else None


def with_seen(found, seen):
    """A copy of the Found with also the texts noted while playing: not those that are in the scripts (translated only
    in part, or identical in the two languages), nor the names. Where the code puts a text together from its values,
    one with [t0], [t1]... in place of them is for all of them; with it also those that it would be mistaken for in the
    game ("You got {item} from {name}" for "You got {item}")."""
    output = copy.copy(found)
    output.entries = dict(found.entries)
    if not seen:
        return output
    known = {_numbered(t) for t in found.entries} | {_numbered(t) for t in found.titles | found.names}
    common, used, general = game_names.common_words(found.dialogues), set(), set()
    made = [_pieces(t) for t in dict.fromkeys(found.together)]
    counted = {_numbered("0".join(pieces)) for pieces in made if len(pieces) > 1}  # ("Day %d": "Day [0]")
    made = sorted(filter(_recognizable, made), key=_letters, reverse=True)
    whole = [p[0] + "".join("[t%d]%s" % i for i in enumerate(p[1:])) for p in made]  # as they are for all the values
    for text in seen:
        shown = re.sub(r"\[\d+\]", "3", text)
        words = renpy_code.plain(shown)
        if text in found.entries or text in known and text not in counted:
            continue
        if not _worth(shown) or _ENGINE_WORDS.match(words) or not (
                renpy_code.sentence(shown) or renpy_code.label(shown)):
            continue
        if not re.search(r"[^\W\d_]{3}", words) and not game_names.foreign(words):  # ("3 PM", "HP: 10")
            continue
        if all(w[0].isupper() for w in words.split()) and not game_names.ordinary(words, common):
            continue  # ("Madelyn Crane")
        for n, pieces in enumerate(made):
            values = _values(pieces, text)
            if values:
                if not all(re.fullmatch(r"\[\d+\]", v) for v in values):  # (only numbers: it is for all of them)
                    for i in range(n if n not in general else 0):  # (those before it have more letters, or as many)
                        if _values(pieces, whole[i]):
                            used.add(tuple(made[i]))
                            output.entries.setdefault(whole[i], [(whole[i], TRANSLATE)])
                    general.add(n)
                    text, counts = pieces[0], [0, 0]
                    for value, piece in zip(values, pieces[1:]):
                        number = bool(re.fullmatch(r"\[\d+\]", value))
                        text += ("[%d]" if number else "[t%d]") % counts[number] + piece
                        counts[number] += 1
                used.add(tuple(pieces))
                break
        output.entries.setdefault(text, [(text, TRANSLATE)])
    output.built = max(0, found.built - len(used))
    return output


def _start_fonts(game, names, start, mark):
    """The fonts set by the translation the game starts in: the texts appear with them (see START_SCRIPT_WORDS)."""
    texts = Texts(styles=True)
    for base, kinds in sorted(_pairs_of_files(names).items()):
        if start and base.startswith("tl/%s/" % start.lower()):
            source = kinds.get("source") or kinds.get("source_py")
            try:
                read_file(game.read(kinds["compiled"]) if "compiled" in kinds else None,
                          game.read(source) if source else None, texts, python="source_py" in kinds, mark=mark)
            except (RenpyError, OSError):
                continue  # its dialogues stay as they are: only the font of this file is not known

    def path(name):  # the engine looks in the folder of the language first
        found = [p + name for p in ("tl/%s/" % start, "tl/%s/fonts/" % start) if game.has(p + name)]
        return found[0] if found else name
    return {k: [path(f) for f in files] for k, files in texts.fonts.items()}


def _common_texts(game, check=None):
    """The texts of the engine's own menus (renpy/common): "Are you sure you want to quit?", "Yes", "No"..."""
    folder = os.path.join(game.root, "renpy", "common")
    names, mark = {}, fingerprint_mark(game.root)
    for base, dirs, files in os.walk(folder):
        dirs.sort()
        for f in files:
            rel = os.path.relpath(os.path.join(base, f), folder).replace(os.sep, "/")
            if not _COMMON_SKIPPED.match(rel):
                names[rel] = os.path.join(base, f)

    def data(name):
        if name is None or os.path.getsize(names[name]) > MAX_SCRIPT:
            return None
        with open(names[name], "rb") as f:
            return f.read()

    for _, kinds in sorted(_pairs_of_files(names).items()):
        if check:
            check()
        texts = Texts()
        source = kinds.get("source") or kinds.get("source_py")
        try:
            read_file(data(kinds.get("compiled")), data(source), texts, python="source_py" in kinds, mark=mark)
        except (RenpyError, OSError, AttributeError):
            continue  # its menus stay in the original language
        yield texts


# --- checks of a translation ------------------------------------------------------------------------------------------

def _codes(text):
    """The codes of a text for Ren'Py: ("[", "[name!t]") variables, ("{", "{b}") tags, ("[[", ...) and ("{{", ...) the
    brackets written as such. ValueError if one is never closed (Ren'Py would stop with an error)."""
    output, pos = [], 0
    while pos < len(text):
        c = text[pos]
        if c not in "[{":
            pos += 1
            continue
        if text.startswith(c * 2, pos):
            output.append((c * 2, c * 2))
            pos += 2
            continue
        close, depth, end = "]" if c == "[" else "}", 0, pos
        while end < len(text):
            depth += (text[end] == c) - (text[end] == close)
            end += 1
            if not depth:
                break
        if depth:
            raise ValueError(BAD_CODES)
        output.append((c, text[pos:end]))
        pos = end
    return output


_FORMAT = re.compile(r"%%|%(?:\([^)]*\))?[-+0#]*\d*(?:\.\d+)?[sdifxXcr]")


def _nested(tags, pairs):
    """True if the tags are closed in order ({b}{i}...{/i}{/b}): Ren'Py stops if one is closed without being open."""
    stack = []
    for t in tags:
        name = re.split(r"[=:\s]", t[1:-1], maxsplit=1)[0]
        if name.startswith("/"):
            if not stack or stack.pop() != name[1:]:
                return False
        elif name in pairs:
            stack.append(name)
    return True


def lost_codes(source, translated, formats=True):
    """Why the game could not show a translation ('' if it can): a variable [name] or a tag {b} lost, added or closed in
    the wrong place. formats: also %s, %d and %(name)s, for the texts completed by the game's code."""
    try:
        before = _codes(source)
        after = _codes(translated)
    except ValueError:
        return BAD_CODES
    if collections.Counter(before) != collections.Counter(after):
        return BAD_CODES
    tags = [t for c, t in before if c == "{"], [t for c, t in after if c == "{"]
    pairs = {t[2:-1] for t in tags[0] if t.startswith("{/")}
    if not _nested(tags[1], pairs) and tags[0] != tags[1]:
        return BAD_CODES
    if translated.count("\u3010") > source.count("\u3010"):  # Ren'Py 8 reads it as the start of a ruby text
        return BAD_CODES
    if formats:
        forms = [f for f in _FORMAT.findall(source) if f != "%%"]
        if forms:
            named = all(f.startswith("%(") for f in forms)
            new = [f for f in _FORMAT.findall(translated) if f != "%%"]
            if (sorted(forms) != sorted(new) if named else forms != new) or "%" in _FORMAT.sub("", translated):
                return BAD_CODES
    return ""


# Thai has no spaces between the words, and the engine would let a long sentence run out of its box: a space of no
# width, where it may start a new line, goes before the vowels that always begin a syllable (they are written first)
_THAI_SYLLABLE = re.compile("(?<=[\u0e01-\u0e3a\u0e45-\u0e4e])(?=[\u0e40-\u0e44])")


def usable(found, translations, allowed, dest_lang, same=None):
    """(pairs {old: new} to write, refused {source: (reason, characters not to use)}). translations: {source: text}.
    allowed: the characters the game's fonts can draw (None: unknown, no limit). same: a dictionary that receives the
    pairs that change nothing ("No" in Italian), which only another language of the game needs (see give_way)."""
    good, refused = {}, {}
    formats = {t for parts in found.entries.values() for t, _ in parts} - {
        t.replace("%%", "%") for t in found.dialogues}
    for source in found.sources():
        t = translations.get(source)
        if not isinstance(t, str) or not t.strip():
            continue
        limit = None if allowed is None else Filter(allowed, added=source)
        ready = adapt_chars(t, limit, dest_lang)
        if ready is None:
            missing = undrawable(t, limit, dest_lang)
            refused[source] = ("characters that the game's fonts can't draw: %s" % " ".join(missing), missing)
            continue
        reason = lost_codes(source, ready, source in formats)
        if not reason and any(0xD800 <= ord(c) <= 0xDFFF for c in ready):
            reason = "unreadable characters"
        if reason:
            refused[source] = (reason, "")
        else:
            good[source] = _THAI_SYLLABLE.sub("\u200b", ready) if language.comparison_key(dest_lang) == "th" else ready
    pairs = {}
    if not good:  # the names of days and months alone are not a translation
        return pairs, refused
    for old, parts in found.entries.items():
        new = []
        for text, kind in parts:
            if kind == LITERAL:
                new.append(text)
            elif kind == READY:
                ready = adapt_chars(text, None if allowed is None else Filter(allowed, added=old), dest_lang)
                if ready is None:
                    break
                new.append(ready)
            elif text in good:
                new.append(good[text].replace("%", "%%") if kind == PERCENT else good[text])
            else:
                break
        else:
            new = renpy_code.with_values("".join(new), found.values)
            if any(0xD800 <= ord(c) <= 0xDFFF for c in old):
                continue
            if new != found.default.get(old, old):
                pairs[old] = new
            elif same is not None:
                same[old] = new
    return pairs, refused


# --- fonts -----------------------------------------------------------------------------------------------------------

def font_chars(game, found, log=None):
    """The characters that the fonts used for the texts can draw, None if it is not known. The fonts are those of the
    settings gui.*_font (without the one of the names) and of the default style; Ren'Py's own (DejaVuSans) if the game
    sets none. Only the characters all of them have count. A font without most of the letters of the game's own texts is
    not used for them (symbols, icons, a few big numbers)."""
    letters = collections.Counter(c for t in found.dialogues or found.sources() for c in _shown_only(t) if c.isalpha())
    settings = {k: v for k, v in found.fonts.items()
                if (k.startswith("gui.") and "name_text" not in k and "glyph" not in k)
                or k.split(" ")[0] == "style.default.font"}
    if all(k.endswith(")") for k in settings):  # (none, or only those of the language the game starts in)
        settings[""] = ["DejaVuSans.ttf"]
    allowed = None
    for setting, files in sorted(settings.items()):
        chars = set()
        for name in files:  # more than one: a group of fonts, each with its own characters
            chars |= _chars_of(game, name) or set()
        if not chars or sum(n for c, n in letters.items() if c in chars) * 2 < sum(letters.values()) and not (
                # (that of another language, the one the game starts in, may not have the letters of the original)
                setting.endswith(")") and len(chars.intersection(string.ascii_letters)) > 26):
            continue
        if log:
            log(DETAIL + "  Font %s: %d characters" % (" + ".join(files), len(chars)))
        allowed = chars if allowed is None else allowed & chars
    return allowed


def _read_font(data):
    return ttf_chars(unpack_woff(data) or data) if data else None


def _chars_of(game, name):
    name = re.sub(r"^\d+@", "", name.replace("\\", "/"))
    for path in (name, "fonts/" + name):
        try:
            data = game.read(path, MAX_FONT)
        except (OSError, RenpyError):
            return None
        if data is not None:
            return _read_font(data)
    path = os.path.join(game.root, "renpy", "common", *name.split("/"))
    try:
        with open(path, "rb") as f:
            return _read_font(f.read(MAX_FONT))
    except (OSError, ValueError):
        pass
    # from 8.5 on the engine's own font is compressed in a way that Python can't read (.woff2); it is always the same
    if name.lower() in ENGINE_FONTS and os.path.isfile(os.path.splitext(path)[0] + ".woff2"):
        return {chr(c) for c in _points(ENGINE_FONT_WORDS)}
    return None


def draws(allowed, dest_lang):
    """False if the game's fonts do not have the alphabet of the language (e.g. Japanese): a translation would show only
    small squares, unless another font is added (see other_font). For the Latin alphabet the missing accented letters
    are replaced (see characters.py)."""
    if allowed is None:
        return True
    sample = ALPHABET_WORDS.get(language.comparison_key(dest_lang), ("", language.endonym(dest_lang) or ""))[1]
    return adapt_chars(sample, Filter(allowed), dest_lang) is not None


# --- the letters that the game's fonts lack --------------------------------------------------------------------------
#
# They are drawn with another font, letter by letter: the engine's own (DejaVuSans: Cyrillic, Greek, Hebrew, Arabic...)
# or one of Windows, which is not copied into the game but opened from its folder while playing. The letters that a font
# of the game has stay in that font. See START_FONT_WORDS for what the added script does.

ENGINE_FONT = "DejaVuSans.ttf"
ENGINE_FONTS = ("dejavusans.ttf", "dejavusans-bold.ttf")
WINDOWS_FONT = "patchsmith_font.ttc"  # the name by which the added script calls the font of Windows
_GAME_FONT = re.compile(r".*\.(?:ttf|otf|ttc|woff)$", re.I)
# letters of DejaVuSans (its symbols are left out)
ENGINE_FONT_WORDS = """
    20-7e a0-2e9 2ec-2ee 2f3 2f7 300-34f 351-353 357-358 35a 35c-362 370-377 37a-37e 384-38a 38c 38e-3a1 3a3-525
    531-556 559-55f 561-587 589-58a 5b0-5c3 5c6-5c7 5d0-5ea 5f0-5f4 606-607 609-60a 60c 615 61b 61f 621-63a 640-655
    657 65a 660-670 674 679-6bf 6c6-6c8 6cb-6cc 6ce 6d0 6d5 6f0-6f9 10a0-10c5 10d0-10fc 1e00-1efb 1f00-1f15
    1f18-1f1d 1f20-1f45 1f48-1f4d 1f50-1f57 1f59 1f5b 1f5d 1f5f-1f7d 1f80-1fb4 1fb6-1fc4 1fc6-1fd3 1fd6-1fdb
    1fdd-1fef 1ff2-1ff4 1ff6-1ffe 2000-2064 206a-2071 2074-208e 2090-209c 20a0-20b5 20b8-20ba 20bd 2100-2109
    210b-2149 214b 214e 2150-2185 2189 2190-2311 25a0-25ff 2600-269c fb00-fb06 fb13-fb17 fb1d-fb36 fb38-fb3c fb3e
    fb40-fb41 fb43-fb44 fb46-fb4f fb52-fba3 fbaa-fbad fbd3-fbdc fbde-fbdf fbe4-fbe9 fbfc-fbff fe70-fe74 fe76-fefc"""
_HAN_WORDS = " 2e80-2fdf 3000-303f 3400-4dbf 4e00-9fff f900-faff ff00-ffef"
# {language: (its characters, a few that a font must have, fonts of Windows from the best one)}; ..._WORDS: not texts
ALPHABET_WORDS = {
    "ja": ("3040-30ff 31f0-31ff" + _HAN_WORDS, "\u65e5\u672c\u8a9e\u3042\u3092\u30a2\u30f3",
           ("YuGothM.ttc", "meiryo.ttc", "msgothic.ttc")),
    "zh-hans": ("3100-312f" + _HAN_WORDS, "\u7b80\u4f53\u4e2d\u6587\u4eec", ("msyh.ttc", "msyh.ttf", "simsun.ttc")),
    "zh-hant": ("3100-312f" + _HAN_WORDS, "\u7e41\u9ad4\u4e2d\u6587\u5011",
                ("msjh.ttc", "msjh.ttf", "mingliu.ttc", "msyh.ttc")),
    "ko": ("1100-11ff 3130-318f ac00-d7af" + _HAN_WORDS, "\ud55c\uad6d\uc5b4", ("malgun.ttf", "gulim.ttc")),
    "th": ("e00-e7f", "\u0e20\u0e32\u0e29\u0e44\u0e17\u0e22", ("LeelawUI.ttf", "tahoma.ttf")),
    "hi": ("900-97f", "\u0939\u093f\u0928\u094d\u0926\u0940", ("Nirmala.ttc", "Nirmala.ttf")),
    "he": ("590-5ff fb1d-fb4f", "\u05e2\u05d1\u05e8\u05d9\u05ea", ("segoeui.ttf", "arial.ttf")),
    "ar": ("600-6ff 750-77f fb50-fdff fe70-fefc", "\u0627\u0644\u0639\u0631\u0628\u064a\u0629",
           ("segoeui.ttf", "arial.ttf")),
    "ru": ("400-52f", "\u0420\u0443\u0441\u0441\u043a\u0438\u0439\u0451", ("segoeui.ttf", "arial.ttf")),
    "uk": ("400-52f", "\u0423\u043a\u0440\u0430\u0457\u043d\u0441\u044c\u043a\u0430\u0454\u0491",
           ("segoeui.ttf", "arial.ttf")),
    "el": ("370-3ff 1f00-1fff", "\u0395\u03bb\u03b7\u03bd\u03b9\u03ba\u03ac", ("segoeui.ttf", "arial.ttf")),
}
_LATIN_WORDS = ("a1-24f 300-36f 1e00-1eff", "\u0142\u0111\u01b0\u1ec7", ("segoeui.ttf", "arial.ttf"))

# name: how the script calls the font; file: in the Windows folder ("": it is the engine's); chars: what it draws;
# lacking: {characters that a font of the game lacks, as ranges: [fonts]}
OtherFont = collections.namedtuple("OtherFont", "name file chars lacking")


def _points(ranges):
    """"41-43 61" -> {0x41, 0x42, 0x43, 0x61}."""
    output = set()
    for r in ranges.split():
        first, _, last = r.partition("-")
        output.update(range(int(first, 16), int(last or first, 16) + 1))
    return output


def _ranges(codes):
    output = []
    for c in sorted(codes):
        if output and output[-1][1] == c - 1:
            output[-1][1] = c
        else:
            output.append([c, c])
    return " ".join("%x" % a if a == b else "%x-%x" % (a, b) for a, b in output)


def windows_fonts():
    return os.path.join(os.environ.get("SystemRoot") or "C:\\Windows", "fonts")


def _windows_chars(file):
    try:
        with open(os.path.join(windows_fonts(), file), "rb") as f:
            return ttf_chars(f.read(MAX_FONT))
    except OSError:
        return None


def _knows(game, path, word):
    """True if a file of the engine (renpy/<path>.py, or what Python compiled from it) contains the word."""
    base = os.path.join(game.root, "renpy", *path.split("/"))
    folder, name = os.path.split(base)
    for f in [base + ".py", base + ".pyo", base + ".pyc"] + sorted(glob.glob(
            os.path.join(glob.escape(folder), "__pycache__", name + ".*.pyc"))):
        try:
            with open(f, "rb") as data:
                if word in data.read(MAX_SCRIPT):
                    return True
        except OSError:
            continue
    return False


def _all_fonts(game):
    """{font, in lower case, as a script may call it: characters} of the fonts of the game and of the engine."""
    output = {}
    for name in sorted(set(game.packed) | set(game.loose)):
        chars = _chars_of(game, name) if _GAME_FONT.match(name) else None
        if chars:
            output[name.lower()] = chars
    for name in list(output):  # from 8.0 on a font of the folder fonts/ can be called without it
        if name.startswith("fonts/"):
            output.setdefault(name[6:], output[name])
    for name in list(output):  # and one in the folder of a language without it, while that language is chosen
        m = re.match(r"tl/[^/]+/((?:fonts/)?(.+))", name)
        for short in set(m.groups()) if m else ():
            output[short] = output.get(short, output[name]) & output[name]
    common = os.path.join(game.root, "renpy", "common")
    names = [os.path.relpath(f, common).replace(os.sep, "/")
             for f in glob.glob(os.path.join(glob.escape(common), "**", "*.[to]tf"), recursive=True)]
    for name in names + [n for n in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf") if n not in names]:
        chars = _chars_of(game, name) if name.lower() not in output else None
        if chars:
            output[name.lower()] = chars
    return output


def other_font(game, dest_lang, translations=None):
    """The OtherFont for the letters that the game's fonts lack, or None: no font of the PC has them, or this version of
    the engine does not choose the font letter by letter (it is looked for in its files)."""
    if not (_knows(game, "text/text", b"subsegment") and _knows(game, "loader", b"file_open_callback")):
        return None
    alphabet, sample, files = ALPHABET_WORDS.get(language.comparison_key(dest_lang), _LATIN_WORDS)
    used = {c for t in (translations or {}).values() if isinstance(t, str) for c in t if ord(c) > 0x7E
            and not c.isspace()}
    best = None
    for name, file in [(ENGINE_FONT, "")] + [(WINDOWS_FONT, f) for f in files]:
        chars = _windows_chars(file) if file else _chars_of(game, name)
        if not chars or not chars.issuperset(sample):
            continue
        without = len(used - chars)
        if best is None or without < best[0]:
            best = without, name, file, chars
        if not without:
            break
    if best is None:
        return None
    _, name, file, chars = best
    codes, lacking = _points(alphabet) | {ord(c) for c in used & chars}, {}
    for font, has in _all_fonts(game).items():
        if font != name.lower():
            missing = codes.difference(map(ord, has))
            if missing:
                lacking.setdefault(_ranges(missing), []).append(font)
    return OtherFont(name, file, chars, lacking) if lacking else None


# --- writing ----------------------------------------------------------------------------------------------------------

def quote(text):
    """The text as a string of a script, on a single line. Both Python 2 (Ren'Py 6 and 7) and 3 read it the same."""
    output = []
    for c in text:
        o = ord(c)
        if c in "\\\"":
            output.append("\\" + c)
        elif c == "\n":
            output.append("\\n")
        elif o < 0x20 or o == 0x7F:
            output.append("\\x%02x" % o)
        elif 0x80 <= o < 0xA0 or o in (0x2028, 0x2029, 0xFEFF):
            output.append("\\u%04x" % o)
        elif 0xD800 <= o <= 0xDFFF:
            raise RenpyError(NOT_READABLE)
        else:
            output.append(c)
    # two underscores before a word are a private name for the engine, which would change the text
    return '"%s"' % re.sub(r"_(?=_)", "\\\\x5f", "".join(output))


def language_name(dest_lang):
    """The name of PatchSmith's language inside the game (a Ren'Py name: letters, digits and _)."""
    return "patchsmith_" + (re.sub(r"\W+", "_", (dest_lang or "").lower(), flags=re.A).strip("_") or "xx")


START_SCRIPT_WORDS = '''%(header)s
# Shows the texts of patchsmith_texts_*.rpy in place of the game's original language. The language chosen by the player
# is not changed: the other languages of the game, if it has them, stay as they are in its menu. Only the one the game
# starts in gives way too (all of them, in a game without a language menu): otherwise nothing of this would be seen.

init 1999 python hide:
%(font)s
    try:
        slots = renpy.game.script.translator.strings
        ours = slots["%(name)s"].translations%(condition)s
        slots[None].translations.update(ours)%(rtl)s
    except Exception:
        try:
            if _preferences.language is None:
                _preferences.language = "%(name)s"
        except Exception:
            pass
    else:
        # some games build their language menu from the languages the engine knows: this one is not to be chosen there
        try:
            renpy.game.script.translator.languages.discard("%(name)s")
        except Exception:
            pass

    # Some games change every dialogue just before showing it (e.g. curved quotes): their texts are looked for after it
    try:
        options = vars(renpy.config)
        changes = [options.get("say_menu_text_filter")] + list(options.get("say_menu_text_filters") or [])
        changes = [i for i in changes if i is not None]
        if changes:
            shown = slots[None].translations
            for old in list(ours):
                new = ours[old]
                changed = old
                for change in changes:
                    changed = change(changed)
                    new = change(new)
                if changed != old and changed not in shown:
                    shown[changed] = ours[changed] = new
    except Exception:
        pass
%(seen)s
    # The language the game starts in: its strings and dialogues give way too
    def give_way(language, ours=ours, slots=slots):
        try:
            same = not slots[language].translations  # it shows the texts of the original
            slots[language].translations.update(ours)
            engine = renpy.game.script.translator
            for key in [k for k in engine.language_translates if k[1] == language]:
                node = engine.default_translates.get(key[0])
                said = [getattr(n, "what", None) for n in getattr(node, "block", None) or [node]]
                said = [t for t in said if t]
                # without the dialogue of that language the original one is shown, and it is looked for among ours
                if said and all(t in ours or t.replace("%%%%", "%%") in ours for t in said):
                    del engine.language_translates[key]
            if same:  # also those of listen
                slots[language].translate = slots[None].translate
        except Exception:
            pass

    try:
        config = renpy.config
        # (also a language without translations: "english" in an English game, where the engine finds nothing)
        starts = [config.default_language, getattr(config, "language", None)]
        if %(every)s:
            starts.extend(renpy.game.script.translator.languages)
        try:
            if config.enable_language_autodetect:
                starts.append(config.locale_to_language_function(*renpy.translation.detect_user_locale()))
        except Exception:
            pass
        for language in set(starts):
            if ours and language and language != "%(name)s":
                if getattr(config, "defer_tl_scripts", False):  # its scripts are read when it is chosen: after them
                    def later(language=language, give_way=give_way):
                        give_way(language)
                    config.language_callbacks[language].append(later)
                else:
                    give_way(language)
    except Exception:
        pass
'''


# The part of the start script for the letters that the game's fonts lack. The engine divides every text into pieces
# with the same font (TextSegment.subsegment, also used by its own font groups): the pieces with missing letters are
# divided again, and those letters get the other font. A font of Windows is given to the engine from its folder.
# (..._WORDS: nothing in it is a text of PatchSmith's window, see ui_language.program_texts)
START_FONT_WORDS = '''
    # The letters that the game's fonts lack are drawn with another font: the engine's own or, if there is a file name
    # below, one opened from the folder of Windows (it is not copied here). Without it the game stays as it was.
    def other_font(name, file, lacking):
        import io
        import os
        import sys
        config = renpy.config
        if file:
            path = os.path.join(os.environ.get("SystemRoot") or "C:\\\\Windows", "Fonts", file)
            io.open(path, "rb").close()
            before = config.file_open_callback

            def open_font(wanted):
                if wanted.split("/")[-1] == name:
                    return io.open(path, "rb")
                return before(wanted) if before else None

            config.file_open_callback = open_font

        table = {}
        for ranges, fonts in lacking:
            limits = [[int(n, 16) for n in r.split("-")] for r in ranges.split()]
            codes = frozenset(c for r in limits for c in range(r[0], r[-1] + 1))
            for font in fonts.split("|"):
                table[font] = table[font] | codes if font in table else codes

        kind = sys.modules["renpy.text.text"].TextSegment
        divide = vars(kind).get("patchsmith_before") or vars(kind)["subsegment"]

        def subsegment(self, text):
            for segment, piece in divide(self, text):
                try:
                    missing = table.get(segment.font.split("@")[-1].lower())
                except Exception:
                    missing = None
                if not missing:
                    yield segment, piece
                    continue
                other = kind(segment)
                other.font = name
                start, changed = 0, False
                for i, c in enumerate(piece):
                    if ord(c) not in (0x20, 0x200b) and (ord(c) in missing) != changed:
                        if i > start:
                            yield (other if changed else segment), piece[start:i]
                        start, changed = i, not changed
                yield (other if changed else segment), piece[start:]

        kind.patchsmith_before = divide
        kind.subsegment = subsegment
        return True

    lacking = []
%(lacking)s
    try:
        ready = other_font(%(name)s, %(file)s, lacking)
    except Exception:
        ready = False
'''


# The part of the start script for the texts that the game's code puts together while playing ("3 days left"), which are
# in none of its scripts. What is drawn goes through StringTranslator.translate just before its [variables] are
# replaced: the texts that are not there are noted in SEEN as they are at that point, so that they are found again there
# once translated (see with_seen), with [0], [1]... in place of the numbers and of what the player typed, whose name
# must not end up in a file. What the player typed can come back another day, from a saved game (a diary): SEEN also has
# a number (CRC-32) for every four words of it, never the words, and a text with them is not noted. Only what Ren'Py
# 6.18 and Python 2 have too; whatever goes wrong, the game must not notice.
START_SEEN_WORDS = r'''
    # The texts that the game puts together while playing ("3 days left") are looked for without their numbers. Those
    # not known yet go into @SEEN@, next to the game: PatchSmith translates them the next time.
    def listen(slots, ours, typed_in):
        import atexit
        import collections
        import io
        import json
        import os
        import re
        import sys
        import threading
        import zlib
        store, path, words = globals(), os.path.join(renpy.config.basedir, "@SEEN@"), type(u"")
        table, lookup = slots[None].translations, slots[None].translate
        engine, kind = sys.modules["renpy.substitutions"], sys.modules["renpy.display.behavior"].Input
        substitute = vars(engine).get("patchsmith_before") or engine.substitute
        update = vars(kind).get("patchsmith_before") or vars(kind)["update_text"]
        # (the containers written with {} would go back in time with the player)
        cache, seen, given, typed, left, private, public, state = [collections.OrderedDict() for _ in range(8)]
        codes = r"@CODE@"
        letters = re.compile(r"[^\W\d_]{2}", re.U)
        word = re.compile(u"[\u3040-\u30ff\u3400-\u9fff]|[^\\W\\d_\u3040-\u30ff\u3400-\u9fff]+", re.U)
        parts = [max(re.split(codes, ours[old]), key=len).strip() for old in ours if ours[old] != old]
        done = tuple(p for p in parts if len(p) > 3)

        rules = collections.deque()
        # (first those with more words of their own: "You got [t0] from [t1]", then "You got [t0]")
        for old in sorted((t for t in ours if "[t0]" in t), key=lambda t: -len(re.sub(codes, "", t))):
            rules.append((re.findall(r"\[t?\d+\]", old), re.split(r"\[t?\d+\]", old), ours[old]))

        def between(pieces, text):
            # the values that a text has between these pieces, None if it is another text
            if not (text.startswith(pieces[0]) and text.endswith(pieces[-1])):
                return None
            values, start, end = (), len(pieces[0]), len(text) - len(pieces[-1])
            for piece in pieces[1:-1]:
                i = text.find(piece, start + 1, end)
                if i < 0:
                    return None
                values, start = values + (text[start:i],), i + len(piece)
            return values + (text[start:end],) if end > start else None

        def value(name):
            # (of a variable of the game, also "player.name")
            parts = name.split(".")
            found = store.get(parts[0])
            for part in parts[1:]:
                found = getattr(found, part, None)
            return found

        def shape(text):
            # (the text with [0], [1]... in place of its numbers and of what the player typed, {"[0]": the first one})
            if re.search(r"\w\[\d", text):  # "[items[0]]" is of the game
                return text, {}
            own = [w for w in list(typed.values()) + [value(n) for n in typed_in] if isinstance(w, words)]
            own = sorted(set(w.strip() for w in own if len(w.strip()) > 1), key=len, reverse=True)
            pieces = re.split("(%s)" % "|".join([codes] + [r"(?<!\w)%s(?!\w)" % re.escape(w) for w in own] + [
                r"@NUMBER@"]), text, flags=re.U)
            values = [p for p in pieces[1::2] if p[0] not in "{["]
            number = iter(range(len(values)))
            text = "".join("[%d]" % next(number) if i % 2 and p[0] not in "{[" else p for i, p in enumerate(pieces))
            return text, dict(("[%d]" % i, v) for i, v in enumerate(values))

        def filled(text, values):
            return re.sub(r"\[t?\d+\]", lambda m: values.get(m.group(), m.group()), text)

        def known(key, values):
            # the translation of a text with values, or None
            if values and key in table:
                return filled(table[key], values)
            for marks, pieces, new in rules:
                found = between(pieces, key)
                if found and all("t" in m or re.match(r"\[\d+\]$", v) for m, v in zip(marks, found)):
                    found = [filled(v, values) for v in found]
                    return filled(new, dict(zip(marks, [table.get(v, v) for v in found])))

        def groups(text, least):
            # every 'least' words of a text, up to four, or all of them if they are fewer
            found = word.findall(text.lower())
            return [" ".join(found[i:i + n]) for n in range(max(min(least, len(found)), 1), 5)
                    for i in range(len(found) - n + 1)]

        def mark(group):
            return zlib.crc32(group.encode("utf-8", "replace")) & 0xffffffff

        def remember(text):
            # something that the player typed
            for group in groups(text, 4):
                private[mark(group)] = True
                if len(private) > 5000:
                    private.popitem(last=False)

        def personal(text):
            # True for a text with something that the player typed, also another day, and the game's texts do not have
            for group in groups(text, 1):
                if mark(group) in private:
                    if group not in public:
                        plain = group.replace(" ", "") if group > u"\u3000" else group
                        public[group] = any(plain in old.lower() for old in ours)
                    if not public[group]:
                        return True
            return False

        def worth(text, key):
            # False for what is already translated: also in the dialogues of a saved game, and with something beside
            old = [(getattr(h, "what", None), getattr(h, "who", None)) for h in store.get("_history_list") or ()]
            return letters.search(re.sub(codes, " ", key)) and len(key) < 2000 and "\\" not in key and \
                "://" not in key and "{fast}" not in key and text not in given and \
                not any(p in text for p in done) and not any(text in h for h in old) and \
                not (private and personal(re.sub(codes, " ", key)))

        def save():
            try:
                state["waiting"] = False
                if state["changed"]:
                    state["changed"] = False
                    for text in list(typed.values()):
                        remember(text)
                    data = json.dumps(([list(private)] if private else []) + list(seen)).encode("ascii")
                    with io.open(path, "wb") as f:
                        f.write(data)
            except Exception:
                pass

        def save_later():
            # written by another thread, with what comes in the next seconds
            state["changed"] = True
            if not state["waiting"]:
                state["waiting"] = True
                timer = threading.Timer(5, save)
                timer.daemon = True
                timer.start()

        def unknown(text):
            # what to show in place of a text that is not in the table
            new = cache.get(text)
            if new is None:
                new = text
                if letters.search(text):
                    key, values = shape(text)
                    new = known(key, values) or text
                    if new == text and key not in seen and key not in left and len(seen) < @MAX_SEEN@:
                        if not worth(text, key):  # (remembered: with a timer beside, it is another text at every frame)
                            if len(left) > 2000:
                                left.clear()
                            left[key] = True
                        else:
                            seen[key] = True
                            save_later()
                if len(cache) > 2000:
                    cache.clear()
                cache[text] = new
            return new

        def translate(text, *args, **kwargs):
            new = lookup(text, *args, **kwargs)
            try:
                # (only what is about to be drawn: with __("...") the code may look for anything)
                if state["drawn"] and new == text and text not in table:
                    new = unknown(text)
            except Exception:
                pass
            return new

        def substituted(s, *args, **kwargs):
            before = state["drawn"]
            try:
                try:  # (the game may have a variable called "len", or "id" below: the functions are looked for there)
                    state["drawn"] = kwargs.get("translate", args[2] if len(args) > 2 else True)
                except Exception:
                    state["drawn"] = False
                output = substitute(s, *args, **kwargs)
                try:
                    text = output[0]
                    if state["drawn"] and text != s and "[" in s and \
                            vars(slots[_preferences.language]).get("translate") is translate:
                        if " " in text and not letters.search(re.sub(codes, " ", s)):  # "[message]": it is in its value
                            output = (translate(text),) + tuple(output[1:])
                        elif text not in given:  # the engine looks for a dialogue again, with its variables replaced
                            if len(given) > 2000:
                                given.clear()
                            given[text] = True
                except Exception:
                    pass
            finally:
                state["drawn"] = before
            return output

        def update_text(self, content, *args, **kwargs):
            try:
                before = typed.get(id(self))
                if before and not content.startswith(before):  # (the field is emptied, or used for something else)
                    remember(before)
                typed[id(self)] = content
                if len(typed) > 50:
                    remember(typed.popitem(last=False)[1])
                if content:
                    save_later()
            except Exception:
                pass
            return update(self, content, *args, **kwargs)

        try:
            with io.open(path, "rb") as f:
                for text in json.loads(f.read().decode("utf-8"))[:@MAX_SEEN@ + 1]:
                    if not isinstance(text, words):
                        private.update((n, True) for n in text)
                    elif text not in table:
                        seen[text] = True
        except Exception:
            pass
        state["changed"], state["waiting"], state["drawn"] = False, False, False
        engine.patchsmith_before, kind.patchsmith_before = substitute, update
        engine.substitute, kind.update_text, slots[None].translate = substituted, update_text, translate
        atexit.register(save)

    try:
        if ours:
            listen(slots, ours, [@TYPED@])
    except Exception:
        pass
'''.replace("@SEEN@", SEEN).replace("@MAX_SEEN@", str(MAX_SEEN)).replace("@CODE@", _SEEN_CODE).replace(
    "@NUMBER@", _SEEN_NUMBER)


def _font_part(other):
    lines = []
    for ranges, fonts in other.lacking.items():
        ranges = ranges.split()
        for i in range(0, len(ranges), 2000):  # (a line of a script has a limit: see MAX_LINE)
            for n in range(0, len(fonts), 100):
                lines.append("    lacking.append((%s, %s))" % (quote(" ".join(ranges[i:i + 2000])),
                                                             quote("|".join(fonts[n:n + 100]))))
    return START_FONT_WORDS % {"name": quote(other.name), "file": quote(other.file), "lacking": "\n".join(lines)}


RIGHT_TO_LEFT_WORDS = "\n        if ours:\n            renpy.config.rtl = True"


def start_script(dest_lang, other=None, every=False, typed_in=()):
    script = START_SCRIPT_WORDS % {"header": HEADER, "name": language_name(dest_lang), "every": bool(every),
                             "font": _font_part(other) if other else "",
                             "seen": START_SEEN_WORDS.replace("@TYPED@", ", ".join(map(quote, typed_in))),
                             "condition": " if ready else {}" if other else "",
                             # (already so in Ren'Py 8.6)
                             "rtl": RIGHT_TO_LEFT_WORDS if language.comparison_key(dest_lang) in ("ar", "he") else ""}
    return script


def text_scripts(pairs, dest_lang):
    """The contents of the files with the translations."""
    name, items, output = language_name(dest_lang), list(pairs.items()), []
    for i in range(0, len(items), PAIRS_PER_FILE):
        lines = [HEADER, "", "translate %s strings:" % name]
        for old, new in items[i:i + PAIRS_PER_FILE]:
            lines += ["", "    old %s" % quote(old), "    new %s" % quote(new)]
        output.append("\n".join(lines) + "\n")
    return output


def check_scripts(scripts, pairs, dest_lang):
    """Reads the files back with the rules of the engine: every pair must be there, once (Ren'Py stops with an error on
    a repeated one) and identical. RenpyError otherwise: nothing is written into the game."""
    seen, name = {}, language_name(dest_lang)
    for text in scripts:
        if "\t" in text or "\r" in text or re.search(r"(?<!\w)__\w", text):
            raise RenpyError(NOT_READABLE)
        lines = logical_lines(text)
        if not lines or lines[0][1:] != (0, "translate %s strings:" % name):
            raise RenpyError(NOT_READABLE)
        old = None
        for number, indent, line in lines[1:]:
            word, value = line[:3], None
            if indent == 4 and word in ("old", "new") and line[3] == " ":
                try:
                    value = ast.literal_eval(line[4:])
                except (ValueError, SyntaxError):
                    value = None
            if not isinstance(value, str) or (word == "old") != (old is None):
                raise RenpyError(NOT_READABLE)
            if word == "old":
                if value in seen:
                    raise RenpyError(NOT_READABLE)
                old = value
            else:
                seen[old], old = value, None
        if old is not None:
            raise RenpyError(NOT_READABLE)
    if seen != pairs:
        raise RenpyError(NOT_READABLE)


# --- installation ----------------------------------------------------------------------------------------------------

def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_manifest(folder):
    try:
        with open(os.path.join(folder, MANIFEST), encoding="utf-8") as f:
            m = legacy.load(f)
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) and m.get("patchsmith") else None


def manifest_present(folder):
    """True if the translation is in the game: its manifest, or at least its files (without the manifest too, e.g. lost
    in an update of the game, they are to be removed)."""
    return os.path.exists(os.path.join(folder, MANIFEST)) or bool(own_files(folder))


def own_files(folder):
    """PatchSmith's files that are in the game's folder, whatever the manifest says: known by their name and first
    line (or only the .rpyc Ren'Py made from them)."""
    output = []
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*", FOLDER, "patchsmith_*.rpy*"))):
        m = re.match(r"(patchsmith_(?:start|texts_\d+)\.rpy)c?$", os.path.basename(path))
        if m and (path.endswith("c") or _read_text(path, 1000).startswith(HEADER)):
            output.append("%s/%s/%s" % (os.path.basename(os.path.dirname(os.path.dirname(path))), FOLDER, m.group(1)))
    return list(dict.fromkeys(output))


def _files(manifest):
    """{file: fingerprint} of the manifest, {} if it is damaged."""
    files = (manifest or {}).get("file")
    return {k: v for k, v in files.items() if isinstance(v, str) or v is None} if isinstance(files, dict) else {}


def _path(folder, rel):
    """The whole path of a file of the manifest. Only PatchSmith's own files: a manifest changed by hand must not make
    it touch anything else."""
    parts = rel.split("/") if isinstance(rel, str) else []
    if len(parts) != 3 or parts[1] != FOLDER or parts[0] in ("", ".", "..") or ":" in rel or "\\" in rel or \
            not re.match(r"patchsmith_\w+\.rpy$", parts[2]):
        return None
    return os.path.join(folder, *parts)


def _remove(folder, rel, fingerprint, log):
    """Removes one of PatchSmith's files and what Ren'Py compiled from it. False if it was changed by hand: it stays.
    fingerprint None: any content (a write stopped halfway)."""
    path = _path(folder, rel)
    if path is None:
        return True
    if os.path.exists(path):
        if fingerprint is not None and _sha256(path) != fingerprint:
            log("  ! %s has been changed after the translation: I'm leaving it as is" % rel)
            return False
        os.remove(path)
    for compiled in (path + "c", path + "c.bak", path + ".bak"):
        if os.path.exists(compiled):
            os.remove(compiled)
    return True


def install(game, pairs, dest_lang, log=print, other=None, every=False, typed_in=()):
    """Writes (or updates) the scripts with the translations inside the scripts' folder, with the manifest. other: the
    font for the letters that the game's fonts lack (see other_font). every: the translations inside the game give way
    to this one, whichever the game starts in (it has no language menu). typed_in: see Found."""
    pairs = {k: v for k, v in pairs.items() if max(len(quote(k)), len(quote(v))) <= MAX_LINE}
    scripts = text_scripts(pairs, dest_lang)
    check_scripts(scripts, pairs, dest_lang)
    base = os.path.basename(game.scripts) + "/" + FOLDER + "/"
    contents = {base + START_FILE: start_script(dest_lang, other, every, typed_in)}
    contents.update({base + TEXTS_FILE % (n + 1): text for n, text in enumerate(scripts)})
    manifest = read_manifest(game.root) or {"patchsmith": True, "version": 1, "file": {}}
    manifest.pop("in_progress", None)
    # all the files of the translation before this one, also changed by hand or not in its list: the game would stop at
    # a text that is both in one of them and in the new ones
    before = dict.fromkeys(list(_files(manifest)) + own_files(game.root))
    for rel in contents:
        path = _path(game.root, rel)
        if rel not in before and os.path.exists(path) and not _read_text(path, 100).startswith(HEADER):
            raise RenpyError("The game already has a file named %s: I haven't added anything." % rel)
    data = {rel: text.encode("utf-8") for rel, text in contents.items()}
    manifest.update(date=datetime.datetime.now().isoformat(timespec="seconds"), language=dest_lang,
                    sources=game.sources())
    # first the list of what will be there (old and new files): a write stopped halfway can still be removed
    fingerprints = {rel: hashlib.sha256(d).hexdigest() for rel, d in data.items()}
    write_atomic(os.path.join(game.root, MANIFEST), json.dumps(
        dict(manifest, file=dict(before, **fingerprints), in_progress=True), indent=2).encode())
    os.makedirs(os.path.join(game.scripts, FOLDER), exist_ok=True)
    for rel, d in data.items():
        write_atomic(_path(game.root, rel), d)
    for rel in before:  # files of a previous translation that are no longer needed
        if rel not in data:
            _remove(game.root, rel, None, log)
    manifest["file"] = fingerprints
    write_atomic(os.path.join(game.root, MANIFEST), json.dumps(manifest, indent=2).encode())
    log("  Translation for Ren'Py added in %s (texts: %d)" % (base.rstrip("/"), len(pairs)))
    return len(pairs)


def uninstall(folder, log=print):
    """Removes PatchSmith's files (those changed by hand stay). The game's own files were never touched."""
    if not manifest_present(folder):
        return False
    manifest, folders = read_manifest(folder) or {}, set()
    files = _files(manifest) or dict.fromkeys(own_files(folder))  # (the list may be lost or damaged)
    for rel, fingerprint in files.items():
        _remove(folder, rel, None if manifest.get("in_progress") else fingerprint, log)
        if _path(folder, rel):
            folders.add(os.path.dirname(_path(folder, rel)))
    for d in folders:
        if os.path.isdir(d) and not os.listdir(d):
            os.rmdir(d)
    for name in (SEEN, MANIFEST):
        if os.path.exists(os.path.join(folder, name)):
            os.remove(os.path.join(folder, name))
    log("  Translation for Ren'Py removed from the game folder")
    return True


def missing_files(folder, manifest):
    """PatchSmith's files that are no longer in the game (e.g. after an update that replaced its folder)."""
    return [rel for rel in _files(manifest)
            if _path(folder, rel) and not os.path.exists(_path(folder, rel))]


def changed_sources(folder, manifest):
    """The game's scripts changed, added or removed after the translation (an update of the game)."""
    before = manifest.get("sources")
    if not isinstance(before, dict):
        return []
    scripts = _script_folder(folder)
    now = _sources(_loose_files(scripts)) if scripts else {}
    return sorted(n for n in set(before) | set(now) if before.get(n) != now.get(n))


def state(folder, log=print):
    """The state of the installed translation, for the command line."""
    manifest = read_manifest(folder)
    if not manifest:
        log("  Translation not installed.")
        return False
    for rel, fingerprint in _files(manifest).items():
        path = _path(folder, rel)
        ok = path and os.path.exists(path) and _sha256(path) == fingerprint
        log("  %s %s (language %s, %s)" % ("OK " if ok else "NO ", rel, manifest.get("language"), manifest.get("date")))
    for name in changed_sources(folder, manifest)[:5]:
        log("  ! The game has been updated (%s): press 'Analyze and translate' to translate the new texts too." % name)
    return True
