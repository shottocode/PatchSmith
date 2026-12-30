"""The strings in the data files of a Unity game, read only.

A file of Unity's data (level0, resources.assets, the inner files of a bundle...) is a list of objects, and the list
says of which type each one is. The texts for the player are only in a few types: the game's own components and data
(MonoBehaviour), its text files (TextAsset) and the two old text components (TextMesh, GUIText). The names of the
animations, of the effects and of the objects of a scene are in the other ones: thousands in a big game, and nobody ever
sees them. A file whose list can't be read (a Unity older than 5.5) is read whole, as one object.
"""
import bisect
import itertools
import re
import struct
import time

from . import interruption, unityfs

TEXT_TYPES = (114, 49, 102, 132)  # MonoBehaviour, TextAsset, TextMesh, GUIText
TEXT_ASSET = 49
MAX_STRING = 4000  # longer ones are documents: tables, stories, configurations
MAX_DOCUMENT = 4_000_000  # of a longer document only the beginning is read (to recognize its language)
_PIECE = 16 * 1024 * 1024  # files are read in pieces, even multi-GB ones
_OVERLAP = 8192  # bytes taken again from the previous piece: a text straddling two pieces is not lost
_GAP = 512 * 1024  # objects closer than this are read together: faster than many small reads
_MAX_LIST = 256 * 1024 * 1024
_TEXT_SEQUENCE = re.compile(
    rb"(?:[\x20-\x7e\x09\x0a\x0d]|[\xc2-\xdf][\x80-\xbf]|[\xe0-\xef][\x80-\xbf]{2}|[\xf0-\xf4][\x80-\xbf]{3}){2,}")


def strings(data, documents=None):
    """The serialized strings (4-byte length + UTF-8) in some bytes of a file. documents: a list that receives the ones
    longer than MAX_STRING."""
    for m in _TEXT_SEQUENCE.finditer(data):
        start = m.start()
        if start < 4:
            continue
        length = struct.unpack_from("<i", data, start - 4)[0]
        if length < 1 or length > m.end() - start or length > MAX_STRING and documents is None:
            continue
        try:
            t = data[start:start + min(length, MAX_DOCUMENT)].decode("utf-8", "strict" if length <= MAX_STRING
                                                                     else "ignore")
        except UnicodeDecodeError:
            continue
        if length > MAX_STRING:
            documents.append(t)
        else:
            yield t


def objects_with_texts(read):
    """[(position, size)] of the objects that can have texts in a serialized file, in order; None if its list can't be
    read. read(position, count): the bytes of the file."""
    try:
        head = read(0, 48)
        size, _, version, start = struct.unpack_from(">IIII", head, 0)
        if not 17 <= version <= unityfs.MAX_SERIALIZED:
            return None
        if version >= 22:
            size, _, start, _ = struct.unpack_from(">IqqQ", head, 20)
        if not 0 < size <= start + 64 or start > _MAX_LIST:
            return None
        listing = unityfs.SerializedFile(read(0, start))
        return sorted((start + o.start, o.size) for o in listing.objects
                      if listing.kinds[o.kind]["class"] in TEXT_TYPES)
    except (unityfs.UnityError, struct.error, IndexError, ValueError):
        return None


def _together(objects):
    """The objects in groups to read at once: [(position, end, [(position, size)])]."""
    groups = []
    for position, size in objects:
        if groups and position - groups[-1][1] <= _GAP and position + size - groups[-1][0] <= _PIECE:
            groups[-1][1] = max(groups[-1][1], position + size)
            groups[-1][2].append((position, size))
        else:
            groups.append([position, position + size, [(position, size)]])
    return groups


def _whole(pieces, documents):
    """The strings of a file read in consecutive pieces, as one object."""
    tail = b""
    for piece in pieces:
        interruption.check()
        data = tail + piece
        yield from strings(data, documents)
        tail = data[-_OVERLAP:]


def of_file(path, documents=None):
    """An iterator of strings for each object with texts of a file of the game."""
    with open(path, "rb") as f:
        def read(position, count):
            f.seek(position)
            return f.read(count)

        objects = objects_with_texts(read)
        if objects is None:
            f.seek(0)
            yield _whole(iter(lambda: f.read(_PIECE), b""), documents)
            return
        for position, end, group in _together(objects):
            interruption.check()
            if end - position > _PIECE:  # (one huge object)
                yield _whole((read(p, min(_PIECE, end - p)) for p in range(position, end, _PIECE)), documents)
                continue
            data = read(position, end - position)
            for start, size in group:
                yield strings(data[start - position:start - position + size], documents)


class Limit:
    """How much to read from the bundles (decompressed MB and seconds)."""

    def __init__(self, mb, seconds):
        self.maximum, self.end, self.read_items = mb * 1024 * 1024, time.monotonic() + seconds, 0

    def finished(self):
        return self.read_items >= self.maximum or time.monotonic() > self.end


class _Reached(Exception):
    """The limit was reached in the middle of a file."""


class _InnerFile:
    """read(position, count) of an inner file of a bundle. Small blocks: only those needed are decompressed. A block
    that is the whole bundle can only be read forward: its bytes go by once, in order."""

    def __init__(self, index, start, size, limit):
        self.index, self.start, self.end, self.limit = index, start, start + size, limit
        self.small = max((b[0] for b in index.blocks), default=0) <= _PIECE
        self.at, self.data, self.source = 0, b"", None
        self.shifts = list(itertools.accumulate((b[0] for b in index.blocks), initial=0))
        self.places = list(itertools.accumulate((b[1] for b in index.blocks), initial=index.data_start))

    def _pieces(self, position):
        number = max(0, bisect.bisect_right(self.shifts, self.start + position) - 1)
        return self.index.pieces(self.start + position, self.end,
                                 (number, self.shifts[number], self.places[number]))

    def read(self, position, count):
        here = self.at + len(self.data)
        if self.source is None or position < self.at or self.small and position > here + _GAP:
            self.at, self.data, self.source = position, b"", self._pieces(position)
        parts, here = [self.data], self.at + len(self.data)
        while here < position + count:
            if self.limit.finished():
                raise _Reached
            interruption.check()
            piece = next(self.source, (None, None))[1]
            if piece is None:
                break
            self.limit.read_items += len(piece)
            here += len(piece)
            parts.append(piece)
            if len(parts) > 1 and here <= position:  # (all of it before what is wanted)
                self.at, parts = here, []
        data = b"".join(parts)
        cut = min(len(data), max(0, position - self.at))
        self.at, self.data = self.at + cut, data[cut:]
        return self.data[:count]


def _order(name):
    """Reading order of the inner files of data.unity3d (None: images and sounds, not to be read)."""
    low = name.lower()
    if low.endswith((".ress", ".resource")):
        return None
    number = int(re.sub(r"\D", "", low) or 0)
    for k, prefix in enumerate(("resources", "globalgamemanagers", "level", "sharedassets")):
        if low.startswith(prefix):
            return k, number
    return 4, number


def of_bundle(path, limit, documents=None):
    """Like of_file, for the inner files of a bundle (not images and sounds), within the limit."""
    with unityfs.Index(path) as index:
        nodes = sorted((n for n in index.nodes if _order(n[0]) is not None), key=lambda n: _order(n[0]))
        for _name, start, size, _flags in nodes:
            if limit.finished():
                return
            inner = _InnerFile(index, start, size, limit)
            try:
                objects = objects_with_texts(inner.read)
                if objects is None:
                    yield _whole((inner.read(p, _PIECE) for p in range(0, size, _PIECE)), documents)
                    continue
                for position, end, group in _together(objects):
                    if end - position > _PIECE:
                        yield _whole((inner.read(p, min(_PIECE, end - p)) for p in range(position, end, _PIECE)),
                                     documents)
                        continue
                    data = inner.read(position, end - position)
                    for first, count in group:
                        yield strings(data[first - position:first - position + count], documents)
            except _Reached:
                return
