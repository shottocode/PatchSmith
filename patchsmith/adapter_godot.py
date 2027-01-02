"""Godot 3 and 4 adapter: games that use Godot's translations (.translation tables imported from CSV files, gettext
catalogues .po and .mo).

The game is not touched: the data package (PCK, also embedded in the executable) is only read. PatchSmith
reads the tables of the source language (OptimizedTranslation, in Godot 3 PHashTranslation: keys in the form of hashes,
texts compressed with smaz; or Translation with the message dictionary), translates the texts and puts next to the
executable:
- override.cfg: the project settings that Godot reads at startup from the executable's folder (the way
  Godot provides to change them without touching the game), with a PatchSmith autoload;
- patchsmith-traduzione.gd: the autoload script, which at startup replaces the tables of the source language
  with a "bridge" (first the original text from the game's tables, then its translation): with the source
  language chosen in the game (usually English) the texts appear translated; it also adds the target language.
  Godot 3 has a script of its own (see godot3);
- patchsmith-traduzione.json: the translations (original text -> translated).
With gettext catalogues the messages are often the texts themselves, and the source language has no table: then the
script adds one.
A game without tables has its texts in the scripts and in the scenes: see godot_texts, which has another script and
other contents for the same three files.
Everything is listed with its fingerprint in patchsmith-godot.json; "Restore originals" removes the files (and puts
back an override.cfg of the game, if there was one).

Encrypted PCK (key in the game's engine): developers' protection, it is not opened.
"""
import base64
import collections
import datetime
import hashlib
import json
import os
import posixpath
import re
import struct
import zlib

from . import gettext_files, legacy
from .adapter_webjson import writable, write_atomic

MANIFEST = "patchsmith-godot.json"
OVERRIDE = "override.cfg"
SCRIPT = "patchsmith-traduzione.gd"
DICTIONARY = "patchsmith-traduzione.json"
SEEN = "patchsmith-visti.json"  # written by the script of godot_texts: the texts seen while playing and not known
AUTOLOAD = "PatchsmithTraduzione"
# <name of the CSV>.<language>.translation, with Godot's language codes: en, pt_BR, zh_Hans_CN, ca_ES_valencia
_LANGUAGE_IN_NAME = re.compile(r"\.([A-Za-z]{2,3}(?:_[A-Za-z0-9]{2,8})*)\.translation$")


class GodotError(ValueError):
    """Something about the game's package that PatchSmith can't read: the message says why, for the player."""


class NotAPackage(GodotError):
    """The file is not a Godot package and has none inside (e.g. an ordinary executable)."""


class NoTexts(GodotError):
    """The translation tables of the game are empty."""


class Encrypted(GodotError):
    """Encrypted by the developers: PatchSmith does not open it."""


# --- data package (PCK) ---------------------------------------------------------------------------------------------
#
# How the engine writes and reads it (core/io/file_access_pack.cpp, core/io/pck_packer.cpp and
# editor/export/editor_export_platform.cpp, from 4.0 to 4.8). Everything is little endian:
#   "GDPC", format, engine version (major, minor, patch): 5 x u32; then
#   - format 1 (3.0-3.6): 64 reserved bytes, then the directory, whose files have no flags; their positions count from
#     the start of the file on disk, even if the package is embedded in an executable;
#   and in the others flags: u32; file base: u64; then
#   - format 2 (4.0-4.4): 64 reserved bytes, then the directory; the files come after it;
#   - formats 3 (4.5, 4.6) and 4 (4.7, 4.8): directory position (u64, from the start of the package) and 64 reserved
#     bytes (in format 4 the first 32 hold the salt of an encrypted sparse bundle). The files come first, then the
#     directory.
#   Directory: number of files (u32); for each one: length of the path (u32), path padded with zeros to a multiple
#   of 4, position and size (u64), md5 of the contents (16 bytes; all zeros if not given), flags (u32).
# A file starts at the file base + its position. The file base counts from the start of the package in formats 3 and
# 4 and, in format 2, with the RELATIVE_BASE flag (4.3 and 4.4, only for a package embedded in the executable);
# without it (4.0-4.2, and separate packages of 4.3 and 4.4) it counts from the start of the file on disk, even if the
# package is embedded in an executable.
# The paths start with res:// up to 4.3, without it from 4.4; "user://" ones are not files of the game.

MAGIC = b"GDPC"
FORMATS = (1, 2, 3, 4)
DIRECTORY_ENCRYPTED, RELATIVE_BASE, SPARSE_BUNDLE = 1, 2, 4  # flags of the package
FILE_ENCRYPTED, FILE_REMOVED, FILE_DELTA = 1, 2, 4  # flags of a file (the last two only in patches of other packages)
_NO_MD5 = b"\0" * 16
_SAMPLE, _SAMPLE_SIZE = 5, 1 << 20  # how many files are compared with their md5, and up to which size
_DAMAGED = "it is incomplete or damaged"

Entry = collections.namedtuple("Entry", "position size md5 flags")


def _package_start(f):
    """Where the package starts in the open file, looked for like the engine does: at the start (.pck file), in the
    executable's "pck" section, at the end of the executable ([size u64]["GDPC"]). None if there isn't one."""
    f.seek(0)
    head = f.read(64)
    if head[:4] == MAGIC:
        return 0
    if head[:2] == b"MZ" and len(head) == 64:  # (a signed executable no longer ends with "GDPC")
        pe = struct.unpack_from("<I", head, 60)[0]
        f.seek(pe)
        header = f.read(24)
        if len(header) == 24 and header[:4] == b"PE\0\0":
            sections, optional = struct.unpack_from("<H", header, 6)[0], struct.unpack_from("<H", header, 20)[0]
            f.seek(pe + 24 + optional)
            table = f.read(40 * sections)
            for i in range(0, len(table) - 39, 40):
                if table[i:i + 8].rstrip(b"\0") == b"pck":
                    section = struct.unpack_from("<I", table, i + 20)[0]
                    f.seek(section)
                    shift = f.read(11).find(MAGIC)  # (the package is aligned to 8, the section may not be)
                    if section and shift >= 0:
                        return section + shift
                    break
    end = f.seek(0, 2)
    if end >= 16:
        f.seek(end - 12)
        size, magic = struct.unpack("<Q4s", f.read(12))
        if magic == MAGIC and size + 12 <= end:
            f.seek(end - 12 - size)
            if f.read(4) == MAGIC:
                return end - 12 - size
    return None


def has_package(path):
    """True if the file is a Godot package or has one inside (whether PatchSmith can read it or not)."""
    try:
        with open(path, "rb") as f:
            return _package_start(f) is not None
    except OSError:
        return False


class Pck:
    """The Godot PCK (.pck file or embedded in the executable): list of files and reading. NotAPackage if the file is
    not one; GodotError, with the reason, if PatchSmith can't read it."""

    def __init__(self, path):
        self.path = path
        self.file, self.catalogues = {}, {}  # catalogues: those already read (see _catalogue)
        with open(path, "rb") as f:
            self.start = _package_start(f)
            if self.start is None:
                raise NotAPackage("this is not a Godot package")
            self.length = f.seek(0, 2)
            try:
                self._read_directory(f)
            except struct.error:  # the file ends before the directory does
                raise GodotError(_DAMAGED) from None
            self._check_contents(f)

    def _read_directory(self, f):
        f.seek(self.start + 4)
        self.fmt, self.major, self.minor, self.patch = struct.unpack("<4I", f.read(16))
        if self.fmt < min(FORMATS) or self.major < 3:
            raise GodotError("it was made with Godot %d, and PatchSmith only reads Godot 3 and 4" % self.major)
        if self.fmt not in FORMATS:
            raise GodotError("it was made with Godot %s, whose package format (%d) is too new for this version of "
                             "PatchSmith" % (self.version(), self.fmt))
        flags, base = struct.unpack("<IQ", f.read(12)) if self.fmt > 1 else (0, 0)
        if flags & DIRECTORY_ENCRYPTED:
            raise Encrypted("the game's file list is encrypted")
        if flags & SPARSE_BUNDLE:
            raise GodotError("it only has the list of the files, which are outside it (sparse bundle): PatchSmith "
                             "doesn't read packages of this kind")
        if self.fmt > 2 or flags & RELATIVE_BASE:
            base += self.start
        if self.fmt > 2:
            directory = struct.unpack("<Q", f.read(8))[0]
            if self.start + directory > self.length:
                raise GodotError(_DAMAGED)
            f.seek(self.start + directory)
        else:
            f.seek(64, 1)
        count = struct.unpack("<I", f.read(4))[0]
        if count * 36 > self.length:  # (36 bytes, plus the path, for each file)
            raise GodotError(_DAMAGED)
        form = struct.Struct("<QQ16sI" if self.fmt > 1 else "<QQ16s")
        for _ in range(count):
            length = struct.unpack("<I", f.read(4))[0]
            if length > self.length:
                raise GodotError(_DAMAGED)
            name = _simple_path(f.read(length).split(b"\0", 1)[0].decode("utf-8", "replace"))
            position, size, md5, file_flags = (form.unpack(f.read(form.size)) + (0,))[:4]
            if not file_flags & FILE_REMOVED:
                self.file[name] = Entry(base + position, size, md5, file_flags)

    def _check_contents(self, f):
        """Compares a few files, spread over the package, with the md5 in the directory. If most of them don't match,
        the files are not where the directory seems to say: better to stop than to read something else."""
        entries = sorted(e for e in self.file.values() if e.size and e.md5 != _NO_MD5 and not e.flags)
        # (small ones, to be quick, but not tiny: a few bytes can be the same elsewhere)
        entries = [e for e in entries if 16 <= e.size <= _SAMPLE_SIZE] or \
            sorted(entries, key=lambda e: abs(e.size - _SAMPLE_SIZE))[:1]
        if len(entries) > _SAMPLE:
            entries = [entries[i * (len(entries) - 1) // (_SAMPLE - 1)] for i in range(_SAMPLE)]
        good = sum(_read_entry(f, e) is not None for e in entries)
        if good * 2 < len(entries):
            raise GodotError("its files are not where its list says: it is damaged, or made in a way that PatchSmith "
                             "doesn't know")

    def version(self):
        return "%d.%d.%d" % (self.major, self.minor, self.patch)

    def read_file(self, name):
        """The contents of a file of the package, checked with its md5."""
        entry = self.file.get(name)
        if entry is None:
            raise GodotError("the file %s is no longer in it" % name)
        if entry.flags & FILE_ENCRYPTED:
            raise Encrypted("the file %s is encrypted" % name)
        if entry.flags & FILE_DELTA:
            raise GodotError("the file %s only has the changes to a file of another package" % name)
        with open(self.path, "rb") as f:
            data = _read_entry(f, entry)
        if data is None:
            raise GodotError("the file %s is damaged" % name)
        return data

    def settings(self):
        """The project settings (project.binary) that are a yes/no, a text or a list of texts: {name: value}. Empty if
        they can't be read (e.g. encrypted)."""
        try:
            data = self.read_file("project.binary")
            if data[:4] != b"ECFG":
                return {}
            r, output = _Reader(data, 4), {}
            for _ in range(r.u32()):
                name = r.read_string()
                value = _setting(r.take(r.u32()), self.major)
                if value is not None:
                    output[name] = value
            return output
        except (GodotError, OSError, struct.error):
            return {}


def _simple_path(name):
    """The path as the engine compares it: without res://, "./" and double slashes. Those that start with something
    else (user://) stay as they are."""
    if name.startswith("res://"):
        name = name[6:]
    return posixpath.normpath(name) if name and "://" not in name else name


def _read_entry(f, entry):
    """The bytes of a file of the package; None if they are not all there or don't match the md5 (if given)."""
    if entry.position + entry.size > os.fstat(f.fileno()).st_size:
        return None
    f.seek(entry.position)
    data = f.read(entry.size)
    return data if entry.md5 in (_NO_MD5, hashlib.md5(data).digest()) else None


def _setting(data, major=4):
    """A value of project.binary (core/io/marshalls.cpp): yes/no, text or list of texts; None for the other types."""
    r = _Reader(data)
    kind = r.u32() & 0xFF
    if kind == 1:
        return bool(r.u32())
    if kind == 4:
        return r.read_string()
    if kind == (34 if major > 3 else 23):
        return [r.read_string(aligned=True) for _ in range(r.u32())]
    return None


def find_pck(folder, depth=2):
    """The game's package (Pck), looked for like the engine does: inside each executable, then in the .pck with the
    executable's name, last in the other .pck files. If the folder has none, in its subfolders (the folder that
    contains the game's one was chosen). None if there is no Godot package; GodotError (or OSError) if there is one
    but it can't be read: the message says why."""
    names = sorted(os.listdir(folder))
    packages = [n for n in names if n.lower().endswith(".pck")]
    main, problem = [], None
    for exe in [n for n in names if n.lower().endswith(".exe")]:
        own = (exe[:-4].lower() + ".pck", exe.lower() + ".pck")
        main += [exe] + [n for n in packages if n.lower() in own]
    for name in dict.fromkeys(main + packages):
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        try:
            return Pck(path)
        except NotAPackage:  # an ordinary executable, or another program's .pck (e.g. Wwise sounds)
            continue
        except GodotError as e:
            if name in main:
                raise
            problem = problem or e
        except OSError as e:
            if name in packages:
                problem = problem or e
    if problem:
        raise problem
    if depth:
        for name in names:
            path = os.path.join(folder, name)
            if os.path.isdir(path):
                try:
                    found = find_pck(path, depth - 1)
                except GodotError as e:
                    problem = problem or e
                except OSError:  # (a folder that can't be opened)
                    continue
                else:
                    if found:
                        return found
    if problem:
        raise problem
    return None


def other_packages(folder, pck):
    """The names of the other packages next to the one of the game (additions, updates): who loads them is the game."""
    try:
        names = sorted(n for n in os.listdir(folder) if n.lower().endswith(".pck"))
    except OSError:
        return []
    return [n for n in names if os.path.normcase(os.path.join(os.path.abspath(folder), n))
            != os.path.normcase(os.path.abspath(pck.path)) and has_package(os.path.join(folder, n))]


def accepts_override(pck):
    """False if the developers turned off override.cfg (setting of the project, from Godot 4.6): the translation next
    to the executable would never be read."""
    key = "application/config/disable_project_settings_override"
    return not any(v is True for k, v in pck.settings().items() if k == key or k.startswith(key + "."))


# --- translation tables -------------------------------------------------------------------------------------------

_SMAZ = [" ", "the", "e", "t", "a", "of", "o", "and", "i", "n", "s", "e ", "r", " th", " t", "in", "he", "th", "h",
         "he ", "to", "\r\n", "l", "s ", "d", " a", "an", "er", "c", " o", "d ", "on", " of", "re", "of ", "t ", ", ",
         "is", "u", "at", "   ", "n ", "or", "which", "f", "m", "as", "it", "that", "\n", "was", "en", "  ", " w",
         "es", " an", " i", "\r", "f ", "g", "p", "nd", " s", "nd ", "ed ", "w", "ed", "http://", "for", "te", "ing",
         "y ", "The", " c", "ti", "r ", "his", "st", " in", "ar", "nt", ",", " to", "y", "ng", " h", "with", "le",
         "al", "to ", "b", "ou", "be", "were", " b", "se", "o ", "ent", "ha", "ng ", "their", "\"", "hi", "from",
         " f", "in ", "de", "ion", "me", "v", ".", "ve", "all", "re ", "ri", "ro", "is ", "co", "f t", "are", "ea",
         ". ", "her", " m", "er ", " p", "es ", "by", "they", "di", "ra", "ic", "not", "s, ", "d t", "at ", "ce",
         "la", "h ", "ne", "as ", "tio", "on ", "n t", "io", "we", " a ", "om", ", a", "s o", "ur", "li", "ll", "ch",
         "had", "this", "e t", "g ", "e\r\n", " wh", "ere", " co", "e o", "a ", "us", " d", "ss", "\n\r\n", "\r\n\r",
         "=\"", " be", " e", "s a", "ma", "one", "t t", "or ", "but", "el", "so", "l ", "e s", "s,", "no", "ter",
         " wa", "iv", "ho", "e a", " r", "hat", "s t", "ns", "ch ", "wh", "tr", "ut", "/", "have", "ly ", "ta", " ha",
         " on", "tha", "-", " l", "ati", "en ", "pe", " re", "there", "ass", "si", " fo", "wa", "ec", "our", "who",
         "its", "z", "fo", "rs", ">", "ot", "un", "<", "im", "th ", "nc", "ate", "><", "ver", "ad", " we", "ly", "ee",
         " n", "id", " cl", "ac", "il", "</", "rt", " wi", "div", "e, ", " it", "whi", " ma", "ge", "x", "e c", "men",
         ".com"]  # the smaz dictionary (thirdparty/misc/smaz.c in Godot)


def _smaz(data):
    output, i = bytearray(), 0
    while i < len(data):
        c = data[i]
        if c == 254:
            output.append(data[i + 1])
            i += 2
        elif c == 255:
            n = data[i + 1] + 1
            output += data[i + 2:i + 2 + n]
            i += 2 + n
        else:
            output += _SMAZ[c].encode("latin-1")
            i += 1
    return bytes(output)


class _Reader:
    def __init__(self, data, o=0):
        self.d, self.o = data, o

    def take(self, n):
        if n > len(self.d) - self.o:
            raise GodotError(_DAMAGED)
        self.o += n
        return self.d[self.o - n:self.o]

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def u64(self):
        return struct.unpack("<Q", self.take(8))[0]

    def read_string(self, aligned=False):
        n = self.u32() & 0x7FFFFFFF
        s = self.take(n).split(b"\0", 1)[0].decode("utf-8", "replace")
        if aligned:
            self.take(-n % 4)
        return s

    def name(self, names):
        """The name of a property: number in the list of names or, with the highest bit, written there."""
        n = self.u32()
        if n & 0x80000000:
            self.o -= 4
            return self.read_string()
        return names[n]

    def variant(self):
        """Only the types needed for the translation tables (core/io/resource_format_binary.cpp); GodotError for the
        others, whose length is unknown."""
        kind = self.u32()
        if kind == 1:  # nil
            return None
        if kind == 2:  # bool
            return bool(self.u32())
        if kind == 3:  # int
            return struct.unpack("<i", self.take(4))[0]
        if kind == 40:  # int64
            return struct.unpack("<q", self.take(8))[0]
        if kind == 41:  # double
            return struct.unpack("<d", self.take(8))[0]
        if kind in (5, 44):  # String, StringName
            return self.read_string()
        if kind == 26:  # Dictionary
            output = {}
            for _ in range(self.u32() & 0x7FFFFFFF):
                key = self.variant()
                output[tuple(key) if isinstance(key, list) else key] = self.variant()
            return output
        if kind == 30:  # Array
            return [self.variant() for _ in range(self.u32() & 0x7FFFFFFF)]
        if kind == 31:  # PackedByteArray (aligned to 4)
            n = self.u32()
            v = self.take(n)
            self.take(-n % 4)
            return v
        if kind == 32:  # PackedInt32Array
            n = self.u32()
            return list(struct.unpack("<%di" % n, self.take(4 * n)))
        if kind == 34:  # PackedStringArray
            return [self.read_string() for _ in range(self.u32())]
        raise GodotError("unexpected type %d" % kind)


def _zstd(data):
    try:
        from compression import zstd
    except ImportError:
        raise GodotError("its texts are compressed (Zstandard): to read them PatchSmith needs Python 3.14 or "
                         "newer") from None
    try:
        return zstd.decompress(data)
    except zstd.ZstdError:
        raise GodotError(_DAMAGED) from None


def _uncompressed(data):
    """The contents of a compressed resource ("RSCC", core/io/file_access_compressed.cpp): method, size of the blocks,
    total size, compressed size of each block (u32), then the blocks. Godot 4 uses it for the translation tables only
    in the versions after 4.8 (Zstandard)."""
    method, block, total = struct.unpack_from("<3I", data, 4)
    decompress = {1: zlib.decompress, 2: _zstd, 3: lambda b: zlib.decompress(b, 31)}.get(method)
    if decompress is None or not block:
        raise GodotError("its texts are compressed in a way that PatchSmith doesn't know (%d)" % method)
    r, output = _Reader(data, 16), []
    for size in [r.u32() for _ in range(total // block + 1)]:
        output.append(decompress(r.take(size)) if len(output) * block < total else b"")
    output = b"".join(output)
    if len(output) != total:
        raise GodotError(_DAMAGED)
    return output


def read_resource(data):
    """(type, {property: value}) of the last internal resource of a binary .translation file."""
    if data[:4] == b"RSCC":  # (inside, without "RSRC" at the start: the positions count from there)
        r = _Reader(_uncompressed(data))
    elif data[:4] == b"RSRC":
        r = _Reader(data, 4)
    else:
        raise GodotError("it's not a binary resource from Godot")
    if r.u32():
        raise GodotError("big-endian resource: not supported")
    r.take(4 * 4)  # real64, version of the engine (major, minor), format
    r.read_string()  # main type
    r.u64()  # importmd
    flags = r.u32()
    r.u64()  # uid
    if flags & 8:  # FORMAT_FLAG_HAS_SCRIPT_CLASS
        r.read_string()
    r.take(4 * 11)  # reserved fields
    names = [r.read_string() for _ in range(r.u32())]
    for _ in range(r.u32()):  # external resources
        r.read_string()
        r.read_string()
        if flags & 2:  # FORMAT_FLAG_UIDS
            r.u64()
    internal_res = [(r.read_string(), r.u64()) for _ in range(r.u32())]
    if not internal_res:
        raise GodotError("no resources found in the file")
    r.o = internal_res[-1][1]
    kind = r.read_string()
    properties = {}
    for _ in range(r.u32()):
        name = r.name(names)
        properties[name] = r.variant()
    return kind, properties


def table_texts(data):
    """(language, [texts]) of a translation table (OptimizedTranslation or Translation)."""
    try:
        kind, p = read_resource(data)
        language = p.get("locale") or "en"  # (en is the default value: Godot does not write it)
        if kind in ("OptimizedTranslation", "PHashTranslation"):
            return language, _optimized_texts(p)
        if kind == "Translation":
            return language, _message_texts(p.get("messages") or {})
    except (struct.error, IndexError, ValueError, TypeError, AttributeError, zlib.error) as e:
        if isinstance(e, GodotError):
            raise
        raise GodotError(_DAMAGED) from None
    raise GodotError("unexpected table of type %s" % kind)


def _message_texts(messages):
    """The texts of a Translation. In Godot 3 [key, text, key, text...]; up to 4.5 {key: text}; from 4.6 {[context,
    key]: [text, plural forms...]} (the engine still accepts the previous ones)."""
    if isinstance(messages, list):
        return [t for t in messages[1::2] if isinstance(t, str)]
    texts = []
    for value in messages.values():
        texts += [t for t in (value if isinstance(value, list) else [value]) if isinstance(t, str)]
    return texts


def _optimized_texts(p):
    """The texts of an OptimizedTranslation. hash_table gives the bucket of each group of keys in bucket_table: number
    of texts, hash function, then for each text the hash of its key and where it is:
    - version 0 (up to 4.8, without the "version" property): position, size compressed with smaz (the same as the
      other: not compressed) and size of the text in "strings";
    - version 1 (after 4.8): position in "offset_table" of the number of forms (plurals) and, for each one, of its
      position and size in "strings"."""
    version = p.get("version") or 0
    if version not in (0, 1):
        raise GodotError("its translation tables are in a format (%d) that is too new for this version of PatchSmith"
                         % version)
    ht, bt, st = p.get("hash_table") or [], p.get("bucket_table") or [], p.get("strings") or b""
    offsets, texts = p.get("offset_table") or [], []

    def cut(start, size):
        if start < 0 or size < 0 or start + size > len(st):
            raise GodotError(_DAMAGED)
        return st[start:start + size]

    for b in ht:
        if b == -1:  # no key in this group
            continue
        for j in range(bt[b]):
            _key, start, compressed, whole = bt[b + 2 + 4 * j:b + 6 + 4 * j]
            if version:
                pieces = [cut(*offsets[start + 1 + 2 * i:start + 3 + 2 * i]) for i in range(offsets[start])]
            else:
                raw = cut(start, compressed)
                pieces = [raw if compressed == whole else _smaz(raw)]
            texts += [t.split(b"\0", 1)[0].decode("utf-8", "replace") for t in pieces]
    return texts


def tables(pck):
    """{language: [paths in the package]} of the translation tables, from their names (e.g. ui.en.translation). A game
    can have several for each language, one for each CSV file. Those of the add-ons count only if the project loads
    them: they are often texts for the developers. The gettext catalogues, that Godot loads as they are, say their
    language inside (or in the name: it.po); in a game with tables, a language that only has catalogues not loaded by
    the project is not one of the game's."""
    loaded = {_simple_path(n) for k, v in pck.settings().items() if isinstance(v, list) and k.startswith(
        ("internationalization/locale/translations", "locale/translations")) for n in v}
    output = {}
    for name in sorted(pck.file):
        if "://" in name or name.startswith(".godot/") or name not in loaded and name.startswith("addons/"):
            continue
        m = _LANGUAGE_IN_NAME.search(name)
        code = m.group(1) if m else None
        if _is_catalogue(name):
            code = _catalogue_language(pck, name)
        if code:
            output.setdefault(code.replace("_", "-"), []).append(name)
    used = {c: names for c, names in output.items() if any(n in loaded or not _is_catalogue(n) for n in names)}
    return used if any(not _is_catalogue(n) for names in used.values() for n in names) else output


def _is_catalogue(name):
    return name.lower().endswith((".po", ".mo"))


def _catalogue(pck, name):
    """The gettext catalogue of the package with this name. GodotError if it can't be read."""
    if name not in pck.catalogues:
        try:
            pck.catalogues[name] = gettext_files.read(pck.read_file(name), name)
        except gettext_files.GettextError as e:
            raise GodotError("%s: %s" % (name, e)) from None
    return pck.catalogues[name]


def _catalogue_language(pck, name):
    from .adapter_gettext import _pattern
    try:
        code = _catalogue(pck, name).language
    except GodotError:  # (the reason comes out when its texts are read)
        code = None
    return code or (_pattern(name) or (None, None))[1]


def source_messages(pck, present):
    """The texts of a game whose gettext catalogues (present: see tables) are translated from the texts themselves:
    their messages, in the original language. Empty if there are none, or if they are names (MENU_START)."""
    from .adapter_gettext import are_keys
    entries, problem = [], None
    for name in sorted(n for names in present.values() for n in names if _is_catalogue(n)):
        try:
            entries += _catalogue(pck, name).entries
        except GodotError as e:  # (the other languages have the same messages)
            problem = problem or e
    if problem and not entries:
        raise problem
    if are_keys(dict.fromkeys(e.id for e in entries)):
        return []
    return [t for t in dict.fromkeys(t for e in entries for t in (e.id, e.plural)) if t and t.strip()]


def _has_key(properties, key):
    """True if this OptimizedTranslation has a text for this key (OptimizedTranslation::get_message)."""
    ht, bt = properties.get("hash_table") or [], properties.get("bucket_table") or []

    def hashed(start):
        for b in key.encode("utf-8"):  # (in the engine each byte is a signed char)
            start = start * 0x1000193 & 0xFFFFFFFF ^ (b if b < 128 else b | 0xFFFFFF00)
        return start

    group = ht[hashed(0x1000193) % len(ht)] if ht else -1
    if group == -1:
        return False
    number = hashed(bt[group + 1] & 0xFFFFFFFF or 0x1000193)
    return any(bt[group + 2 + 4 * j] & 0xFFFFFFFF == number for j in range(bt[group]))


def keys_among(pck, names, texts):
    """Those of these texts that are keys of the tables with these names. GodotError if one can't be read."""
    found = set()
    for name in names:
        if _is_catalogue(name):
            found.update(x for e in _catalogue(pck, name).entries for x in (e.id, e.plural))
            continue
        try:
            kind, p = read_resource(pck.read_file(name))
            if kind == "Translation":
                messages = p.get("messages") or {}
                keys = messages[::2] if isinstance(messages, list) else messages
                found.update(k if isinstance(k, str) else k[-1] for k in keys)
            else:
                found.update(t for t in texts if _has_key(p, t))
        except (struct.error, IndexError, ValueError, TypeError, AttributeError, zlib.error) as e:
            raise e if isinstance(e, GodotError) else GodotError(_DAMAGED) from None
    return found.intersection(texts)


def texts_of(pck, names):
    """The texts of the tables with these names, each one once. GodotError if one can't be read (the game would stay
    partly in the original language) or if there are none."""
    from .adapter_gettext import are_keys
    texts = []
    for name in names:
        if _is_catalogue(name):
            entries = _catalogue(pck, name).entries
            keys = are_keys([e.id for e in entries])
            for e in entries:  # (an empty translation shows the message itself)
                texts += e.strings if e.translated else [] if keys else [e.id, e.plural or ""]
            continue
        data = pck.read_file(name)
        try:
            texts += table_texts(data)[1]
        except GodotError as e:
            raise GodotError("%s: %s" % (name, e)) from None
    texts = list(dict.fromkeys(t for t in texts if t.strip()))
    if not texts:
        raise NoTexts("its translation tables have no texts")
    return texts


# --- installation ----------------------------------------------------------------------------------------------------

SCRIPT_GD = '''extends Node
## Patchsmith: translation of this game (added by Patchsmith: "Restore originals" in Patchsmith removes it).
## Takes the place of the tables of the language given in patchsmith-traduzione.json ("language", usually "en"):
## with that language chosen in the game the texts appear translated. Also adds the languages in "additions".
## Only uses what every Godot from 4.0 on has.

class Bridge extends Translation:
	var originals: Array = []
	var texts := {}

	func _translate(source: String, key: StringName) -> StringName:
		var t = texts.get(String(key) if source.is_empty() else source)
		return StringName(t) if t != null else StringName(source)

	func _get_message(src_message: StringName, context: StringName) -> StringName:
		for i in originals.size():
			var original: Translation = originals[i]
			var source := String(original.get_message(src_message, context))
			if not source.is_empty():
				return _translate(source, src_message)
		return _translate("", src_message)

	func _get_plural_message(src_message: StringName, src_plural_message: StringName, n: int, context: StringName) -> StringName:
		for i in originals.size():
			var original: Translation = originals[i]
			var source := String(original.get_plural_message(src_message, src_plural_message, n, context))
			if not source.is_empty():
				return _translate(source, src_message)
		return _translate("", src_message if n == 1 else src_plural_message)

var _done := false
var _originals: Array = []
var _bridges: Array = []

func _enter_tree() -> void:
	_replace()

func _exit_tree() -> void:
	# (when the game closes, the engine ends the scripts before the translations: one of ours left there would crash it)
	for bridge in _bridges:
		TranslationServer.remove_translation(bridge)
	for original in _originals:
		TranslationServer.add_translation(original)
	_bridges.clear()
	_originals.clear()
	_done = false

func _ready() -> void:
	if _done:
		_refresh()
	else:
		_replace_later.call_deferred()

func _replace_later() -> void:
	_replace()
	if _done:
		_refresh()

func _replace() -> void:
	if _done:
		return
	var f := FileAccess.open("res://patchsmith-traduzione.json", FileAccess.READ)
	if f == null:
		return
	var data = JSON.parse_string(f.get_as_text())
	if typeof(data) != TYPE_DICTIONARY:
		return
	var language: String = data.get("language", "en")
	var originals: Array = []
	var original := TranslationServer.get_translation_object(language)
	while original != null and not (original is Bridge) and not originals.has(original):
		if not originals.is_empty() and original.locale != originals[0].locale:
			break
		originals.append(original)
		TranslationServer.remove_translation(original)
		original = TranslationServer.get_translation_object(language)
	# (with "sources" the messages of the game are the texts themselves, and their language can have no table)
	if originals.is_empty() and not data.get("sources", false):
		return
	_done = true
	var texts: Dictionary = data.get("texts", {})
	var languages: Array = [language]
	languages.append_array(data.get("additions", []))
	for l in languages:
		var bridge := Bridge.new()
		bridge.originals = originals
		bridge.texts = texts
		bridge.locale = l
		TranslationServer.add_translation(bridge)
		_bridges.append(bridge)
	_originals = originals
	TranslationServer.set_locale(TranslationServer.get_locale())

func _refresh() -> void:
	# up to 4.2 the texts of the first scene, prepared before this script starts, are not translated again on their own
	if Engine.get_version_info().get("hex", 0) < 0x040300 and is_inside_tree():
		get_tree().root.propagate_notification(NOTIFICATION_TRANSLATION_CHANGED)
'''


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
    return os.path.exists(os.path.join(folder, MANIFEST))


def _original(manifest):
    """The text of the game's override.cfg (if there was one), or None."""
    if manifest.get("original_override") is None:
        return None
    return base64.b64decode(manifest["original_override"]).decode("utf-8", "replace")


def _without_autoload(text):
    """The lines of an override.cfg, without PatchSmith's."""
    return [r for r in text.replace("\r\n", "\n").split("\n") if not r.strip().startswith(AUTOLOAD + "=")]


def _is_ours(path):
    """True if this override.cfg is the one PatchSmith wrote (also if an interrupted installation did not list it, or
    someone changed it afterwards): it loads PatchSmith's script."""
    with open(path, "rb") as f:
        return (AUTOLOAD + "=").encode() in f.read()


def _override_text(previous, autoload):
    """override.cfg with PatchSmith's autoload (added to the game's one, if there was one)."""
    line = '%s="*res://%s"' % (AUTOLOAD, autoload)
    lines = _without_autoload(previous) if previous else []
    if "[autoload]" in [r.strip() for r in lines]:
        i = [r.strip() for r in lines].index("[autoload]")
        lines.insert(i + 1, line)
    else:
        lines += (["", "[autoload]"] if lines and lines[-1].strip() else ["[autoload]"]) + [line]
    return "\n".join(lines).strip("\n") + "\n"


def _godot_language(code):
    """The code as Godot writes it: 'pt_BR'; 'es' for 'es-419' (Godot only knows regions of two letters)."""
    return "es" if code == "es-419" else code.replace("-", "_")


def install(folder, table_language, translations, dest_lang, log=print, present=(), pck=None, names=(), sources=False):
    """Writes (or updates) override.cfg, the script and the translations next to the executable, with the manifest.
    present: the languages of the game. The translated one is added to them, unless the game already has it (translated
    anyway: its own stays, ours takes the place of the original language only). pck, names: the game's package and its
    tables in the original language; sources: there are none, the messages are the texts (see source_messages)."""
    dictionary = {k: v for k, v in translations.items() if isinstance(v, str) and v and v != k}
    contents = {"language": table_language.replace("-", "_"),
                "additions": [x for x in [_godot_language(dest_lang)]
                              if x not in [_godot_language(c) for c in present]],
                "texts": dictionary}
    if sources:
        contents["sources"] = True
    if pck is None or pck.major != 3:
        return _write(folder, SCRIPT_GD, contents, len(dictionary), log, pck and pck.path)
    from . import godot3
    contents = dict(contents, sources=sources, fonts=godot3.fonts_for(dest_lang),
                    **godot3.table_contents(pck, names, dictionary))
    return _write(folder, godot3.SCRIPT_TABLES, contents, len(dictionary), log, pck.path)


def install_texts(folder, script, contents, languages, count, package=None, log=print):
    """Like install, for the games without tables (see godot_texts): its script and contents. package: the game's
    package, to notice its updates (package_changed)."""
    contents = dict(contents, languages=[_godot_language(c) for c in languages])
    return _write(folder, script, contents, count, log, package)


def missing_files(folder):
    """The files of the translation that are no longer there, or an override.cfg that no longer starts it."""
    files = (read_manifest(folder) or {}).get("file", {})
    return [n for n in files if not os.path.exists(os.path.join(folder, n))
            or n == OVERRIDE and not _is_ours(os.path.join(folder, n))]


def package_changed(folder):
    """The name of the game's package if it is no longer the one that was translated (an update), or None."""
    package = (read_manifest(folder) or {}).get("package") or {}
    try:
        same = os.path.getsize(os.path.join(folder, package["name"])) == package["size"]
    except (OSError, KeyError, TypeError):
        return None
    return None if same else package["name"]


def _write(folder, script, dictionary, count, log, package=None):
    manifest = read_manifest(folder) or {"patchsmith": True, "version": 1, "file": {}}
    override = os.path.join(folder, OVERRIDE)
    # the game's override.cfg (its own, or a new one that came with an update of the game): it is kept
    if os.path.exists(override) and not _is_ours(override):
        with open(override, "rb") as f:  # (the exact bytes: it is put back identical)
            manifest["original_override"] = base64.b64encode(f.read()).decode("ascii")
        log("  game's override.cfg: kept, adding only PatchSmith's line")
    if package:
        manifest["package"] = {"name": os.path.basename(package), "size": os.path.getsize(package)}
    contents = {
        OVERRIDE: _override_text(_original(manifest), SCRIPT).encode("utf-8"),
        SCRIPT: script.encode("utf-8"),
        # (the letters outside ASCII as codes, for Godot 3: on Windows it would lose those beyond the first 65536)
        DICTIONARY: json.dumps(dictionary, ensure_ascii="fonts" in dictionary, indent=0, sort_keys=True).encode(),
    }
    manifest["date"] = datetime.datetime.now().isoformat(timespec="seconds")
    write_atomic(os.path.join(folder, MANIFEST), json.dumps(dict(manifest, in_progress=True), indent=2).encode())
    for name, data in contents.items():
        write_atomic(os.path.join(folder, name), data)
        manifest["file"][name] = hashlib.sha256(data).hexdigest()
    write_atomic(os.path.join(folder, MANIFEST), json.dumps(manifest, indent=2).encode())
    log("  Translation for Godot next to the executable: %d texts (override.cfg, %s, %s)" % (
        count, SCRIPT, DICTIONARY))
    return count


def uninstall(folder, log=print):
    """Removes PatchSmith's files (those changed by hand stay) and puts back the game's override.cfg."""
    manifest = read_manifest(folder)
    if manifest is None:
        return False
    fingerprints, original = manifest.get("file", {}), manifest.get("original_override")
    for name in (OVERRIDE, SCRIPT, DICTIONARY):  # (first the line that loads the script, then the script)
        p = os.path.join(folder, name)
        if name == SCRIPT and original is not None:
            write_atomic(os.path.join(folder, OVERRIDE), base64.b64decode(original))
            log("  game's override.cfg restored as it was")
        if not os.path.exists(p):
            continue
        ours = name != OVERRIDE or _is_ours(p)
        # (an installation that stopped halfway: the manifest does not list all the files yet)
        if _sha256(p) == fingerprints.get(name) or ours and manifest.get("in_progress"):
            if name == OVERRIDE and original is not None:
                continue  # (the game's own takes its place)
            with writable(p):
                os.remove(p)
        elif name == OVERRIDE and not ours:  # the game's own: a new one that came with an update of the game
            original = None
            log("  ! %s has been changed after the translation: I'm leaving it as is" % name)
        elif name == OVERRIDE and original is None:  # changed by hand: only PatchSmith's line goes away
            with open(p, encoding="utf-8", errors="surrogateescape", newline="") as f:
                text = "\n".join(_without_autoload(f.read()))
            write_atomic(p, text.encode("utf-8", "surrogateescape"))
            log("  ! %s has been changed after the translation: I'm only removing PatchSmith's line" % name)
        elif name != OVERRIDE:
            log("  ! %s has been changed after the translation: I'm leaving it as is" % name)
    for name in (SEEN, MANIFEST):
        if os.path.exists(os.path.join(folder, name)):
            os.remove(os.path.join(folder, name))
    log("  Translation for Godot removed from the game folder")
    return True
