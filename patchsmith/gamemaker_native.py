"""The texts inside the program of the GameMaker games compiled with YYC (standard library only).

With YYC the code of the game becomes machine code, in the .exe, and data.win has no code. The texts written in the
code are in the .exe with those of GameMaker itself, and, as in the games for the virtual machine (gamemaker_code),
many are not for the player: names of variables, keys of the saves, file names... So PatchSmith reads the machine code
(x86) and follows every text up to the function that receives it, with the rules of gamemaker_code.

How such a program (x64) is made:
- each text is a constant: a small function at the start of the program puts it in a variable of its own, and the code
  of the game only uses that variable. The same texts are also in the list of data.win (STRG), which tells them from
  those of GameMaker;
- a value is 16 bytes: the value or its address, and its type. The functions that copy, join and compare the values
  receive their addresses; those that compare are recognized because the code looks at their result right after;
- the functions of GameMaker are called by number, and a table of the program gives the name of each number. The same
  for the variables. Another table has the addresses of the scripts of the game;
- the functions of GameMaker and the scripts receive the list of the addresses of the arguments.

A translated text is written in a new section at the end of the program, and only the instruction that puts the
constant in its variable is changed to read it from there: nothing else moves (see write).
"""
import bisect
import collections
import functools
import hashlib
import heapq
import itertools
import os
import re
import struct

from . import interruption, x86
from .gamemaker import GameMakerError, executables, names_of_game, pieces
from .gamemaker_code import CHANGED, Analysis, CodeTexts, Entry, UnknownCode, names_in, placed_in_rooms

SECTION = b".psmith\0"
_NAME = re.compile(rb"@{0,2}[A-Za-z_][\w@$]{0,250}\0")
_KEY = re.compile(rb"[^\0]{1,1000}\0")
_SCRIPT = re.compile(r"gml_(Global)?Script_")
_RESULT, _ARGUMENTS = 8, 0x28  # where a script finds the place for its result (r8) and the list of the arguments
_MANY, _NAMES = 32, 16  # places that an address can be, and names that a number can be, at most
_NOT_UNDERSTOOD = "code not understood"
_UNDEFINED = 5  # the type of an empty value
_JOINS, _OPERATION, _TO_NUMBER = b"unable to add a number to string", b"invalid type for %s lhs", \
    b'unable to convert string "%s" to '  # errors of GameMaker
NOTHING, _EMPTY, _ANY = ("n", 0), ("n", -1), ("n", None)
_GIVEN = x86.RCX, x86.RDX, x86.R8, x86.R9  # the registers with what a function receives
_LIST = 8 * 32  # how long a list of arguments can be, more or less
_APART = 1 << 20  # how far the stack of a "catch" is from the one of its function
_WRITES = frozenset({x86.LOAD, x86.LEA, x86.MOVE, x86.KEEP, x86.NUMBER, x86.ADD, x86.LOST, x86.TAKE16, x86.POP, x86.SUM,
                     x86.TIMES, x86.EITHER})
_WRITES |= {x86.SPOILED}
_PUTS = frozenset({x86.STORE, x86.STORE_NUMBER, x86.STORE16})
_CHANGES = frozenset({x86.ADD, x86.SUM, x86.EITHER, x86.SPOILED})  # of these, those that also read it
_READS = frozenset({x86.LEA, x86.LOAD, x86.LOAD16, x86.EITHER, x86.SPOILED, x86.SPOILED16})  # a memory
_WRITES16 = frozenset({x86.LOAD16, x86.MOVE16, x86.LOST16, x86.PUT16, x86.SPOILED16})


class Program:
    """A 64-bit Windows program: its sections, its functions and the names in its tables."""

    def __init__(self, data):
        self.data = data
        try:
            if data[:2] != b"MZ":
                raise UnknownCode("the program is not a Windows one")
            self.header = struct.unpack_from("<I", data, 60)[0]
            machine, count = struct.unpack_from("<HH", data, self.header + 4)
            if data[self.header:self.header + 4] != b"PE\0\0" or machine != 0x8664:
                raise UnknownCode("the program is not a 64-bit one")
            self.optional = self.header + 24
            self.table = self.optional + struct.unpack_from("<H", data, self.header + 20)[0]
            self.base = struct.unpack_from("<Q", data, self.optional + 24)[0]
            self.sections = []  # (address, size in memory, position in the file, size in the file, flags)
            for i in range(count):
                size, address, length, position = struct.unpack_from("<IIII", data, self.table + 40 * i + 8)
                flags = struct.unpack_from("<I", data, self.table + 40 * i + 36)[0]
                self.sections.append((address, size, position, max(0, min(length, len(data) - position)), flags))
            code = [s for s in self.sections if s[4] & 0x20000000 and s[3]]
            if len(code) != 1:
                raise UnknownCode("the code of the program is not in one section")
            self.code_address, self.code_position, self.code_size = code[0][0], code[0][2], min(code[0][1], code[0][3])
            self.code = data[self.code_position:self.code_position + self.code_size]
            self._read_functions()
        except (struct.error, IndexError):
            raise UnknownCode("the program is not as expected") from None

    def position(self, address):
        """The position in the file of an address, or None if it is not there."""
        for start, size, position, length, _ in self.sections:
            if start <= address < start + min(length, size or length):
                return address - start + position
        return None

    def address(self, position):
        """The address of a position in the file, or None."""
        for start, _, first, length, _ in self.sections:
            if first <= position < first + length:
                return position - first + start
        return None

    def text(self, address):
        """The bytes of the text at an address."""
        p = self.position(address)
        return b"" if p is None else self.data[p:self.data.index(b"\0", p)]

    def _read_functions(self):
        """The pieces of code of each function (the table of exceptions of x64 has them all): {start: [(start, end)]},
        where a function divided by the compiler is again one; self.catches: {start: {start of the piece with what it
        does after an error ("catch"): ([where it goes on], [(start, end) of the code where the error can be])}}."""
        table, size = struct.unpack_from("<II", self.data, self.optional + 112 + 8 * 3)
        p = self.position(table)
        if not table or p is None:
            raise UnknownCode("the program has no list of its functions")
        parent, ranges, catches = {}, [], {}
        for start, end, info in struct.iter_unpack("<III", self.data[p:p + size // 12 * 12]):
            if not self.code_address <= start < end <= self.code_address + self.code_size:
                continue
            ranges.append((start, end))
            q = self.position(info & ~1)
            if q is None:
                continue
            after = q + 4 + (self.data[q + 2] + 1) // 2 * 4
            if self.data[q] >> 3 & 4:  # it is a piece of another one
                parent[start] = struct.unpack_from("<I", self.data, after)[0]
            elif self.data[q] >> 3 & 3:
                try:
                    catches[start] = self._read_catches(start, struct.unpack_from("<I", self.data, after + 4)[0])
                except (struct.error, IndexError, TypeError):  # (another kind of errors: there is something else there)
                    continue
        for start in [s for s, found in catches.items() if s in found]:  # (in version 3 a "catch" has the description
            del catches[start]  # of its function)
        ranges.sort()
        self.functions = collections.defaultdict(list)
        self.owner = {}
        for start, end in ranges:
            first, steps = start, 0
            while first in parent and steps < 50:
                first, steps = parent[first], steps + 1
            self.functions[first].append((start, end))
            self.owner[start] = first
        self.functions = dict(self.functions)
        self.catches, pieces_ = {}, {c: start for start, found in catches.items() for c in found if c in self.functions}
        for c, start in sorted(pieces_.items()):
            first = self.owner[start]
            if c != first and first not in pieces_:
                self.catches.setdefault(first, {})[c] = None if len(self.functions[c]) > 1 or any(
                    p in self.functions for p in catches.get(c, ())) else catches[start][c]
        for first, found in self.catches.items():
            for c in found:
                for p in self.functions.pop(c):
                    self.functions[first].append(p)
                    self.owner[p[0]] = first
        self.starts = [start for start, _ in ranges]
        self.ends = [end for _, end in ranges]

    def _read_catches(self, start, info):
        """{address of a "catch" of a function: ([where the function goes on after it], [(start, end) of the code of
        its "try"])}, from the description that the compiler writes for C++ (its version 4, where most of the numbers
        are as short as possible, or 3)."""
        data, found = self.data, {}

        def number(p):
            size = 1
            while size < 5 and data[p] >> size - 1 & 1:
                size += 1
            value = int.from_bytes(data[p:p + size], "little") >> size if size < 5 else \
                int.from_bytes(data[p + 1:p + 5], "little")
            return value, p + size

        def place(p):
            return self.position(struct.unpack_from("<I", data, p)[0])

        def few(count):
            if count > _LIST:
                raise IndexError(count)
            return range(count)

        def code(states, low, high):
            """The parts of the code that are in some of the states. states: [(address, its state from there on)]."""
            ends = [a for a, _ in states[1:]] + [1 << 32]
            return [(a, b) for (a, state), b in zip(states, ends) if low <= state <= high] or [(0, 1 << 32)]
        p = self.position(info)
        if struct.unpack_from("<I", data, p)[0] & 0x1FFFFFFF in (0x19930520, 0x19930521, 0x19930522):
            count, states = struct.unpack_from("<I", data, p + 20)[0], place(p + 24)
            states = [struct.unpack_from("<Ii", data, states + 8 * i) for i in range(min(count, self.code_size))]
            tries = place(p + 16)
            for i in few(struct.unpack_from("<I", data, p + 12)[0]):
                handlers = place(tries + 20 * i + 16)
                parts = code(states, *struct.unpack_from("<II", data, tries + 20 * i))
                for j in few(struct.unpack_from("<I", data, tries + 20 * i + 12)[0]):
                    found[struct.unpack_from("<I", data, handlers + 20 * j + 12)[0]] = [], parts
            return found
        kind, p = data[p], p + 1
        if kind & 4:
            p = number(p)[1]
        if not kind & 16:
            return found
        p += 4 * (kind >> 3 & 1)
        count, tries = number(place(p))
        maps, states = [(start, place(p + 4))], []
        if kind & 2:  # (a map for each piece of the function)
            pieces_, p = number(maps[0][1])
            maps = [(struct.unpack_from("<I", data, p + 8 * i)[0], place(p + 8 * i + 4)) for i in few(pieces_)]
        for at, p in maps:
            changes, p = number(p)
            for _ in range(changes):
                shift, p = number(p)
                state, p = number(p)
                at += shift
                states.append((at, state - 1))
        states.sort()
        for _ in few(count):
            low, tries = number(tries)
            high, tries = number(tries)
            tries = number(tries)[1]
            parts = code(states, low, high)
            handlers, p = number(place(tries))
            tries += 4
            for _ in few(handlers):
                kind, p = data[p], p + 1
                if kind & 1:
                    p = number(p)[1]
                p += 4 * (kind >> 1 & 1)
                if kind & 4:
                    p = number(p)[1]
                goes_on, _ = found.setdefault(struct.unpack_from("<I", data, p)[0], ([], parts))
                p += 4
                for _ in range(kind >> 4 & 3):
                    if kind & 8:
                        goes_on.append(struct.unpack_from("<I", data, p)[0])
                        p += 4
                    else:
                        shift, p = number(p)
                        goes_on.append(start + shift)
        return found

    def function_at(self, address):
        """The start of the function that contains an address, or None."""
        i = bisect.bisect_right(self.starts, address) - 1
        return self.owner[self.starts[i]] if i >= 0 and address < self.ends[i] else None

    def read_names(self):
        """The tables of names: self.names {address: name of a function of GameMaker, or of a variable}, whose number
        is 8 bytes after, and self.scripts {address of the code: name}."""
        self.names, self.scripts = {}, {}
        inside = [(a + self.base, a + n + self.base, p - a - self.base) for a, _, p, n, flags in self.sections
                  if not flags & 0x20000000 and n]
        low, high = min(s[0] for s in inside), max(s[1] for s in inside)
        code = self.code_address + self.base, self.code_address + self.code_size + self.base
        for address, _, position, length, flags in self.sections:
            if flags & 0x20000000 or not length:
                continue
            values = struct.unpack_from("<%dQ" % (length // 8), self.data, position)
            for i, v in enumerate(values):
                if not low <= v < high:
                    continue
                for a, b, shift in inside:
                    if a <= v < b:
                        break
                else:
                    continue
                # (any text can be the key of a structure: its number is not known until the game starts)
                m = (_KEY if i + 1 < len(values) and values[i + 1] == 0xFFFFFFFF else _NAME).match(self.data, v + shift)
                if not m or self.data[v + shift - 1]:
                    continue
                name = m.group()[:-1].decode("utf-8", "replace")
                self.names[address + 8 * i] = name
                if name.startswith("gml_") and i + 1 < len(values) and code[0] <= values[i + 1] < code[1]:
                    self.scripts.setdefault(values[i + 1] - self.base, name)


# the instructions with an address relative to their position: the operation and ModRM, then 4 bytes
_RELATIVE = re.compile(rb"(?:[\x48\x4c]\x8d|\x8b|\x0f\x10|\x0f\x28|\x0f\x6f)[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]")
# a call followed by the check of its result (al or eax: a "yes" or "no", not an address)
_CHECKED = re.compile(rb"\xe8(....)\x90?(?:\x84\xc0|\x85\xc0|\x83\xf8|\x3c|\x0f\xb6[\xc0-\xff]|\x44\x0f\xb6[\xc0-\xff]|"
                      rb"[\x40\x44]?\x8a[\xc0-\xff]|\x88[\xc0-\xc7]|\x40\x88[\xc0-\xc7]|\x41\x88[\xc0-\xc7])", re.S)
_CALL = re.compile(rb"\xe8(...[\x00\xff\x01\xfe])", re.S)
# a comparison that is not "==": -2 is the result for values that have no order
_UNEQUAL = re.compile(rb"\xe8(....)\x90?\x83\xf8\xfe", re.S)
# the addresses of a function and of its name, one close to the other: this is how GameMaker lists its functions
_REGISTERED = [(re.compile(rb"\x48\x8d\x15(....)(?:(?!\xe8).){0,12}?\x48\x8d\x0d(....)", re.S), 1),
               (re.compile(rb"\x48\x8d\x0d(....)(?:(?!\xe8).){0,12}?\x48\x8d\x15(....)", re.S), 2)]


class NativeCode:
    """The code of a YYC game as gamemaker_code.Analysis wants it: strings {address of a text: the text}, entries (the
    scripts). constants: {address of a variable: address of its text}, uses {address of a text: [address after each
    instruction that puts it in a constant: the 4 bytes before are where the text is, counted from there]}."""

    def __init__(self, program, data):
        self.program = program
        table = pieces(data)
        start, size = table["STRG"]
        count = struct.unpack_from("<I", data, start)[0]
        if 4 + 4 * count > size:
            raise UnknownCode("the STRG chunk has a wrong length")
        self.listed = set()
        for p in struct.unpack_from("<%dI" % count, data, start + 4):
            length = struct.unpack_from("<I", data, p)[0]
            self.listed.add(bytes(data[p + 4:p + 4 + length]))
        self.studio1 = False  # (in GameMaker Studio 1 there was no x64)
        self.strings, self.constants, self.uses = {}, {}, collections.defaultdict(list)
        self.references = collections.defaultdict(list)  # {address: [address after the number of the instruction]}
        self._read_references()
        program.read_names()
        self.registered = {}  # {address of a function of GameMaker: its name}
        unpack, shift = struct.Struct("<i").unpack, program.code_address
        for pattern, function in _REGISTERED:
            for m in pattern.finditer(program.code):
                address, name = (shift + m.end(i) + unpack(m.group(i))[0] for i in (function, 3 - function))
                if shift <= address < shift + program.code_size and address not in program.scripts:
                    name = _NAME.match(program.data, program.position(name) or 0)
                    if name:
                        self.registered[address] = name.group()[:-1].decode("ascii")
        self.scripts = []
        self.entries = [Entry(n, a, 0, 0) for a, n in program.scripts.items()]
        self.blocks, self.word, self.names = {}, {}, {}

    def _read_references(self):
        """Where the code reads or takes an address outside itself."""
        program, code = self.program, self.program.code
        low = min(s[0] for s in program.sections if not s[4] & 0x20000000)
        high = max(s[0] + s[1] for s in program.sections)
        unpack, shift, limit = struct.Struct("<i").unpack_from, program.code_address, len(code) - 4
        for m in _RELATIVE.finditer(code):
            p = m.end()
            if p <= limit:
                target = p + 4 + shift + unpack(code, p)[0]
                if low <= target < high:
                    self.references[target].append(p + 4 + shift)

    def game_text(self, address):
        """The text of the game at an address, or None."""
        found = self.strings.get(address)
        if found is None and address in self.references:
            p = self.program.position(address)
            if p and not self.program.data[p - 1]:
                raw = self.program.text(address)
                if raw and raw in self.listed and not raw.startswith(b"gml_"):  # (each function has its own name)
                    try:
                        found = self.strings[address] = raw.decode("utf-8")
                    except UnicodeDecodeError:
                        return None
        return found


class NativeAnalysis(Analysis):
    """Follows the texts of a YYC game (see gamemaker_code.Analysis, whose rules decide)."""

    # A value of a register or of the stack is a tuple, where the first element says what it is:
    #   "at": the address of a value: the places where it may be. A place is ("s", position in the stack), ("in",
    #         position): something inside the list or structure that is there, ("any", position): that one or one of
    #         those after it, ("g", address), or a node of Analysis; ("up", name): a value of the function that called
    #         this one, which is not a script and has received its address, or that of a structure with it; ("args",
    #         number): as "list", where there can be another address
    #   "is": the first half of a value: where it comes from, a frozenset of (node, changed)
    #   "text": the address of a text of the game, and the address after the instruction that took it
    #   "name": the number of a function of GameMaker or of a variable: its name, or a tuple of those that it can be
    #   "code": the address of a script: its name; "list": the arguments of the script, from this one on; "n": a number
    # The stack is counted from the address it has when the function starts. A place of it that is not in the state was
    # not used yet; _EMPTY is a value still empty, NOTHING a number or one not known.

    def __init__(self, code):
        self.code = code
        self.program = code.program
        self.literals = collections.Counter()
        self.edges = collections.defaultdict(set)
        self.ends = collections.defaultdict(set)
        self.changed_ends = collections.defaultdict(set)
        self.filled, self.calls, self.direct, self.markers = set(), [], set(), set()
        self.not_followed = []
        self.by_name = {e.name: e for e in code.entries}
        self._seen = set()  # addresses after the instructions that read a constant
        self._fresh = collections.Counter()  # {function: how many times it fills an empty place of the stack}
        self._used = collections.Counter()
        self._sites = {}
        self._given = set()  # what a function receives
        self._known, self._names, self._params = {}, {}, {}
        self._spread = {}  # {function: the first of the places of the stack that it uses through an index}
        self._left = {}  # {function: the node with what was in those places, when nobody else read it any more}
        self._mixed = {}  # {(function, where some values come from): its number}, see _either
        self._varied = set()  # the functions that take any number of arguments
        self._written = {}  # {function: see _puts}
        self._variable = set()  # the functions that read or write a variable
        self._two, self._pairs = collections.Counter(), frozenset()  # those that nearly always compare two values
        self._read_checks()
        self._read_operators()
        self._read_constants()
        self._read_ends()
        self._follow_all()
        self._resolve_calls()
        self._share_lists()
        self._propagate()

    def _read_checks(self):
        """The functions whose result is a "yes" or "no": among those that receive two values, they compare them."""
        code, checked, every = self.program.code, collections.Counter(), collections.Counter()
        unpack = struct.Struct("<i").unpack
        for pattern, count in ((_CALL, every), (_CHECKED, checked)):
            for m in pattern.finditer(code):
                count[m.start() + 5 + unpack(m.group(1))[0]] += 1
        shift = self.program.code_address
        self._compares = {t + shift for t, n in checked.items() if n * 2 >= every[t]}
        self._orders = set()  # "<", ">"...: a place of the code, or a small function that does only that
        for m in _UNEQUAL.finditer(code):
            if m.start() + 5 + unpack(m.group(1))[0] + shift in self._compares:
                self._orders.add(m.start() + 5 + shift)
                f = self.program.function_at(m.start() + shift)
                if f in self._compares and self.program.functions[f][-1][1] - f < 120:
                    self._orders.add(f)

    def _read_operators(self):
        """The functions of GameMaker that join two texts and those whose result is never a text (the other operations,
        the conversions to a number), recognized by the errors they can give."""
        program, code = self.program, self.program.code
        unpack, shift = struct.Struct("<i").unpack, program.code_address
        found = {}
        for message in (_JOINS, _OPERATION, _TO_NUMBER):
            functions, p = set(), program.data.find(message)
            while p >= 0:
                functions |= {program.function_at(r - 1) for r in self.code.references.get(program.address(p), ())}
                p = program.data.find(message, p + 1)
            found[message] = functions - {None}
        callers = collections.defaultdict(set)
        wanted = found[_JOINS] | found[_OPERATION]
        for m in _CALL.finditer(code):
            target = m.start() + 5 + unpack(m.group(1))[0] + shift
            if target in wanted:
                f = program.function_at(m.start() + shift)
                if f not in program.scripts:
                    callers[target].add(f)
        both = {k: v.union(*(callers[f] for f in v)) if v else v for k, v in found.items() if k != _TO_NUMBER}
        self._joins = both[_JOINS]
        self._numbers = (both[_OPERATION] | found[_TO_NUMBER]) - self._joins
        if not self._joins or not both[_OPERATION]:
            raise UnknownCode("the operations on the texts were not found")

    def _read_constants(self):
        """The variables with the texts: the functions that take the address of a text of the game and, close to it,
        that of a variable are followed."""
        where, writable = collections.defaultdict(list), [s for s in self.program.sections if s[4] & 0x80000000]
        variables = sorted(p for address, places in self.code.references.items()
                           if any(s[0] <= address < s[0] + s[1] for s in writable) for p in places)
        for address, places in list(self.code.references.items()):
            if self.code.game_text(address) is not None:
                for p in places:
                    i = bisect.bisect_left(variables, p - 40)
                    if i < len(variables) and variables[i] <= p + 40:
                        where[self.program.function_at(p - 1)].append(p)
        where.pop(None, None)
        self._read_empty(where)
        self._constants_now = True
        for start in sorted(where):
            self._function(start)
        self._constants_now, several = False, set()
        for node, where_from in list(self.edges.items()):
            if node[0] == "text":
                for target, _ in where_from:
                    if target[0] == "g":
                        # (a variable with two texts is not a constant)
                        old = self.code.constants.setdefault(target[1], node[1])
                        if old != node[1]:
                            self.code.constants[target[1]] = None
                            several |= {old, node[1]}
        self.code.constants = {a: t for a, t in self.code.constants.items() if t is not None}
        self._not_constant = several - {None}
        self._readers = {f for f, places in where.items() if any(
            p in self.code.uses[t] for p in places for t in [self._text_at(p)])}
        for collection in (self.edges, self.ends, self.changed_ends, self.filled, self.calls, self.direct,
                           self.markers, self.literals, self._seen, self.not_followed, self._sites):
            collection.clear()

    def _read_empty(self, where):
        """Leaves only the functions that call the one that makes a value of a text, and adds those that make it of an
        empty text."""
        code, shift, called, callers = self.program.code, self.program.code_address, collections.Counter(), {}
        for m in _CALL.finditer(code):
            f = self.program.function_at(m.start() + shift)
            target = m.start() + 5 + struct.unpack("<i", m.group(1))[0] + shift
            callers.setdefault(target, set()).add(f)
            called[target] += f in where
        if not called:
            return
        maker, times = called.most_common(1)[0]
        if times * 2 < len(where):
            return  # it is not clear which one it is
        for f in where.keys() - callers[maker]:
            del where[f]
        for f in callers[maker] - {None} if b"" in self.code.listed else ():
            if f not in where and self.program.functions[f][-1][1] - f < 100:
                try:
                    lines = x86.read(code, f - shift, self.program.functions[f][0][1] - shift, shift)[0]
                except x86.UnknownInstruction:
                    continue
                for _, _, what in lines:
                    if what and what[0] == x86.LEA and what[2][0] == x86.ADDRESS and what[1] != x86.RCX and \
                            self.program.position(what[2][2]) and not self.program.text(what[2][2]):
                        self.code.strings[what[2][2]] = ""
                        where[f] = []

    def _read_ends(self):
        """The functions that destroy a value: the one that receives the constants when the program ends, and the small
        ones that only call it."""
        code, shift = self.program.code, self.program.code_address
        called, small = collections.Counter(), {}
        for start, pieces_ in self.program.functions.items():
            if len(pieces_) > 1 or pieces_[0][1] - start > 64:
                continue
            try:
                lines = x86.read(code, start - shift, pieces_[0][1] - shift, shift)[0]
            except x86.UnknownInstruction:
                continue
            what = [w for _, _, w in lines if w]
            targets = [w[1] for w in what if w[0] == x86.CALL or w[0] == x86.JUMP and not (
                w[1] and start <= w[1] < pieces_[0][1])]
            small[start] = targets
            if len(targets) == 1 and any(w[0] == x86.LEA and w[1] == x86.RCX and w[2][0] == x86.ADDRESS and
                                         w[2][2] in self.code.constants for w in what):
                called[targets[0]] += 1
        called.pop(None, None)
        self._destroy = set()
        if called and called.most_common(1)[0][1] * 2 > len(self.code.constants):
            self._destroy.add(called.most_common(1)[0][0])
            for _ in range(3):
                self._destroy |= {f for f, targets in small.items() if targets and self._destroy.issuperset(targets)}

    def _text_at(self, after):
        """The address in the instruction that ends there (the last 4 bytes)."""
        p = after - self.program.code_address
        return after + struct.unpack_from("<i", self.program.code, p - 4)[0]

    def _follow_all(self):
        """All the functions that use a constant, the name of a function or of a variable, or that call a script."""
        functions, uses = set(), collections.defaultdict(list)
        first = self._readers
        for address, places in self.code.references.items():
            constant = self.code.constants.get(address)
            if constant is None and address - 8 not in self.program.names and address not in self.program.scripts:
                continue
            for p in places:
                f = self.program.function_at(p - 1)
                if constant is not None and f not in first:
                    uses[constant].append(p)
                functions.add(f)
        functions |= set(self.program.scripts)
        functions = sorted(f for f in functions - first - {None} if f in self.program.functions)
        self._inner = set(functions) - set(self.program.scripts)
        for least in (0.1, 0.2):  # which functions put a value where there was none: seen on some, twice
            self._later_read = []
            for f in functions[::max(1, len(functions) // 500)]:
                self._function(f)
            self._fills = self._filling(least)
            self._pairs = {t for t, n in self._two.items() if n > 0}
            self._two.clear()
            for collection in (self.edges, self.ends, self.changed_ends, self.filled, self.calls, self.direct,
                               self._used, self.markers, self.literals, self._seen, self.not_followed, self._sites,
                               self._fresh):
                collection.clear()
        self._later_read = None
        for i, f in enumerate(functions):
            if not i % 200:
                interruption.check()
            self._function(f)
        for text in self._not_constant:
            self.ends["text", text].add(_NOT_UNDERSTOOD)
            self.literals[text] += 1
        names = set(self.not_followed)
        unread = {f for f in functions if (self.program.scripts.get(f) or "%x" % f) in names}
        for text, places in uses.items():
            for p in places:
                if p not in self._seen or self.program.function_at(p - 1) in unread:
                    self.ends["text", text].add("code not reached")
                    self.literals[text] += 1
        shift, callers = self.program.code_address, collections.defaultdict(set)
        for m in _CALL.finditer(self.program.code):
            target = m.start() + 5 + struct.unpack("<i", m.group(1))[0] + shift
            if target in self._inner:
                callers[target].add(self.program.function_at(m.start() + shift))
        known = set(functions) - unread
        direct = collections.defaultdict(set)
        for node, targets in self.edges.items() if self._inner else ():
            for target, _ in targets if node[0] == "text" else ():
                if target[0] == "up":
                    direct[target].add((node, 0))
        for f in self._inner:
            node = "up", "%x" % f
            if not callers[f]:  # (the part of a script that is done after an error: its values are those of the script)
                self._both_ends((16, direct[node], None), _NOT_UNDERSTOOD)
            elif not callers[f] <= known:  # it is not known what it receives, or where its result goes
                self._both_ends((16, {(node, 0)}, None), _NOT_UNDERSTOOD)
        for address, places in self.code.references.items() if unread else ():  # the variables that they use
            name = self.program.names.get(address - 8)
            if name and any(self.program.function_at(p - 1) in unread for p in places):
                self._both_ends((16, {(("name", name), 0)}, None), _NOT_UNDERSTOOD)
        # (the scripts that are not in the list of the functions are empty: one that calls others is always there)
        self.followed = len(functions)

    _fills, _inner, _destroy, _later_read = {}, frozenset(), frozenset(), None

    def _propagate(self):
        """First, the texts whose way is lost, e.g. in an instruction that is not followed: those that never arrive to
        a function, to a variable or to something known."""
        back = collections.defaultdict(list)
        for a, targets in self.edges.items():
            for b, _ in targets:
                back[b].append(a)
        queue = list({n for ends in (self.ends, self.changed_ends) for n, v in ends.items() if v} | self._given |
                     {n for n in back if n[0] in ("name", "g")})
        arrived = set(queue)
        while queue:
            for n in back.get(queue.pop(), ()):
                if n not in arrived:
                    arrived.add(n)
                    queue.append(n)
        for text in self.literals:
            if ("text", text) not in arrived:
                self.ends["text", text].add(_NOT_UNDERSTOOD)
        super()._propagate()

    def _call(self, e, p, name, arguments):
        self._given.update(n for a in arguments for n, _ in a[1])
        return super()._call(e, p, name, arguments)

    # --- one function ---

    def _function(self, start):
        name = self._now = self.program.scripts.get(start) or "%x" % start
        try:
            self._follow(name, start)
        except x86.UnknownInstruction:
            self.not_followed.append(name)

    def _follow(self, name, start):
        """Follows the values in a function; again, if it turns out that it also uses the places after another one."""
        for _ in range(9):
            low, left = self._spread.get(name), name in self._left
            self._follow_once(name, start, low)
            if self._spread.get(name) == low and (name in self._left) == left:
                return
        raise x86.UnknownInstruction(name)

    def _follow_once(self, name, start, low):
        blocks = _simpler(self._blocks(start), start, self._constant, self._destroy)
        registers = [None] * 16
        registers[x86.RSP] = "at", frozenset({("s", 0)})
        if name in self.by_name:
            registers[_RESULT] = "at", frozenset({("result", name)})
            stack = {_ARGUMENTS: ("list", 0)}
        else:
            above = "at", frozenset({("up", name)})
            for r in _GIVEN:
                registers[r] = above
            stack = {_ARGUMENTS: above, _ARGUMENTS + 8: above}
        states = {start: (registers, {}, stack)}
        order, needed = _order(blocks, start), None
        queue, waiting, rounds = [(0, start)], {start}, 0
        while queue:
            rounds += 1
            if rounds > 60 * len(blocks) + 200:
                raise x86.UnknownInstruction(name)  # (it does not end)
            at = heapq.heappop(queue)[1]
            waiting.discard(at)
            registers, wide, stack = states[at]
            state = list(registers), dict(wide), dict(stack)
            instructions, targets = blocks[at]
            for after, what in instructions:
                self._step(name, after, what, *state)
            if needed is None:
                base = state[0][x86.RSP], state[0][x86.RBP]
                needed = _needed(blocks, start, state[0], self._fills, self._later_read)
            self._leave(name, state, needed[at], low)
            for t in targets:
                if t < 0:
                    changed = self._caught(name, states, t, state, base, needed[t, "before"], low)
                elif (t, "before") in needed:  # (what the call replaces: only for the "catch" it is still there)
                    without = list(state[0]), dict(state[1]), dict(state[2])
                    self._leave(name, without, needed[t, "before"], low)
                    changed = self._meet(name, states, t, without)
                else:
                    changed = t in blocks and self._meet(name, states, t, state)
                if changed and t not in waiting:
                    waiting.add(t)
                    heapq.heappush(queue, (order[t], t))

    def _leave(self, name, state, needed, low):
        """Takes out of a state what is not read any more. low: where the places that an index can still reach begin."""
        for p, v in _leave_out(state, *needed):
            if low is not None and p >= low:
                for source, c in self._sources(v, {}):
                    node = "met", name, None, 4
                    self.edges[source].add((node, c))
                    self._left[name] = frozenset({(node, 0)})

    def _caught(self, name, states, target, state, base, needed, low):
        """Joins a state to the one that a "catch" finds (see _blocks): only the stack, as an error can come at any
        call, with rbp if it always is the same. base: rsp and rbp in the function. True if there is something new."""
        old, new = states.get(target), False
        registers = [None] * 16
        registers[x86.RSP] = base[0]
        registers[x86.RBP] = state[0][x86.RBP] if state[0][x86.RSP] == base[0] else base[1]  # (not in another "catch")
        if old and old[0][x86.RBP] != registers[x86.RBP]:
            registers[x86.RBP], new = _ANY, old[0][x86.RBP] != _ANY
            old[0][x86.RBP] = _ANY
        state = registers, {}, dict(state[2])
        self._leave(name, state, needed, low)
        return self._meet(name, states, target, state) or new

    def _blocks(self, start, ranges=None):
        """{address: ([(address after the instruction, what it does)], [where it goes next])}. ranges: where the pieces
        of the function are, if it is not one of those listed in the program."""
        code, shift = self.program.code, self.program.code_address
        catches = {} if ranges else self.program.catches.get(start, {})
        lines, starts, ends, ranges = [], {start}, {}, ranges or self.program.functions[start]
        tables = set()
        while True:  # (the table of a "switch" can be in another piece of the same function: then that one ends there)
            lines, before, wrong = [], set(tables), None
            for a, b in ranges:
                try:
                    piece, found = x86.read(code, a - shift, min([t for t in tables if a < t < b], default=b) - shift,
                                            shift)
                except x86.UnknownInstruction as e:
                    wrong = e
                    continue
                lines.append(piece)
                tables.update(t + shift for t in found)
            if tables == before or len(ranges) == 1:
                if wrong:
                    raise wrong
                break
        for t in tables:
            limit = min([x for x in tables if x > t] + [b for a, b in ranges if a < t < b] +
                        self.program.starts[bisect.bisect_right(self.program.starts, t):][:1] + [shift + len(code)])
            for v in struct.unpack_from("<%dI" % ((limit - t) // 4), code, t - shift):
                if not any(a <= v < b for a, b in ranges):
                    break
                ends.setdefault(t, set()).add(v)
                starts.add(v)
        for piece in lines:
            for _, after, what in piece:
                if what and what[0] in (x86.JUMP, x86.BRANCH):
                    starts.add(what[1])
                    starts.add(after + shift)
        for c, goes_on in catches.items():
            if goes_on is None:  # (there is another one inside, or it is in pieces)
                raise x86.UnknownInstruction(c)
            goes_on, inside = set(goes_on[0]), goes_on[1]
            catches[c] = goes_on, inside
            for (a, _), piece in zip(ranges, lines):
                goes_on.update(what[2][2] for _, _, what in piece if a == c and what and what[0] == x86.LEA and
                               what[2][0] == -2 and any(a <= what[2][2] < b for a, b in ranges))
            starts |= goes_on
        output = {}
        for (a, b), piece in zip(ranges, lines):
            current, open_ = [], a
            for i, (p, after, what) in enumerate(piece):
                p, after = p + shift, after + shift
                if p in starts and p != open_:
                    if open_ is not None:
                        output[open_] = current, [p]
                    current, open_ = [], p
                if open_ is None:
                    continue
                if what is None:
                    continue
                kind = what[0]
                if kind == x86.JUMP:
                    if what[2:]:
                        near = [w[2][2] for _, _, w in piece[max(0, i - 16):i] if w and w[0] == x86.LOAD and
                                w[3] == 4 and type(w[2]) is tuple and w[2][2] in ends]
                        if not near:
                            raise x86.UnknownInstruction(p)  # (it is not known where it goes)
                        output[open_] = current, sorted(ends[near[-1]])
                    elif what[1] is not None and any(a <= what[1] < b for a, b in ranges):
                        output[open_] = current, [what[1]]
                    else:  # another function, which will return to the one that called this
                        current += [(after, (x86.ADD, x86.RSP, 8)), (after, (x86.CALL, what[1])), (after, (x86.END,))]
                        output[open_] = current, []
                    open_ = None
                elif kind == x86.BRANCH:
                    output[open_] = current, [what[1], after]
                    current, open_ = [], None
                elif kind == x86.END and a in catches:
                    output[open_] = current + [(after, (x86.ADD, x86.RSP, _APART))], sorted(catches[a][0])
                    open_ = None
                elif kind == x86.END:
                    current.append((after, what))
                    output[open_] = current, []
                    open_ = None
                elif kind != x86.TESTED:
                    caught = ()
                    if kind == x86.CALL and catches:  # (after an error in a "catch": the one of an attempt around it)
                        caught = [-c for c in catches if c != a and (
                            any(x <= after <= y for x, y in catches[c][1]) or a in catches and all(
                                any(x <= w and z <= y for x, y in catches[c][1]) for w, z in catches[a][1]))]
                    if caught:  # the error can come before the call changes something, or after
                        output[open_] = current, [p + 1] + caught
                        current, open_ = [], p + 1
                    current.append((after, what))
                    if caught:
                        output[open_] = current, [after] + caught
                        current, open_ = [], after
            if open_ is not None:  # it goes on in the next piece, if there is one right after
                output[open_] = current, [b] if after == b and any(a == b for a, _ in ranges) else []
        for c in catches:  # it has a stack of its own, and receives the one of the function in rdx
            output[-c] = [(c, (x86.MOVE, x86.RDX, x86.RSP)), (c, (x86.ADD, x86.RSP, -_APART))] + [
                (c, (x86.LOST, r)) for r in (x86.RAX, x86.RCX, x86.R8, x86.R9, 10, 11)], [c]
            if any(t not in output for t in catches[c][0]):
                raise x86.UnknownInstruction(c)
        first = output[start][0]
        for i in range(2, len(first)):  # a big stack is prepared by a function: "rax = size; call; rsp -= rax"
            if first[i][1][:3] == (x86.SUM, x86.RSP, x86.RAX) and first[i - 1][1][0] == x86.CALL and \
                    first[i - 2][1][:2] == (x86.NUMBER, x86.RAX):
                first[i - 1:i + 1] = [(first[i][0], (x86.ADD, x86.RSP, -first[i - 2][1][2]))]
                break
        return output

    def _meet(self, name, states, target, state):
        """Joins a state to the one already known at an address. True if there is something new. Where two values with
        different origins meet, a node of the graph takes their place: what arrives later only adds an edge to it."""
        old = states.get(target)
        if old is None:
            states[target] = list(state[0]), dict(state[1]), dict(state[2])
            return True
        new = False
        for k in [k for k, w in old[2].items() if k not in state[2] and w[0] not in _POINTERS]:
            new |= self._set_aside(k, old[2])
        for part, mine in enumerate(old):
            for k, v in enumerate(state[0]) if part == 0 else state[part].items():
                w = mine[k] if part == 0 else mine.get(k)
                if w is v or w == v:
                    continue
                if part == 2 and (w is None or _aside(w) or _aside(v)) and v[0] not in _POINTERS and \
                        (w is None or w[0] not in _POINTERS):
                    new |= self._set_aside(k, mine, v)
                    continue
                if w is not None and v is not None and w[0] == v[0] == "is":
                    met = "met", name, target, part, k
                    for source, c in v[1]:
                        if source != met:
                            self.edges[source].add((met, c))
                    if (met, 0) in w[1]:
                        continue
                    for source, c in w[1]:
                        self.edges[source].add((met, c))
                    both = "is", frozenset({(met, 0)})
                else:
                    both = self._either(w, v)
                if both != w:
                    mine[k] = both
                    new = True
            for k, w in list(mine.items()) if part else ():
                if w and w[0] == "name" and k not in state[part]:
                    both = self._either(w, None)
                    if both != w:
                        mine[k] = both
                        new = True
        return new

    def _set_aside(self, place, stack, value=None):
        """A place of the stack used on only one of the ways that lead here: maybe it is not used any more (see
        _place), but the values it can still have are kept together. True if there is something new."""
        node, old = ("met", self._now, None, 2, place), stack.get(place)
        sources = self._sources(old, {}) | self._sources(value, {})
        for source, c in sources:
            if source != node:
                self.edges[source].add((node, c))
        if sources:
            stack[place] = "is", frozenset({(node, 0)})
        else:
            stack.pop(place, None)
        return stack.get(place) != old

    def _lost(self, value, stack):
        """A value, or the address of one, that goes where it is not followed: what is there stays as it is."""
        if value and value[0] == "list":
            sources = {(("argument", self._now, None), 0)}
        elif value and value[0] == "at" and any(p[0] == "s" or p[0] == "any" for p in value[1]):
            raise x86.UnknownInstruction(self._now)  # (what will be put there later would be lost too)
        else:
            sources = self._sources(value, stack)
        self._both_ends((16, sources, None), _NOT_UNDERSTOOD)

    def _gone(self, value, stack):
        """The same, for an address that becomes something else. Returns what it still is: inside the same thing."""
        if value and value[0] == "at":
            same = frozenset(p for p in value[1] if p[0] in ("in", "met", "up"))
            if len(same) < len(value[1]):
                self._lost(("at", value[1] - same), stack)
            return ("at", same) if same else None
        if value and value[0] in _ADDRESSES:
            self._lost(value, stack)
        return None

    def _either(self, a, b):
        """One value or the other: what is known of both."""
        if a == b:
            return a
        if a is None or b is None or a[0] != b[0] and "n" in (a[0], b[0]):
            more = b if a is None or a[0] == "n" and b is not None else a
            if more[0] != "name":
                return more
            a, b = more, ("name", "")  # (a function, or another one that is not known)
        if (a[0] == "list") != (b[0] == "list"):
            a, b = (("at", frozenset({("args", v[1])})) if v[0] == "list" else v for v in (a, b))
        if a[0] == b[0] == "at":
            both = a[1] | b[1]
            if len(both) <= _MANY:
                return "at", both
            self._lost(("at", both - a[1]), {})
            return a
        if a[0] == b[0] == "name":
            both = {n for v in (a, b) for n in (v[1] if type(v[1]) is tuple else (v[1],))}
            if len(both) > _NAMES:
                raise x86.UnknownInstruction(self._now)
            return "name", tuple(sorted(both))
        if a[0] in _HELD and b[0] in _HELD or a[0] == "at" and b[0] in _HELD or b[0] == "at" and a[0] in _HELD:
            a, b = (v if v[0] == "at" else ("is", self._sources(v, {})) for v in (a, b))
            if a[0] == b[0]:
                return "is", a[1] | b[1]
        if a[0] == b[0]:
            return a[0], None  # any number, any of the arguments
        more, less = (a, b) if _ORDER[a[0]] >= _ORDER[b[0]] else (b, a)
        if more[0] == "is" and less[0] == "at":  # the address of a value, or of something inside another one
            others = more[1] - {(p, 0) for p in less[1]}
            if not others:
                return less
            node = "met", self._now, None, 3, self._mixed.setdefault((self._now, others), len(self._mixed))
            for source, c in others:
                self.edges[source].add((node, c))
            return self._either(less, ("at", frozenset({node})))
        self._lost(less, {})
        return more

    # --- one instruction ---

    def _step(self, name, after, what, registers, wide, stack):
        kind = what[0]
        if kind == x86.LOAD:
            registers[what[1]] = self._load(name, after, what[2], what[3], registers, stack)
        elif kind == x86.LEA:
            registers[what[1]] = self._address(after, what[2], registers, stack)
        elif kind == x86.STORE:
            self._store(after, what[1], registers[what[2]], registers, stack, what[3])
        elif kind == x86.MOVE:
            registers[what[1]] = registers[what[2]]
        elif kind == x86.CALL:
            registers[x86.RAX] = self._called(name, after, what[1], registers, stack)
            for r in (x86.RCX, x86.RDX, x86.R8, x86.R9, 10, 11):
                registers[r] = None
        elif kind == x86.NUMBER:
            registers[what[1]] = "n", what[2]
        elif kind == x86.STORE_NUMBER:
            self._store(after, what[1], ("n", what[2]), registers, stack, what[3])
        elif kind == x86.LOST:
            registers[what[1]] = None
        elif kind == x86.SPOILED:
            a, b = registers[what[1]], None if what[2] is None else registers[what[2]] if type(what[2]) is int else \
                self._load(name, after, what[2], 8, registers, stack)
            registers[what[1]] = self._joined(a, b, stack)
        elif kind == x86.EITHER:
            a, b = registers[what[1]], self._load(name, after, what[2], what[3], registers, stack) \
                if type(what[2]) is tuple else registers[what[2]]
            if what[3] < 8:  # (half an address is not one any more)
                a, b = (v if v and v[0] in ("n", "name") else None for v in (a, b))
            registers[what[1]] = self._either(a, b)
        elif kind == x86.KEEP:
            v = registers[what[2]]
            registers[what[1]] = v if v and v[0] in ("n", "name") else None
        elif kind == x86.ADD:
            registers[what[1]] = self._moved(registers[what[1]], what[2], after, stack)
        elif kind == x86.SUM:
            registers[what[1]] = self._sum(registers[what[1]], registers[what[2]], what[3], after, stack)
        elif kind == x86.TIMES:
            v = registers[what[2]]
            registers[what[1]] = ("n", v[1] and v[1] * what[3]) if v and v[0] == "n" else None
        elif kind == x86.LOAD16:
            wide[what[1]] = self._load(name, after, what[2], 8, registers, stack)
            self._second(what[1], self._beside(what[2], registers, stack) if what[3] == 16 else None, wide)
        elif kind == x86.STORE16:
            base, index, number = what[1]
            self._store(after, what[1], wide.get(what[2]), registers, stack, 8)
            second = wide.get(what[2] + 16)
            if what[3] == 16 and (second or self._beside(what[1], registers, stack)):
                self._store(after, (base, index, number + 8), second, registers, stack, 8)
        elif kind == x86.MOVE16:
            wide[what[1]] = wide.get(what[2])
            self._second(what[1], wide.get(what[2] + 16), wide)
        elif kind == x86.LOST16:
            wide[what[1]] = "n", 0
            self._second(what[1], None, wide)
        elif kind == x86.PUT16:
            wide[what[1]] = registers[what[2]]
            self._second(what[1], None, wide)
        elif kind == x86.SPOILED16:
            second = self._load(name, after, what[2], 8, registers, stack) if type(what[2]) is tuple else \
                wide.get(what[2])
            self._second(what[1], second, wide)
        elif kind == x86.TAKE16:
            registers[what[1]] = wide.get(what[2])
        elif kind == x86.PUSH:
            registers[x86.RSP] = self._moved(registers[x86.RSP], -8, after, stack)
            self._store(after, (x86.RSP, x86.NONE, 0), None if what[1] is None else registers[what[1]], registers,
                        stack, 8)
        elif kind == x86.POP:
            if what[1] is not None:
                registers[what[1]] = self._load(name, after, (x86.RSP, x86.NONE, 0), 8, registers, stack)
            registers[x86.RSP] = self._moved(registers[x86.RSP], 8, after, stack)
        elif kind == x86.COPY:
            count = registers[x86.RCX] if what[2] else ("n", 1)
            self._copy(name, after, count[1] * what[1] if count and count[0] == "n" and count[1] else 0,
                       registers, stack)
        elif kind == x86.END and name not in self.by_name:
            v = registers[x86.RAX]
            if v and v[0] == "at":
                v = "at", frozenset(p for p in v[1] if p[0] != "s")
            self._write(("up", name), self._sources(v, stack), stack)

    @staticmethod
    def _second(x, value, wide):
        """The second half of an xmm register: another address or value, if it is one."""
        if value and value[0] in _TRACKED:
            wide[x + 16] = value
        else:
            wide.pop(x + 16, None)

    def _beside(self, memory, registers, stack):
        """What is 8 bytes after the first 8 of a memory of the stack, if it is an address or a value."""
        base, index, number = memory
        v, output = registers[base] if base >= 0 and index == x86.NONE else None, None
        for place in v[1] if v and v[0] == "at" else ():
            found = stack.get(place[1] + number + 8) if place[0] == "s" else None
            if found and found[0] in _TRACKED:
                output = self._either(output, found)
        return output

    def _joined(self, a, b, stack):
        """The result of an operation: something of the values that were there."""
        held = [v for v in (v if v and v[0] == "is" else self._gone(v, stack) for v in (a, b)) if v]
        if held:
            return self._either(*held) if len(held) == 2 else held[0]
        return ("n", None) if a and a[0] == "n" else None

    def _sum(self, a, b, sign, after, stack):
        """a + b, or a - b."""
        a, b = (None if v and v[0] == "at" and w and w[0] in _TRACKED and all(p[0] == "up" for p in v[1]) else v
                for v, w in ((a, b), (b, a)))  # (a number, then: only one of the two is an address)
        if sign > 0 and not (a and a[0] in _TRACKED):
            a, b = b, a
        if b and b[0] == "n" and b[1] is not None:
            return self._moved(a, b[1] * sign, after, stack)
        kind = a and a[0]
        if sign > 0 and not (b and b[0] in _TRACKED):  # an address and a number that is not known
            if kind == "list":
                return "list", None
            if kind == "text" or kind == "is":
                return a
            if kind == "at":
                places = frozenset(("any", p[1]) if p[0] == "s" else ("args", None) if p[0] == "args" else p
                                   for p in a[1] if p[0] in _WIDE)
                self._spread_from(places)
                if len(places) < len(a[1]):
                    self._lost(("at", a[1] - places), stack)
                return ("at", places) if places else None
        return self._joined(a, b, stack)

    def _moved(self, value, number, after, stack):
        """An address plus a number."""
        if value is None or not number:
            return value
        kind = value[0]
        if kind == "list" or kind == "n":
            return value if value[1] is None else (kind, value[1] + number)
        if kind == "is":  # (inside what it refers to)
            return value
        if kind != "at":
            return self._gone(value, stack)
        places = set()
        for p in value[1]:
            if p[0] == "s" or p[0] == "any":
                places.add((p[0], p[1] + number))
            elif p[0] == "g":
                self._constant(p[1] + number, after)
                places.add(("g", p[1] + number))
            elif p[0] == "args":
                places.add(("args", None if p[1] is None else p[1] + number))
            elif p[0] in ("in", "met", "up"):
                places.add(p)
            elif not 0 < number < 16:  # (otherwise it is the other half of the value)
                self._lost(("at", frozenset({p})), stack)
        self._spread_from(places)
        return ("at", frozenset(places)) if places else None

    def _spread_from(self, places):
        """Takes note of the first place of the stack among those that an index can reach: see _follow."""
        for p in places:
            if p[0] == "any" and p[1] < self._spread.get(self._now, 1 << 40):
                self._spread[self._now] = p[1]

    def _constant(self, address, after):
        """The text of a constant, seen while following the code."""
        text = self.code.constants.get(address)
        if text is not None and after not in self._seen:
            self._seen.add(after)
            self.literals[text] += 1
        return text

    def _indexed(self, memory, after, registers, stack):
        """The address that a memory has, when a register of it is an index."""
        base, index, number = memory
        i = registers[index]
        return self._sum(self._moved(registers[base] if base >= 0 else None, number, after, stack),
                         i if i and (i[0] in _TRACKED or i[0] == "n") else ("n", None), 1, after, stack)

    def _address(self, after, memory, registers, stack):
        base, index, number = memory
        if index != x86.NONE:
            return self._indexed(memory, after, registers, stack)
        if base != x86.ADDRESS:
            return self._moved(registers[base], number, after, stack)
        if self.code.game_text(number) is not None and number not in self.code.constants:
            return "text", number, after
        if self.program.code_address <= number < self.program.code_address + self.program.code_size:
            script = self.program.scripts.get(number)
            return ("code", script) if script else None
        self._constant(number, after)
        return "at", frozenset({("g", number)})

    def _load(self, name, after, memory, size, registers, stack):
        base, index, number = memory
        if index != x86.NONE:
            v, number = self._indexed(memory, after, registers, stack), 0
        elif base == x86.ADDRESS:
            if size < 8:
                found = self.program.names.get(number - 8) if size == 4 else None
                return ("name", found) if found else None
            self._constant(number, after)
            return "is", self._read(("g", number), stack)
        else:
            v = registers[base]
        kind = v and v[0]
        if kind == "list":
            return "at", frozenset({("argument", name, None if v[1] is None else (v[1] + number) // 8)})
        if kind == "is":
            if size < 4:  # its letters are read
                self._lost(v, stack)
            return v if size == 8 else None
        if kind == "text":
            self._gone(v, stack)
        if kind != "at":
            return None
        every = []
        for place in v[1]:
            if place[0] == "s":
                every.append(stack.get(place[1] + number))
            elif place[0] == "any":
                every += [v for p, v in stack.items() if place[1] <= p < _end(place[1])]
                every += [("is", self._left[self._now])] if self._now in self._left else []
            elif size < 8:
                every.append(None)
            elif place[0] == "g":
                self._constant(place[1] + number, after)
                every.append(("is", self._read(("g", place[1] + number), stack)))
            elif place[0] == "args":
                i = None if place[1] is None else (place[1] + number) // 8
                every.append(("at", frozenset({("argument", name, i)})))
            elif place[0] == "up":  # (the value, or its address)
                every.append(("at", frozenset({place})))
            elif not number or place[0] == "in" or place[0] == "met":
                every.append(("is", self._read(place, stack)))
            elif 0 < number < 16:  # the other half of the value
                every.append(None)
            else:
                self._lost(("at", frozenset({place})), stack)
        output = functools.reduce(self._either, every) if every else None
        return output if size == 8 or output and output[0] in ("name", "n") else None

    def _store(self, after, memory, value, registers, stack, size):
        base, index, number = memory
        if index != x86.NONE:
            v, number = self._indexed(memory, after, registers, stack), 0
        elif base == x86.ADDRESS:
            v, number = ("at", frozenset({("g", number)})), 0
        else:
            v = registers[base]
        if v is None or v[0] != "at":
            if size == 8:
                self._lost(value, stack)
            return
        places = v[1]
        for place in places:
            if place[0] == "any" or place[0] == "args":
                raise x86.UnknownInstruction(self._now)
            if place[0] == "s":
                slot = place[1] + number
                if size != 8 and (value is None or value[0] != "name"):
                    if value == ("n", _UNDEFINED) and slot - 12 in stack:
                        stack[slot - 12] = _EMPTY  # (this is its type)
                    elif slot in stack and len(places) == 1:  # (half of what was there is not there any more)
                        stack[slot] = "n", None
                elif value is None or value[0] == "n":  # (a number is what an empty value starts with)
                    if len(places) == 1:
                        stack[slot] = NOTHING
                elif len(places) == 1:
                    stack[slot] = value
                else:
                    stack[slot] = self._either(stack.get(slot), value)
            elif size == 8 and value and value[0] == "is" and (not number or place[0] in ("in", "g", "up")):
                self._write(("g", place[1] + number) if place[0] == "g" else place, value[1], stack)
            elif size == 8 and value:
                if value[0] == "at":  # what is there, not the list of the functions that are running
                    held = frozenset().union(*(self._read(p, stack) if p[0] == "args" else {(p, 0)}
                                               for p in value[1] if p[0] not in ("s", "in", "any")))
                    if place[0] != "g" and any(p[0] in ("s", "in", "any") for p in value[1]):
                        self._lost(value, stack)
                    self._write(place, held, stack)
                else:
                    self._lost(value, stack)

    def _copy(self, name, after, length, registers, stack):
        """Some bytes go from the address in RSI to the one in RDI, 0 if it is not known how many."""
        a, b = registers[x86.RSI], registers[x86.RDI]
        if a and b and a[0] == b[0] == "at" and 0 < length <= _LIST and not length % 8:
            values = [self._load(name, after, (x86.RSI, x86.NONE, i), 8, registers, stack)
                      for i in range(0, length, 8)]
            for i, value in enumerate(values):
                self._store(after, (x86.RDI, x86.NONE, 8 * i), value, registers, stack, 8)
        else:
            self._gone(a, stack)
            self._gone(b, stack)
        registers[x86.RSI] = registers[x86.RDI] = registers[x86.RCX] = None

    # --- values ---

    def _read(self, place, stack):
        """Where the value at a place comes from."""
        kind = place[0]
        if kind == "args":
            return frozenset({(("argument", self._now, None if place[1] is None else place[1] // 8), 0)})
        if kind == "any":
            return self._left.get(self._now, frozenset()).union(*(
                self._read(("s", p), stack) for p in stack if place[1] <= p < _end(place[1])))
        if kind == "s" or kind == "in":
            v = stack.get(place[1])
            if v is None:  # never used
                return frozenset()
            if v[0] == "at":  # (an address, or the value that is there)
                return frozenset((p, 0) for p in v[1] if p[0] == "up" or p[0] == "met")
            return self._sources(v, stack)
        if kind == "g":
            text = self.code.constants.get(place[1])
            if text is not None:
                return frozenset({(("text", text), 0)})
            if self._fixed(place[1]):
                return frozenset()
        return frozenset({(place, 0)})

    def _fixed(self, address):
        """True if the program holds a value there from the start: a number, "undefined"... that never changes."""
        known = self._known.get(address)
        if known is None:
            p = self.program.position(address)
            known = self._known[address] = p is not None and any(self.program.data[p:p + 16])
        return known

    def _sources(self, value, stack):
        """Where a value comes from, given itself or its address."""
        if value is None:
            return frozenset()
        kind = value[0]
        if kind == "at":
            output = frozenset()
            for place in value[1]:
                output |= self._read(place, stack)
            return output
        if kind == "is":
            return value[1]
        if kind == "text":
            self._took(value)
            return frozenset({(("text", value[1]), 0)})
        if kind == "code":
            return frozenset({(("function", value[1]), 0)})
        return frozenset()

    def _took(self, value):
        """The instruction with the address of a text put it in a value: it is the one to change."""
        if not self._constants_now:  # (without a constant: it is not known how to change it)
            self.literals[value[1]] += 1
            self.ends["text", value[1]].add(_NOT_UNDERSTOOD)
        elif value[2] not in self.code.uses[value[1]]:
            self.code.uses[value[1]].append(value[2])

    def _write(self, place, sources, stack, whole=False):
        """Puts a value in a place. whole: instead of what was there."""
        kind = place[0]
        if kind == "s" or kind == "in":
            old = stack.get(place[1])
            before = old[1] if old and old[0] == "is" else frozenset()
            if kind == "in":  # in a list that is also elsewhere
                self._put((16, sources, None), (16, before, None))
            stack[place[1]] = "is", sources if whole and kind == "s" else before | sources
        elif kind == "any" or kind == "args":
            raise x86.UnknownInstruction(self._now)
        elif kind == "met":  # (inside a value)
            self._both_ends((16, sources, None), _NOT_UNDERSTOOD)
        elif sources and not (kind == "g" and (place[1] in self.code.constants or self._fixed(place[1]))):
            for source, c in sources:
                if source != place:
                    self.edges[source].add((place, c))

    # --- calls ---

    def _called(self, name, after, target, registers, stack):
        """What a call does with the values it receives; returns its result."""
        top = registers[x86.RSP]
        top = next(iter(top[1]))[1] if top and top[0] == "at" and len(top[1]) == 1 else None
        given = [registers[r] for r in _GIVEN]
        if top is not None:
            given += [stack.get(top + 0x20), stack.get(top + 0x28)]
        called = next((v[1] for v in given if v and v[0] == "name"), None)
        script = self.program.scripts.get(target)
        function = script or given[4:] and given[4] and given[4][0] == "name"  # (otherwise a name is a variable's)
        if target is not None and not script and not called and top is not None and given[4] and \
                given[4][0] == "at" and given[3] and given[3][0] == "n":
            called = self._name(target)
        for p in (0x20, 0x28):
            if top is not None and stack.get(top + p, (None,))[0] == "name":
                del stack[top + p]
        count = given[3][1] if given[3] and given[3][0] == "n" else None
        if count is not None and not 0 <= count < 1000:
            count = None
        if count is None and (given[3] is None or given[3][0] == "n") and (function or any(
                self._is_list(v, stack) for v in given[4:])):
            count = -1  # (there are arguments, but not how many)
        if script or called or target not in self._compares:
            for k, v in enumerate(given[4:] if script or called or count else ()):
                arguments = self._arguments(v, count, stack)
                if arguments is None:
                    continue
                if script or called:
                    names = called if not script and type(called) is tuple else (script or called,)
                    output = frozenset().union(*(self._call(None, after, n or "an unknown function", arguments)
                                                 for n in names))
                elif count:
                    output = ("result", after)
                    # the function is just before its arguments (then the first two are the objects), or it is the first
                    held = frozenset().union(*(self._sources(x, stack) for x in (given[4:5] if k else given[:2])))
                    if held:
                        self._later(after, held, arguments, output)
                    else:
                        for a in arguments:
                            self._both_ends(a, "given to an unknown function")
                    output = frozenset({(output, 0)})
                for p in (0x20, 0x28):  # (they are not there any more for the next call)
                    if stack.get(top + p, (None,))[0] == "at":
                        del stack[top + p]
                if given[2] and given[2][0] == "at":
                    for place in given[2][1]:
                        self._write(place, output, stack, whole=len(given[2][1]) == 1)
                    return given[2]
                return "is", output
        if count and function and any(v and v[0] in ("at", "list") for v in given[4:]):
            raise x86.UnknownInstruction(self._now)  # (it has arguments, but they are not where they should be)
        if script:  # called without arguments
            return "at", frozenset({("result", script)})
        given = given[:4]
        if not called:
            used = self._receives(target)
            given = [v if used >> r & 1 else None for r, v in zip(_GIVEN, given)]
        if called and (type(called) is str and called.startswith("@@") or
                       called not in [v[1] for v in given if v and v[0] == "name"]):
            return None  # a function of GameMaker called without arguments
        if not called and target in self._variable or type(called) is tuple and "" in called:
            raise x86.UnknownInstruction(self._now)  # (it is not known which variable)
        if type(called) is tuple:  # (one of these variables: here they are the same one)
            node = "name", " | ".join(called)
            for n in called:
                self.edges[node].add((("name", n), 0))
                self.edges["name", n].add((node, 0))
        elif called:
            node = "name", called
        if called:  # a variable: its object, its name, the index, and the place of the value to read or to write
            named = next(i for i, v in enumerate(given) if v and v[0] == "name")
            i, value = next(((i, v) for i, v in reversed(list(enumerate(given))) if i > named and v and (
                v[0] == "at" or v[0] == "is" and v[1])), (None, None))
            if value:
                if target is not None:
                    self._variable.add(target)
                if target not in self._fills:
                    self._write(node, self._sources(value, stack), stack)
                if self._fills.get(target, i) == i:
                    if value[0] == "is":  # (inside something that is not clear)
                        self._put((16, frozenset({(node, 0)}), None), (16, value[1], None))
                    for place in value[1] if value[0] == "at" else ():
                        if target in self._fills or place[0] not in ("any", "args", "met"):
                            self._write(place, frozenset({(node, 0)}), stack,
                                        target in self._fills and len(value[1]) == 1)
            return "at", frozenset({node})
        arguments = next((v for v in given[1:] if v and v[0] == "list"), None)
        if arguments and given[0] and given[0][0] == "at":  # an object with a copy of the list of the arguments
            for place in given[0][1]:
                if place[0] == "s":
                    stack[place[1]] = stack[place[1] + 8] = arguments
            return given[0]
        values = [v for v in given if v and v[0] in ("at", "is", "text", "code")]
        every, listed = values, []
        for count, v in zip(given, given[1:]):  # how many addresses, and where they are: e.g. the parts of a text
            if count and count[0] == "n" and count[1] and self._is_list(v, stack) and v in values:
                listed = self._arguments(v, count[1] if 0 < count[1] < 1000 else None, stack) or []
                values = [w for w in values if w is not v] if listed else values
        if top is not None and given[2] and given[2][0] == "n" and given[3] and given[3][0] == "at":
            for i in range(min(given[2][1] or 0, 10000) - 1):  # a list written in the code: one after the other
                v = stack.get(top + 0x20 + 8 * i)
                if v and v[0] == "at":
                    values.append(v)
        if arguments:  # (what it does with them is not known)
            self._lost(arguments, stack)
        if not values:
            for a in listed:
                self._both_ends(a, "given to an unknown function")
            return None
        if target in self._numbers:  # the place of the result has no text
            if len(values) > 2 and values[0][0] == "at" and len(values[0][1]) == 1:
                kind, place = next(iter(values[0][1]))[:2]
                if kind == "s":
                    stack[place] = "is", frozenset()
            return values[0] if len(values) > 1 else None
        if target in self._compares:
            self._two[target] += 1 if len(values) > 1 else -1
            if target in self._orders or after in self._orders:
                return None
            if len(values) > 1:
                a, b = ((16, self._sources(v, stack), None) for v in values[:2])
                self._compared(a, b)
            elif target in self._pairs:  # with something that is not known
                self._both_ends((16, self._sources(values[0], stack), None), "compared")
            return None
        if target in self._inner:  # all that it can reach, also through a structure of addresses
            node = "up", "%x" % target
            sources, places = self._reached(every, stack)
            self._write(node, sources, stack)
            for place in places:
                if place != node:
                    self._write(place, frozenset({(node, 0)}), stack)
            return "is", frozenset({(node, 0)})
        for v in values:
            for place in v[1] if v[0] == "at" else ():  # a structure with the addresses of other values
                if place[0] == "s" and (stack.get(place[1]) or (None,))[0] == "at":
                    self._both_ends((16, self._reached([("at", frozenset({place}))], stack)[0], None),
                                    "given to an unknown function")
        filled = self._fills.get(target, 0)
        if given[filled] in values:  # the first one, unless it is known that it puts its result in another one
            values.remove(given[filled])
            values.insert(0, given[filled])
        first = values[0]
        if first[0] != "at":  # inside this value: each of the others can be put there, or taken from there
            sources = self._sources(first, stack)
            for a in listed:
                self._put(a, (16, sources, None))
            for v in values[1:]:
                self._put((16, self._sources(v, stack), None), (16, sources, None))
                for place in v[1] if v[0] == "at" and sources else ():
                    if place[0] == "s" and (stack.get(place[1]) or (None,))[0] not in _ADDRESSES:
                        self._write(place, sources, stack)
            return "is", sources
        if len(first[1]) > 1:  # an argument, or "undefined" if the script did not receive it: that one never changes
            some = frozenset(p for p in first[1] if p[0] != "g")
            first = ("at", some) if some else first
        if len(values) == 1 and not listed:  # e.g. the element of a list: a place inside the same one
            return "at", frozenset(("in", p[1]) if p[0] == "s" else p for p in first[1])
        sources = frozenset().union(*(self._sources(v, stack) for v in values[1:]), *(a[1] for a in listed))
        if target in self._joins or len(listed) > 1:
            sources = frozenset((n, CHANGED) for n, _ in sources)
        if target is not None:
            for i, v in enumerate(given):
                if v and v[0] == "at":
                    self._place(target, i, v, stack)
        whole = target in self._fills and len(first[1]) == 1
        if target in self._joins:  # a text, not something inside a list
            first = "at", frozenset(("s", p[1]) if p[0] == "in" else p for p in first[1])
        for place in first[1]:
            self._write(place, sources, stack, whole)
        return first

    def _reached(self, values, stack):
        """(where the values come from, the places) that can be reached from some addresses: those of a structure of
        the stack that has others are also followed."""
        sources, places, queue = frozenset(), set(), list(values)
        while queue:
            v = queue.pop()
            if v[0] != "at":
                sources |= self._sources(v, stack)
                continue
            for place in v[1] - places:
                places.add(place)
                sources |= self._read(place, stack)
                p = place[1] if place[0] == "s" and (stack.get(place[1]) or (None,))[0] == "at" else None
                while p is not None and p < place[1] + _LIST and p in stack:
                    queue.append(stack[p])
                    p += 8
        return sources, {p for p in places if p[0] != "s" or (stack.get(p[1]) or (None,))[0] not in _ADDRESSES}

    def _receives(self, target, depth=0):
        """Which of the registers of the arguments a function reads, one bit each: the others only have what was left
        there."""
        every = sum(1 << r for r in _GIVEN)
        if target is None or depth > 4:
            return every
        if target not in self._params:
            self._params[target] = every  # (if it calls itself)
            blocks = self._small(target)
            if blocks is None:
                return every
            if _any_number(blocks, target):
                self._varied.add(target)
            first = {}
            for at, (instructions, _) in blocks.items():
                read = written = 0
                for _, what in instructions:
                    reads, writes = _touched(what)
                    if what[0] == x86.CALL:
                        reads = self._receives(what[1], depth + 1) if reads & ~written & every else 0
                        if what[1] in self._varied:  # (what this function did not put there is not for it)
                            reads &= 1 << x86.RCX
                    read |= reads & ~written
                    written |= writes
                first[at] = read, written
            read, written = first[target]
            self._params[target] = (read | _read_after(blocks, first)[target] & ~written) & every
        return self._params[target]

    def _puts(self, target, depth=0):
        """In which of the addresses that it receives a function could put something, one bit each: also when it is not
        sure, but not where it only reads."""
        every = sum(1 << r for r in _GIVEN)
        if target in self._written:
            return self._written[target]
        blocks = self._small(target) if depth < 5 else None
        if blocks is None:
            return every
        self._written[target] = every  # (if it calls itself)
        states, queue = {target: [1 << r if r in _GIVEN else 0 for r in range(16)]}, {target}
        kept = output = 0  # kept: the addresses that it also puts in the stack
        while queue:
            at = min(queue)
            queue.discard(at)
            held, was = list(states[at]), kept  # held: the addresses that each register can have
            for _, what in blocks[at][0]:
                kind = what[0]
                memory = _held(held, what[1]) if len(what) > 1 and type(what[1]) is tuple else 0
                if kind in _PUTS:
                    output |= memory
                    if kind == x86.STORE and what[3] == 8:
                        output, kept = (output | held[what[2]], kept) if memory else (output, kept | held[what[2]])
                elif kind == x86.PUT16:
                    output |= held[what[2]]
                elif kind == x86.PUSH and what[1] is not None:
                    kept |= held[what[1]]
                elif kind == x86.COPY:
                    output |= held[x86.RDI]
                elif kind == x86.CALL:
                    put, given = self._puts(what[1], depth + 1), [held[r] for r in _GIVEN]
                    for r, addresses in zip(_GIVEN, given):
                        output |= addresses if put >> r & 1 else 0
                        held[r] = 0
                    held[x86.RAX] = functools.reduce(int.__or__, given)
                elif kind in _WRITES and what[1] is not None and what[1] != x86.RSP:
                    source, new = what[2] if len(what) > 2 else None, 0
                    if type(source) is tuple:
                        inside = _held(held, source)
                        new = inside if kind == x86.LEA else 0 if inside else kept
                    elif type(source) is int and kind in (x86.MOVE, x86.SUM, x86.EITHER, x86.SPOILED):
                        new = held[source]
                    elif kind == x86.POP:
                        new = kept
                    held[what[1]] = new | (held[what[1]] if kind in _CHANGES else 0)
            for t in blocks[at][1]:
                old = states.get(t)
                new = held if old is None else [a | b for a, b in zip(old, held)]
                if t in blocks and new != old:
                    states[t] = new
                    queue.add(t)
            if kept != was:  # (it can be read anywhere)
                queue.update(states)
        self._written[target] = output & every
        return self._written[target]

    def _small(self, target):
        """The blocks of a function, also of one of the smallest: those that do not use the stack are not listed in the
        program. None if they can't be read."""
        code, starts = self.program.code_address, self.program.starts
        if target is None or not code <= target < code + self.program.code_size:
            return None
        ranges = self.program.functions.get(target)
        if not ranges:
            ranges = [(target, min(starts[bisect.bisect_right(starts, target):][:1] + [target + 4096]))]
        try:
            return self._blocks(target, ranges)
        except x86.UnknownInstruction:
            return None

    def _name(self, target):
        """The name of the function of GameMaker that a function calls, if it does little else (some have one of their
        own for the scripts, and are called without their number)."""
        if target not in self._names:
            names, pieces_, calls = set(), self.program.functions.get(target, ()), 0
            shift = self.program.code_address
            for start, end in pieces_:
                try:
                    lines = x86.read(self.program.code, start - shift, end - shift, shift)[0]
                except x86.UnknownInstruction:
                    lines = ()
                called = [what[1] for _, _, what in lines if what and (what[0] == x86.CALL or
                                                                       what[0] == x86.JUMP and what[1] is None)]
                calls += len(called)
                names |= {self.code.registered.get(t) for t in called}
            names.discard(None)
            self._names[target] = names.pop() if len(names) == 1 and calls < 8 else None
        return self._names[target]

    def _filling(self, least):
        """{function: which of the addresses that it receives is that of a place where it puts a value}: it was often
        empty before; or, for a function on a variable, its value is always read after."""
        output = {}
        for (t, i), n in sorted(self._fresh.items(), key=lambda x: (-x[1] / self._used[x[0]], x[0])):
            if n > self._used[t, i] * (0.5 if i else least) and self._puts(t) >> _GIVEN[i] & 1:
                output.setdefault(t, i)  # (usually it is the first one)
        every, later = collections.Counter(), collections.Counter()
        for t, i, read in self._later_read:
            if t in self._variable:
                every[t, i] += 1
                later[t, i] += read
        output.update({t: i for (t, i), n in later.items() if i and n > every[t, i] * 0.9})
        self._counted_later = every, later
        return output

    def _place(self, target, i, value, stack):
        """Counts how many times a function finds an empty place where it could put a value (see _follow_all)."""
        if len(value[1]) == 1 and i < len(_GIVEN):
            kind, place = next(iter(value[1]))[:2]
            if kind == "s":
                self._used[target, i] += 1
                v = stack.get(place, _EMPTY)
                self._fresh[target, i] += v == _EMPTY or _aside(v)

    def _later(self, after, held, arguments, result):
        """A call of a function that is in a variable (see _resolve_calls), once for each instruction."""
        old = self._sites.get(after)
        if old is None:
            self._sites[after] = old = [set(), [], result]
        old[0] |= held
        while len(old[1]) < len(arguments):
            old[1].append((16, frozenset(), None))
        for i, a in enumerate(arguments):
            old[1][i] = 16, old[1][i][1] | a[1], None

    def _resolve_calls(self):
        self.calls += [(frozenset(held), arguments, result) for held, arguments, result in self._sites.values()]
        super()._resolve_calls()

    @staticmethod
    def _is_list(value, stack):
        """True for the address of a list of addresses, or for the arguments of the script."""
        return value and (value[0] == "list" or value[0] == "at" and all(
            p[0] == "s" and (stack.get(p[1]) or (None,))[0] == "at" for p in value[1]))

    def _arguments(self, value, count, stack):
        """The values of a list of addresses in the stack, or None if it is not one."""
        if value and value[0] == "list" and count:  # those that the script received
            first = None if value[1] is None or count < 0 else value[1] // 8
            return [(16, frozenset({(("argument", self._now, first if first is None else first + i), 0)}), None)
                    for i in range(count if count > 0 else _LIST // 8)]
        if not value or value[0] != "at" or count is None:
            return None
        if count and value[1] and all(p[0] == "up" for p in value[1]):
            return [(16, frozenset((p, 0) for p in value[1]), None)] * (count if count > 0 else _LIST // 8)
        starts = [p[1] for p in value[1] if p[0] == "s"]
        if len(starts) < len(value[1]):
            return None
        slots = range(count if count >= 0 else _LIST // 8)
        if count and not any((stack.get(start + 8 * i) or (None,))[0] in _ADDRESSES for start in starts for i in slots):
            return None
        if count > 0:  # an address made of something that is not clear
            for v in (stack.get(start + 8 * i) for start in starts for i in slots):
                if v and v[0] == "is":
                    self._lost(v, stack)
        output = [(16, frozenset().union(*(self._sources(v, stack) for v in (
            stack.get(start + 8 * i) for start in starts) if v and (
                v[0] in _ADDRESSES or count < 0 and v[0] == "is"))), None) for i in slots]
        while count < 0 and output and not output[-1][1]:
            output.pop()
        return output


def _order(blocks, start):
    """{address: its number}, where a block comes before those it leads to (except for the loops)."""
    seen, done, path = {start}, [], [(start, iter(blocks[start][1]))]
    while path:
        at, following = path[-1]
        for t in following:
            if t in blocks and t not in seen:
                seen.add(t)
                path.append((t, iter(blocks[t][1])))
                break
        else:
            done.append(at)
            path.pop()
    return {at: i for i, at in enumerate(reversed(done))}


@functools.lru_cache(1 << 16)
def _touched(what):
    """The registers that an instruction reads and those it writes, one bit each (from bit 16 on, the xmm ones)."""
    kind, reads, writes = what[0], 0, 0
    if kind == x86.CALL:
        return 0b1100001110, 0b111100000111 | 0b111111 << 16  # (rcx is also read; rsp is never lost)
    for m in what[1:3]:
        if type(m) is tuple:  # a memory
            reads |= (1 << m[0] if m[0] >= 0 else 0) | (1 << m[1] if m[1] >= 0 else 0)
    if kind in _WRITES and what[1] is not None:
        writes = 1 << what[1]
        reads |= writes if kind in _CHANGES else 0
    elif kind in _WRITES16:
        writes = 1 << 16 + what[1]
        reads |= writes if kind == x86.SPOILED16 else 0
    elif kind == x86.END:
        reads = 1 << x86.RAX
    elif kind == x86.COPY:
        reads = 1 << x86.RSI | 1 << x86.RDI | 1 << x86.RCX
    elif kind == x86.PUSH and what[1] is not None:
        reads |= 1 << what[1]
    if kind in (x86.STORE, x86.MOVE, x86.KEEP, x86.SUM, x86.TIMES, x86.PUT16) or \
            kind in (x86.EITHER, x86.SPOILED) and type(what[2]) is int:
        reads |= 1 << what[2]
    elif kind in (x86.STORE16, x86.MOVE16, x86.TAKE16) or kind == x86.SPOILED16 and type(what[2]) is int:
        reads |= 1 << 16 + what[2]
    return reads, writes


def _end(place):
    """Where the part of the stack of a function ends, or that of its "catch" (see NativeAnalysis._blocks): a list that
    is there does not go on in what the function received."""
    return next((end for end in (-_APART, 0) if place < end), 1 << 62)


def _aside(value):
    """True for a place of the stack where there is nothing on one of the ways that lead there (see _set_aside)."""
    return value[0] == "is" and value[1] != frozenset() and all(
        n[0] == "met" and n[2] is None and n[3] == 2 for n, _ in value[1])


def _held(registers, memory):
    """What the registers of a memory have, one bit each."""
    base, index, _ = memory
    return (registers[base] if base >= 0 else 0) | (registers[index] if index >= 0 else 0)


def _any_number(blocks, start):
    """Whether a function takes any number of arguments, like the one that writes a message: it puts all the registers
    of the arguments in the stack of who calls it, even those without one, and takes the address of that place."""
    kept, moved = set(), 0
    for _, what in blocks[start][0]:
        if what[0] == x86.STORE and what[1][:2] == (x86.RSP, x86.NONE):
            kept.add((what[1][2] + moved, what[2]))
        elif what[0] == x86.PUSH:
            moved -= 8
        elif what[0] == x86.ADD and what[1] == x86.RSP:
            moved += what[2]
    return kept >= {(16, x86.RDX), (24, x86.R8), (32, x86.R9)} and any(
        what[0] == x86.LEA and what[2][:2] == (x86.RSP, x86.NONE) and what[2][2] + moved in (16, 24, 32)
        for instructions, _ in blocks.values() for _, what in instructions)


def _read_after(blocks, first):
    """{address of a block: what is read after it}, one bit for each thing. first: {address: (what it reads, what it
    writes)}, where a thing written first does not count as read."""
    before = collections.defaultdict(list)
    for at, (_, targets) in blocks.items():
        for t in targets:
            if t in blocks:
                before[t].append(at)
    after, queue = dict.fromkeys(blocks, 0), collections.deque(sorted(blocks, reverse=True))
    waiting = set(queue)
    while queue:
        at = queue.popleft()
        waiting.discard(at)
        read, written = first[at]
        inside = read | after[at] & ~written
        for b in before[at]:
            if inside & ~after[b]:
                after[b] |= inside
                if b not in waiting:
                    waiting.add(b)
                    queue.append(b)
    return after


def _simpler(blocks, start, unread, destroy):
    """The blocks without what does not matter, joined where there is only one way: the instructions that write a
    register nobody reads, the calls that only destroy a value and the numbers that are not values (e.g. the line of
    the code). unread: called with the address of a memory outside the stack that is only read for them."""
    for at, (lines, targets) in blocks.items():
        blocks[at] = [line for line in lines if not (
            line[1][0] == x86.USED or line[1][0] == x86.CALL and line[1][1] in destroy or
            line[1][0] == x86.STORE_NUMBER and line[1][3] != 8 and line[1][2] != _UNDEFINED)], targets
    first = {}
    for at, (instructions, _) in blocks.items():
        read = written = 0
        for _, what in instructions:
            reads, writes = _touched(what)
            read |= reads & ~written
            written |= writes
        first[at] = read, written
    after, output = _read_after(blocks, first), {}
    stack = 1 << x86.RSP | 1 << x86.RBP
    for at, (instructions, targets) in blocks.items():
        needed, kept = after[at] | stack, []
        for line in reversed(instructions):
            what = line[1]
            reads, writes = _touched(what)
            if writes and not writes & needed and what[0] != x86.CALL and what[0] != x86.POP:
                if len(what) > 2 and type(what[2]) is tuple and what[2][0] == x86.ADDRESS:
                    unread(what[2][2], line[0])
                continue
            needed = needed & ~writes | reads
            kept.append(line)
        output[at] = kept[::-1], targets
    empty = {at: targets[0] for at, (lines, targets) in output.items()
             if not lines and len(targets) == 1 and at != start}
    for at, (lines, targets) in output.items():
        new = []
        for t in targets:
            steps = 0
            while t in empty and steps < 100:
                t, steps = empty[t], steps + 1
            if t in output and t not in new:
                new.append(t)
        output[at] = lines, new
    arrivals = collections.Counter(t for at, (_, targets) in output.items() if at not in empty for t in targets)
    joined = set()
    for at in sorted(output):
        if at in joined or at in empty:
            continue
        lines, targets = output[at]
        while len(targets) == 1 and arrivals[targets[0]] == 1 and targets[0] not in (at, start) \
                and targets[0] not in joined:
            joined.add(targets[0])
            more, targets = output[targets[0]]
            lines = lines + more
        output[at] = lines, targets
    seen, queue = {start}, [start]
    while queue:
        for t in output[queue.pop()][1]:
            if t not in seen:
                seen.add(t)
                queue.append(t)
    return {at: output[at] for at in seen}


def _needed(blocks, start, registers, replace, count=None):
    """{address of a block: (the registers, the xmm registers and the places of the stack whose value is read after it,
    and the places that can be part of a list read after it)}. registers: those at the end of the first block, where
    the function has prepared its part of the stack. replace: {function: which of the addresses that it receives is
    that of a value that it does not read, because it puts another one in its place}. count: a list where to put, for
    every address given to a function, (function, which address, if the value there is read after the call). For each
    "catch", and for each call that leads there, (its address, "before"): the same, from its start on."""
    frame = {}
    for r in (x86.RSP, x86.RBP):
        v = registers[r]
        if v and v[0] == "at" and len(v[1]) == 1:
            kind, place = next(iter(v[1]))[:2]
            if kind == "s":
                frame[r] = place
    frames = _frames(blocks, start, frame)
    places = sorted({m[2] + f[m[0]] for at, (instructions, _) in blocks.items() for (_, what), f in
                     zip(instructions, frames.get(at) or itertools.repeat(frame))
                     for m in what[1:3] if type(m) is tuple and m[0] in f})
    number = {p: i for i, p in enumerate(places)}
    lists, first = 32 + len(places), {}

    def given(frame):
        bits = [number[frame[x86.RSP] + p] for p in (0x20, 0x28) if frame.get(x86.RSP, 0) + p in number]
        return sum(1 << 32 + i | 1 << lists + i for i in bits) if x86.RSP in frame else 0
    given_here, alone, filled, only_given, direct = given(frame), {}, {}, 0, 0
    for at, (_, targets) in blocks.items():  # {a block: the one after it, with only a call that can give an error}
        if frames and len(targets) > 1 and targets[0] > 0 > targets[1] and \
                [what[0] for _, what in blocks[targets[0]][0]] == [x86.CALL]:
            alone[at] = targets[0]
    for at in sorted(blocks, key=lambda at: (at not in alone, at)):
        instructions = blocks[at][0]
        read = written = 0
        inside = frames.get(at) or [frame] * len(instructions)
        replaced, waits, later = set(), {}, None  # the instructions that take the address of a value to replace
        for k, (_, what) in enumerate(instructions):
            if what[0] == x86.CALL:
                if what[1] in replace:
                    replaced.add(waits.get(_GIVEN[replace[what[1]]]))
                waits = {}
            elif what[0] in _WRITES:
                waits[what[1]] = k if what[0] == x86.LEA and what[2][0] in inside[k] and what[2][1] < 0 else None
        if at in alone:
            called = blocks[alone[at]][0][0][1][1]
            later = waits.get(_GIVEN[replace[called]]) if called in replace else None
            if later is not None:
                m = instructions[later][1][2]
                filled[alone[at]] = 1 << 32 + number[m[2] + inside[later][m[0]]]
        for j, (_, what) in enumerate(instructions):
            kind = what[0]
            reads, writes = _touched(what)
            f = inside[j]
            if j == later:  # (the value is still there, if the error comes before the call)
                written |= writes
                continue
            writes |= filled.get(at, 0) if kind == x86.CALL else 0
            if kind == x86.CALL:
                here = given_here if f is frame else given(f)
                reads, only_given = reads | here, only_given | here
            for m in what[1:3]:
                if type(m) is tuple and m[0] in f:
                    i = number[m[2] + f[m[0]]]
                    if j in replaced:
                        writes |= 1 << 32 + i
                    elif kind in _READS:
                        reads |= 1 << 32 + i
                        if kind == x86.LOAD16 and places[i] + 8 in number:
                            reads |= 1 << 32 + number[places[i] + 8]
                        if kind == x86.LEA:  # it can be a list: the places after this one are its others
                            last = bisect.bisect_left(places, places[i] + _LIST)
                            reads |= (1 << last) - (1 << i) << lists
                    elif kind in _PUTS and what[3] >= 8:
                        writes |= 1 << 32 + i | 1 << lists + i
            direct |= 0 if kind == x86.CALL else reads
            read |= reads & ~written
            written |= writes
        first[at] = read, written
    keep, after = 1 << x86.RSP | 1 << x86.RBP, _read_after(blocks, first)
    if count is not None:
        for at, (instructions, _) in blocks.items():
            bits, given_to = after[at], blocks[alone[at]][0][0][1][1] if at in alone else None
            later = after[alone[at]] if at in alone else None
            for (_, what), f in zip(reversed(instructions), reversed(frames.get(at) or [frame] * len(instructions))):
                if what[0] == x86.CALL:
                    given_to, later = what[1], bits
                elif what[0] == x86.LEA and what[1] in _GIVEN and what[2][0] in f and given_to:
                    place = number[what[2][2] + f[what[2][0]]]
                    count.append((given_to, _GIVEN.index(what[1]), later >> 32 + place & 1))
                for m in what[1:3]:
                    if type(m) is tuple and m[0] in f:
                        i = 32 + number[m[2] + f[m[0]]]
                        if what[0] in _READS:
                            bits |= 1 << i
                            if what[0] == x86.LOAD16 and places[i - 32] + 8 in number:
                                bits |= 1 << 32 + number[places[i - 32] + 8]
                        elif what[0] in _PUTS and what[3] >= 8:
                            bits &= ~(1 << i)
    output = {at: (bits | keep, number, lists) for at, bits in after.items()}
    for at in after:
        if at < 0 or at in filled:
            bits = first[at][0] | after[at] & ~first[at][1]
            if at < 0:  # the arguments of the call that did not end are not those of the next one
                bits &= ~(only_given & ~direct)
            output[at, "before"] = bits | keep, number, lists
    return output


def _frames(blocks, start, frame):
    """{address of a block that is, also in part, in a "catch": [{register: where in the stack of the function it is},
    for each instruction]}: a "catch" has a stack of its own, and it reads that of the function through rbp."""
    if not any(at < 0 for at in blocks):
        return {}
    if x86.RSP not in frame:
        raise x86.UnknownInstruction(start)
    output, inside, queue = {}, {start: None}, [start]
    while queue:
        at = queue.pop()
        now, lines = inside[at], []
        for _, what in blocks[at][0]:
            lines.append(now or frame)
            if what == (x86.ADD, x86.RSP, -_APART):
                now = {x86.RSP: frame[x86.RSP] - _APART}
            elif what == (x86.ADD, x86.RSP, _APART):
                now = None
            elif now and what[0] in (x86.PUSH, x86.POP) or now and what[:2] == (x86.ADD, x86.RSP):
                now = dict(now)
                now[x86.RSP] += what[2] if what[0] == x86.ADD else 8 if what[0] == x86.POP else -8
                if what[0] == x86.POP and what[1] == x86.RBP:
                    now.pop(x86.RBP, None)
            elif now and (what == (x86.MOVE, x86.RBP, x86.RDX) or
                          what[:2] == (x86.LEA, x86.RBP) and what[2][:2] == (x86.RDX, -1)):
                now = dict(now)
                now[x86.RBP] = frame[x86.RSP] + (what[2][2] if what[0] == x86.LEA else 0)
        if any(f is not frame for f in lines):
            output[at] = lines
        for t in blocks[at][1]:
            if t in blocks and t not in inside:
                inside[t] = now
                queue.append(t)
    return output


def _leave_out(state, bits, number, lists):
    """Takes out of a state what nobody reads any more (see _needed): [(place of the stack, what was there)]."""
    registers, wide, stack = state
    queue, pointed = [], set()
    for i, v in enumerate(registers):
        if v is not None:
            if not bits >> i & 1:
                registers[i] = None
            elif v[0] == "at":
                queue += v[1]
    for i in [i for i in wide if not bits >> 16 + (i & 15) & 1]:
        del wide[i]
    kept = set()
    for p, v in stack.items():
        i = number.get(p)
        if i is None or (bits >> 32 + i | (bits >> lists + i if v[0] == "at" or v[0] == "name" else 0)) & 1:
            kept.add(p)
            if v[0] == "at":
                queue += v[1]
    while queue:  # what an address still in use leads to, also through a list of other addresses
        place = queue.pop()
        p = place[1] if place[0] in ("s", "in", "any") else None
        if p is None or p in pointed:
            continue
        pointed.add(p)
        q = p
        while q < p + _LIST and (stack.get(q) or (None,))[0] == "at":
            if q not in kept:
                kept.add(q)
                queue += stack[q][1]
            q += 8
    return [(p, stack.pop(p)) for p in list(stack) if p not in kept and p not in pointed]


_ORDER = {"n": 0, "name": 1, "list": 2, "at": 3, "code": 4, "text": 5, "is": 6}
_HELD = {"code", "text", "is"}  # the values that say by themselves where they come from
_ADDRESSES = {"at", "list", "text", "code"}
_TRACKED = _ADDRESSES | {"is"}
_POINTERS = {"at", "list", "name"}
_WIDE = {"s", "in", "any", "met", "up", "args"}  # the places where one more or one less is not known, or it is the same


# --- the texts, and the program with the translations -----------------------------------------------------------------

class NativeTexts(CodeTexts):
    """The texts of the code of a YYC game that can be translated (see gamemaker_code.CodeTexts: here the positions are
    the addresses of the texts). UnknownCode if the program can't be read with certainty."""

    def __init__(self, program, data):
        self.data = program
        try:
            code = NativeCode(Program(program), data)
            if not code.entries:
                raise UnknownCode("the program has no scripts of the game")
            analysis = NativeAnalysis(code)
        except (struct.error, IndexError, KeyError, ValueError, TypeError, StopIteration) as e:
            raise UnknownCode("the program is not as expected (%s: %s)" % (type(e).__name__, e)) from e
        self.uses = dict(code.uses)
        for i in analysis.literals:
            if i not in self.uses:
                analysis.where[i].add("code not reached")
        self._choose(code, analysis, names_in(data), placed_in_rooms(data))

    def serialize(self, replacements):
        """The program with the translations {address of the text: text}, checked. UnknownCode if there is no room for
        them, or if it does not match."""
        places = {p: text for i, text in replacements.items() for p in self.uses[i]}
        if not places:
            return self.data
        data = write(self.data, places)
        verify(self.data, data, places)
        return data


def _room(program):
    """Where another section can go: (the position of its header, its address). UnknownCode if there is no room."""
    data = program.data
    header = program.table + 40 * len(program.sections)
    headers = struct.unpack_from("<I", data, program.optional + 60)[0]
    if header + 40 > min([headers] + [s[2] for s in program.sections if s[3]]) or any(data[header:header + 40]):
        raise UnknownCode("the program has no room for another section")
    end = max(s[2] + s[3] for s in program.sections)
    signature, length = struct.unpack_from("<II", data, program.optional + _SIGNATURE)
    signed = length and signature >= end  # (otherwise it is not one)
    if any(data[end:signature] if signed else data[end:]) or signed and signature + length < len(data):
        raise UnknownCode("there is something else after the end of the program")
    unit, file_unit, size = struct.unpack_from("<II16xI", data, program.optional + 32)
    if not 0 < file_unit <= unit or unit & unit - 1 or file_unit & file_unit - 1:  # (they must be powers of two)
        raise UnknownCode("the sections of the program are not as expected")
    address = _up(max(s[0] + (s[1] or s[3]) for s in program.sections), unit)
    if address != _up(size, unit):
        raise UnknownCode("the sections of the program are not as expected")
    return header, address


def write(data, places):
    """The program where the instructions that end at these addresses take the address of another text ({address:
    text}): the texts are in a new section at the end."""
    program = Program(data)
    header, address = _room(program)
    unit, file_unit = struct.unpack_from("<II", data, program.optional + 32)
    output, texts, found = bytearray(data), bytearray(), {}
    for p in sorted(places):
        text = places[p].encode("utf-8")
        if text not in found:
            found[text] = address + len(texts)
            texts += text + b"\0"
        struct.pack_into("<i", output, program.position(p - 4), found[text] - p)
    output += b"\0" * (-len(output) % file_unit)
    size = _up(len(texts), file_unit)
    struct.pack_into("<8sIIIIIIHHI", output, header, SECTION, len(texts), address, size, len(output), 0, 0, 0, 0,
                     0x40000040)  # (data that can only be read)
    struct.pack_into("<H", output, program.header + 6, len(program.sections) + 1)
    struct.pack_into("<I", output, program.optional + 8,
                     struct.unpack_from("<I", output, program.optional + 8)[0] + size)
    struct.pack_into("<I", output, program.optional + 56, _up(address + len(texts), unit))
    struct.pack_into("<II", output, program.optional + _SIGNATURE, 0, 0)  # (it would no longer be valid)
    output += texts + b"\0" * (size - len(texts))
    if struct.unpack_from("<I", output, program.optional + _CHECKSUM)[0]:
        struct.pack_into("<I", output, program.optional + _CHECKSUM, _checksum(output, program.optional + _CHECKSUM))
    return bytes(output)


_SIGNATURE, _CHECKSUM = 112 + 8 * 4, 64  # from the start of the "optional header"


def _up(n, unit):
    return (n + unit - 1) // unit * unit


def _checksum(data, place):
    """The checksum of a program, as Windows calculates it."""
    data = data[:place] + b"\0" * 4 + data[place + 4:] + b"\0" * (-len(data) % 4)
    total = sum(struct.unpack("<%dI" % (len(data) // 4), data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return total + len(data)


def verify(before, after, places):
    """Checks a program just written against the original one: every byte that was there is the same, except the header
    and the addresses of the translated texts, and each one of those reads back as expected."""
    old, new = Program(before), Program(after)
    if new.sections[:-1] != old.sections or new.functions != old.functions or new.sections[-1][0] != _room(old)[1]:
        raise UnknownCode("the sections do not match")
    restored = bytearray(after[:len(before)])
    changed = [(old.header + 6, 2), (old.optional + 8, 4), (old.optional + 56, 4), (old.optional + _CHECKSUM, 4),
               (old.optional + _SIGNATURE, 8), (old.table + 40 * len(old.sections), 40)]
    for p, size in changed + [(old.position(a - 4), 4) for a in places]:
        restored[p:p + size] = before[p:p + size]
    if restored != before:
        raise UnknownCode("something else changed")
    for a, text in places.items():
        if new.text(a + struct.unpack_from("<i", after, new.position(a - 4))[0]) != text.encode("utf-8"):
            raise UnknownCode("a translated text does not read back")


def translated(path):
    """True if a program was written by PatchSmith."""
    with open(path, "rb") as f:
        start = f.read(4096)
    return start[:2] == b"MZ" and SECTION in start


def programs_of(folder, data):
    """The programs with the code of a YYC game that can be read and changed, among those in its folder (not, e.g., a
    32-bit one): their paths, that of the game with this data.win first (there can also be a copy made by hand). They
    are only recognized: the texts are not read yet."""
    found = []
    for path in executables(folder):
        try:
            with open(path, "rb") as f:
                program = Program(f.read())
            program.read_names()
            if SECTION not in program.data[:4096]:
                _room(program)
        except (OSError, UnknownCode, struct.error, IndexError, ValueError):
            continue
        if any(name.startswith("gml_") for name in program.scripts.values()):
            found.append(path)
    with open(data, "rb") as f:
        names = {n.lower() for n in names_of_game(f.read())}
    stem = {p: os.path.splitext(os.path.basename(p))[0].lower() for p in found}
    return sorted(found, key=lambda p: (stem[p] not in names, len(stem[p])))


_last = [None, None]


def read(path, data):
    """The texts of the program in 'path' (or its backup), of the game with this data.win. They take one or two minutes:
    those of the last game are kept."""
    contents = []
    for p in (path, data):
        with open(p, "rb") as f:
            contents.append(f.read())
    key = [hashlib.sha1(c).digest() for c in contents]
    if _last[0] != key:
        _last[:] = None, None
        _last[:] = key, NativeTexts(*contents)
    return _last[1]
