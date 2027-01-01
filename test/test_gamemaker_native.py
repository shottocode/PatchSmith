"""Test of the texts inside the program of a GameMaker game compiled with YYC: which ones are translated, and how.

Usage: python -I test/test_gamemaker_native.py <empty_temp_folder>
The programs are made here, instruction by instruction, as the ones of GameMaker for x64: no game file is needed, and
none of them is ever started.
"""
import contextlib
import io
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(1, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import (  # noqa: E402
    auto as automatic, cli, configurator, gamemaker_code, gamemaker_native, project, x86)
from test_gamemaker_data import Game, fingerprints, silent  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


# --- a small compiler: from the instructions to a program -------------------------------------------------------------

UNIT, FILE_UNIT, HEADERS, FRAME = 0x1000, 0x200, 0x400, 0x188
READS = bytes.fromhex("48 89 c8 48 89 d0 4c 89 c0 4c 89 c8")  # rax = rcx, rdx, r8, r9: what a function receives
FUNCTIONS = {"copy": "48 8b 02 48 89 01 48 8b 42 08 48 89 41 08",  # [rcx] = [rdx], [rcx + 8] = [rdx + 8]
             "make": "48 89 11", "read": "49 89 09 48 89 d0 4c 89 c0", "write": READS.hex() + "49 8b 01",
             "call": READS.hex() + "49 89 08", "same": "48 8b 01 48 2b 02", "error": "48 89 c8"}
CODE, DATA, CONSTANT = 0x60000020, 0xC0000040, 0x40000040


def at(opcode, label):
    """An instruction with an address relative to its position."""
    return [bytes.fromhex(opcode), ("to", label)]


def here(label):
    """The place of a label, for the jumps."""
    return [("here", label)]


def on_stack(opcode, position):
    """In a "catch", what is in the stack of its function is read through rbp instead of rsp."""
    code = bytes.fromhex(opcode)
    if Native.catching and position >= 0x30:
        code = code[:-1] + bytes([code[-1] + 1])
    return [code + struct.pack("<I", position)]


def short(n):
    """A number as the compiler writes it in what describes the errors: it takes only the bytes that it needs."""
    size = next(i for i in range(1, 5) if n < 1 << 7 * i)
    return ((n << 1 | 0) << size - 1 | (1 << size - 1) - 1).to_bytes(size, "little")


RCX, RDX, RAX, R8, R9 = "48 8d 0d", "48 8d 15", "48 8d 05", "4c 8d 05", "4c 8d 0d"  # lea register, [address]
RCX_S, RDX_S, RAX_S, R8_S, R9_S = "48 8d 8c 24", "48 8d 94 24", "48 8d 84 24", "4c 8d 84 24", "4c 8d 8c 24"  # the stack
RESULT, LIST, ARGUMENT = 0x40, 0x80, FRAME + 0x28


class Native:
    """A program with the pieces of GameMaker that PatchSmith looks for, and the code of a game: {name of a script:
    instructions}. The texts are constants, as YYC makes them."""
    catching = False  # while the code of a "catch" is made

    def __init__(self, scripts, errors=True, bits=64, room=True, after=b"", signature=b"", more=None, longer=0,
                 stale=False, split=None, version=4):
        """more: {name: (the function of which it is another piece, None or, if it is not code, "", instructions)}.
        longer: bytes of the last section that are only in the file. stale: a signature declared where there is not
        one. split: a generator of random numbers, to divide the code of the game into more pieces, one after the
        other. version: how what describes the errors is written (see attempt)."""
        self.split, self.version, self.tries, self.around = split, version, {}, []
        self.catches = set()
        self.more, self.longer, self.stale, self.labels = more or {}, longer, stale, 0
        self.scripts, self.constants, self.names, self.words = scripts, {}, {}, {}
        self.room, self.bits, self.after, self.signature = room, bits, after, signature
        self.functions = {name: [bytes.fromhex(code) + b"\xc3"] for name, code in FUNCTIONS.items()}
        messages = {"join": "unable to add a number to string", "minus": "invalid type for %s lhs",
                    "number": 'unable to convert string "%s" to number'}
        for name, message in messages.items():
            self.functions[name] = [bytes.fromhex("48 89 c8 48 8b 02 49 03 00 48 89 01")] + \
                at(RCX, self.word(message if errors else "error")) + at("e8", "error") + [b"\xc3"]
        self.functions["subtract"] = [READS[:9]] + at("e8", "minus") + [b"\xc3"]
        for name, code in scripts.items():
            self.current = name
            self.functions[name] = on_stack("48 81 ec", FRAME) + [x for piece in code for x in piece(self)] + \
                on_stack("48 81 c4", FRAME) + [b"\xc3"]
        for name, (_, code) in self.more.items():
            self.current = name
            self.functions[name] = [x for piece in code for x in piece(self)]
        for i, (text, name) in enumerate(self.constants.items()):
            self.functions["constant %d" % i] = at(RDX, self.word(text)) + at(RCX, name) + at("e8", "make") + [b"\xc3"]

    def attempt(self, inside, after, says=True):
        """The code of a "try". after: what its "catch" does, a function of its own that nobody calls, as MSVC makes it;
        then it goes on after the "try". says: where is written in the description, or it is what it returns."""
        first, end, goes_on, catch = (self.label() for _ in range(4))
        found = [first, end, goes_on if says and self.version == 4 else None, catch, []]
        self.catches.add(catch)
        (self.around[-1][4] if self.around else self.tries.setdefault(self.current, [])).append(found)
        self.around.append(found)
        code = [x for piece in inside for x in piece(self)]
        self.around.pop()
        was, Native.catching = (self.current, self.around), True
        self.current, self.around = catch, []
        try:
            self.functions[catch] = [bytes.fromhex("48 89 54 24 10 55 53 48 83 ec 58 48 8b ea")] + [
                x for piece in after for x in piece(self)] + (at(RAX, goes_on) if not found[2] else [b"\x33\xc0"]) + [
                bytes.fromhex("48 83 c4 58 5b 5d c3")]
        finally:
            Native.catching, (self.current, self.around) = was[0] in self.catches, was
        return here(first) + code + here(end) + here(goes_on)

    def _catches_of(self, name):
        """The "catch"s of a function, also those inside others."""
        tries, found = list(self.tries.get(name, ())), []
        while tries:
            *_, catch, others = tries.pop()
            found.append(catch)
            tries += others + self.tries.get(catch, [])
        return found

    def _errors(self, name, words, start, places):
        """What describes the "try"s of a function, after 'words' (at the address 'start'): where it is."""
        rows, changes, count = [], [], 0  # rows: [(first state, last one, that of the catch, its label...)]

        def number(tries, outside):
            nonlocal count
            for first, end, goes_on, catch, others in tries:
                low, count = count, count + 1
                changes.append((places[first], len(changes), low))
                number(others, low)
                high, caught = count - 1, count
                count += 1
                if self.version == 3:  # the description of a function is also that of its "catch"
                    changes.append((places[catch], len(changes), caught))
                    number(self.tries.get(catch, ()), caught)
                rows.append((low, high, count - 1, goes_on, catch))
                changes.append((places[end], len(changes), outside))
        number(self.tries[name], -1)
        states = [(places[name], -1)] + [(a, state) for a, _, state in sorted(changes)]

        def put(data):
            words.extend(b"\0" * (-len(words) % 4) + data)
            return start + len(words) - len(data)
        if self.version == 3:
            tries = [struct.pack("<5I", low, high, catch, 1, put(struct.pack("<5I", 0x40, 0, 0, places[label], 0x38)))
                     for low, high, catch, _, label in rows]
            ways = put(struct.pack("<II", 0xFFFFFFFF, 0) * count)
            tries, moves = put(b"".join(tries)), put(b"".join(struct.pack("<Ii", *x) for x in states))
            info = struct.pack("<10I", 0x19930522, count, ways, len(rows), tries, len(states), moves, 0, 0, 1)
        else:
            tries = short(len(rows))
            for low, high, catch, goes_on, label in rows:
                after = short(places[goes_on] - places[name]) if goes_on else b""
                handler = put(short(1) + (b"\x13" if goes_on else b"\x03") + short(0x40) + b"\0" * 4 +
                              struct.pack("<I", places[label]) + after)
                tries += short(low) + short(high) + short(catch) + struct.pack("<I", handler)
            moves, before = short(len(states)), places[name]
            for a, state in states:
                moves, before = moves + short(a - before) + short(state + 1), a
            info = b"\x38" + struct.pack("<III", put(short(count) + b"\x08" * count), put(tries), put(moves))
        return put(struct.pack("<III", 0x19, places["error"], put(info)))

    def label(self):
        self.labels += 1
        return "label %d" % self.labels

    def word(self, text):
        return self.words.setdefault(text, "word %d" % len(self.words))

    def constant(self, text):
        return self.constants.setdefault(text, "variable %d" % len(self.constants))

    def number(self, name):
        """Where the number of a function of GameMaker, or of a variable, is."""
        self.word(name)
        return self.names.setdefault(name, "number %d" % len(self.names))

    def build(self):
        places, pieces, ranges, cuts = {"image": 0}, bytearray(), {}, {}
        address = UNIT
        self.functions = {name: self.functions[name] for name in sorted(self.functions, key=self.catches.__contains__)}
        for name, code in self.functions.items():
            pieces += b"\xcc" * (-len(pieces) % 16)
            places[name] = address + len(pieces)
            for x in code:
                if x[0] == "here":
                    places[x[1]] = address + len(pieces)
                else:
                    pieces += x if isinstance(x, bytes) else b"\0" * 4
            ranges[name] = places[name], address + len(pieces)
            if self.split and (name in self.scripts or name in self.more):
                ends, p = [], places[name]
                for x in code:
                    if isinstance(x, bytes) and p > places[name]:
                        ends.append(p)
                    p += 0 if x[0] == "here" else len(x) if isinstance(x, bytes) else 4
                cuts[name] = sorted(self.split.sample(ends, min(self.split.randint(0, 3), len(ends))))
        sections = [(b".text", address, pieces, CODE)]
        address = _up(address + len(pieces), UNIT)
        words = bytearray(16)  # (the first bytes: how the functions leave the stack, the same for all)
        for text, label in self.words.items():
            places[label] = address + len(words)
            words += text.encode("utf-8") + b"\0"
        sections.append((b".rdata", address, words, CONSTANT))
        unwind, chained = address, {}
        for name, (parent, _) in self.more.items():
            if parent == "":
                del ranges[name]
            elif parent:  # it says of which function it is a piece
                words += b"\0" * (-len(words) % 4)
                chained[name] = address + len(words)
                words += struct.pack("<IIII", 0x21, *ranges[parent], unwind)
        for name in self.tries:
            if name not in self.catches or self.version == 4:
                chained[name] = self._errors(name, words, address, places)
                for catch in self._catches_of(name) if self.version == 3 else ():
                    chained[catch] = chained[name]
        rows = []
        for name, (a, b) in ranges.items():
            ends = [*cuts.get(name, ()), b]
            rows.append((a, ends[0], chained.get(name, unwind)))
            for c, d in zip(ends, ends[1:]):
                words += b"\0" * (-len(words) % 4)
                rows.append((c, d, address + len(words)))
                words += struct.pack("<IIII", 0x21, a, ends[0], unwind)
        address = _up(address + len(words), UNIT)
        data = bytearray()
        for name, label in self.names.items():
            data += struct.pack("<QQ", BASE + places[self.words[name]], 0xFFFFFFFF if " " in name else 7)
            places[label] = address + len(data) - 8
        for name in self.scripts:
            data += struct.pack("<QQ", BASE + places[self.word(name)], BASE + places[name]) if name in self.words \
                else b""
        for label in self.constants.values():
            data += b"\0" * 16
            places[label] = address + len(data) - 16
        sections.append((b".data", address, data, DATA))
        address = _up(address + len(data), UNIT)
        table = b"".join(struct.pack("<III", *row) for row in sorted(rows))
        sections.append((b".pdata", address, table, CONSTANT))
        p = 0
        for name, code in self.functions.items():
            p = places[name] - UNIT
            for x in code:
                if x[0] == "here":
                    continue
                if isinstance(x, tuple):
                    struct.pack_into("<i", pieces, p, places[x[1]] - (UNIT + p + 4 if x[0] == "to" else 0))
                p += len(x) if isinstance(x, bytes) else 4
        self.places = places
        return self._program(sections, address, table)

    def _program(self, sections, exceptions, table):
        output, body, position = bytearray(HEADERS), b"", HEADERS
        output[:2] = b"MZ"
        struct.pack_into("<I", output, 60, 0x80)
        struct.pack_into("<4sHHIIIHH", output, 0x80, b"PE\0\0", 0x8664 if self.bits == 64 else 0x14C, len(sections),
                         0, 0, 0, 240, 0x22)
        optional = 0x98
        struct.pack_into("<H", output, optional, 0x20B)
        struct.pack_into("<QII", output, optional + 24, BASE, UNIT, FILE_UNIT)
        last = sections[-1]
        struct.pack_into("<IIII", output, optional + 56, _up(last[1] + len(last[2]), UNIT), HEADERS, 12345, 0)
        struct.pack_into("<I", output, optional + 108, 16)
        struct.pack_into("<II", output, optional + 112 + 24, exceptions, len(table))
        for i, (name, address, data, flags) in enumerate(sections):
            data = bytes(data) + b"\0" * (-len(data) % FILE_UNIT + (self.longer if i == len(sections) - 1 else 0))
            struct.pack_into("<8sIIIIIIHHI", output, optional + 240 + 40 * i, name, len(sections[i][2]), address,
                             len(data), position, 0, 0, 0, 0, flags)
            body, position = body + data, position + len(data)
        if not self.room:
            output[optional + 240 + 40 * len(sections)] = 1
        if self.signature:
            struct.pack_into("<II", output, optional + 112 + 32, position, len(self.signature))
        if self.stale:
            struct.pack_into("<II", output, optional + 112 + 32, HEADERS + 16, 100)
        return bytes(output) + body + self.signature + self.after


BASE = 0x140000000


def _up(n, unit):
    return (n + unit - 1) // unit * unit


# --- pieces of code: each one is a function that gives its instructions -----------------------------------------------

def value(what):
    """rax = the address of a text, of a place of the stack (a number) or of the first argument of the script (None).
    Or other instructions that put it there."""
    if callable(what):
        return what
    if what is None:
        return lambda n: on_stack("48 8b 84 24", ARGUMENT) + [b"\x48\x8b\x00"]
    if isinstance(what, int):
        return lambda n: on_stack(RAX_S, what)
    return lambda n: at(RAX, n.constant(what))


def arguments(n, values):
    code = []
    for i, v in enumerate(values):
        code += value(v)(n) + on_stack("48 89 84 24", LIST + 8 * i)
    return code


def one_of(n, ways):
    """One of these pieces of code or another, on ways that meet after them."""
    end = n.label()
    return [x for way in ways[:-1] for x in way + at("0f 84", end)] + ways[-1] + here(end)


def call(name, *values, result=RESULT):
    """A function of GameMaker, called by its number (or one of these functions, on ways that meet before the call)."""
    names = name if isinstance(name, tuple) else (name,)
    return lambda n: arguments(n, values) + on_stack(RAX_S, LIST) + on_stack("48 89 84 24", 0x28) + \
        one_of(n, [at("8b 05", n.number(x)) for x in names]) + on_stack("89 84 24", 0x20) + \
        [b"\x41\xb9" + struct.pack("<I", len(values))] + on_stack(R8_S, result) + at("e8", "call")


def script(name, *values, result=RESULT, counts=()):
    """counts: the numbers of arguments, if it depends on the way."""
    return lambda n: arguments(n, values) + on_stack(RAX_S, LIST) + on_stack("48 89 84 24", 0x20) + \
        one_of(n, [[b"\x41\xb9" + struct.pack("<I", c)] for c in counts or (len(values),)]) + \
        on_stack(R8_S, result) + at("e8", name)


def compare(a, b):
    """if (a == b)"""
    return lambda n: value(b)(n) + [b"\x48\x89\xc2"] + value(a)(n) + [b"\x48\x89\xc1"] + at("e8", "same") + \
        [b"\x84\xc0\x74\x00"]


def join(place, a, b):
    """place = a + b"""
    return lambda n: value(b)(n) + [b"\x49\x89\xc0"] + value(a)(n) + [b"\x48\x89\xc2"] + on_stack(RCX_S, place) + \
        at("e8", "join")


def variable(what, name, v):
    """what "read": the variable goes into the place v of the stack; "write": the value v goes into the variable."""
    return lambda n: value(v)(n) + [b"\x49\x89\xc1\x41\xb8\x00\x00\x00\x80"] + at("8b 15", n.number(name)) + \
        [b"\x31\xc9"] + at("e8", what)


def draw(what):
    return call("draw_text", 0x50, 0x50, what)


# --- the checks -------------------------------------------------------------------------------------------------------

STORY = ["The keeper of tower %d asks for what the river took from him." % i for i in range(80)]


def game(**options):
    scripts = {
        "gml_Object_obj_talk_Draw_0": [draw("Hello, traveller!"), draw(STORY[0]), draw("OK")],
        "gml_Script_say": [draw(None)],
        "gml_Object_obj_door_Create_0": [script("gml_Script_say", "The door is closed."),
                                         call("ini_read_string", "Options", "Full name")],
        "gml_Object_obj_hint_Create_0": [variable("write", "hint", "A lamp would help you here.")],
        "gml_Object_obj_hint_Draw_0": [variable("read", "hint", 0x60), draw(0x60)],
        "gml_Object_obj_lamp_Create_0": [variable("write", "Old lamp", "It gives little light, but it is warm.")],
        "gml_Object_obj_lamp_Draw_0": [variable("read", "Old lamp", 0x60), draw(0x60)],
        "gml_Script_choose_mode": [compare(None, "Story mode")],
        "gml_Object_obj_menu_Create_0": [script("gml_Script_choose_mode", "Quick mode"), draw("Quick mode"),
                                         call("steam_set_achievement", "Winner takes it all.")],
        "gml_Object_obj_sum_Draw_0": [variable("read", "gold", 0x70), join(0x60, "Coins: ", 0x70), draw(0x60)],
        "gml_Object_obj_name_Draw_0": [draw("Old Mill")]}
    scripts.update(options.pop("more", {}))
    program = Native(scripts, more=options.pop("pieces", None), **options)
    for name in scripts:
        program.word(name)
    return program


def data_of(program, listed=True):
    """The data.win of the game with this program."""
    data = Game(yyc=True, assets=("Old Mill",))
    for text in program.constants if listed else ():
        data.string(text)
    return data.build()


def refused(program, data):
    try:
        gamemaker_native.NativeTexts(program, data).serialize({})
    except gamemaker_code.UnknownCode as e:
        return str(e)
    return ""


def instructions():
    def one(code, **options):
        return x86.read(bytes.fromhex(code), 0, len(bytes.fromhex(code)), **options)[0][0][2]

    known = {"48 8b 44 24 28": (x86.LOAD, 0, (4, -1, 0x28), 8), "4c 89 4c 24 20": (x86.STORE, (4, -1, 0x20), 9, 8),
             "48 8d 15 10 00 00 00": (x86.LEA, 2, (x86.ADDRESS, -1, 0x17)), "49 89 c0": (x86.MOVE, 8, 0),
             "41 b9 03 00 00 00": (x86.NUMBER, 9, 3), "48 81 ec 88 00 00 00": (x86.ADD, 4, -0x88),
             "e8 fb ff ff ff": (x86.CALL, 0), "c3": (x86.END,), "48 29 c4": (x86.SUM, 4, 0, -1),
             "48 6b c1 10": (x86.TIMES, 0, 1, 16), "31 c9": (x86.NUMBER, 1, 0)}
    wrong = [k for k, v in known.items() if one(k) != v]
    check("machine code: the instructions that move values (%d)%s" % (len(known), " " + str(wrong) if wrong else ""),
          not wrong)
    try:
        one("06")
        check("machine code: an instruction that does not exist in x64 is refused", False)
    except x86.UnknownInstruction:
        check("machine code: an instruction that does not exist in x64 is refused", True)


def analysis():
    program = game()
    code = program.build()
    texts = gamemaker_native.NativeTexts(code, data_of(program))
    units = {t for _, t in texts.units}
    why = {texts.strings[i]: r for i, r in texts.kept.items()}
    check("drawn by the code: translated", {"Hello, traveller!", STORY[0], "OK"} <= units)
    check("given to a script that draws it: translated", "The door is closed." in units)
    check("kept in a variable that is drawn: translated", "A lamp would help you here." in units)
    check("the same, with a name that is not a word", "It gives little light, but it is warm." in units)
    check("joined to a number and drawn: translated", "Coins: " in units)
    check("compared by the code: stays", why.get("Story mode") == "compared")
    check("key of a file: stays, with the reason", why.get("Options") == why.get("Full name")
          == "given to ini_read_string")
    check("given to an unknown function: stays", why.get("Winner takes it all.") == "given to steam_set_achievement")
    check("also a name in the game: stays", why.get("Old Mill") == gamemaker_code.NAME)
    check("nothing else is taken for a text of the game", units | set(why) == set(program.constants))
    check("drawn, but also compared or a name: told among those that the player may see, if they are a few",
          set(texts.uncertain()) == {"Old Mill", "Quick mode", "Winner takes it all."} and texts.some_stay())
    program = game(more={"gml_Object_obj_menu_Create_1": [variable("write", "item", "continue"), variable(
        "write", "item", "btn_quit")], "gml_Object_obj_menu_Draw_1": [variable("read", "item", 0x60), draw(0x60)]})
    data = Game(yyc=True, assets=("Old Mill",), rooms=["Beware of the dog, he bites!", "Instances"])
    for word in program.constants:
        data.string(word)
    texts = gamemaker_native.NativeTexts(program.build(), data.build())
    check("a lowercase word kept in a variable and drawn: translated, not the name of something for the code",
          "continue" in {t for _, t in texts.units} and "btn_quit" in {texts.strings[i] for i in texts.kept})
    check("a sentence placed in a room is told too", "Beware of the dog, he bites!" in texts.uncertain()
          and "Instances" not in texts.uncertain())


def doubts():
    """What is not followed to the end stays as it is: with a text that is a key on one of the ways."""
    say, delete = "gml_Script_say", "ini_key_delete"
    many = ["Which of these %d gates is the right one?" % i for i in range(40)]
    choice = ["The first choice of the player.", "The second choice of the player."]
    answer = "The answer that opens the door."
    switch = at(RDX, "image") + [b"\x8b\x8c\x82", ("rva", "table"), b"\x48\x03\xca\xff\xe1"]
    case = [lambda n: here("case")] + [call(delete, None), lambda n: on_stack("48 81 c4", FRAME) + [b"\xc3"]]
    table = [lambda n: here("table") + [("rva", "case")] * 2]

    def kept(name, texts, scripts, more=None, unread=(), reason="given to " + delete, version=4):
        program = game(more=scripts, pieces=more, version=version)
        found = gamemaker_native.NativeTexts(program.build(), data_of(program))
        why = {found.strings[i]: r for i, r in found.kept.items()}
        reasons = reason if type(reason) is tuple else (reason,)
        wrong = {t: why.get(t) for t in texts if why.get(t) not in reasons}
        check("%s: they stay" % name, not wrong and found.not_followed == list(unread)
              and "Hello, traveller!" in {t for _, t in found.units})
        if wrong or found.not_followed != list(unread):
            print("   ", wrong, found.not_followed)

    def either(n):
        return at(RAX, n.constant(choice[0])) + at(RDX, n.constant(choice[1])) + [b"\x48\x0f\x45\xc2"]
    for number in (10, 40):
        kept("one of %d texts, chosen on as many ways" % number, many[:number], {"gml_Script_a": [
            call(delete, lambda n, c=number: one_of(n, [at(RAX, n.constant(t)) for t in many[:c]]))]},
            reason=("given to " + delete, "code not understood"))
    kept("one of two texts, chosen without a jump", choice, {"gml_Script_a": [call(delete, either)]})
    for names in (("draw_text", delete), (delete, "draw_text")):
        kept("given to %s or to %s, with one call" % names, [answer], {"gml_Script_a": [call(names, answer)]})
    use = {"gml_Script_b": [call(delete, None)]}
    kept("given to a script with a number of arguments that depends on the way", [answer],
         dict(use, gml_Script_a=[script("gml_Script_b", answer, counts=(1, 2))]))
    kept("given to a script that goes to another one with a jump", [answer], {
        "gml_Script_c": [call(delete, None)], "gml_Script_a": [script("gml_Script_b", answer)],
        "gml_Script_b": [lambda n: on_stack("48 81 c4", FRAME) + at("e9", "gml_Script_c")]})

    def unknown(n):
        return [b"\x48\x89\xc8"]  # rax = rcx, which is not known

    def drawn(n):  # draw_text, or another function that is not known
        return at("8b 05", n.number("draw_text")) + [b"\x89\xca\x0f\x45\xc2"]
    kept("given after a value that is not known", [answer], {"gml_Script_a": [call(delete, unknown, answer)]})
    kept("given to draw_text or to an unknown function, chosen without a jump", [answer], {
        "gml_Script_a": [lambda n: arguments(n, [answer]) + on_stack(RAX_S, LIST) + on_stack("48 89 84 24", 0x28)
                         + drawn(n) + on_stack("89 84 24", 0x20) + [b"\x41\xb9\x01\0\0\0"]
                         + on_stack(R8_S, RESULT) + at("e8", "call")]}, reason="given to an unknown function")
    kept("one of two texts, taken with an index", choice, {"gml_Script_a": [
        lambda n: value(choice[0])(n) + [b"\x0f\x10\x00"] + on_stack("0f 11 84 24", 0x100) +
        value(choice[1])(n) + [b"\x0f\x10\x00"] + on_stack("0f 11 84 24", 0x110) +
        [b"\x48\x63\xc9\x48\xc1\xe1\x04"] + on_stack("48 8d 84 0c", 0x100) + [b"\x48\x89\xc3"],
        call(delete, lambda n: [b"\x48\x89\xd8"])]})
    kept("a text, and another one written over it or somewhere else", choice, {"gml_Script_a": [
        lambda n: value(choice[0])(n) + [b"\x0f\x10\x00"] + on_stack("0f 11 84 24", 0x100) +
        value(choice[1])(n) + [b"\x0f\x10\x00"] + on_stack("48 8d 84 24", 0x100) + on_stack("48 8d 8c 24", 0x110) +
        [b"\x48\x0f\x45\xc1\x0f\x11\x00"],  # cmovne rax, rcx; movups [rax], xmm0
        call(delete, lambda n: on_stack("48 8d 84 24", 0x100))]})

    def store(what, place):  # a local variable of the script
        return lambda n: value(what)(n) + [b"\x0f\x10\x00"] + on_stack("0f 11 84 24", place)
    first, last = choice
    for how, code in (("add rcx, [rax+8]; mov rax, rcx", "48 03 48 08 48 89 c8"),
                      ("mov rax, [rax+8]; add rax, rcx", "48 8b 40 08 48 03 c1")):
        def element(n, code=code):  # movsxd rcx, ebx; shl rcx, 4; mov rax, [rsp+...]
            return [bytes.fromhex("48 63 cb 48 c1 e1 04")] + on_stack("48 8b 84 24", 0x100) + [bytes.fromhex(code)]
        kept("the element of a list, without a call: " + how, [first], {"gml_Script_a": [
            store(first, 0x100), draw(0x100), call(delete, 0x60, element)]}, reason="code not understood")
        kept("compared with the element of a list, without a call: " + how, [first], {"gml_Script_a": [
            store(first, 0x100), draw(0x100), compare(element, 0x60)]}, reason=("compared", "code not understood"))
        kept("a variable with the element of a list, without a call: " + how, [first], {
            "gml_Script_a": [store(first, 0x100), draw(0x100), variable("write", "chosen", element)],
            "gml_Script_b": [variable("read", "chosen", 0x60), call(delete, 0x60)]})
        for counts in ((1,), (1, 2)):
            kept("a script with the element of a list, without a call, and %d numbers of arguments: %s" % (
                len(counts), how), [first], {
                    "gml_Script_a": [store(first, 0x100), draw(0x100), script("gml_Script_b", element, counts=counts)],
                    "gml_Script_b": [call(delete, None)]}, unread=["gml_Script_a"] if len(counts) == 1 else (),
                 reason=("given to " + delete, "code not understood", "code not reached"))
    kept("a variable that a script returns", [first], {
        "gml_Script_a": [draw(first), variable("write", "chosen", first)],
        "gml_Script_b": [variable("read", "chosen", lambda n: [b"\x4c\x89\xc0"])],  # mov rax, r8
        "gml_Script_c": [script("gml_Script_b", result=0x60), call(delete, 0x60)]})
    for version, says in ((4, True), (4, False), (3, False)):
        def attempt(inside, after):
            return lambda n: n.attempt(inside, after, says)
        how = " (version %d%s)" % (version, ", where it goes on is written" if says else "")
        kept("a local variable, used after an error" + how, [first], {"gml_Script_a": [
            store(first, 0x100), draw(0x100), attempt([draw(0x50)], [call(delete, 0x100)])]}, version=version)
        kept("compared after an error" + how, [first, last], {"gml_Script_a": [
            store(first, 0x100), store(last, 0x110), draw(0x100), draw(0x110),
            attempt([draw(0x50)], [compare(0x110, 0x100)])]}, reason="compared", version=version)
        kept("what the script receives, used after an error" + how, [first], {
            "gml_Script_a": [draw(None), attempt([draw(0x50)], [call(delete, None)])],
            "gml_Script_b": [script("gml_Script_a", first)]}, version=version)
        kept("written after an error, and used then" + how, [first], {"gml_Script_a": [
            store(last, 0x100), draw(0x100), attempt([draw(0x50)], [store(first, 0x100), draw(0x100)]),
            call(delete, 0x100)]}, version=version)
        kept("changed before another call that can give the error" + how, [first], {"gml_Script_a": [
            draw(first), attempt([draw(0x50), store(first, 0x100), call("show_debug_message", 0x50, result=0x100)],
                                 [call(delete, 0x100)])]}, version=version)
        kept("one attempt inside another" + how, [first, last], {"gml_Script_a": [
            draw(first), draw(last), attempt([draw(0x50), attempt([store(first, 0x100), draw(0x50)], [
                store(last, 0x110), draw(0x50)]), store("Nothing.", 0x100), store("Nothing.", 0x110)], [
                    call(delete, 0x100), call(delete, 0x110)])]}, version=version)
        program = game(more={"gml_Script_a": [
            store(first, 0x100), store("nothing", 0x110),
            attempt([draw(0x100), store("After the error it is another story.", 0x120), call(delete, 0x110)], [
                store("The story could not be told.", 0x120), call(delete, 0x110)]), draw(0x120)]}, version=version)
        found = gamemaker_native.NativeTexts(program.build(), data_of(program))
        check("with an attempt that does not touch them, the texts are translated" + how, not found.not_followed and {
            first, "After the error it is another story.", "The story could not be told."} <= {
                t for _, t in found.units})
        kept("an attempt after an error" + how, [first], {"gml_Script_a": [
            store(first, 0x100), draw(0x100), attempt([draw(0x50)], [attempt([draw(0x50)], [call(delete, 0x100)])])]},
            unread=["gml_Script_a"] if version == 4 else (), version=version,
            reason="code not reached" if version == 4 else "given to " + delete)
    kept("given to a script that jumps where it is not known", [answer], {
        "gml_Script_b": [lambda n: [b"\xff\xe1"], call(delete, None)],
        "gml_Script_a": [script("gml_Script_b", answer)]},
        unread=["gml_Script_b"], reason="code not understood")
    for place, more in (("another piece", {"second piece": ("gml_Script_b", case + table)}),
                        ("no function", {"second piece": ("gml_Script_b", case), "places": ("", table)})):
        kept("given to a script whose \"switch\" has its table in " + place, [answer], {
            "gml_Script_b": [lambda n: list(switch)], "gml_Script_a": [script("gml_Script_b", answer)]}, more)

    twice = ["The first name of the tower.", "The second name of the tower."]

    def again(n):
        return at(RDX, n.word(twice[1])) + at(RCX, n.constant(twice[0])) + at("e8", "make") + [b"\xc3"]
    program = game(more={"gml_Script_a": [draw(twice[0])]}, pieces={"again": (None, [again])})
    data = Game(yyc=True)
    for text in list(program.constants) + twice:
        data.string(text)
    found = gamemaker_native.NativeTexts(program.build(), data.build())
    check("two texts for the same constant: they stay", not {t for _, t in found.units}.intersection(twice)
          and "Hello, traveller!" in {t for _, t in found.units})
    odd = [lambda n: at(RDX, n.word("")) + at("e8", "make") + [bytes.fromhex("62 f1 7c 48 10 00"), b"\xc3"]]
    program = game(pieces={"odd": (None, odd)})
    check("a function with an unknown instruction: the others are read all the same",
          len(gamemaker_native.NativeTexts(program.build(), data_of(program)).units) == 7)
    check("(%s draws what it receives)" % say, "The door is closed." in {t for _, t in found.units})


def refusals():
    program = game()
    code, data = program.build(), data_of(program)
    check("a program that is not one: refused", refused(b"MZ" + b"\0" * 200, data) and refused(b"", data))
    check("a 32-bit program: refused", "64-bit" in refused(game(bits=32).build(), data))
    check("a damaged list of the functions: refused", refused(code[:0x98 + 136] + b"\0" * 8 + code[0x98 + 144:], data))
    check("without the operations on the texts: refused", "operations" in refused(game(errors=False).build(), data))
    for name, options in (("no room for another section", {"room": False}), ("something after the program",
                                                                             {"after": b"archive"})):
        texts = gamemaker_native.NativeTexts(game(**options).build(), data)
        try:
            texts.serialize({texts.units[0][0]: "x"})
            check(name + ": not written", False)
        except gamemaker_code.UnknownCode:
            check(name + ": not written", True)
    wrong = []
    for size in range(0x98, len(code), 40):  # cut short anywhere, or with a byte changed
        for damaged in (code[:size], code[:size] + b"\xff" + code[size + 1:]) if size < 0x300 else (code[:size],):
            try:
                gamemaker_native.NativeTexts(damaged, data)
            except gamemaker_code.UnknownCode:
                pass
            except Exception as e:
                wrong.append((size, type(e).__name__, str(e)))
    check("a program cut short or damaged: refused, or read all the same%s" % (" %s" % wrong[:3] if wrong else ""),
          not wrong)


def constants_of(program, data):
    """{original text: the one that the program puts in that constant}, with a reader of its own."""
    count = struct.unpack_from("<H", data, 0x86)[0]
    sections = [struct.unpack_from("<IIII", data, 0x98 + 240 + 40 * i + 8) for i in range(count)]
    sections = [(size, a, min(size, n), p) for size, a, n, p in sections]

    def where(address):
        return next(address - a + p for _, a, n, p in sections if a <= address < a + n)
    output = {}
    for i, text in enumerate(program.constants):
        start = program.places["constant %d" % i]
        p = where(start + 7 + struct.unpack_from("<i", data, where(start) + 3)[0])
        output[text] = data[p:data.index(b"\0", p)].decode("utf-8")
    return output


def writing():
    program = game(signature=b"signed by somebody" * 4)
    code, data = program.build(), data_of(program)
    texts = gamemaker_native.NativeTexts(code, data)
    changes = {i: "[è] " + t for i, t in texts.units}
    written = texts.serialize(changes)
    expected = {t: "[è] " + t if t in {u for _, u in texts.units} else t for t in program.constants}
    check("the program written: the translated constants have the new texts, the others the same",
          constants_of(program, written) == expected and constants_of(program, code) == {t: t for t in expected})
    check("the new section can only be read, and the signature is no longer declared",
          struct.unpack_from("<8sIIIIIIHHI", written, 0x98 + 240 + 160)[::9] == (gamemaker_native.SECTION, CONSTANT)
          and struct.unpack_from("<II", written, 0x98 + 144) == (0, 0))
    image, checksum = struct.unpack_from("<I", written, 0x98 + 56)[0], struct.unpack_from("<I", written, 0x98 + 64)[0]
    size, address = struct.unpack_from("<II", written, 0x98 + 240 + 160 + 8)
    total = sum(struct.unpack("<%dH" % (len(written) // 2), written[:0x98 + 64] + b"\0" * 4 + written[0x98 + 68:]))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    check("size of the program in memory and checksum are right", image == _up(address + size, UNIT)
          and checksum == total + len(written))
    check("no translations: the program stays the same", texts.serialize({}) == code)
    for name, options in (("a last section with more bytes in the file than in memory", {"longer": 0x3000}),
                          ("a signature declared where there is not one", {"stale": True})):
        other = game(**options)
        start = other.build()
        output = gamemaker_native.NativeTexts(start, data).serialize(changes)
        check(name + ": written, right after the others in memory", constants_of(other, output) == expected
              and struct.unpack_from("<I", output, 0x98 + 240 + 160 + 12) == struct.unpack_from("<I", start, 0x98 + 56))
    for name, damaged in (("another byte changed", written[:0x500] + b"\xEE" + written[0x501:]),
                          ("a text that is not the expected one", written.replace("[è] OK".encode(), b"[e]  OK"))):
        try:
            gamemaker_native.verify(code, damaged, {p: changes[i] for i in changes for p in texts.uses[i]})
            check("check before writing: %s is refused" % name, False)
        except gamemaker_code.UnknownCode:
            check("check before writing: %s is refused" % name, True)


def full_flow(base):
    project.DATA_ROOT = os.path.join(base, "PatchSmith")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    os.makedirs(automatic.PROFILES_FOLDER)
    os.makedirs(os.path.join(project.DATA_ROOT, "memory"))
    was_open, was_control = project.game_open, configurator.smart_app_control
    project.game_open, configurator.smart_app_control = lambda *a, **k: False, lambda: 0

    def make(name, program, files=()):
        folder = os.path.join(base, name)
        os.makedirs(folder)
        for n, content in [("Game.exe", program.build()), ("data.win", data_of(program))] + list(files):
            os.makedirs(os.path.dirname(os.path.join(folder, n)), exist_ok=True)
            with open(os.path.join(folder, n), "wb") as f:
                f.write(content)
        return folder

    def go(folder, consent, to="it", **options):
        result = automatic.analyze_and_translate(folder, "auto", to, "fake", silent, consent=consent,
                                                 **options)[2]["outcome"]
        with open(os.path.join(folder, "Game.exe"), "rb") as f:
            return result, f.read()
    program = game()
    folder = make("Small Game", program)
    before = fingerprints(folder)
    for consent in (False, None):
        result, _ = go(folder, consent)
        check("without the consent (%s): the question, and nothing changes" % consent,
              result.extra.get("change_program") and not result.extra.get("other_files")
              and "Game.exe" in result.reason and fingerprints(folder) == before)
    configurator.smart_app_control = lambda: 1
    result, _ = go(folder, True)
    check("with Smart App Control: not supported, with the reason", result.code == "NOT_SUPPORTED"
          and "Smart App Control" in result.reason and fingerprints(folder) == before)
    check("the same when trying only a few phrases", "Smart App Control" in getattr(
        automatic.try_phrases(folder, "auto", "it", "fake", silent), "reason", ""))
    configurator.smart_app_control = lambda: 0
    tried = automatic.try_phrases(folder, "auto", "it", "fake", silent)
    check("trying a few phrases needs no consent, and nothing changes", isinstance(tried, dict) and tried["pairs"]
          and fingerprints(folder) == before and not configurator.has_consent(folder))
    result, written = go(folder, True)
    now = constants_of(program, written)
    check("with the consent: translated in the program (%d texts)" % result.translated_items, result.written
          and now[STORY[0]] == "[it] " + STORY[0] and now["Story mode"] == "Story mode"
          and fingerprints(folder)["data.win"] == before["data.win"])
    check("the consent is remembered for this game", go(folder, False)[0].written)
    check("the program written is recognized", gamemaker_native.translated(os.path.join(folder, "Game.exe"))
          and gamemaker_native.programs_of(folder, os.path.join(folder, "data.win")) == [
              os.path.join(folder, "Game.exe")])
    automatic.restore(folder, silent, outcome={})
    check("restore: every file is as before", fingerprints(folder) == before)

    # a few texts in a file, the others in the program
    def tips_file(count):
        return [("tips.json", json.dumps({"tips": [{"text": "Remember to look behind the door number %d." % i}
                                                   for i in range(count)]}).encode())]
    tips = tips_file(12)
    many = {"gml_Object_obj_story_Draw_0": [draw(s) for s in STORY]}
    folder = make("Tips Game", game(more=many), tips)
    before = fingerprints(folder)
    result, _ = go(folder, False)
    check("few texts in the files and the others in the program: the question", result.extra.get("change_program")
          and fingerprints(folder) == before)
    result, _ = go(folder, True)
    check("the same, with the consent: the story is translated (%d texts)" % result.translated_items,
          result.translated_items >= len(STORY))
    for name, consent, control in (("without the consent any more", None, 0), ("with Smart App Control", True, 1)):
        go(folder, True, force=True)
        both = gamemaker_native.translated(os.path.join(folder, "Game.exe"))
        os.remove(configurator._log_file(folder))
        configurator.smart_app_control = lambda control=control: control
        go(folder, consent, force=True)
        configurator.smart_app_control = lambda: 0
        now = fingerprints(folder)
        check("translated, and then %s: the program is again the original one, the file stays translated" % name,
              both and now["Game.exe"] == before["Game.exe"] and now["tips.json"] != before["tips.json"])

    # the same, with the game in a folder of its own
    folder = make("Inner Game", game(more=many), tips)
    os.makedirs(os.path.join(folder, "bin"))
    for n in ("Game.exe", "data.win"):
        os.replace(os.path.join(folder, n), os.path.join(folder, "bin", n))
    result = automatic.analyze_and_translate(folder, "auto", "it", "fake", silent, True, consent=True)[2]["outcome"]
    check("the same, with the program in a folder inside: translated (%d texts)" % result.translated_items,
          gamemaker_native.translated(os.path.join(folder, "bin", "Game.exe")))

    # the same, answering no: only the file, and the next time the question comes back
    folder = make("Other Tips Game", game(more=many), tips)
    before = fingerprints(folder)
    result, _ = go(folder, None, force=True)
    now = fingerprints(folder)
    check("the same, answering no: only the file is translated, and it is said", result.translated_items == 12
          and result.code == "PARTIAL" and result.extra.get("left_in") == "program"
          and now["Game.exe"] == before["Game.exe"] and now["tips.json"] != before["tips.json"])
    result, _ = go(folder, False)
    check("the next time the question comes back", result.extra.get("change_program"))
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        cli.main(["auto", folder, "--a", "it", "--backend", "fake", "--force"])
    check("command line: how to translate the program too, and it stays the same",
          "--modify-executables" in output.getvalue() and fingerprints(folder)["Game.exe"] == before["Game.exe"])

    # a file of the game's language, which PatchSmith knows
    def language_file(count):
        lines = {"line_%d" % i: "Bring the lantern number %d to the old bridge." % i for i in range(count)}
        return [("lang/english.json", json.dumps(lines).encode()),
                ("lang/german.json", json.dumps({k: t + " auf Deutsch" for k, t in lines.items()}).encode())]
    folder = make("Language Game", game(more=many), language_file(40))
    before = fingerprints(folder)
    result, _ = go(folder, False, regenerate=True, reuse=os.path.join(base, "another game.json"))
    check("a language file with fewer texts than the program: the question, with the choices made so far",
          result.extra.get("other_files") is True and result.extra.get("regenerate") is True
          and result.extra.get("reuse") and fingerprints(folder) == before)
    check("without an answer the game is not registered: its translations of another folder can still be reused",
          automatic.find_profile(folder) is None)
    result, _ = go(folder, None)
    check("the same, answering no: only the file is translated, and it is said", result.translated_items == 40
          and result.extra.get("left_in") == "program" and fingerprints(folder)["Game.exe"] == before["Game.exe"])
    result, _ = go(folder, True)
    check("the same, answering yes afterwards: both (%d texts)" % result.translated_items,
          result.translated_items >= 40 + len(STORY))
    now = fingerprints(folder)
    os.remove(configurator._log_file(folder))  # (e.g. the game was moved to another folder)
    result, _ = go(folder, False)
    profile = automatic._read_profile(automatic.find_profile(folder))
    check("without the consent of before: the question, and until the answer nothing changes",
          result.extra.get("change_program") and fingerprints(folder) == now
          and [v["path"] for v in profile["file"]] == ["lang/english.json", "Game.exe"])
    go(folder, None)
    check("then, answering no: the program is again the original one", fingerprints(folder)["Game.exe"]
          == before["Game.exe"])
    folder = make("Written Game", game(more=many), language_file(200))
    result, _ = go(folder, False)
    check("a language file with more texts than the program: no question", result.written
          and result.translated_items == 200 and not result.extra.get("left_in"))

    # an update of the game, with new texts; then a translation corrected by hand in the file
    def lines_of(name, suffix=""):
        with open(os.path.join(folder, *name.split("/")) + suffix, encoding="utf-8") as f:
            return [v for _, _, v in automatic.adapter_webjson.leaves(json.load(f))]
    for kind, name, files in (("language", "lang/english.json", language_file), ("text", "tips.json", tips_file)):
        folder = make("Updated Game, %s file" % kind, game(), files(200))
        go(folder, None, force=True)
        first = len(lines_of(name)), all(t.startswith("[it] ") for t in lines_of(name))
        for n, content in files(260):
            with open(os.path.join(folder, *n.split("/")), "wb") as f:
                f.write(content)
        go(folder, None, force=True)
        now = lines_of(name)
        check("%s file changed by an update: also its new texts are translated at once" % kind,
              first == (200, True) and len(now) == 260 and all(t.startswith("[it] ") for t in now))
        path = os.path.join(folder, *name.split("/"))
        with open(path, encoding="utf-8") as f:
            corrected = f.read().replace("number 7 ", "number seven ").replace("number 7.", "number seven.")
        with open(path, "w", encoding="utf-8") as f:
            f.write(corrected)
        go(folder, None, force=True)
        check("%s file corrected by hand after the translation: the original stays the one of before" % kind,
              "seven" in corrected and len(lines_of(name)) == 260
              and not any(t.startswith("[it] ") or "seven" in t for t in lines_of(name, project.BACKUP_SUFFIX)))
        with open(path, "w", encoding="utf-8") as f:
            f.write(corrected)
        go(folder, None, "es", force=True)
        check("%s file corrected by hand, then another language: translated from the original" % kind,
              all(t.startswith("[es] ") and "[it]" not in t for t in lines_of(name)) and not any(
                  t.startswith("[") or "seven" in t for t in lines_of(name, project.BACKUP_SUFFIX)))
        saved = project.memory_path(automatic._read_profile(automatic.find_profile(folder)), True)
        with open(saved, "w", encoding="utf-8") as f:
            f.write("{")
        result, _ = go(folder, None, "fr", force=True)
        check("%s file, with the translations of another language damaged: translated all the same" % kind,
              result.written and all(t.startswith("[fr] ") for t in lines_of(name)))

    # everything from scratch, when the program can't be translated any more
    folder = make("Blocked Game", game(more=many), tips_file(12))
    before = fingerprints(folder)
    _, changed = go(folder, True, force=True)
    configurator.smart_app_control = lambda: 1
    result, again = go(folder, True, force=True, regenerate=True)
    configurator.smart_app_control = lambda: 0
    check("everything again with Smart App Control on: the program is again the original one",
          changed != again and fingerprints(folder)["Game.exe"] == before["Game.exe"] and result.translated_items == 12)

    # another program in the folder: a copy made by hand, a damaged one
    folder = make("Copied Game", game(), [("Another copy.exe", game().build()), ("Broken.exe", b"MZ" + b"\0" * 70)])
    lines = []
    automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append, consent=True)
    check("more programs in the folder: the one with the name of the game is translated, and it is said",
          gamemaker_native.translated(os.path.join(folder, "Game.exe"))
          and not gamemaker_native.translated(os.path.join(folder, "Another copy.exe"))
          and any("more than one program" in x and "Game.exe" in x for x in lines))
    for name, places in (("no alignment", b"\0" * 8), ("one that is not a power of two", b"\0\x30\0\0\0\x02\0\0")):
        with open(os.path.join(folder, "Broken.exe"), "wb") as f:
            code = game().build()
            f.write(code[:0x98 + 32] + places + code[0x98 + 40:])
        check("a program with %s is left out" % name, os.path.join(folder, "Broken.exe") not in
              gamemaker_native.programs_of(folder, os.path.join(folder, "data.win")))
    folder = make("Full Game", game(after=b"archive"))
    before = fingerprints(folder)
    result, _ = go(folder, False)
    check("a program that can't be written: not supported, without the question", result.code == "NOT_SUPPORTED"
          and not result.extra.get("change_program") and fingerprints(folder) == before)
    project.game_open, configurator.smart_app_control = was_open, was_control


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    instructions()
    analysis()
    doubts()
    refusals()
    writing()
    full_flow(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
