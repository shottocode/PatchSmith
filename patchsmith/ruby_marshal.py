"""Ruby's Marshal format, version 4.8: the data files of RPG Maker XP, VX and VX Ace.

The file is read into nodes that keep everything Ruby wrote (load), and written again from them (dump): with nothing
changed the bytes are the same. Nothing is executed and no Ruby class is needed: an object is its class name and its
variables, the binary dumps of the engine's own classes (Table, Color, Tone) stay as bytes.

An object written twice is a link (@) to its number, a symbol written twice a link (;) to its own. The numbers follow
the order of writing, so adding or removing an object moves them: here a link is the same node met again, and dump
gives the numbers back.
"""
VERSION = b"\x04\x08"
MAX_DEPTH = 150  # nested objects: real data has about ten levels, a damaged file must not exhaust the stack


class MarshalError(ValueError):
    """Not Marshal 4.8, damaged, or a kind of value that is not known."""


class Symbol:
    __slots__ = ("name", "ivars")

    def __init__(self, name, ivars=None):
        self.name = name  # bytes
        self.ivars = ivars  # [[Symbol, value]] of a symbol with an encoding (Ruby 1.9), or None

    def __str__(self):
        return self.name.decode("utf-8", "replace")


class Node:
    """A value that is not nil, true, false, an integer or a symbol. kind: the letter Ruby writes.

    '"' string and '/' regular expression: value = bytes, extra = the options byte;  'f' float, 'c' 'm' 'M' class or
    module: value = bytes;  'l' big integer: value = the bytes after the letter;  '[' array: value = list;  '{' and '}'
    hash: value = [[key, value]], extra = the default;  'o' object and 'S' struct: name = Symbol, value = [[Symbol,
    value]];  'u' (_dump): name, value = bytes;  'U' (marshal_dump) and 'd': name, value = the node inside.
    ivars: [[Symbol, value]] written around it (the encoding of a string: E true is UTF-8), or None;
    wraps: [('C' or 'e', Symbol)] a subclass of String, Array... or the modules that extend the object."""
    __slots__ = ("kind", "name", "value", "extra", "ivars", "wraps")

    def __init__(self, kind, value=None, name=None, extra=None, ivars=None, wraps=None):
        self.kind, self.value, self.name = kind, value, name
        self.extra, self.ivars, self.wraps = extra, ivars, wraps

    def get(self, name):
        """The value of an object's variable (without its @), or None."""
        name = b"@" + name.encode("ascii")
        return next((v for k, v in self.value if k.name == name), None) if self.kind == "o" else None


class _Reader:
    def __init__(self, data):
        self.data, self.at = data, 2
        self.symbols, self.objects = [], []

    def byte(self):
        self.at += 1
        return self.data[self.at - 1]

    def long(self):
        c = self.byte()
        c = c - 256 if c > 127 else c
        if c == 0:
            return 0
        if 4 < c or c < -4:
            return c - 5 if c > 0 else c + 5
        n = abs(c)
        raw = self.data[self.at:self.at + n]
        if len(raw) < n:
            raise IndexError
        self.at += n
        value = int.from_bytes(raw, "little")
        return value if c > 0 else value - (1 << (8 * n))

    def bytes(self):
        n = self.long()
        if n < 0 or self.at + n > len(self.data):
            raise MarshalError("damaged: a length goes past the end of the file")
        self.at += n
        return self.data[self.at - n:self.at]

    def count(self):
        n = self.long()
        if n < 0 or n > len(self.data) - self.at:  # every element takes at least one byte
            raise MarshalError("damaged: a list longer than the file")
        return n

    def symbol(self, depth):
        kind = self.byte()
        if kind == 0x49:  # I
            if self.byte() != 0x3A:
                raise MarshalError("damaged: symbol expected")
            return self.new_symbol(True, depth)
        if kind == 0x3A:  # :
            return self.new_symbol(False, depth)
        if kind == 0x3B:  # ;
            return self.symbols[self.link(self.symbols)]
        raise MarshalError("damaged: symbol expected")

    def new_symbol(self, with_ivars, depth):
        s = Symbol(self.bytes())
        self.symbols.append(s)
        if with_ivars:
            s.ivars = self.pairs(depth, self.symbol)
        return s

    def link(self, items):
        n = self.long()
        if not 0 <= n < len(items):
            raise MarshalError("damaged: link to a value that is not there")
        return n

    def pairs(self, depth, key):
        output = []
        for _ in range(self.count()):
            k = key(depth)
            output.append([k, self.value(depth + 1)])
        return output

    def value(self, depth=0):
        if depth > MAX_DEPTH:
            raise MarshalError("too deeply nested")
        kind = chr(self.byte())
        if kind == "0":
            return None
        if kind == "T":
            return True
        if kind == "F":
            return False
        if kind == "i":
            return self.long()
        if kind == ":":
            return self.new_symbol(False, depth)
        if kind == ";":
            return self.symbols[self.link(self.symbols)]
        if kind == "@":
            return self.objects[self.link(self.objects)]
        ivars = kind == "I"
        if ivars:
            kind = chr(self.byte())
            if kind == ":":
                return self.new_symbol(True, depth)
        wraps = []
        while kind in ("C", "e"):
            wraps.append((kind, self.symbol(depth)))
            kind = chr(self.byte())
        node = Node(kind, wraps=wraps or None)
        if kind == "u":  # the only one numbered after what is inside it
            node.name, node.value = self.symbol(depth), self.bytes()
            if ivars:
                node.ivars = self.pairs(depth, self.symbol)
            self.objects.append(node)
            return node
        self.objects.append(node)
        if kind in '"fcmM':
            node.value = self.bytes()
        elif kind == "/":
            node.value, node.extra = self.bytes(), self.byte()
        elif kind == "l":
            start = self.at
            self.byte()
            n = self.long()
            if n < 0 or self.at + 2 * n > len(self.data):
                raise MarshalError("damaged: a length goes past the end of the file")
            self.at += 2 * n
            node.value = self.data[start:self.at]
        elif kind == "[":
            node.value = [self.value(depth + 1) for _ in range(self.count())]
        elif kind in "{}":
            node.value = self.pairs(depth, lambda d: self.value(d + 1))
            if kind == "}":
                node.extra = self.value(depth + 1)
        elif kind in "oS":
            node.name = self.symbol(depth)
            node.value = self.pairs(depth, self.symbol)
        elif kind in ("U", "d"):
            node.name = self.symbol(depth)
            node.value = self.value(depth + 1)
        else:
            raise MarshalError("unknown kind of value (0x%02x)" % ord(kind))
        if ivars:
            node.ivars = self.pairs(depth, self.symbol)
        return node


def load(data):
    """(value, bytes after it) of a Marshal file. The value: None, True, False, int, Symbol or Node."""
    if data[:2] != VERSION:
        raise MarshalError("not a Marshal 4.8 file")
    reader = _Reader(data)
    try:
        value = reader.value()
    except IndexError:
        raise MarshalError("damaged: it ends too early") from None
    except RecursionError:
        raise MarshalError("too deeply nested") from None
    return value, data[reader.at:]


def _long(n):
    if n == 0:
        return b"\0"
    if 0 < n < 123:
        return bytes((n + 5,))
    if -124 < n < 0:
        return bytes(((n - 5) & 0xFF,))
    if not -(1 << 32) <= n < 1 << 32:
        raise MarshalError("integer too large")
    size = 1
    while not (0 <= n < 1 << (8 * size) if n > 0 else -(1 << (8 * size)) <= n):
        size += 1
    return bytes((size if n > 0 else 256 - size,)) + (n & ((1 << (8 * size)) - 1)).to_bytes(size, "little")


def dump(value, tail=b""):
    """The bytes of a value read by load (with its changes), followed by 'tail'."""
    output, symbols, objects = [VERSION], {}, {}  # {id: number}: the nodes stay alive as long as 'value' does
    add = output.append

    def symbol(s):
        number = symbols.get(id(s))
        if number is not None:
            add(b";" + _long(number))
            return
        symbols[id(s)] = len(symbols)
        add((b"I:" if s.ivars is not None else b":") + _long(len(s.name)) + s.name)
        if s.ivars is not None:
            pairs(s.ivars, symbol)

    def pairs(items, key):
        add(_long(len(items)))
        for k, v in items:
            key(k)
            write(v)

    def write(v):
        if v is None or v is True or v is False:
            add(b"0" if v is None else b"T" if v else b"F")
            return
        if isinstance(v, int):
            add(b"i" + _long(v))
            return
        if isinstance(v, Symbol):
            symbol(v)
            return
        number = objects.get(id(v))
        if number is not None:
            add(b"@" + _long(number))
            return
        kind = v.kind
        if v.ivars is not None:
            add(b"I")
        for letter, name in v.wraps or ():
            add(letter.encode("ascii"))
            symbol(name)
        add(kind.encode("latin-1"))
        if kind != "u":
            objects[id(v)] = len(objects)
        if kind in '"fcmM/':
            add(_long(len(v.value)) + v.value)
            if kind == "/":
                add(bytes((v.extra,)))
        elif kind == "l":
            add(v.value)
        elif kind == "[":
            add(_long(len(v.value)))
            for x in v.value:
                write(x)
        elif kind in "{}":
            pairs(v.value, write)
            if kind == "}":
                write(v.extra)
        elif kind == "u":
            symbol(v.name)
            add(_long(len(v.value)) + v.value)
        elif kind in "oS":
            symbol(v.name)
            pairs(v.value, symbol)
        else:
            symbol(v.name)
            write(v.value)
        if v.ivars is not None:
            pairs(v.ivars, symbol)
        if kind == "u":
            objects[id(v)] = len(objects)

    write(value)
    return b"".join(output) + tail


# --- strings ---------------------------------------------------------------------------------------------------------

_ENCODINGS = {b"UTF-8": "utf-8", b"Shift_JIS": "cp932", b"Windows-31J": "cp932", b"CP932": "cp932",
              b"Windows-1252": "cp1252", b"GBK": "gbk", b"GB18030": "gb18030", b"Big5": "big5", b"EUC-JP": "euc_jp",
              b"EUC-KR": "euc_kr", b"CP949": "cp949"}


def text(node):
    """The text of a string node, or None if it is not a string or cannot be read with certainty: bytes without an
    encoding (Ruby 1.8: XP and VX) are UTF-8, as the editor writes them, or are left alone."""
    if not isinstance(node, Node) or node.kind != '"' or node.wraps:
        return None
    encoding = "utf-8"
    for k, v in node.ivars or ():
        if k.name == b"encoding":
            encoding = _ENCODINGS.get(v.value) if isinstance(v, Node) and v.kind == '"' else None
            if encoding is None:
                return None
    try:
        return node.value.decode(encoding)
    except UnicodeDecodeError:
        return None


def with_text(node, new, encoded, symbol):
    """A new string node like 'node' with another text. encoded: the game's Ruby knows the encodings (VX Ace): the text
    is marked as UTF-8; before, a string has only its bytes. symbol: gives the Symbol of a name (see Symbols)."""
    marks = [[k, v] for k, v in node.ivars or () if k.name not in (b"E", b"encoding")]
    if encoded or node.ivars is not None:
        marks.insert(0, [symbol(b"E"), True])
    return Node('"', new.encode("utf-8"), ivars=marks or None)


class Symbols:
    """The symbols of a tree by name: a new value uses the ones already there, as Ruby does."""

    def __init__(self, value):
        self.found, seen, stack = {}, set(), [value]
        while stack:
            v = stack.pop()
            if isinstance(v, Symbol):
                self.found.setdefault(v.name, v)
                continue
            if not isinstance(v, (Node, list, tuple)) or id(v) in seen:
                continue
            seen.add(id(v))
            if isinstance(v, Node):
                stack += [v.name, v.extra, v.ivars, v.wraps]
                if not isinstance(v.value, bytes):
                    stack.append(v.value)
            else:
                stack += v

    def __call__(self, name):
        return self.found.setdefault(name, Symbol(name))
