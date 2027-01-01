"""Test of the texts inside the program of a GameMaker game compiled with YYC, on programs made at random.

Usage: python -I test/test_gamemaker_random.py <empty_temp_folder> [number of programs] [first one]
Each program moves texts in all the ways that a compiler can choose, and is also run here, step by step, many times and
on different ways: a text that even once arrives to a key or to a comparison must never be among those to translate.
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(1, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import gamemaker_native  # noqa: E402
from test_gamemaker_native import (  # noqa: E402
    ARGUMENT, FRAME, LIST, RAX, RAX_S, RCX_S, at, call, data_of, game, here, on_stack, script, variable)

SLOTS, ARGUMENTS, CAPTURED, RUNS = 8, 2, 3, 40
SLOT, TEMPORARY, NUMBER, POINTERS, RESULT_OF, STRUCTURE_OF, STRUCTURE = 0x100, 0x30, 0x38, 0x40, 0x60, 0x68, 0xB0
LOAD_RAX, STORE_RAX, LOAD_RCX = "48 8b 84 24", "48 89 84 24", "48 8b 8c 24"


def raw(code):
    return [bytes.fromhex(code)]


class Thrown(Exception):
    """An error of the game, in a call."""


class Maker:
    """Makes a program at random. Each step is a couple: a function that gives its instructions, and one that does the
    same on the values, here. A value is the set of the texts it is made of; an address is (where, position)."""

    def __init__(self, seed, attempts=True):
        """attempts: also with some "try"."""
        self.attempts, self.trying, self.calls = random.Random(-1 - seed) if attempts else None, 0, False
        self.random = random.Random(seed)
        self.size = self.random.choice([4, 6, 9, 14])
        self.texts, self.keys, self.variables, self.pieces = 0, set(), {}, {}
        self.scripts = []  # [(name, steps)], from the last one: each one calls only those already made
        self.inner = []
        for i in range(self.random.randint(0, 2)):
            self.inner.append(("inner %d" % i, self.block(True, 2)))
        for i in range(self.random.randint(1, 3)):
            self.scripts.append(("gml_Script_r%d" % i, self.block(False, 2)))
        self.events = [("gml_Object_obj_r%d_Create_0" % i, self.block(None, 2)) for i in range(2)]

    # --- where a value is: rax = its address ---

    def source(self, inner, depth=0):
        r = self.random
        kind = r.choice(["text", "text", "slot", "slot", "slot", "pointer", "read-only", "register", "own", "index",
                         "either"])
        if kind == "text":
            text = "Sentence number %d of the old story." % self.texts
            self.texts += 1
            return lambda n: at(RAX, n.constant(text)), lambda f: ({0: frozenset([text])}, 0)
        if kind == "slot":
            i = r.randrange(SLOTS)
            return lambda n: on_stack(RAX_S, SLOT + 16 * i), lambda f: (f.slots, i)
        if kind in ("pointer", "read-only"):
            i = r.randrange(2) + (2 if kind == "read-only" else 0)
            return lambda n: on_stack(LOAD_RAX, POINTERS + 8 * i), lambda f: f.pointers[i]
        if kind == "register":
            return lambda n: raw("48 89 d8"), lambda f: f.register
        if kind == "own" and inner is not None:
            i = r.randrange(CAPTURED if inner else ARGUMENTS)
            return lambda n: on_stack(LOAD_RAX, STRUCTURE_OF if inner else ARGUMENT) + \
                [b"\x48\x8b\x40" + bytes([8 * i])], lambda f: f.received[i]
        if kind == "index":
            first = r.randrange(SLOTS - 1)
            last = r.randrange(first + 1, SLOTS)
            one = r.random() < 0.5

            def code(n):
                return on_stack("8b 8c 24", NUMBER) + raw("48 63 c9 48 c1 e1 04") + (
                    on_stack("48 8d 84 0c", SLOT + 16 * first) if one else
                    on_stack(RAX_S, SLOT + 16 * first) + raw("48 01 c8"))
            return code, lambda f: (f.slots, f.random.randint(first, last))
        if kind == "either" and not depth:
            (a, a_run), (b, b_run) = self.source(inner, 1), self.source(inner, 1)
            return lambda n: b(n) + raw("48 89 c2") + a(n) + raw("48 0f 45 c2"), \
                lambda f: (a_run if f.random.random() < 0.5 else b_run)(f)
        i = r.randrange(SLOTS)
        return lambda n: on_stack(RAX_S, SLOT + 16 * i), lambda f: (f.slots, i)

    # --- where a value goes: rcx = its address ---

    def target(self, inner):
        kind = self.random.choice(["slot", "slot", "slot", "pointer", "register", "own"])
        i = self.random.randrange(SLOTS)
        if kind == "pointer":
            return lambda n: on_stack(LOAD_RCX, POINTERS + i % 2 * 8), lambda f: f.pointers[i % 2]
        if kind == "register":
            return lambda n: raw("48 89 d9"), lambda f: f.register
        if kind == "own" and inner:
            i %= CAPTURED
            return lambda n: on_stack(LOAD_RCX, STRUCTURE_OF) + [b"\x48\x8b\x49" + bytes([8 * i])], \
                lambda f: f.received[i]
        if kind == "own" and inner is False:
            return lambda n: on_stack(LOAD_RCX, RESULT_OF), lambda f: f.result
        return lambda n: on_stack(RCX_S, SLOT + 16 * i), lambda f: (f.slots, i)

    # --- the steps ---

    def step(self, inner, depth, kind=None):
        if self.attempts and depth and not kind and self.attempts.random() < 0.12:
            return self.attempt(inner, depth)
        code, does = self.simple(inner, depth, kind)

        def step(f):
            if self.trying and f.random.random() < 0.15:
                raise Thrown  # (before the call does something)
            does(f)
        return (code, step) if self.calls else (code, does)

    def attempt(self, inner, depth):
        """A "try": the error can come in any call, also inside a script that is called there."""
        says = self.attempts.random() < 0.7
        inside, after = (self.block(inner, d, False) for d in (depth - 1, 0))

        def again(n):  # after an error the registers are read again
            return on_stack("48 8d 9c 24", SLOT) + on_stack("0f 10 b4 24", SLOT)

        def attempt(f):
            self.trying += 1
            wrong = False
            try:
                run(inside, f)
            except Thrown:
                wrong = True
            finally:
                self.trying -= 1
            f.register, f.held = (f.slots, 0), get((f.slots, 0))
            if wrong:
                run(after, f)
                f.register, f.held = (f.slots, 0), get((f.slots, 0))
        return lambda n: n.attempt([lambda n: code_of(inside, n)], [again, lambda n: code_of(after, n)],
                                   says) + again(n), attempt

    def simple(self, inner, depth, kind):
        r = self.random
        kind = kind or r.choice(["move"] * 6 + ["point"] * 3 + ["draw"] * 3 + [
            "join", "read", "write", "hold", "drop", "script", "inner"] + ["key", "same"] * (r.random() < 0.3) + [
            "if", "loop"] * (depth > 0))
        (a, a_run), (b, b_run), (to, to_run) = self.source(inner), self.source(inner), self.target(inner)
        name = "variable_%d" % r.randrange(3)
        self.calls = kind not in ("move", "point", "hold", "drop", "if", "loop")
        if kind == "move":
            way = r.choice([at("e8", "copy"), raw("0f 10 00 0f 11 01"),
                            raw("48 8b 10 48 89 11 8b 50 08 89 51 08 8b 50 0c 89 51 0c"),
                            raw("48 89 c6 48 89 cf b9 10 00 00 00 f3 a4")])

            self.calls = way == at("e8", "copy")

            def move(f):
                value = get(a_run(f))
                put(to_run(f), value)
            return lambda n: a(n) + raw("48 89 c2") + to(n) + way, move
        if kind == "point":
            i = r.randrange(5)
            j = r.randrange(SLOTS)
            if i > 1 and i < 4:  # only read: also the address of a text
                return lambda n: a(n) + on_stack(STORE_RAX, POINTERS + 8 * i), \
                    lambda f: f.pointers.__setitem__(i, a_run(f))
            if i == 4:
                def turn(f):
                    f.register = to_run(f)
                return lambda n: to(n) + raw("48 89 cb"), turn
            return lambda n: on_stack(RAX_S, SLOT + 16 * j) + on_stack(STORE_RAX, POINTERS + 8 * i), \
                lambda f: f.pointers.__setitem__(i, (f.slots, j))
        if kind == "join":
            def join(f):
                value = get(a_run(f)) | get(b_run(f))
                put(to_run(f), value)
            return lambda n: b(n) + on_stack(STORE_RAX, TEMPORARY) + a(n) + raw("48 89 c2") + \
                on_stack("4c 8b 84 24", TEMPORARY) + to(n) + at("e8", "join"), join
        if kind == "read":
            i = r.randrange(SLOTS)
            return variable("read", name, SLOT + 16 * i), \
                lambda f: put((f.slots, i), self.variables.get(name, frozenset()))
        if kind == "write":
            return variable("write", name, a), lambda f: self.variables.__setitem__(name, get(a_run(f)))
        if kind == "draw":
            return call("draw_text", a, result=0x70), lambda f: None
        if kind == "key":
            return call("ini_key_delete", a, result=0x70), lambda f: self.keys.update(get(a_run(f)))
        if kind == "same":
            def same(f):  # (two whole texts are the same, or not, also after the translation; not their pieces)
                one, other = get(a_run(f)), get(b_run(f))
                if one and other and one != other and len(one | other) > 2:
                    self.keys.update(one | other)
            return lambda n: b(n) + on_stack(STORE_RAX, TEMPORARY) + a(n) + raw("48 89 c1") + \
                on_stack("48 8b 94 24", TEMPORARY) + at("e8", "same") + raw("84 c0"), same
        if kind == "hold":
            def hold(f):
                f.held = get(a_run(f))
            return lambda n: a(n) + raw("0f 10 30"), hold
        if kind == "drop":
            return lambda n: to(n) + raw("0f 11 31"), lambda f: put(to_run(f), f.held)
        if kind == "script" and self.scripts and inner is not True:
            called, steps = r.choice(self.scripts)
            i = r.randrange(SLOTS)

            def go(f):  # (the result has a place of its own, empty at the start)
                result = {}
                run(steps, Frame(f.random, [a_run(f), b_run(f)], (result, 0)))
                put((f.slots, i), result.get(0, frozenset()))
            return lambda n: script(called, a, b, result=0x70)(n) + on_stack("0f 10 84 24", 0x70) + \
                on_stack("0f 11 84 24", SLOT + 16 * i), go
        if kind == "inner" and self.inner and inner is not True:
            called, steps = r.choice(self.inner)
            places = [r.randrange(SLOTS) for _ in range(CAPTURED)]

            def structure(n):
                code = []
                for i, j in enumerate(places):
                    code += on_stack(RAX_S, SLOT + 16 * j) + on_stack(STORE_RAX, STRUCTURE + 8 * i)
                return code + on_stack(RCX_S, STRUCTURE) + at("e8", called)
            return structure, lambda f: run(steps, Frame(f.random, [(f.slots, j) for j in places]))
        if kind == "if":
            yes, no = self.block(inner, depth - 1, False), self.block(inner, depth - 1, False)
            self.calls = False

            def choice(n):
                other, end = n.label(), n.label()
                return at("0f 84", other) + code_of(yes, n) + at("e9", end) + here(other) + code_of(no, n) + here(end)
            return choice, lambda f: run(yes if f.random.random() < 0.5 else no, f)
        if kind == "loop":
            again = self.block(inner, depth - 1, False)
            self.calls = False

            def loop(n):
                start = n.label()
                return here(start) + code_of(again, n) + at("0f 85", start)

            def around(f):
                for _ in range(f.random.randint(1, 3)):
                    run(again, f)
            return loop, around
        return call("draw_text", a, result=0x70), lambda f: None

    def block(self, inner, depth, whole=True):
        steps = [self.step(inner, depth) for _ in range(self.random.randint(2, self.size if whole else 4))]
        if not whole:
            return steps
        for kind in self.random.sample(["draw"] * 5 + ["key", "same"], 3):  # what the places have in the end
            steps.append(self.step(inner, 0, kind))

        def start(n):  # the addresses are always of something
            code = on_stack("4c 89 84 24", RESULT_OF) + on_stack("48 89 8c 24", STRUCTURE_OF)
            for i in range(4):
                code += on_stack(RAX_S, SLOT + 16 * i) + on_stack(STORE_RAX, POINTERS + 8 * i)
            return code + on_stack("48 8d 9c 24", SLOT)
        return [(start, lambda f: None)] + steps

    def program(self):
        more = {name: [lambda n, s=steps: code_of(s, n)] for name, steps in self.scripts + self.events}
        pieces = {name: (None, [lambda n, s=steps: on_stack("48 81 ec", FRAME) + code_of(s, n) + on_stack(
            "48 81 c4", FRAME) + [b"\xc3"]]) for name, steps in self.inner}
        return game(more=more, pieces=pieces, split=self.random if self.random.random() < 0.5 else None,
                    version=3 if self.attempts and self.attempts.random() < 0.25 else 4)

    def run(self, seed):
        for turn in range(RUNS):
            chance = random.Random(seed * 1000 + turn)
            for name, steps in chance.sample(self.events, len(self.events)):
                run(steps, Frame(chance, []))


class Frame:
    """The values of a function while it runs."""

    def __init__(self, chance, received, result=None):
        self.random, self.received, self.result = chance, received, result
        self.slots, self.held = {}, frozenset()
        self.pointers = {i: (self.slots, i) for i in range(4)}
        self.register = self.slots, 0


def get(address):
    return address[0].get(address[1], frozenset())


def put(address, value):
    address[0][address[1]] = value


def run(steps, frame):
    for _, step in steps:
        step(frame)


def code_of(steps, n):
    return [x for code, _ in steps for x in code(n)]


def one(seed, attempts=True):
    """(the texts to translate that must stay as they are, how many are shown only, how many of them are found, the
    functions not followed)."""
    maker = Maker(seed, attempts)
    program = maker.program()
    texts = gamemaker_native.NativeTexts(program.build(), data_of(program))
    units = {t for _, t in texts.units if t.startswith("Sentence")}
    maker.run(seed)
    why = {texts.strings[i]: r for i, r in texts.kept.items()}
    free = {t for t in program.constants if t.startswith("Sentence")} - maker.keys
    return sorted(units & maker.keys), len(free), len(units & free), texts.not_followed, why


RARE = 2698, 5064, 7811  # defects that nearly no other program finds


def main(base, count="400", first="0"):
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    wrong, free, found, lost = [], 0, 0, 0
    for seed in list(range(int(first), int(first) + int(count))) + list(RARE):
        bad, f, g, unread, _ = one(seed, seed not in RARE)
        wrong += [(seed, bad)] if bad else []
        free, found, lost = free + f, found + g, lost + bool(unread)
    checks = [("%d programs: no key and no text that is compared would be translated" % (int(count) + len(RARE)),
               not wrong),
              ("%d of the %d texts that never arrive there are translated" % (found, free), found * 10 > free),
              ("nearly all the functions are followed (%d programs with one that is not)" % lost,
               lost * 10 < int(count))]
    for name, ok in checks:
        print(("OK    " if ok else "ERROR ") + "  " + name)
    for seed, bad in wrong[:20]:
        print("    program", seed, bad)
    return all(ok for _, ok in checks)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(*sys.argv[1:]) else 1)
