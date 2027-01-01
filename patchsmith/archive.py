"""Web games packed in one archive: Electron's app.asar, NW.js's package.nw (a zip) and the zip after an NW.js program.

The rest of PatchSmith sees files. The texts of the archive are extracted into a temporary folder (Workspace), where
they have the path "resources/app.asar!/data/Map001.json": the same path of the game profile. There they are read and
written like the loose files of any web game, and at the end the changed ones go into the archive, once.

How the archive is written, so that nothing else in it changes and a large backup is not needed:
- the archive keeps all its bytes where they are. The changed files are added after the end, and only the index is
  written again: in a zip at the end too (the last index is the one that counts), in an asar at the beginning, where
  it is. If the index of an asar grows, the few files it would cover are copied after the end as well. Electron takes
  the place of each file from the index, so the order does not matter and the bytes no longer used are ignored: it
  holds for every version, because the format never had another rule;
- the backup is therefore the beginning of the archive (the old index) and its length: "Restore originals" writes the
  beginning back and cuts what was added, and the archive is the original again, byte for byte (its fingerprint is
  checked). A zip only needs to be cut;
- the new archive is written next to the old one, read back, and only then takes its place.

What is not opened: an archive with an index that does not add up (damaged, or made unreadable on purpose), one whose
content is checked by the program (Electron's "EmbeddedAsarIntegrityValidation", NW.js's verified_contents.json), a
program with a digital signature, encrypted files. They are protections: PatchSmith says so and changes nothing.
"""
import errno
import hashlib
import io
import json
import mmap
import os
import re
import shutil
import struct
import tempfile
import weakref
import zlib

from . import __version__, interruption
from .adapter_webjson import TMP_SUFFIX, replace, writable, write_atomic

_INSIDE = re.compile(r"(.+?\.(?:asar|nw|exe))!/(.+)$", re.I)
# the files PatchSmith may read (fonts included, to know their letters): the others stay in the archive
EXTENSIONS = (".json", ".js", ".mjs", ".cjs", ".html", ".htm", ".css", ".csv", ".tsv", ".ks", ".tjs", ".txt", ".ttf",
              ".otf", ".woff", ".woff2")
MAX_FILE = 64 * 1024 * 1024
MARGIN = 64 * 1024 * 1024  # free space left on the disk after writing
FUSES = b"dL7pKGdnNz796PbbjQWNKmHXBZaB9tsX"  # then the version of the list and how many switches, one byte each
INTEGRITY_FUSE = 4  # EmbeddedAsarIntegrityValidation
_BLOCK = 1 << 20

REASON_UNREADABLE = ("The game's files are packed in one archive (%s) that cannot be read: it is damaged, or it was "
                     "made unreadable on purpose. PatchSmith leaves it as it is.")
REASON_CHECKED = ("The game's files are packed in one archive (%s), and the game checks that nobody has changed it. It "
                  "is a protection chosen by the developer: PatchSmith does not remove it.")
REASON_SIGNED = ("The game's files are inside its program (%s), which has a digital signature: changing them would "
                 "break it. PatchSmith leaves it as it is.")
REASON_ENCRYPTED = ("The game's files are packed in one archive (%s) and are encrypted: PatchSmith does not remove the "
                    "protection chosen by the developer.")


class ArchiveError(ValueError):
    """The archive cannot be used. reason: the sentence for the user, with %s where the name of the file goes."""
    def __init__(self, reason, detail=""):
        super().__init__(detail or reason)
        self.reason = reason


# --- paths -----------------------------------------------------------------------------------------------------------

def split(rel):
    """("resources/app.asar", "data/Map001.json") for the path of a file inside an archive, otherwise None."""
    m = _INSIDE.match(rel or "")
    return m.groups() if m else None


def outer(rel):
    """The file of the game's folder where that path is: the archive, or the path itself for a loose file."""
    inside = split(rel)
    return inside[0] if inside else rel


def containers(profile):
    """The archives with the files of a game profile (normally none, or one)."""
    return sorted({split(e["path"])[0] for e in profile.get("file", ()) if split(e.get("path"))})


def _under(folder, rel):
    return os.path.join(folder, *rel.split("/"))


def exists(folder, rel):
    """True if the file of a game profile is still there, loose or inside its archive."""
    inside = split(rel)
    if not inside:
        return os.path.exists(_under(folder, rel))
    path = _under(folder, inside[0])
    try:
        key = path, _signature(path)
        if key not in _names:
            _names.clear()
            _names[key] = set(Archive(path).files)
        return inside[1] in _names[key]
    except (OSError, ValueError):
        return False


# --- protections -----------------------------------------------------------------------------------------------------

def fuses(folder):
    """The switches ("fuses") of the Electron program in the folder, one byte each (0x31: on), b"" if it has none."""
    try:
        for name in sorted(os.listdir(folder)):
            if name.lower().endswith(".exe"):
                with open(os.path.join(folder, name), "rb") as f, mmap.mmap(f.fileno(), 0,
                                                                            access=mmap.ACCESS_READ) as data:
                    p = data.find(FUSES)
                    if p >= 0:
                        p += len(FUSES)
                        return data[p + 2:p + 2 + (data[p + 1:p + 2] or b"\0")[0]]
    except (OSError, ValueError):  # (ValueError: empty file)
        pass
    return b""


def signed(path):
    """True if the program has a digital signature (the certificate table of the PE file). When in doubt, True."""
    try:
        with open(path, "rb") as f:
            start = f.read(64)
            f.seek(struct.unpack_from("<I", start, 60)[0])
            pe = f.read(24 + 240)
        if start[:2] != b"MZ" or pe[:4] != b"PE\0\0":
            return True
        directories = 24 + {0x10b: 96, 0x20b: 112}[struct.unpack_from("<H", pe, 24)[0]]
        return struct.unpack_from("<I", pe, directories - 4)[0] > 4 and any(pe[directories + 32:directories + 40])
    except (OSError, struct.error, KeyError):
        return True


def refusal(folder, container):
    """Why the packed game cannot be translated (a sentence for the user), or None if it can."""
    path, name = _under(folder, container), container.split("/")[-1]
    try:
        archive = Archive(path)
    except ArchiveError as e:
        return e.reason % name
    except (OSError, ValueError):
        return REASON_UNREADABLE % name
    if archive.kind == "asar":
        switches = fuses(os.path.dirname(os.path.dirname(path)))
        return REASON_CHECKED % name if switches[INTEGRITY_FUSE:INTEGRITY_FUSE + 1] == b"1" else None
    if any(n.split("/")[-1].lower() == "verified_contents.json" for n in archive.files):
        return REASON_CHECKED % name
    return REASON_SIGNED % name if name.lower().endswith(".exe") and signed(path) else None


# --- the archive as it was -------------------------------------------------------------------------------------------

def _info(path):
    """What PatchSmith wrote about the archive (see write), None if it never changed it."""
    from . import project
    info = project.read_info(path)
    return info if info and isinstance(info.get("archive"), dict) else None


def _backup(path):
    from . import project
    return path + project.BACKUP_SUFFIX


def _hash_from(f, start, size):
    h = hashlib.sha256()
    f.seek(start)
    while size > 0:
        block = f.read(min(_BLOCK, size))
        if not block:
            break
        h.update(block)
        size -= len(block)
    return h.hexdigest()


def state(path, info):
    """"original" (never changed, or already restored), "ours" (the one PatchSmith wrote) or "other" (an update of the
    game, or another program, replaced it). Of an archive changed by PatchSmith only the added part is read."""
    if not info:
        return "original"
    try:
        with open(_backup(path), "rb") as f:
            head = f.read()
    except OSError:
        return "other"
    size, original = os.path.getsize(path), info["archive"]["size"]
    with open(path, "rb") as f:
        if size == original:  # (the whole file: an update can have the same size, and a zip has no beginning)
            return "original" if f.read(len(head)) == head and \
                _hash_from(f, 0, size) == info["original_hash"] else "other"
        # the beginning is not looked at: it may already be the original one, if a restore was interrupted
        return "ours" if any(w["size"] == size and w["added"] == _hash_from(f, original, size - original)
                             for w in info["archive"]["written"]) else "other"


class _Original(io.RawIOBase):
    """The original archive, read from the changed one: its beginning is in the backup, what was added is not seen."""
    def __init__(self, path, head=b"", size=None):
        super().__init__()
        self._file, self._head = open(path, "rb"), head
        self._size = os.path.getsize(path) if size is None else size
        self._at = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self._at

    def seek(self, offset, whence=0):
        self._at = max(0, offset + (0, self._at, self._size)[whence])
        return self._at

    def readinto(self, buffer):
        n = min(len(buffer), max(0, self._size - self._at))
        if n <= 0:
            return 0
        if self._at < len(self._head):
            data = self._head[self._at:self._at + n]
        else:
            self._file.seek(self._at)
            data = self._file.read(n)
        buffer[:len(data)] = data
        self._at += len(data)
        return len(data)

    def close(self):
        self._file.close()
        super().close()


class Archive:
    """The original content of an archive, also when PatchSmith has already changed it. files: {name: entry}."""
    def __init__(self, path, as_it_is=False):
        self.path = path
        self.info = None if as_it_is else _info(path)
        self.state = state(path, self.info)
        head = b""
        if self.state == "ours":
            with open(_backup(path), "rb") as f:
                head = f.read()
        self.size = self.info["archive"]["size"] if self.state == "ours" else os.path.getsize(path)
        self._head = head
        with self.open() as f:
            self.kind = "asar" if path.lower().endswith((".asar", ".asar" + TMP_SUFFIX)) else "zip"
            try:
                self.files = self._read_asar(f) if self.kind == "asar" else self._read_zip(f)
            except ArchiveError:
                raise
            except (ValueError, KeyError, TypeError, AttributeError, struct.error, RecursionError) as e:
                raise ArchiveError(REASON_UNREADABLE, "%s: %s" % (os.path.basename(path), e)) from e

    def open(self):
        return io.BufferedReader(_Original(self.path, self._head, self.size), _BLOCK)

    # asar: four numbers of 4 bytes (4, length of what follows, the same - 4, length of the index), the index in JSON,
    # then the files one after the other. Their position ("offset") is counted from the end of the index.

    def _read_asar(self, f):
        four, length, payload, letters = struct.unpack("<4I", f.read(16))
        self.base = 8 + length
        if four != 4 or payload + 4 != length or letters + 8 > length or self.base > self.size:
            raise ArchiveError(REASON_UNREADABLE, "not an asar archive")
        self._index = f.read(letters).decode("utf-8")
        return self._nodes(json.loads(self._index))

    def _nodes(self, tree):
        found, folders = {}, [("", tree)]
        while folders:
            prefix, folder = folders.pop()
            for name, node in folder["files"].items():
                if "files" in node:
                    folders.append((prefix + name + "/", node))
                elif "link" in node:
                    continue
                else:
                    size, offset = node["size"], 0 if node.get("unpacked") else int(node["offset"])
                    # (sizes that go beyond the end: a way to make the archive unreadable to other programs)
                    if not isinstance(size, int) or size < 0 or offset < 0 or (
                            size and not node.get("unpacked") and self.base + offset + size > self.size):
                        raise ArchiveError(REASON_UNREADABLE, "%s: impossible position" % (prefix + name))
                    found[prefix + name] = node
        return found

    # zip: the index is at the end ("central directory"). In a program with the zip after it, the positions are
    # counted from the beginning of the zip (self.base).

    def _read_zip(self, f):
        tail = min(self.size, 22 + 0xffff)
        f.seek(self.size - tail)
        end = f.read(tail)
        p = end.rfind(b"PK\5\6")
        if p < 0 or len(end) < p + 22:
            raise ArchiveError(REASON_UNREADABLE, "not a zip archive")
        disk, _, _, count, length, offset, comment = struct.unpack("<4H2IH", end[p + 4:p + 22])
        self._comment = end[p + 22:p + 22 + comment]
        at = self.size - tail + p - length
        self.base = at - offset
        if disk or self.base < 0 or at < 0 or 0xffff == count or 0xffffffff in (length, offset):
            raise ArchiveError(REASON_UNREADABLE, "zip archive in several pieces or larger than 4 GB")
        f.seek(at)
        index = f.read(length)
        found, p = {}, 0
        for _ in range(count):
            if index[p:p + 4] != b"PK\1\2":
                raise ArchiveError(REASON_UNREADABLE, "the zip index is damaged")
            fields = struct.unpack("<6H3I5H2I", index[p + 4:p + 46])
            end = p + 46 + sum(fields[9:12])
            raw, name = index[p:end], index[p + 46:p + 46 + fields[9]]
            name = name.decode("utf-8" if fields[2] & 0x800 else "cp437")
            if fields[2] & 1:
                raise ArchiveError(REASON_ENCRYPTED, "%s: encrypted" % name)
            if fields[8] == 0xffffffff or self.base + fields[15] + 30 + fields[7] > at:
                raise ArchiveError(REASON_UNREADABLE, "%s: impossible position" % name)
            found[name] = {"raw": raw, "method": fields[3], "crc": fields[6], "packed": fields[7], "size": fields[8],
                           "offset": fields[15]}
            p = end
        self._index = {n: e["raw"] for n, e in found.items()}
        return {n: e for n, e in found.items() if not n.endswith("/")}

    def loose(self, name):
        """The file next to the archive (app.asar.unpacked) where Electron looks for it, or None."""
        return _under(self.path + ".unpacked", name) if self.kind == "asar" and \
            self.files.get(name, {}).get("unpacked") else None

    def read(self, name, f=None):
        """The original bytes of a file."""
        entry = self.files[name]
        beside = self.loose(name)
        if beside:
            from .adapter_rpgmaker import original_path
            with open(original_path(beside), "rb") as g:
                return g.read()
        if f is None:
            with self.open() as f:
                return self.read(name, f)
        if self.kind == "asar":
            f.seek(self.base + int(entry.get("offset", 0)))
            data = f.read(entry["size"])
        else:
            f.seek(self.base + entry["offset"])
            local = f.read(30)
            if local[:4] != b"PK\3\4":
                raise ArchiveError(REASON_UNREADABLE, "%s: impossible position" % name)
            f.seek(sum(struct.unpack("<2H", local[26:30])), 1)
            data = f.read(entry["packed"])
            if entry["method"] == 8:
                try:
                    data = zlib.decompressobj(-15).decompress(data, entry["size"] + 1)
                except zlib.error as e:
                    raise ArchiveError(REASON_UNREADABLE, "%s: %s" % (name, e)) from e
            elif entry["method"]:
                raise ArchiveError(REASON_UNREADABLE, "%s: unknown compression" % name)
            if zlib.crc32(data) != entry["crc"]:
                raise ArchiveError(REASON_UNREADABLE, "%s: damaged" % name)
        if len(data) != entry["size"]:
            raise ArchiveError(REASON_UNREADABLE, "%s: damaged" % name)
        return data

    # --- writing

    def _plan(self, changes):
        """(new beginning, pieces to add after the end: bytes, or (position, length) of the original)."""
        return (self._plan_asar if self.kind == "asar" else self._plan_zip)(changes)

    def _plan_asar(self, changes):
        tree = json.loads(self._index)
        nodes = self._nodes(tree)
        hashes = next((n["integrity"].get("blockSize") for n in nodes.values()
                       if isinstance(n.get("integrity"), dict)), None)
        for name, data in changes.items():
            node = nodes.get(name)
            if node is None:  # a new file: in its folder, which exists
                folder = tree
                for part in name.split("/")[:-1]:
                    folder = folder["files"][part]
                node = nodes[name] = folder["files"][name.split("/")[-1]] = {}
            node["size"] = len(data)
            if isinstance(node.get("integrity"), dict) or (hashes and "offset" not in node and
                                                           not node.get("unpacked")):
                node["integrity"] = _integrity(data, (node.get("integrity") or {}).get("blockSize") or hashes)
        places = {n: self.base + int(e["offset"]) for n, e in self.files.items() if "offset" in e}
        base = self.base
        while True:  # the longer the index, the more files it covers, and their new positions are in the index
            pieces, at = [], self.size
            for name, node in nodes.items():
                if node.get("unpacked"):
                    continue
                if name in changes:
                    piece = changes[name]
                elif node["size"] and places[name] < base:
                    piece = (places[name], node["size"])
                else:
                    node["offset"] = str(max(0, places[name] - base))
                    continue
                pieces.append(piece)
                node["offset"] = str(at - base)
                at += node["size"]
            index = json.dumps(tree, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if 16 + len(index) <= base:
                break
            base = (16 + len(index) + 64 + 3) // 4 * 4
        index += b" " * (base - 16 - len(index))  # spaces after the JSON text are ignored
        return struct.pack("<4I", 4, base - 8, base - 12, base - 16) + index, pieces

    def _plan_zip(self, changes):
        pieces, at, records = [], self.size, {}
        for name, data in changes.items():
            entry = self.files.get(name)
            raw = entry["raw"] if entry else None
            encoded = raw[46:46 + struct.unpack_from("<H", raw, 28)[0]] if raw else name.encode("utf-8")
            flags = struct.unpack_from("<H", raw, 8)[0] & 0x800 if raw else 0 if name.isascii() else 0x800
            method = entry["method"] if entry else 8
            packed = data
            if method:
                z = zlib.compressobj(9, zlib.DEFLATED, -15)
                packed = z.compress(data) + z.flush()
            times = raw[12:16] if raw else b"\0\0\x21\0"  # (the first day of 1980)
            common = struct.pack("<3H", 20, flags, method) + times + struct.pack(
                "<3I2H", zlib.crc32(data), len(packed), len(data), len(encoded), 0)
            pieces += [b"PK\3\4" + common + encoded, packed]
            records[name] = b"PK\1\2" + (raw[4:6] if raw else b"\x14\0") + common + (
                b"\0" * 4 + raw[36:42] if raw else b"\0" * 10) + struct.pack("<I", at - self.base) + encoded
            at += 30 + len(encoded) + len(packed)
        every = {n: records.pop(n, None) or raw for n, raw in self._index.items()}
        every.update(records)
        index = b"".join(every.values())
        end = struct.pack("<4s4H2IH", b"PK\5\6", 0, 0, len(every), len(every), len(index), at - self.base,
                          len(self._comment)) + self._comment
        if len(every) >= 0xffff or at + len(index) >= 0xffffffff:
            raise ArchiveError(REASON_UNREADABLE, "the zip archive would become larger than 4 GB")
        return b"", pieces + [index, end]

    def write(self, changes, log=print):
        """Puts the changed files ({name: bytes}, new ones too) into the archive. True if it was written, False if it
        already had exactly those. The original bytes always come from the original archive, so writing again replaces
        what was written before. RuntimeError if there is no room on the disk, OSError if the file is in use."""
        from . import project
        beside = {n: d for n, d in changes.items() if self.loose(n)}
        head, pieces = self._plan(changes)
        if beside:  # (they stay out of the archive: only their size in the index changes)
            for name, data in beside.items():
                self._write_loose(self.loose(name), data)
        added = hashlib.sha256()
        with self.open() as f:
            for piece in pieces:
                if isinstance(piece, bytes):
                    added.update(piece)
                else:
                    for block in _blocks(f, *piece):
                        added.update(block)
        extra = sum(len(p) if isinstance(p, bytes) else p[1] for p in pieces)
        size, added = self.size + extra, added.hexdigest()
        last = self.info["archive"]["written"][-1] if self.state == "ours" else None
        if last and (last["size"], last["added"], last["head"]) == (size, added, _sha(head)):
            with open(self.path, "rb") as f:
                if f.read(len(head)) == head:
                    return False
        free = shutil.disk_usage(os.path.dirname(os.path.abspath(self.path))).free
        if free < size + MARGIN:
            raise RuntimeError("There isn't enough free space on the game's disk to write %s: %d MB are needed and %d "
                               "MB are free. I haven't touched the game; the translations are saved." % (
                                   os.path.basename(self.path), (size + MARGIN) // 1024 ** 2, free // 1024 ** 2))
        if self.state == "other":
            log("  ! %s has changed (game update?): it's the new original" % os.path.basename(self.path))
        temp_file = self.path + TMP_SUFFIX
        try:
            original, whole = self._write_copy(temp_file, head, pieces)
            self._verify(temp_file, whole, changes)
            self._replace(project, temp_file, head, original, whole,
                          {"size": size, "added": added, "head": _sha(head)})
        finally:
            if os.path.exists(temp_file):
                os.remove(temp_file)
        return True

    def _write_copy(self, temp_file, head, pieces):
        """Writes the new archive; returns the fingerprints of the original and of the new one."""
        original, whole = hashlib.sha256(), hashlib.sha256()
        with self.open() as f, open(temp_file, "wb") as g:
            original.update(f.read(len(head)))
            whole.update(head)
            g.write(head)
            for block in _blocks(f, len(head), self.size - len(head)):
                original.update(block)
                whole.update(block)
                g.write(block)
            for piece in pieces:
                for block in (piece,) if isinstance(piece, bytes) else _blocks(f, *piece):
                    whole.update(block)
                    g.write(block)
            g.flush()
            os.fsync(g.fileno())
        original = original.hexdigest()
        if self.info and self.state != "other" and original != self.info["original_hash"]:
            raise RuntimeError("The backup of %s doesn't match the recorded original: stopping." % self.path)
        return original, whole.hexdigest()

    def _verify(self, temp_file, whole, changes):
        """The archive just written, read back from the disk: the same bytes, the same files, the new contents."""
        with open(temp_file, "rb") as f:
            same = _hash_from(f, 0, os.path.getsize(temp_file)) == whole
        new = Archive(temp_file, as_it_is=True)
        same = same and set(new.files) == set(self.files) | set(changes)
        with new.open() as f, self.open() as g:
            for name in new.files if same else ():
                if new.files[name].get("unpacked"):
                    continue
                if name in changes:
                    same = new.read(name, f) == changes[name]
                elif self.kind == "asar":
                    a, b = new.files[name], self.files[name]
                    here, before = new.base + int(a["offset"]), self.base + int(b["offset"])
                    same = a["size"] == b["size"] and a.get("integrity") == b.get("integrity") and (
                        here == before or not a["size"] or new.read(name, f) == self.read(name, g))
                else:
                    same = new.files[name]["raw"] == self.files[name]["raw"]
                if not same:
                    break
        if not same:
            raise RuntimeError("%s, read back after writing it, is not what it should be: I haven't touched the game."
                               % os.path.basename(self.path))

    def _replace(self, project, temp_file, head, original, whole, written):
        """The backup and what was written are recorded before the new archive takes the place of the old one."""
        backup, before = _backup(self.path), None
        if self.info and self.state != "other":
            info = self.info
            with open(backup, "rb") as f:
                before = f.read()
        else:
            info = {"original_hash": original, "written_hashes": [], "created": [], "prior": [],
                    "archive": {"size": self.size, "written": []}}
        first = before is None
        if first or len(before) < len(head):  # (the longer beginning is still the original one)
            with self.open() as f:
                write_atomic(backup, f.read(len(head)))
        info["written_hashes"] = ([h for h in info["written_hashes"] if h != whole] + [whole])[-10:]
        info["archive"]["written"] = ([w for w in info["archive"]["written"] if w != written] + [written])[-10:]
        info["patchsmith_version"] = __version__
        project.save_info(self.path, info)
        try:
            replace(temp_file, self.path)
        except OSError:
            if first and self.state == "original":  # in use: as if nothing had happened
                project._remove_info(self.path)
                os.remove(backup)
            raise

    @staticmethod
    def _write_loose(path, data):
        from . import project
        info = project.read_info(path) if os.path.exists(path + project.BACKUP_SUFFIX) else None
        if info is None or project._hash_file(path) not in info["written_hashes"] + [info["original_hash"]]:
            info = project.create_backup(path)
        info["written_hashes"] = ([h for h in info["written_hashes"] if h != _sha(data)] + [_sha(data)])[-10:]
        project.save_info(path, info)
        write_atomic(path, data)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _blocks(f, start, size):
    f.seek(start)
    while size > 0:
        interruption.check()
        block = f.read(min(_BLOCK, size))
        if not block:
            raise OSError("the archive has become shorter while it was being read")
        size -= len(block)
        yield block


def _integrity(data, block):
    """The fingerprints Electron keeps for each file: of the whole file and of its blocks."""
    return {"algorithm": "SHA256", "hash": _sha(data), "blockSize": block,
            "blocks": [_sha(data[i:i + block]) for i in range(0, max(1, len(data)), block)]}


def restore(path, info, log):
    """"Restore originals" for an archive (see project.restore_file). No free space is needed: the beginning is written
    back, then what was added is cut. If it is interrupted in the middle it can be repeated."""
    from . import project
    name, backup = os.path.basename(path), _backup(path)
    if not os.path.exists(path):
        log("  %s: The game has removed the file, I'm just deleting the backup" % name)
    elif not os.path.exists(backup) and project._hash_file(path) == info["original_hash"]:
        log("  %s: already original" % name)  # (a restore stopped after removing the backup)
    elif not os.path.exists(backup):
        log("  ! %s: its backup is missing, leaving it as it is (check it by hand)" % name)
        return False
    else:
        now = state(path, info)
        if now == "ours":
            with open(backup, "rb") as f:
                head = f.read()
            with writable(path), open(path, "r+b") as f:
                f.write(head)
                f.flush()
                os.fsync(f.fileno())
                f.truncate(info["archive"]["size"])
                f.flush()
                os.fsync(f.fileno())
            if project._hash_file(path) != info["original_hash"]:
                log("  ! %s: restore not verified, the backup stays in place" % name)
                return False
            log("  %s: Restored (identical to the original)" % name)
        else:
            log("  %s: already original" % name if now == "original" else
                "  %s: Updated by the game (not modified by PatchSmith)" % name)
    if os.path.exists(backup):
        os.remove(backup)
    project._remove_info(path)
    return True


def unused_backup(backup):
    """True if this file is the backup of an archive that was not changed in the end: the program was closed between
    the two (see _replace), and nothing else says that the backup is there."""
    from . import project
    path = backup[:-len(project.BACKUP_SUFFIX)]
    if not backup.endswith(project.BACKUP_SUFFIX) or not path.lower().endswith((".asar", ".nw", ".exe")) or \
            not os.path.exists(path) or any(os.path.exists(path + s) for s in project.INFO_SUFFIXES):
        return False
    with open(backup, "rb") as f, open(path, "rb") as g:
        head = f.read()
        return g.read(len(head)) == head


# --- the files of the archive as loose files --------------------------------------------------------------------------

class Workspace:
    """The texts of an archive in a temporary folder, which is deleted with the object (or when PatchSmith closes).
    folder: like the game's folder, with a folder named "resources/app.asar!" for the archive."""
    def __init__(self, folder, container):
        self.path, self.container = _under(folder, container), container
        self.signature = _signature(self.path)
        archive = Archive(self.path)
        self.names = tuple(archive.files)  # of all its files, also those that are not extracted
        self.folder = tempfile.mkdtemp(prefix="patchsmith-")
        self._delete = weakref.finalize(self, shutil.rmtree, self.folder, True)
        self.root = _under(self.folder, container + "!")
        os.makedirs(self.root)
        with archive.open() as f:
            for name in sorted(archive.files, key=lambda n: (archive.files[n].get("offset") is None,
                                                             int(archive.files[n].get("offset") or 0))):
                parts = name.split("/")
                if not name.lower().endswith(EXTENSIONS) or archive.files[name]["size"] > MAX_FILE or \
                        "node_modules" in parts or any(_BAD_NAME.search(p) for p in parts):
                    continue
                interruption.check()
                destination = _under(self.root, name)
                try:
                    data = archive.read(name, f)
                    os.makedirs(os.path.dirname(destination), exist_ok=True)
                    with open(destination, "wb") as g:
                        g.write(data)
                except (OSError, ArchiveError) as e:  # damaged, or a path too long for Windows: it stays as it is
                    if getattr(e, "errno", None) == errno.ENOSPC:
                        raise

    def file(self, name):
        return _under(self.root, name)

    def commit(self, names, log=print):
        """Puts into the archive the files of the workspace that PatchSmith has changed, among 'names' (those of the
        game profile), with the files created next to them. False if there was nothing to write."""
        from . import project
        archive, changes = Archive(self.path), {}
        for name in dict.fromkeys(names):
            info = project.read_info(self.file(name))
            if not info:
                continue
            above = name.rpartition("/")[0]
            for n in [name] + [(above + "/" if above else "") + c for c in info.get("created", ())]:
                if os.path.exists(self.file(n)):
                    with open(self.file(n), "rb") as f:
                        data = f.read()
                    if n not in archive.files or data != archive.read(n):
                        changes[n] = data
        written = bool(changes) and archive.write(changes, log)
        self.signature = _signature(self.path)
        return written


# not usable as the name of a file in Windows, or a way out of the folder
_BAD_NAME = re.compile(r'[<>:"|?*\\\x00-\x1f]|^\.{0,2}$|[. ]$|^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)', re.I)
_open = {}  # {path of the archive: Workspace}: the last ones used
_names = {}  # {(path of the archive, its signature): names of its files}: the last one asked for


def _signature(path):
    s = os.stat(path)
    return s.st_size, s.st_mtime_ns


def workspace(folder, container, fresh=False):
    """The Workspace of an archive of the game: the same one until the archive changes, or a new one."""
    path = _under(folder, container)
    key = os.path.normcase(os.path.abspath(path))
    found = _open.get(key)
    if found is None or fresh or found.signature != _signature(path) or not os.path.isdir(found.root):
        _open.pop(key, None)
        found = Workspace(folder, container)
        for old in list(_open)[:-2]:
            del _open[old]
        _open[key] = found
    return found


def names_in(folder):
    """The paths (from 'folder', with /) of the files that the archive has there, also those that are not extracted
    (pictures, sounds), if 'folder' is in one of the last Workspaces."""
    inside = os.path.join(os.path.abspath(folder), "").lower()
    for found in _open.values():
        base = os.path.join(os.path.abspath(found.root), "").lower()
        if inside.startswith(base):
            start = inside[len(base):].replace(os.sep, "/")
            return [n[len(start):] for n in found.names if n.lower().startswith(start)]
    return []


def disk_space(folder):
    """The bytes needed to write the packed game again (0 if it is not packed): see preflight_checks."""
    return max([os.path.getsize(p) + MARGIN for p in (os.path.join(folder, "resources", "app.asar"),
                                                      os.path.join(folder, "package.nw")) if os.path.isfile(p)],
               default=0)
