"""Reader of the IoStore containers of Unreal 4.26+ and 5 (.utoc with .ucas), read only: the cooked assets of the games
made with it are there, the paks next to them only keep the other files (.ini, .locres, fonts...).

.utoc: a 144 byte header, the identifiers of the chunks (12 bytes), their position in the uncompressed data (5 + 5
bytes, big endian), the seeds of the perfect hash (from version 4, not needed here), the compression blocks (12 bytes:
position, packed size, real size, method), the names of the methods, the signature, the directory index (names of the
files). .ucas: the packed blocks, one after the other.

An encrypted container is not opened (IoStoreError with code NOT_SUPPORTED): PatchSmith does not bypass the protection
of the developer. Oodle needs a library that is already on the PC (see oodle.py).
"""
import os
import struct
import zlib

from . import oodle

MAGIC = b"-==--==--==--==-"
_ENCRYPTED, _SIGNED, _INDEXED = 2, 4, 8  # container flags
_NONE = 0xFFFFFFFF
HEAD = 65536  # enough for the header of almost every package
SCRIPT_OBJECTS = 5  # kind of chunk with the names of the engine's classes (Unreal 5, global.utoc)


class IoStoreError(Exception):
    def __init__(self, message="", code=None):
        super().__init__(message)
        self.code = code


def _fstring(data, pos):
    n = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    size = n if n >= 0 else -2 * n
    if pos + size > len(data):
        raise IoStoreError("damaged directory index")
    if n >= 0:
        return data[pos:pos + max(0, n - 1)].decode("utf-8", "replace"), pos + size
    return data[pos:pos + size - 2].decode("utf-16-le", "replace"), pos + size


class Container:
    """A .utoc and its .ucas: names {full name: number of the chunk}, read(name)."""

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            data = f.read()
        try:
            self._parse(data)
        except (struct.error, IndexError) as e:
            raise IoStoreError("%s: damaged index (%s)" % (os.path.basename(path), e)) from e
        self._files = {}

    def _parse(self, data):
        if data[:16] != MAGIC:
            raise IoStoreError("%s is not a valid Unreal container" % os.path.basename(self.path))
        self.version = data[16]
        (size, count, blocks, block_entry, methods, method_length, self.block_size, directory_size,
         self.partitions) = struct.unpack_from("<9I", data, 20)
        flags = data[80]
        if flags & _ENCRYPTED:
            raise IoStoreError("%s is encrypted (requires the game's AES key): Not supported"
                               % os.path.basename(self.path), "NOT_SUPPORTED")
        if size != 144 or block_entry != 12 or not self.block_size:
            raise IoStoreError("%s: container version %d not supported" % (os.path.basename(self.path), self.version))
        if methods > 255:  # (each block says its own with one byte)
            raise IoStoreError("%s: damaged index" % os.path.basename(self.path))
        seeds, self.partition_size, overflow = struct.unpack_from("<IQI", data, 84)
        if self.version < 3 or not self.partition_size:  # one .ucas only
            self.partitions, self.partition_size = 1, 1 << 63
        pos = size
        self._ids = data[pos:pos + 12 * count]
        pos += 12 * count
        self._where = data[pos:pos + 10 * count]
        pos += 10 * count
        pos += (4 * seeds if self.version >= 4 else 0) + (4 * overflow if self.version >= 5 else 0)
        self._blocks = data[pos:pos + 12 * blocks]
        pos += 12 * blocks
        self.methods = [None] + [data[pos + i * method_length:pos + (i + 1) * method_length].split(b"\x00")[0]
                                 .decode("ascii", "replace") for i in range(methods)]
        pos += methods * method_length
        if flags & _SIGNED:  # two signatures of the same length, a SHA-1 for each block
            pos += 4 + 2 * struct.unpack_from("<i", data, pos)[0] + 20 * blocks
        self.count = count
        self.names = self._directory(data[pos:pos + directory_size]) if flags & _INDEXED and directory_size else {}

    def _directory(self, data):
        mount, pos = _fstring(data, 0)
        tables = []
        for width in (4, 3):  # folders (name, first child, next one, first file), files (name, next one, chunk)
            n = struct.unpack_from("<I", data, pos)[0]
            tables.append(list(struct.iter_unpack("<%dI" % width, data[pos + 4:pos + 4 + 4 * width * n])))
            if len(tables[-1]) != n:
                raise IoStoreError("damaged directory index")
            pos += 4 + 4 * width * n
        folders, files = tables
        strings = []
        n = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        for _ in range(n):
            text, pos = _fstring(data, pos)
            strings.append(text)
        while mount.startswith("../"):
            mount = mount[3:]
        names, waiting, seen, listed = {}, [(0, mount.strip("/"))] if folders else [], 0, 0
        while waiting:
            i, path = waiting.pop()
            seen += 1
            if seen > len(folders):
                raise IoStoreError("damaged directory index")
            _name, child, _next, file = folders[i]
            while file != _NONE:
                listed += 1
                if listed > len(files):  # (a file that comes after itself)
                    raise IoStoreError("damaged directory index")
                name, following, chunk = files[file]
                names["/".join(x for x in (path, strings[name]) if x)] = chunk
                file = following
            while child != _NONE and len(waiting) <= len(folders):
                waiting.append((child, "/".join(x for x in (path, strings[folders[child][0]]) if x)))
                child = folders[child][2]
        return names

    def kind(self, chunk):
        """The kind of data of the chunk (Unreal 5: 1 an asset, 2-4 bulk data, 5 the engine's classes...)."""
        return self._ids[12 * chunk + 11]

    def extent(self, chunk):
        """(position in the uncompressed data, length) of a chunk."""
        raw = self._where[10 * chunk:10 * chunk + 10]
        if len(raw) < 10:
            raise IoStoreError("damaged index")
        return int.from_bytes(raw[:5], "big"), int.from_bytes(raw[5:], "big")

    def position(self, name):
        """Where the data of the file starts in the .ucas: reading in this order is much faster on a hard disk."""
        return self.extent(self.names[name])[0]

    def read(self, name):
        return self.read_chunk(self.names[name])

    def read_chunk(self, chunk, limit=None):
        """The uncompressed data of a chunk (only its first bytes with 'limit')."""
        start, length = self.extent(chunk)
        length = min(length, limit or length)
        parts = []
        for i in range(start // self.block_size, (start + length + self.block_size - 1) // self.block_size):
            entry = self._blocks[12 * i:12 * i + 12]
            if len(entry) < 12:
                raise IoStoreError("%s: damaged index" % os.path.basename(self.path))
            at, packed = int.from_bytes(entry[:5], "little"), int.from_bytes(entry[5:8], "little")
            parts.append(self._block(at, packed, int.from_bytes(entry[8:11], "little"), entry[11]))
        data = b"".join(parts)
        skip = start % self.block_size
        if len(data) < skip + length:
            raise IoStoreError("%s: data missing" % os.path.basename(self.path))
        return data[skip:skip + length]

    def _block(self, at, packed, size, method):
        part, at = divmod(at, self.partition_size)
        f = self._files.get(part)
        if f is None:
            f = self._files[part] = open(self.path[:-5] + ("_s%d" % part if part else "") + ".ucas", "rb")
        f.seek(at)
        data = f.read(packed)
        if not method:
            return data[:size]
        name = self.methods[method] if method < len(self.methods) else "?"
        if name.lower() == "zlib":
            try:
                return zlib.decompressobj().decompress(data, size)  # (never more than the index says)
            except zlib.error as e:
                raise IoStoreError("%s: %s" % (os.path.basename(self.path), e)) from e
        if name.lower() != "oodle":
            raise IoStoreError("%s is compressed with %s: not supported" % (os.path.basename(self.path), name),
                               "NOT_SUPPORTED")
        from .adapter_unreal import REASON_OODLE, game_root
        library = oodle.find(game_root(self.path))
        if not library:
            raise IoStoreError(REASON_OODLE % oodle.user_folder(), "NOT_SUPPORTED")
        try:
            return oodle.decompress(data, size, library)
        except oodle.OodleError as e:
            raise IoStoreError("%s: %s" % (os.path.basename(self.path), e), "NOT_SUPPORTED") from e

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        for f in self._files.values():
            f.close()
        self._files = {}


def _names(data, pos):
    """A name map as written in the packages and in the global container: (names, position after it)."""
    count = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    if not count:
        return [], pos
    pos += 4 + 8 + 8 * count  # size of the strings, version and hashes
    lengths = data[pos:pos + 2 * count]
    if len(lengths) < 2 * count:
        raise IoStoreError("damaged names")
    pos += 2 * count
    names = []
    for i in range(count):
        wide, n = lengths[2 * i] & 0x80, (lengths[2 * i] & 0x7F) << 8 | lengths[2 * i + 1]
        if wide:
            pos += pos % 2
            names.append(data[pos:pos + 2 * n].decode("utf-16-le", "replace"))
            pos += 2 * n
        else:
            names.append(data[pos:pos + n].decode("latin-1"))
            pos += n
    return names, pos


def script_objects(container):
    """{identifier: name} of the engine's classes and objects, from the global container of Unreal 5: the packages
    call their classes with these identifiers. {} if it has none (Unreal 4)."""
    chunk = next((i for i in range(container.count) if container.kind(i) == SCRIPT_OBJECTS), None)
    if chunk is None:
        return {}
    data = container.read_chunk(chunk)
    try:
        names, pos = _names(data, 0)
        count = struct.unpack_from("<i", data, pos)[0]
        found = {}
        for name, _number, identifier in struct.iter_unpack("<IIQ16x", data[pos + 4:pos + 4 + 32 * count]):
            if name & 0x3FFFFFFF < len(names):
                found[identifier] = names[name & 0x3FFFFFFF]
        return found
    except struct.error:
        return {}


def package_classes(data, objects):
    """The names of the classes of the objects in a package of Unreal 5, or None if they are not known. objects: see
    script_objects."""
    try:
        exports, bundles = struct.unpack_from("<ii", data, 32)
        if not objects or not 40 < exports <= bundles <= len(data) or (bundles - exports) % 72:
            return None
        return {objects.get(struct.unpack_from("<Q", data, at + 32)[0], "") for at in range(exports, bundles, 72)}
    except struct.error:
        return None
