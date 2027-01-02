"""Unreal adapter (.pak archives of Unreal 4 and 5): translates the .locres localization files.

1. reads (read only) the game's .pak files and finds the .locres files of the original language,
   for example DDS/Content/Localization/Game/en/Game.locres (the language comes from the .locmeta file);
2. translates the lines (translation memory + Google), protecting {x} placeholders, <Style>...</> tags and separators;
3. writes a NEW patch pak (Content/Paks/zz_Patchsmith_<language>_999_P.pak) with the translated .locres files at the
   same path: Unreal loads it with a higher priority and shows the translation ("_P" = patch,
   "_999" = high patch number, so it wins even over the official patches "_1_P", "_2_P"...).
The original paks are never modified: to go back, removing the added pak is enough.

Current limits: pak version 3-12 (UE 4.x and 5) with an unencrypted index and uncompressed, zlib or Oodle files
(read by PatchSmith itself, see oodle.py); the patch pak has the format of the game's pak;
the language that was replaced (usually English, see culture_to_replace) must be selected in the game. In UE5 games
with IoStore (.utoc/.ucas) the .locres files stay in the .pak, so they are translated in the same way; from Unreal
5.6 the game refuses a pak without its container, and an empty one is written with it (see container_formats). A game
without .locres files is translated too, if Unreal can look up the texts of its assets: see unreal_texts.
"""
import contextlib
import datetime
import glob
import hashlib
import json
import mmap
import os
import re
import struct
import unicodedata
import zlib

from . import __version__, language, legacy, detection, oodle
from .adapter_webjson import TMP_SUFFIX, write_atomic
from .system import game_open

MAGIC_PAK = 0x5A6F12E1
MAGIC_LOCRES = bytes.fromhex("0e147475674a03fc4a15909dc3377f1b")
MAGIC_LOCMETA = bytes.fromhex("4fee4ca1684855836c4c46bd70da507c")
MANIFEST = "patchsmith-unreal.json"
PAK_PREFIX = "zz_Patchsmith_"


def game_root(pak_path):
    """The game's folder from the path of one of its paks (<game>/<project>/Content/Paks/...)."""
    folder = os.path.dirname(os.path.abspath(pak_path))
    for _ in range(6):
        if os.path.basename(folder).lower() == "content":
            return os.path.dirname(os.path.dirname(folder))
        folder = os.path.dirname(folder)
    return os.path.dirname(os.path.abspath(pak_path))


def pak_name(target_lang):
    return "%s%s_999_P.pak" % (PAK_PREFIX, target_lang)


class UnrealError(Exception):
    def __init__(self, message="", code=None):
        super().__init__(message)
        self.code = code  # outcome for the interface (see outcome.py), e.g. GAME_OPEN


# --- FString ------------------------------------------------------------------------------------

def _read_fstring(data, pos):
    n = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    if n == 0:
        return "", pos
    if n > 0:
        return data[pos:pos + n - 1].decode("latin-1"), pos + n
    n = -n
    return data[pos:pos + 2 * n - 2].decode("utf-16-le", "surrogatepass"), pos + 2 * n


def _write_fstring(s):
    if not s:
        return struct.pack("<i", 0)
    if all(ord(c) < 128 for c in s):
        return struct.pack("<i", len(s) + 1) + s.encode("ascii") + b"\x00"
    encoded = s.encode("utf-16-le", "surrogatepass")
    return struct.pack("<i", -(len(encoded) // 2 + 1)) + encoded + b"\x00\x00"


def _read_name(data, pos, version):
    """The name of a file in the directory index of a pak: from version 12 in UTF-8, without a terminator."""
    if version < 12:
        return _read_fstring(data, pos)
    n = struct.unpack_from("<i", data, pos)[0]
    if not 0 <= n <= len(data) - pos - 4:
        raise UnrealError("inconsistent index")
    return data[pos + 4:pos + 4 + n].decode("utf-8"), pos + 4 + n


def _write_name(name, version):
    if version < 12:
        return _write_fstring(name)
    encoded = name.encode("utf-8")
    return struct.pack("<i", len(encoded)) + encoded


# --- .pak archives ------------------------------------------------------------------------------

def full_name(mount, name):
    """The full name of a file in the pak: the mount point without the leading '../', plus the name. UnrealPak uses
    as mount point the folder shared by all the files of the pak: '../../../' for the main paks (the names are
    already complete, 'Proj/Content/...'), a deeper folder for small paks (Remnant: '../../../Remnant/
    Content/', with the names 'Localization/Game/en/Game.locres')."""
    m = (mount or "").replace("\\", "/")
    while m.startswith("../"):
        m = m[3:]
    m = m.lstrip("/")
    if m and not m.endswith("/"):
        m += "/"
    return m + name.lstrip("/")


class PakEntry:
    def __init__(self, name, offset, size, orig_size, method, blocks, flags, block_size, sha1, header_length):
        self.name, self.offset, self.size, self.orig_size = name, offset, size, orig_size
        self.method, self.blocks, self.flags, self.block_size, self.sha1 = method, blocks, flags, block_size, sha1
        self.header_length = header_length  # the entry written in front of the file's data (sha1: None if unknown)


def _read_entry(data, pos, width=4):
    """An FPakEntry as written in the index of versions 3-9 (and in front of each file's data), without the name."""
    start = pos
    offset, dim, dim_orig = struct.unpack_from("<qqq", data, pos)
    pos += 24
    method = struct.unpack_from("<I" if width == 4 else "<B", data, pos)[0]
    pos += width
    sha1 = data[pos:pos + 20]
    pos += 20
    blocks = []
    if method:
        nb = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        for _ in range(nb):
            blocks.append(struct.unpack_from("<qq", data, pos))
            pos += 16
    flags = data[pos]
    block_size = struct.unpack_from("<I", data, pos + 1)[0]
    pos += 5
    return PakEntry(None, offset, dim, dim_orig, method, blocks, flags, block_size, sha1, pos - start), pos


def _decode_entry(data, pos):
    """An entry of the 'encoded' list of versions 10-11 (UE 4.26+ and UE5): a 32-bit field (block size, number of
    blocks, encryption, compression method, which values fit in 32 bits) followed by offset and sizes. The hash is
    not there: it stays in the entry in front of the data."""
    value = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    if value & 0x3F == 0x3F:
        block_size = struct.unpack_from("<I", data, pos)[0]
        pos += 4
    else:
        block_size = (value & 0x3F) << 11
    method = (value >> 23) & 0x3F

    def number(fits_32):
        nonlocal pos
        n = struct.unpack_from("<I" if fits_32 else "<Q", data, pos)[0]
        pos += 4 if fits_32 else 8
        return n

    offset = number(value & (1 << 31))
    orig_size = number(value & (1 << 30))
    size = number(value & (1 << 29)) if method else orig_size
    encrypted = bool(value & (1 << 22))
    count = (value >> 6) & 0xFFFF
    # the entry in front of the data: offset, sizes, method, hash, flags, block size (+ the blocks if compressed)
    header_length = 53 + (4 + 16 * count if method else 0)
    blocks, start = [], header_length  # positions relative to the entry, as from version 5
    if count == 1 and not encrypted:
        blocks = [(start, start + size)]
    else:
        for _ in range(count):
            length = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            blocks.append((start, start + length))
            start += (length + 15) // 16 * 16 if encrypted else length
    return PakEntry(None, offset, size, orig_size, method, blocks, int(encrypted), block_size, None,
                    header_length), pos


class Pak:
    """Reader of Unreal paks version 3-9 ('legacy' index, UE4) and 10-12 (encoded entries and directory index,
    UE 4.26+ and UE5). Version 12 is like 11, with the names of the files (not those of the folders) in UTF-8 and
    without a terminator in the directory index."""

    def __init__(self, path):
        self.path = path
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            f.seek(max(0, size - 1024))
            tail = f.read()
        i = tail.rfind(struct.pack("<I", MAGIC_PAK))
        if i < 0:
            raise UnrealError("%s is not a valid Unreal pak" % os.path.basename(path))
        self.version, self.index_offset, self.index_size = struct.unpack_from("<Iqq", tail, i + 4)
        if not 3 <= self.version <= 12:
            raise UnrealError("Pak version %d: Not yet supported (versions 3-12, Unreal 4 and 5, are supported)"
                              % self.version)
        self.index_encrypted = self.version >= 4 and tail[i - 1] != 0
        self.key_guid = tail[i - 17:i - 1] if self.version >= 7 else b"\x00" * 16
        if self.index_encrypted:
            raise UnrealError("The PAK index is encrypted (requires the game's AES key): Not supported")
        rest = tail[i + 4 + 4 + 8 + 8 + 20:]
        self.frozen = rest[0] if self.version == 9 else None  # (only version 9 has it)
        names = rest[1:] if self.version == 9 else rest
        self.compression_slots = len(names) // 32 if self.version >= 8 else 0
        self.methods = [names[k * 32:(k + 1) * 32].split(b"\x00")[0].decode("ascii", "replace")
                       for k in range(self.compression_slots)]
        with open(path, "rb") as f:
            f.seek(self.index_offset)
            idx = f.read(self.index_size)
            if self.version >= 10:
                try:
                    self.mount, self.entries = self._read_index_v10(f, idx)
                except (struct.error, UnicodeDecodeError, IndexError) as e:
                    raise UnrealError("Pak index unreadable (%s)" % e) from e
                self.method_width = 4
            else:
                for width in ((4, 1) if self.version == 8 else (4,)):  # 4.22 used 1 byte for the method
                    try:
                        self.mount, self.entries = self._read_index(idx, width)
                        self.method_width = width
                        break
                    except (struct.error, UnrealError, UnicodeDecodeError):
                        continue
                else:
                    raise UnrealError("Pak index unreadable")
        self.prefix = full_name(self.mount, "")

    def _read_index(self, idx, width):
        mount, pos = _read_fstring(idx, 0)
        n = struct.unpack_from("<i", idx, pos)[0]
        pos += 4
        entries = {}
        for _ in range(n):
            name, pos = _read_fstring(idx, pos)
            entries[name], pos = _read_entry(idx, pos, width)
            entries[name].name = name
        if pos != len(idx):
            raise UnrealError("inconsistent index")
        return mount, entries

    def _read_index_v10(self, f, idx):
        """Index of versions 10-12: mount point, number of files, the optional path hash index and the full directory
        index (elsewhere in the file), the encoded entries and the entries that could not be encoded. The names
        come from the directory index ({folder: {file: where its entry is}})."""
        mount, pos = _read_fstring(idx, 0)
        count = struct.unpack_from("<i", idx, pos)[0]
        pos += 4 + 8  # (+ seed of the path hash index)
        if struct.unpack_from("<i", idx, pos)[0]:  # path hash index: offset, size, hash (not needed)
            pos += 8 + 8 + 20
        pos += 4
        if not struct.unpack_from("<i", idx, pos)[0]:
            raise UnrealError("the pak has no directory index (only file name hashes): not supported")
        directory_at, directory_size = struct.unpack_from("<qq", idx, pos + 4)
        pos += 4 + 16 + 20
        size = struct.unpack_from("<i", idx, pos)[0]
        encoded = idx[pos + 4:pos + 4 + size]
        pos += 4 + size
        listed = []
        not_encoded = struct.unpack_from("<i", idx, pos)[0]
        pos += 4
        for _ in range(not_encoded):
            entry, pos = _read_entry(idx, pos)
            listed.append(entry)
        f.seek(directory_at)
        directories = f.read(directory_size)
        entries, p = {}, 4
        for _ in range(struct.unpack_from("<i", directories, 0)[0]):
            folder, p = _read_fstring(directories, p)
            n = struct.unpack_from("<i", directories, p)[0]
            p += 4
            for _ in range(n):
                file, p = _read_name(directories, p, self.version)
                where = struct.unpack_from("<i", directories, p)[0]
                p += 4
                entry = _decode_entry(encoded, where)[0] if where >= 0 else listed[-where - 1]
                name = (folder if folder != "/" else "").lstrip("/") + file
                entry.name = name
                entries[name] = entry
        if len(entries) != count:
            raise UnrealError("inconsistent index (%d files listed, %d expected)" % (len(entries), count))
        return mount, entries

    def method_name(self, entry):
        if not entry.method:
            return None
        if self.version >= 8:
            return self.methods[entry.method - 1] if entry.method - 1 < len(self.methods) else "?"
        return {1: "Zlib", 2: "Gzip"}.get(entry.method, "Custom")

    def read_file(self, name, file=None):
        """The data of a file in the pak, from its name in the pak or its full name (see full_name). file: the pak
        already open (when reading many files)."""
        entry = self.entries.get(name)
        if entry is None and self.prefix and name.startswith(self.prefix):
            entry = self.entries.get(name[len(self.prefix):])
        if entry is None:
            raise KeyError(name)
        if entry.flags & 1:
            raise UnrealError("%s is encrypted: not supported" % name)
        with contextlib.nullcontext(file) if file else open(self.path, "rb") as f:
            if not entry.method:
                f.seek(entry.offset + entry.header_length)
                data = f.read(entry.size)
            else:
                method = self.method_name(entry).lower()
                if method not in ("oodle", "zlib"):
                    raise UnrealError("%s is compressed with %s: not supported" % (name, self.method_name(entry)))
                base = entry.offset if self.version >= 5 else 0  # relative blocks from version 5

                def blocks():  # each block gives a full block of data, the last one what is left
                    left = entry.orig_size
                    for start, end in entry.blocks:
                        f.seek(base + start)
                        size = min(entry.block_size or left, left)
                        yield f.read(end - start), size
                        left -= size
                try:
                    data = b"".join(oodle.unpack(blocks()) if method == "oodle" else
                                    [zlib.decompress(block) for block, _ in blocks()])
                except oodle.OodleError as e:
                    raise UnrealError("%s: %s" % (name, e)) from e
        if not entry.method and entry.sha1 is not None and hashlib.sha1(data).digest() != entry.sha1:
            raise UnrealError("%s: hash different from the one in the index" % name)
        return data


def _serialize_entry(version, offset, data, method_width=4):
    """FPakEntry of an uncompressed file (version 3-9)."""
    parts = struct.pack("<qqq", offset, len(data), len(data))
    parts += struct.pack("<B", 0) if method_width == 1 else struct.pack("<i", 0)
    parts += hashlib.sha1(data).digest()
    parts += struct.pack("<BI", 0, 0)  # flags (not encrypted), block size
    return parts


def _index_v10(mount, entries, index_offset, version=11):
    """(primary index, directory index) of versions 10-12 for uncompressed files: the encoded entries (offset and size
    in 32 bits) and the full directory index right after the primary one, without the path hash index (Unreal uses
    the directory index when a pak has only that)."""
    encoded, folders = bytearray(), {}
    for name, offset, data in entries:
        folder, _, file = name.rpartition("/")
        folders.setdefault(folder + "/" if folder else "/", []).append((file, len(encoded)))
        encoded += struct.pack("<III", (1 << 31) | (1 << 30) | (1 << 29), offset, len(data))
    directories = struct.pack("<i", len(folders))
    for folder, files in folders.items():
        directories += _write_fstring(folder) + struct.pack("<i", len(files))
        for file, where in files:
            directories += _write_name(file, version) + struct.pack("<i", where)
    head = _write_fstring(mount) + struct.pack("<iQi", len(entries), 0, 0)  # files, hash seed, no path hash index
    tail = struct.pack("<i", len(encoded)) + bytes(encoded) + struct.pack("<i", 0)  # no entries left not encoded
    primary_size = len(head) + 4 + 16 + 20 + len(tail)
    primary = head + struct.pack("<iqq", 1, index_offset + primary_size, len(directories)) + \
        hashlib.sha1(directories).digest() + tail
    return primary, directories


def write_pak(path, model, file, mount=None):
    """Writes an uncompressed pak with the same format as the 'model' pak. file: [(name, data)]. mount: the mount
    point (usually the model's; '../../../' with full names)."""
    v, width = model.version, getattr(model, "method_width", 4)
    mount = model.mount if mount is None else mount
    body = bytearray()
    entries = []
    for name, data in file:
        offset = len(body)
        body += _serialize_entry(v, 0, data, width)  # the header in front of the data has offset 0 (like UnrealPak)
        body += data
        entries.append((name, offset, data))
    if v >= 10:
        idx, after = _index_v10(mount, entries, len(body), v)
    else:
        idx, after = _write_fstring(mount) + struct.pack("<i", len(entries)), b""
        for name, offset, data in entries:
            idx += _write_fstring(name) + _serialize_entry(v, offset, data, width)
    tail = b""
    if v >= 7:
        tail += b"\x00" * 16  # no encryption key
    if v >= 4:
        tail += b"\x00"  # index not encrypted
    tail += struct.pack("<IIqq", MAGIC_PAK, v, len(body), len(idx)) + hashlib.sha1(idx).digest()
    if v == 9:
        tail += b"\x00"  # index not frozen (only version 9 has this byte)
    if v >= 8:
        tail += b"\x00" * 32 * model.compression_slots
    with open(path, "wb") as f:
        f.write(bytes(body) + idx + after + tail)


# --- .locres / .locmeta -------------------------------------------------------------------------

def read_locres(data):
    """Structure of a .locres (versions 1-3). The translated strings are at the end of the file. "hashes": for each of
    the "keys", the hash of its source text (see unreal_texts.source_hash)."""
    if data[:16] != MAGIC_LOCRES:
        raise UnrealError("'Legacy' .locres format (no header): not yet supported")
    version = data[16]
    if not 1 <= version <= 3:
        raise UnrealError(".locres version %d not supported" % version)
    pos = 17
    strings_offset = struct.unpack_from("<q", data, pos)[0]
    pos += 8
    if version >= 2:
        pos += 4  # number of entries
    nns = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    keys, hashes = [], []
    for _ in range(nns):
        if version >= 2:
            pos += 4
        ns, pos = _read_fstring(data, pos)
        nk = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        for _ in range(nk):
            if version >= 2:
                pos += 4
            key, pos = _read_fstring(data, pos)
            source_hash, idx = struct.unpack_from("<Ii", data, pos)
            pos += 8
            keys.append((ns, key, idx))
            hashes.append(source_hash)
    if pos != strings_offset:
        raise UnrealError(".locres inconsistent (key section)")
    n = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    strings = []
    for _ in range(n):
        s, pos = _read_fstring(data, pos)
        ref = None
        if version >= 2:
            ref = struct.unpack_from("<i", data, pos)[0]
            pos += 4
        strings.append((s, ref))
    if pos != len(data):
        raise UnrealError(".locres inconsistent (strings)")
    if any(not 0 <= i < n for _, _, i in keys):
        raise UnrealError(".locres inconsistent (string indices)")
    return {"version": version, "head": data[:strings_offset], "keys": keys, "hashes": hashes, "strings": strings}


def write_locres(info, new_lines):
    """Same .locres with the strings replaced (everything else identical byte for byte)."""
    output = bytearray(info["head"]) + struct.pack("<i", len(new_lines))
    for s, (_, ref) in zip(new_lines, info["strings"]):
        output += _write_fstring(unicodedata.normalize("NFC", s))  # accents the way Unreal expects them
        if info["version"] >= 2:
            output += struct.pack("<i", ref)
    return bytes(output)


def native_culture(locmeta_data):
    """Original language written in the .locmeta (e.g. 'en')."""
    try:
        culture, _ = _read_fstring(locmeta_data, 17 if locmeta_data[:16] == MAGIC_LOCMETA else 0)
        return culture or None
    except (struct.error, UnicodeDecodeError):
        return None


# --- game analysis ------------------------------------------------------------------------------

def priority(path):
    """The order in which an archive of the game (.pak or .utoc) counts, the last one wins. Unreal gives the patches
    ("..._P") 100 more for their number: 1 without a number, N + 1 for "..._N_P", so that _10_P comes after _2_P
    (FPakPlatformFile, "ChunkVersionNumber"); archives with the same number are in alphabetical order."""
    name = os.path.basename(path).lower()
    patch = re.search(r"(?:_([0-9]+))?_p\.\w+$", name)
    return 1 + int(patch.group(1) or 0) if patch else 0, name


def _paks(folder):
    """Paks of the projects (not those of Engine/Programs), ours excluded, those with a lower priority first."""
    found = []
    for root, dirs, files in os.walk(folder):
        rel = os.path.relpath(root, folder).replace(os.sep, "/")
        if "Engine" in rel.split("/"):
            dirs[:] = []
            continue
        for f in files:
            if f.lower().endswith(".pak") and not f.startswith(PAK_PREFIX):
                found.append(os.path.join(root, f))
    return sorted(found, key=priority)


MISSING_CONTAINER_WORDS = "utoc not found"  # an error of the programs made with Unreal 5.6 or later
MAX_PROGRAM = 1 << 30  # a bigger program is not read


def refuses_lone_pak(folder):
    """The projects of the game that may refuse an added pak: their paks have their IoStore container (.utoc), and the
    program is of an Unreal (5.6 or later) that has an error for a pak without one. It only reads the game's program,
    in an instant: the version written in the paks does not say it. (The setting pak.AllowMissingUToc of these
    versions is off if the game does not say otherwise, so finding its name in the program changes nothing.)"""
    root = glob.escape(os.path.abspath(folder))
    projects = {os.path.dirname(os.path.dirname(os.path.dirname(path))) for depth in ("", "*", os.path.join("*", "*"))
                for path in glob.glob(os.path.join(root, depth, "Content", "Paks", "*.utoc"))
                if os.path.exists(path[:-5] + ".pak") and not os.path.basename(path).startswith(PAK_PREFIX)}
    return [project for project in sorted(projects) if _refuses_missing_container(project)]


def may_ignore_pak(folder):
    """True if the game may refuse an added pak and PatchSmith cannot write the container that goes with it."""
    return any(container_formats(project) is None for project in refuses_lone_pak(folder))


def container_formats(project):
    """How to write a container for this project (see unreal_iostore.empty), None if it is not known. It looks at the
    smallest container of the game's: they are all made by the same Unreal."""
    from . import unreal_iostore
    paths = [p for p in glob.glob(os.path.join(glob.escape(project), "Content", "Paks", "*.utoc"))
             if os.path.exists(p[:-5] + ".pak") and not os.path.basename(p).startswith(PAK_PREFIX)]
    for path in sorted(paths, key=os.path.getsize)[:1]:
        try:
            with unreal_iostore.Container(path) as container:
                return unreal_iostore.formats(container)
        except (unreal_iostore.IoStoreError, OSError, struct.error):
            pass
    return None


def _refuses_missing_container(project):
    programs = [p for pattern in ("Binaries/Win64/*.exe", "Binaries/WinGDK/*.exe")
                for p in glob.glob(os.path.join(glob.escape(project), *pattern.split("/")))]
    try:
        program = max(programs, key=os.path.getsize, default=None)
        if program is None or os.path.getsize(program) > MAX_PROGRAM:
            return False
        with open(program, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return data.find(MISSING_CONTAINER_WORDS.encode("utf-16-le")) >= 0
    except (OSError, ValueError):  # (an empty file cannot be mapped)
        return False


def present_cultures(folder):
    """Languages the game is localized in ({'en', 'fr', 'es-419'...}), from the .locres files in the paks (read
    only)."""
    cultures = set()
    for path in _paks(folder):
        try:
            pak = Pak(path)
        except (UnrealError, OSError, struct.error):
            continue
        for name in pak.entries:
            full = full_name(pak.mount, name)
            m = re.match(r"^(.*/Localization/([^/]+))/([^/]+)/\2\.locres$", full)
            if m and not full.startswith("Engine/"):
                cultures.add(m.group(3))
    return cultures


# the regions to be preferred when a language has only regional versions, before the one with the language's own name
# (fr-FR, de-DE, it-IT...) and the others
_FIRST_REGIONS = {"en": ("us", "gb"), "ja": ("jp",), "ko": ("kr",), "zh": ("hans", "cn", "hant", "tw"), "uk": ("ua",),
                  "cs": ("cz",), "da": ("dk",), "sv": ("se",), "nb": ("no",), "el": ("gr",), "ar": ("sa",),
                  "pt": ("pt", "br")}


def same_language_culture(native, cultures):
    """The culture to translate among those of the game: the native one or, if it is not there (the .locmeta says "en"
    and the game only has en-US and en-GB), its language without a region or the best region. None if there is none."""
    native = native.lower()
    base = native.split("-")[0]
    regions = _FIRST_REGIONS.get(base, (base,))

    def rank(culture):
        c = culture.lower()
        region = c[len(base) + 1:]
        return c != native, c != base, regions.index(region) if region in regions else len(regions), c

    return min((c for c in cultures if language.same_language(c, native)), key=rank, default=None)


def _localizations(folder, skipped=None):
    """({folder of a target: {culture: (pak, full name, target, culture)}}, {folder of a target: its native culture})
    of the game's .locres files (highest-priority version) and .locmeta files. skipped: see find_locres."""
    read_items = []
    for path in _paks(folder):
        try:
            pak = Pak(path)
        except (UnrealError, OSError, struct.error, ValueError) as e:
            if skipped is not None:
                skipped.append("%s: %s" % (os.path.basename(path), e))
            continue
        read_items.append((pak, [full_name(pak.mount, name) for name in pak.entries]))
    native_lang = {}  # the original language of each target, from its .locmeta (even in another pak)
    for pak, names in read_items:
        for name in names:
            m = re.match(r"^(.*/Localization/([^/]+))/\2\.locmeta$", name)
            if m and not name.startswith("Engine/"):
                try:
                    native_lang[m.group(1)] = native_culture(pak.read_file(name))
                except (UnrealError, OSError, struct.error, ValueError) as e:
                    if skipped is not None:
                        skipped.append("%s (%s): %s" % (os.path.basename(pak.path), name, e))
    present = {}  # {folder of the target: {culture: (pak, name, target, culture)}}; later paks overwrite (priority)
    for pak, names in read_items:
        for name in names:
            m = re.match(r"^(.*/Localization/([^/]+))/([^/]+)/\2\.locres$", name)
            if m and not name.startswith("Engine/"):
                present.setdefault(m.group(1), {})[m.group(3)] = (pak, name, m.group(2), m.group(3))
    return present, native_lang


COMPLETE = 0.9  # part of the native texts that the English ones must have to take their place


def culture_to_replace(folder, origin="auto", target_lang=None):
    """The language whose .locres files give way to the translation, if it is not simply the native one of a game in
    English (None: see find_locres). origin: the language chosen by the player ("From"), which counts if the game has
    it. Otherwise, in a game whose native language is another one: English, if it has (almost) all of the native texts,
    or else the native language. English is the language in which Unreal starts the game when it does not have the one
    of the PC ("No localization for 'it' exists, so 'en' will be used": this is why there is something to translate),
    and the one from which the translators work best."""
    present, native_lang = _localizations(folder)
    if origin and origin != language.AUTO:
        if any(same_language_culture(origin, cultures) for cultures in present.values()):
            natives = {native_lang.get(root) or "en" for root in present}
            return None if all(language.same_language(n, "en") and language.same_language(n, origin)
                               for n in natives) else origin
    foreign = {root: native_lang[root] for root in present
               if not language.same_language(native_lang.get(root) or "en", "en")}
    if not foreign:
        return None
    try:
        texts = {(root, culture): _locres_texts(cultures[culture]) for root, cultures in present.items()
                 for culture in (same_language_culture(native_lang.get(root) or "en", cultures),
                                 same_language_culture("en", cultures)) if culture}
    except (UnrealError, OSError, struct.error, ValueError):  # (whoever reads them next says why)
        return next(iter(foreign.values()))
    totals = {}  # {native language: its texts}: the language of the game is that of most of its texts
    for root in present:
        native = native_lang.get(root) or "en"
        culture = same_language_culture(native, present[root])
        totals[native] = totals.get(native, 0) + len(texts.get((root, culture), ()))
    main = max(sorted(foreign.values()), key=totals.get)
    if any(n > totals[main] for native, n in totals.items() if language.same_language(native, "en")):
        return None
    if target_lang and any(language.same_language(x, target_lang) for x in (main, "en")):
        return main  # (into English although the game has it, "Translate anyway": not from its own English)
    all_items = found = same = 0
    for root, native in foreign.items():
        original = texts.get((root, same_language_culture(native, present[root])), {})
        english = texts.get((root, same_language_culture("en", present[root])), {})
        all_items += len(original)
        found += len(original.keys() & english.keys())
        same += sum(1 for k in original.keys() & english.keys() if original[k] == english[k])
    has_english = any(same_language_culture("en", present[root]) for root in foreign)
    return "en" if has_english and found >= COMPLETE * all_items and 2 * same <= found else main


def _locres_texts(source):
    """{(namespace, key): text} of a .locres (see find_locres), without those that have no letters."""
    info = read_locres(source[0].read_file(source[1]))
    texts = {(namespace, key): info["strings"][i][0] for namespace, key, i in info["keys"]}
    return {k: s for k, s in texts.items() if any(c.isalpha() for c in s)}


def find_locres(folder, skipped=None, regions=None, wanted=None):
    """[(pak, full name, target, culture)] of the .locres files of the original language (highest-priority
    version), with full names also from paks with a deeper mount point (see full_name: Pak.read_file accepts them).
    A pak that cannot be read (newer format, encrypted, corrupted) is skipped, without stopping the others: 'skipped'
    (a list) receives 'name: reason'. The original language is 'wanted' (see culture_to_replace) or, without it or in a
    folder that does not have it, the native culture. If the paks do not have that culture, the .locres are those of a
    region of the same language (see same_language_culture) or, lacking that too, of English; 'regions' (a dictionary)
    then receives {full name: [(pak, full name) of the other regions]}: which one the game loads depends on the
    player."""
    present, native_lang = _localizations(folder, skipped)
    sources = []
    for target_root, cultures in present.items():
        native = native_lang.get(target_root) or "en"
        if wanted and same_language_culture(wanted, cultures):
            native = wanted
        culture = same_language_culture(native, cultures) or same_language_culture("en", cultures)
        if culture is None:
            continue
        sources.append(cultures[culture])
        if native not in cultures and regions is not None:
            regions[cultures[culture][1]] = [x[:2] for c, x in sorted(cultures.items())
                                             if c != culture and language.same_language(c, culture)]
    return sources


FEW_TEXTS = 500  # with fewer texts in the .locres files, the assets are looked at too


def find_sources(folder, log=print, skipped=None, regions=None, wanted=None, left_in=None):
    """find_locres, plus the texts of the assets in the same form (see unreal_texts) if the game has no .locres files,
    or if they hold so little that most of the texts must be elsewhere (files left there from an old version, or empty
    ones: Bloodstained, Palworld). left_in (a list) receives where the texts that cannot be translated are, if the ones
    found are few: "plain" (kept in a way that Unreal does not translate), "files" (in archives that cannot be read)."""
    skipped = [] if skipped is None else skipped
    sources = find_locres(folder, skipped, regions, wanted)
    texts = {s for pak, name, _, _ in sources for s, _ in read_locres(pak.read_file(name))["strings"]
             if any(c.isalpha() for c in s)}
    if len(texts) >= FEW_TEXTS:
        return sources
    from . import unreal_texts
    why = ""
    try:
        sources = unreal_texts.sources(folder, sources, len(texts), log, skipped)
    except UnrealError as e:
        if not texts:
            raise
        why = str(e)
    unread = why and why not in unreal_texts.REASONS  # the assets are compressed with Oodle: it says what is missing
    if unread:
        log("  ! " + why)
    if left_in is not None:
        if (skipped or unread) and len(texts) + sum(getattr(pak, "count", 0) for pak, _, _, _ in sources) < FEW_TEXTS:
            left_in.append("files")
        elif why in (unreal_texts.REASON_PLAIN, unreal_texts.REASON_NO_PATH):
            left_in.append("plain")
        elif not why and unreal_texts.mostly_plain(sources):
            left_in.append("plain")
    return sources


def current_sources(folder, manifest):
    """The "sources" of the manifest as they are now in the game: if they are different, it has been updated. For the
    texts taken from the assets it only looks at the game's archives, without reading the assets again."""
    regions = {}
    found = find_locres(folder, regions=regions, wanted=manifest.get("culture"))
    if "cultures" not in manifest:  # (made up to version 0.4.0, which only looked for the native culture itself)
        found = [x for x in found if x[1] not in regions]
    current = {n: hashlib.sha1(pak.read_file(n)).hexdigest() for pak, n, _, _ in found}
    if manifest.get("assets"):  # (the empty .locres that were not used do not count: the fingerprint is enough)
        from . import unreal_texts
        now = unreal_texts.fingerprint(folder)
        current = {n: h for n, h in current.items() if n in manifest.get("sources", {})}
        current.update((n, now) for n in manifest["assets"])
    return current


def analyze(folder):
    paks = _paks(folder)
    info = {"paks": paks, "versions": [], "iostore": False, "signed": False, "problems": []}
    for p in paks:
        if os.path.exists(p[:-4] + ".utoc"):
            info["iostore"] = True
        if os.path.exists(p[:-4] + ".sig"):
            info["signed"] = True
        try:
            info["versions"].append(Pak(p).version)
        except UnrealError as e:
            info["problems"].append("%s: %s" % (os.path.basename(p), e))
    if info["signed"]:
        info["problems"].append("the game's paks are signed (.sig): an added pak would be rejected")
    return info


# --- manifest -----------------------------------------------------------------------------------

def read_manifest(folder):
    try:
        with open(os.path.join(folder, MANIFEST), encoding="utf-8") as f:
            m = legacy.load(f)
    except (OSError, ValueError):
        return None
    def ours(entries):
        return isinstance(entries, dict) and all(
            isinstance(r, str) and r.endswith((".pak", ".utoc", ".ucas")) and ".." not in r.split("/")
            and not os.path.isabs(r) and ":" not in r and os.path.basename(r).startswith(PAK_PREFIX) and isinstance(h, str)
            for r, h in entries.items())
    valid = (isinstance(m, dict) and m.get("patchsmith") is True and ours(m.get("file"))
              and ours(m.get("prior", {})) and set(m.get("prior", {})) <= set(m["file"]))
    return m if valid else None


def manifest_present(folder):
    return os.path.exists(os.path.join(folder, MANIFEST))


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# --- installation -------------------------------------------------------------------------------

def _checks(folder):
    if game_open(folder):
        raise UnrealError("The game is open: close it and try again.", "GAME_OPEN")
    if analyze(folder)["signed"]:
        raise UnrealError("The game's paks are signed (.sig files): the game would reject an added pak.",
                           "NOT_SUPPORTED")
    outcome = detection.detect(folder)
    names = [r["name"] for r in outcome["results"] if r["section"] == "AntiCheat"]
    if names:
        raise UnrealError("This game has an anti-cheat system (%s): I won't add modified paks (risk of a ban)."
                           % ", ".join(names), "ANTICHEAT")


def texts_to_translate(folder, log=print, wanted=None):
    """(sources, unique texts to translate, original language). wanted: see find_locres."""
    sources = find_sources(folder, log, wanted=wanted)
    if not sources:
        raise UnrealError("I haven't found any localization files (.locres) within the game's PAK files.",
                          "NOT_SUPPORTED")
    texts, cultures = {}, {}
    for pak, name, target, culture in sources:
        info = read_locres(pak.read_file(name))
        log("  %s (%s): %d phrases" % (name, culture, len(info["strings"])))
        cultures[culture] = cultures.get(culture, 0) + len(info["strings"])
        for s, _ in info["strings"]:
            if any(c.isalpha() for c in s):
                texts.setdefault(s, None)
    return sources, list(texts), max(sorted(cultures), key=cultures.get)


# typographic punctuation that Google may introduce: if the game does not already use it, its font
# may not have it (little boxes would appear), so it becomes ASCII
SUBSTITUTES = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2026": "...",
             "\u00ab": '"', "\u00bb": '"', "\u00a0": " "}
# languages with a non-Latin script: their texts say nothing about the accented letters of Latin fonts
_NON_LATIN_LANGS = {"ja", "zh", "ko", "ru", "uk", "be", "bg", "mk", "sr", "kk", "ky", "mn", "el", "ar", "he", "fa",
                    "ur", "th", "hi", "bn", "ta", "te", "ka", "hy", "km", "lo", "my"}
_LATIN_1 = {chr(c) for c in range(0xA0, 0x100)}
_LATIN_1_LANGS = {"it", "es", "pt", "de", "en", "nl", "sv", "da", "no", "fi", "id"}  # (no other letter of their own)


def own_letter(c, dest_lang):
    """True if the character can be one that the texts of the language are made of, and Latin-1 does not have it. What
    the other languages of a game use says nothing about these letters (and for those that a font lacks the engine has
    fonts of its own); it does for the symbols (\u2605, \u2192)."""
    lang = dest_lang.split("-")[0].lower()
    if lang in _NON_LATIN_LANGS:
        return unicodedata.category(c)[0] != "S"
    return bool(lang) and lang not in _LATIN_1_LANGS and c.isalpha() and (c < "\u0250" or "\u1e00" <= c < "\u1f00")


class _WithOwnLetters(set):
    """The characters of the set, and the letters of the language (see own_letter)."""
    dest_lang = ""

    def __contains__(self, c):
        return super().__contains__(c) or own_letter(c, self.dest_lang)


def culture_chars(folder, excluded_cultures=()):
    """(characters of the texts of the game's other languages written in Latin script, [those languages]) from the
    .locres files in the paks (read only): a letter the game uses in its official translations, its fonts can draw."""
    chars, cultures = set(), set()
    for path in _paks(folder):
        try:
            pak = Pak(path)
        except (UnrealError, OSError, struct.error, ValueError):
            continue
        for name in pak.entries:
            full = full_name(pak.mount, name)
            m = re.match(r"^(.*/Localization/([^/]+))/([^/]+)/\2\.locres$", full)
            if not m or full.startswith("Engine/"):
                continue
            culture = m.group(3)
            if culture.split("-")[0].lower() in _NON_LATIN_LANGS or \
                    any(language.same_language(culture, c) for c in excluded_cultures):  # (also its other regions)
                continue
            try:
                info = read_locres(pak.read_file(name))
            except (UnrealError, OSError, struct.error, ValueError, UnicodeDecodeError):
                continue
            cultures.add(culture)
            for s, _ in info["strings"]:
                chars.update(s)
    return chars, sorted(cultures)


def allowed_chars(folder, present, native=(), dest_lang=""):
    """The characters that can be written in the translated .locres files, or None if unknown (no limit): ASCII,
    those of the original texts ('present'), those of the official translations in Latin-script languages and the
    letters of the language of the translation (see own_letter).
    Unreal's fonts are .ttf/.otf files: if the official translations use accented Latin-1 letters
    (\u00e9, \u00fc, \u00f1...), the font has the whole block (including \u00ec and \u00f2, which French or Spanish do
    not use). Without official translations in Latin-script languages, or if they use no accented letter, there is no
    clue: no limit."""
    other_ones, cultures = culture_chars(folder, native)
    if not cultures or not any(c.isalpha() and not c.isascii() for c in other_ones):
        return None
    from .characters import ASCII
    allowed = _WithOwnLetters(set(ASCII) | set(present) | other_ones)
    allowed.dest_lang = dest_lang
    if any(c in _LATIN_1 and c.isalpha() for c in other_ones):
        allowed |= _LATIN_1
    return allowed


def _adapt(translation, present, allowed=None, target_lang="it"):
    """Translation ready for the .locres, or None if it must be rejected (U+0000 and U+FFFF truncate the text; a
    character the game's fonts cannot draw and that cannot be replaced: see allowed_chars)."""
    if "\x00" in translation or "\uffff" in translation:
        return None
    ready_text = "".join(SUBSTITUTES[c] if c in SUBSTITUTES and c not in present else c for c in translation)
    if allowed is not None:
        from .characters import adapt_chars
        ready_text = adapt_chars(ready_text, allowed, target_lang)
    return ready_text


def _same_keys(keys, pak, name):
    """True if another region of the same language has the same texts: the translation can take its place too."""
    try:
        other = read_locres(pak.read_file(name))
    except (UnrealError, OSError, struct.error, ValueError):
        return False
    return {k[:2] for k in keys} == {k[:2] for k in other["keys"]}


def install(folder, a, profile_name, memory, log=print, refused=None, wanted=None):
    """Writes the patch pak with the translated .locres files using the translations in 'memory' {original:
    translated}. Returns the number of translated lines inserted. Characters the game's fonts probably lack are
    adapted (see allowed_chars: è -> e'); a translation that cannot be adapted stays in the original and goes into
    'refused' (if given), {original: chars}, for problemi.json. wanted: see find_locres."""
    folder = os.path.abspath(folder)
    _checks(folder)
    regions = {}
    sources = find_sources(folder, log, regions=regions, wanted=wanted)
    if not sources:
        raise UnrealError("I haven't found any localization files (.locres) within the game's PAK files.",
                          "NOT_SUPPORTED")
    manifest = read_manifest(folder) if manifest_present(folder) else None
    if manifest_present(folder) and manifest is None:
        raise UnrealError("The file %s is invalid: I'm not using it. Please check the folder manually." % MANIFEST)

    read_items = [(pak, name, pak.read_file(name)) for pak, name, _, _ in sources]
    read_items = [(pak, name, original, read_locres(original)) for pak, name, original in read_items]
    present = {c for _, _, _, info in read_items for s, _ in info["strings"] for c in s}
    allowed = allowed_chars(folder, present, {culture for _, _, _, culture in sources}, a)
    by_pak, translated_count, total, adapted, rejected = {}, 0, 0, 0, {}
    for pak, name, original, info in read_items:
        new_lines = []
        for s, _ in info["strings"]:
            raw_translation = memory.get(s)
            t = _adapt(raw_translation, present, allowed, a) if raw_translation else None
            if raw_translation and t is None and allowed is not None and _adapt(raw_translation, present) is not None:
                from .characters import Filter, undrawable
                rejected[s] = undrawable(raw_translation, Filter(allowed, added=s), a)
            elif t and _adapt(raw_translation, present) != t:
                adapted += 1
            new_lines.append(t if t else s)
            translated_count += bool(t) and t != s
            total += 1
        new = write_locres(info, new_lines)
        checks = read_locres(new)  # it must read back with the same structure
        if checks["keys"] != info["keys"] or checks["head"] != info["head"]:
            raise UnrealError("Check of the translated .locres failed for %s: not writing anything" % name)
        file = by_pak.setdefault(os.path.dirname(pak.path), (pak, []))[1]
        file.append((name, new, original))
        own_keys = getattr(pak, "own_keys", None) or info["keys"]  # (without the texts of the assets)
        added = [(n, new) for p, n in regions.get(name, ()) if _same_keys(own_keys, p, n)]
        file += [(n, d, None) for n, d in added + list(getattr(pak, "extra", {}).items())]
    if adapted:
        log("  %d phrases adapted to the game's font characters (letters that its languages don't use, e.g., \"è\")"
            % adapted)
    if rejected:
        log("  ! %d translations have characters the game's fonts probably lack and stay untranslated, e.g. %r (I'll "
            "redo the ones written by PatchSmith without those characters)" % (
                len(rejected), next(iter(rejected))[:60]))
        if refused is not None:
            refused.update(rejected)

    # the languages that give way to the translation, first the one of most texts: the one to select in the game
    weights = {}
    for _, name, _, info in read_items:
        culture = name.rsplit("/", 2)[1]
        weights[culture] = weights.get(culture, 0) + len(info["strings"])
    cultures = sorted({n.rsplit("/", 2)[1] for _, f in by_pak.values() for n, _, _ in f if n.endswith(".locres")},
                      key=lambda c: (-weights.get(c, 0), c))

    # 1) each new pak is written alongside with a temporary name (Unreal only loads .pak files) and verified
    ready, old_files = {}, (manifest or {}).get("file", {})
    refusing = {os.path.normcase(project): container_formats(project) for project in refuses_lone_pak(folder)}
    temporary = []

    def new_file(paks_folder, name):
        dest_lang = os.path.join(paks_folder, name)
        rel = os.path.relpath(dest_lang, folder).replace(os.sep, "/")
        if os.path.exists(dest_lang) and rel not in old_files:
            raise UnrealError("There's already %s, which wasn't created by PatchSmith: I won't overwrite it." % rel)
        temporary.append(dest_lang + TMP_SUFFIX)
        return rel, dest_lang, temporary[-1]
    try:
        for paks_folder, (model, file) in by_pak.items():
            inside = os.path.normcase(os.path.abspath(paks_folder))  # (also in a subfolder of Paks, such as ~mods)
            kinds = next((k for project, k in refusing.items() if inside.startswith(os.path.join(project, ""))), None)
            if kinds:  # (the container before the pak: alone, the game does not look at it)
                from . import unreal_iostore
                stem = pak_name(a)[:-4]
                for ending, content in zip((".utoc", ".ucas"), unreal_iostore.empty(stem, kinds)):
                    rel, dest_lang, temp_file = new_file(paks_folder, stem + ending)
                    with open(temp_file, "wb") as f:
                        f.write(content)
                    ready[rel] = (temp_file, dest_lang, _sha256(temp_file))
            rel, dest_lang, temp_file = new_file(paks_folder, pak_name(a))
            # full names with the root mount point: this also works for the .locres files of a pak mounted in a
            # deeper folder (for the main paks it is the same mount point, '../../../')
            write_pak(temp_file, model, [(n, d) for n, d, _ in file], mount="../../../")
            was_read = Pak(temp_file)  # verification: the written pak must read back with the same files
            if any(was_read.read_file(n) != d for n, d, _ in file) or set(was_read.entries) != {n for n, _, _ in file}:
                raise UnrealError("Verification of the written pak failed: not installing anything")
            ready[rel] = (temp_file, dest_lang, _sha256(temp_file))
    except BaseException:
        for temp_file in temporary:
            if os.path.exists(temp_file):
                os.remove(temp_file)
        raise

    # 2) manifest written BEFORE putting the paks in place: if things stop halfway, restore
    #    recognizes both the new pak and the one that was there before ("prior" field)
    def write_manifest(file, prior):
        write_atomic(os.path.join(folder, MANIFEST), json.dumps({
            "version": 1, "patchsmith": True, "patchsmith_version": __version__, "language": a,
            "profile": profile_name,
            "date": datetime.datetime.now().isoformat(timespec="seconds"),
            "file": file, "prior": prior,
            "sources": {name: getattr(pak, "fingerprint", None) or hashlib.sha1(original).hexdigest()
                        for pak, name, original, _ in read_items},
            "cultures": cultures, "culture": wanted,
            "assets": [name for pak, name, _, _ in read_items if hasattr(pak, "extra")],
        }, ensure_ascii=False, indent=2).encode("utf-8"))

    new_files = {rel: fingerprint for rel, (_, _, fingerprint) in ready.items()}
    write_manifest(dict(old_files, **new_files), {rel: h for rel, h in old_files.items() if rel in new_files})
    for temp_file, dest_lang, _ in ready.values():
        os.replace(temp_file, dest_lang)
    # 3) paks of a previous language (e.g. switching from it to es): remove them
    for rel, fingerprint in old_files.items():
        p = os.path.join(folder, *rel.split("/"))
        if rel not in new_files and os.path.exists(p) and _sha256(p) == fingerprint:
            os.remove(p)
    write_manifest(new_files, {})
    log("  Translation pak written: %s (%d of %d sentences translated)"
        % (", ".join(n for n in new_files if n.endswith(".pak")), translated_count, total))
    return translated_count


def uninstall(folder, log=print):
    folder = os.path.abspath(folder)
    if not manifest_present(folder):
        return False
    manifest = read_manifest(folder)
    if manifest is None:
        raise UnrealError("The file %s is invalid: for your safety, I won't delete anything." % MANIFEST)
    if game_open(folder):
        raise UnrealError("The game is open: close it and try again.", "GAME_OPEN")
    for rel, fingerprint in manifest["file"].items():
        p = os.path.join(folder, *rel.split("/"))
        if os.path.exists(p + TMP_SUFFIX):
            os.remove(p + TMP_SUFFIX)
        if os.path.exists(p):
            if _sha256(p) in (fingerprint, manifest.get("prior", {}).get(rel)):
                os.remove(p)
                log("  Removed %s" % rel)
            else:
                log("  ! %s has been modified by others: I'm leaving it as is" % rel)
    if os.path.exists(os.path.join(folder, MANIFEST + TMP_SUFFIX)):
        os.remove(os.path.join(folder, MANIFEST + TMP_SUFFIX))
    os.remove(os.path.join(folder, MANIFEST))
    log("  Translation removed: the game is using its original files again.")
    return True


def state(folder, log=print):
    info = analyze(folder)
    log("  Game paks: %d (versions %s)%s" % (len(info["paks"]), sorted(set(info["versions"])),
                                                ", IoStore present" if info["iostore"] else ""))
    for p in info["problems"]:
        log("  ! " + p)
    manifest = read_manifest(folder)
    if not manifest:
        log("  Translation not installed.")
        return False
    for rel, fingerprint in manifest["file"].items():
        p = os.path.join(folder, *rel.split("/"))
        ok = os.path.exists(p) and _sha256(p) == fingerprint
        log("  %s %s (language %s, %s)" % ("OK " if ok else "NO ", rel, manifest.get("language"), manifest.get("date")))
    try:
        if current_sources(folder, manifest) != manifest.get("sources"):
            log("  ! The game has been updated: press 'Analyze and translate' to translate the new texts too (the ones "
                "already translated are kept).")
    except UnrealError as e:
        log("  ! " + str(e))
    return True
