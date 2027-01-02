"""Test of the texts written in the code of a GameMaker game (data.win): which ones are translated, and how.

Usage: python -I test/test_gamemaker_data.py <empty_temp_folder>
The games are made here, instruction by instruction, for several versions of GameMaker: no game file is needed.
"""
import hashlib
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import (adapter_gamemaker, auto as automatic, backend, characters as chars, checks, gamemaker,
                        gamemaker_code, project)  # noqa: E402
from patchsmith.outcome import window  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


# --- a small compiler: from the instructions to a data.win ------------------------------------------------------------

TYPES = {"d": 0, "f": 1, "i": 2, "l": 3, "b": 4, "v": 5, "s": 6, "e": 15}
MATH = {"conv": 0x07, "add": 0x0C, "cmp": 0x15}
JUMPS = {"b": 0xB6, "bt": 0xB7, "bf": 0xB8, "pushenv": 0xBA, "popenv": 0xBB}
EQUAL = 3
SELF, GLOBAL, LOCAL, BUILTIN = -1, -5, -7, -6


class Game:
    """The chunks of a data.win. functions_after: the address of a function's first use is the one after the
    instruction (from GameMaker 2.3). rooms: the texts placed in the rooms (only what matters here: what points to
    them)."""

    def __init__(self, version=17, major=2, functions_after=True, code=(), assets=(), fonts=None, yyc=False,
                 duplicates=(), rooms=()):
        self.version, self.major, self.functions_after, self.yyc = version, major, functions_after, yyc
        self.code, self.assets, self.fonts = list(code), list(assets), fonts or {}
        self.strings, self.places = [], {}
        self.rooms = list(rooms)
        for text in ("game", "Game", "Default") + tuple(self.assets) + tuple(self.rooms):
            self.string(text)
        self.duplicates = duplicates

    def string(self, text, copy=0):
        """The position in STRG (copy: another string with the same text)."""
        if (text, copy) not in self.places:
            self.places[text, copy] = len(self.strings)
            self.strings.append(text)
        return self.places[text, copy]

    def _assemble(self, instructions):
        """(words, uses of variables and functions, start of each function inside)."""
        words, labels, jumps, uses, starts = [], {}, [], [], {}
        for item in instructions:
            op, rest = item[0], item[1:]
            if op == "label":
                labels[rest[0]] = len(words)
            elif op == "function":
                starts[rest[0]] = len(words) * 4
            elif op == "s":
                words += [0xC0060000, self.string(*rest)]
            elif op == "n":
                words.append(0x840F0000 | rest[0] & 0xFFFF)
            elif op == "d":
                words += [0xC0000000, *struct.unpack("<II", struct.pack("<d", rest[0]))]
            elif op in ("v", "pop"):
                name, instance = rest[0], rest[1]
                kind = TYPES[rest[2]] if len(rest) > 2 else 5
                uses.append(("variable", name, instance, len(words), rest[3] if len(rest) > 3 else 0xA0))
                words += [(0xC0050000 if op == "v" else 0x45050000 | kind << 20) | instance & 0xFFFF, 0]
            elif op == "call":
                uses.append(("function", rest[0], 0, len(words), 0))
                words += [0xD9020000 | rest[1], 0]
            elif op == "pushfunction":
                uses.append(("function", rest[0], 0, len(words), 0))
                words += [0xC0020000, 0]
            elif op == "callv":
                words.append(0x99050000 | rest[0])
            elif op in MATH:
                words.append(MATH[op] << 24 | TYPES[rest[0]] << 16 | TYPES[rest[1]] << 20 | (
                    rest[2] << 8 if len(rest) > 2 else 0))
            elif op in JUMPS:
                jumps.append((len(words), JUMPS[op], rest[0]))
                words.append(0)
            else:
                words.append({"popz": 0x9E050000, "ret": 0x9C050000, "exit": 0x9D020000,
                              "dup": 0x86050000, "bad": 0x33000000}[op])
        labels.setdefault("end", len(words))
        for at, op, label in jumps:
            words[at] = op << 24 | (labels[label] - at) & 0x7FFFFF
        return words, uses, starts

    def build(self):
        self._layout = {"STRG": 0, "CODE": 0, "TXTR": 0}
        self._string_at = {}
        for _ in range(3):  # the addresses are known only when everything has its place
            data = self._build()
        return data

    def _pointer(self, text):
        return self._string_at.get(self.string(text), 0) + 4

    def _build(self):
        output = bytearray(b"FORM\0\0\0\0")
        blobs, uses, entries = [], {}, []
        for name, instructions in self.code:
            words, found, starts = self._assemble(instructions)
            blobs.append((name, words))
            entries.append((name, len(blobs) - 1, 0))
            entries += [(n, len(blobs) - 1, at) for n, at in starts.items()]
            for kind, who, instance, at, how in found:
                uses.setdefault((kind, who, instance), []).append((len(blobs) - 1, at, how))
        for name, _, _ in entries:
            self.string(name)
        for _, who, _ in uses:
            self.string(who)

        def chunk(name, make):
            nonlocal output
            output += name.encode() + b"\0\0\0\0"
            start = len(output)
            make(start)
            output += b"\0" * (-len(output) % 16)
            struct.pack_into("<I", output, start - 4, len(output) - start)

        def add(form, *values):
            nonlocal output
            output += struct.pack("<" + form, *values)

        def gen8(_):
            add("BBHIIII", 0, self.version, 0, self._pointer("game"), self._pointer("Default"), 0, 0)
            add("I16sIIIII", 1, b"", self._pointer("Game"), self.major, 0, 0, 0)
            add("60s", b"")

        def sprites(start):  # only what matters here: a name that an asset points to
            add("I", len(self.assets))
            for k in range(len(self.assets)):
                add("I", start + 4 + 4 * len(self.assets) + 80 * k)
            for name in self.assets:
                add("I76s", self._pointer(name), b"")

        def fonts(start):
            add("I", len(self.fonts))
            table = len(output)
            add("%ds" % (4 * len(self.fonts)), b"")
            for k, (name, letters) in enumerate(self.fonts.items()):
                struct.pack_into("<I", output, table + 4 * k, len(output))
                add("I48s", self._pointer(name), b"")
                add("I", len(letters))
                first = len(output) + 4 * len(letters)
                add("%dI" % len(letters), *[first + 16 * i for i in range(len(letters))])
                for c in sorted(letters):
                    add("HHHHHhhH", ord(c), 0, 0, 8, 8, 8, 0, 0)

        def code(start):
            nonlocal output
            add("I", len(entries))
            first = start + 4 + 4 * len(entries)
            add("%dI" % len(entries), *[first + 20 * k for k in range(len(entries))])
            where = first + 20 * len(entries)
            self._blob_at = []
            for _, words in blobs:
                self._blob_at.append(where)
                where += 4 * len(words)
            for k, (name, blob, offset) in enumerate(entries):
                add("IIHHiI", self._pointer(name), 4 * len(blobs[blob][1]), 1, 0,
                    self._blob_at[blob] - (first + 20 * k + 12), offset)
            for _, words in blobs:
                add("%dI" % len(words), *words)
            for (kind, who, _), places in uses.items():  # each use says how far the next one is; the last has the name
                at = [self._blob_at[b] + 4 * i for b, i, _ in places]
                for k, (_, _, how) in enumerate(places):
                    value = at[k + 1] - at[k] if k + 1 < len(at) else self.string(who)
                    struct.pack_into("<I", output, at[k] + 4, value | how << 24)

        def first_use(places):
            b, i, _ = places[0]
            return self._blob_at[b] + 4 * i

        def variables(_):
            add("III", 1, 1, 1)
            for (kind, who, instance), places in uses.items():
                if kind == "variable":
                    add("IiiII", self._pointer(who), instance, 0, len(places), first_use(places))

        def functions(_):
            items = [(who, places) for (kind, who, _), places in uses.items() if kind == "function"]
            add("I", len(items))
            for who, places in items:
                add("III", self._pointer(who), len(places), first_use(places) + 4 * self.functions_after)
            add("I", 0)

        def strings(start):
            add("I", len(self.strings))
            table = len(output)
            add("%ds" % (4 * len(self.strings)), b"")
            for i, text in enumerate(self.strings):
                output.extend(b"\0" * (-len(output) % 4))
                struct.pack_into("<I", output, table + 4 * i, len(output))
                self._string_at[i] = len(output)
                raw = text.encode("utf-8")
                add("I%dsB" % len(raw), len(raw), raw, 0)

        chunk("GEN8", gen8)
        chunk("SPRT", sprites)
        chunk("FONT", fonts)
        if self.rooms:
            chunk("ROOM", lambda _: add("%dI" % (1 + len(self.rooms)), len(self.rooms),
                                        *map(self._pointer, self.rooms)))
        if not self.yyc:
            chunk("CODE", code)
            chunk("VARI", variables)
            chunk("FUNC", functions)
        chunk("STRG", strings)
        chunk("TXTR", lambda _: add("I60s", 0, b"\x89PNG"))
        chunk("AUDO", lambda _: add("I28s", 0, b"RIFF"))
        struct.pack_into("<I", output, 4, len(output) - 8)
        return bytes(output)


# --- pieces of code ---------------------------------------------------------------------------------------------------

def text(t, copy=0):
    return [("s", t, copy), ("conv", "s", "v")]


def number(n):
    return [("n", n), ("conv", "e", "v")]


def call(name, *arguments):
    """name(arguments): GameMaker puts them on the stack from the last one."""
    return [x for a in reversed(arguments) for x in a] + [("call", name, len(arguments))]


def do(name, *arguments):
    return call(name, *arguments) + [("popz",)]


def draw(what):
    return do("draw_text", number(10), number(20), what)


def variable(name, instance=SELF):
    return [("v", name, instance)]


def let(name, value, instance=SELF):
    return value + [("pop", name, instance, "v")]


def when(condition, then, label):
    return condition + [("bf", label)] + then + [("label", label)]


def equal(value, literal, copy=0):
    return value + [("s", literal, copy), ("cmp", "s", "v", EQUAL)]


CODE = [
    ("gml_Object_obj_menu_Create_0",
     let("title", text("Open the old door?")) + let("state", text("Main Menu")) + let("lone", text("Rest here")) +
     let("hint", text("Hello @name@, how are you?")) + let("speed", number(3)) +
     do("ds_map_add", variable("map"), text("Best score"), text("The dragon sleeps in the cave.")) +
     let("unknown", text("A long story, never shown anywhere.")) + let("key", text("Left Arrow")) +
     let("saved", call("ini_read_string", text("Game Options"), text("Sound Level"), text("Very Loud"))) +
     do("steam_set_achievement", text("Winner takes all")) + [("exit",)]),
    ("gml_Object_obj_menu_Draw_0",
     draw(text("Welcome, hero!")) + draw(variable("title")) + draw(variable("state")) +
     when(equal(variable("state"), "Main Menu"), draw(text("Sword")), "a") +
     draw(call("string_replace", variable("hint"), text("@name@"), variable("player"))) +
     draw(call("ds_map_find_value", variable("map"), text("Best score"))) +
     # cond ? "Yes, please" : "No, thanks": the text is on the stack while the code jumps
     [("v", "sure", SELF), ("conv", "v", "b"), ("bf", "no")] + text("Yes, please") + [("b", "both")] +
     [("label", "no")] + text("No, thanks") + [("label", "both")] + number(20) + number(10) +
     [("call", "draw_text", 3), ("popz",)] +
     draw(text("Twice here")) + when(equal(variable("where"), "Twice here", 1), draw(text("42")), "b") +
     # "Score: " + string(points)
     draw([("s", "Your score: "), *call("string", variable("points")), ("add", "v", "s")]) +
     when(equal(call("string_lower", variable("lone")), "rest here"), draw(variable("lone")), "c") +
     draw(variable("key")) + do("keyboard_set_map", variable("other"), number(3)) +
     do("ds_list_find_index", variable("list"), variable("key")) + [("exit",)]),
]
SCRIPTS = [
    # function say(what) { draw_text(10, 20, what) }   say("Good morning to you")
    ("gml_GlobalScript_scr_say",
     [("b", "after"), ("function", "gml_Script_say")] + draw(variable("argument0", BUILTIN)) + [("exit",)] +
     [("label", "after")] + do("gml_Script_say", text("Good morning to you")) + [("exit",)]),
]
OLD_SCRIPTS = [  # up to GameMaker 2.2: a script is a piece of code of its own, called by its name
    ("gml_Script_say", draw(variable("argument0", BUILTIN)) + [("exit",)]),
    ("gml_Object_obj_say_Create_0", do("say", text("Good morning to you")) + [("exit",)]),
]
TRANSLATED = {"Welcome, hero!", "Open the old door?", "Hello @name@, how are you?", "The dragon sleeps in the cave.",
              "Yes, please", "No, thanks", "Your score: ", "Good morning to you", "A long story, never shown anywhere."}
KEPT = {"Main Menu": "compared", "Sword": "also a name in the game", "Best score": "key", "Winner takes all":
        "given to steam_set_achievement", "Game Options": "given to ini_read_string", "Sound Level":
        "given to ini_read_string", "Twice here": "compared", "Rest here": "compared",
        "Left Arrow": "given to ds_list_find_index", "@name@": "looked for in other texts", "42": "no words"}
ASCII = set(chars.ASCII)


def game(version=17, major=2, after=True, scripts=None, more=(), main=CODE, **options):
    options.setdefault("fonts", {"fnt_text": {c for c in map(chr, range(32, 127))}})
    return Game(version, major, after, main + (scripts or (SCRIPTS if after else OLD_SCRIPTS)) + list(more),
                ["Sword"], **options)


# --- another reader, written on its own, to look at the files that PatchSmith writes ----------------------------------

def reread(data):
    """({chunk: (start, content)}, [(address, text) of each string])."""
    assert data[:4] == b"FORM" and struct.unpack("<I", data[4:8])[0] == len(data) - 8
    chunks, p = {}, 8
    while p < len(data):
        size = int.from_bytes(data[p + 4:p + 8], "little")
        chunks[data[p:p + 4].decode()] = (p + 8, data[p + 8:p + 8 + size])
        p += 8 + size
    assert p == len(data)
    strings, content = [], chunks["STRG"][1]
    for i in range(int.from_bytes(content[:4], "little")):
        at = int.from_bytes(content[4 + 4 * i:8 + 4 * i], "little")
        size = int.from_bytes(data[at:at + 4], "little")
        assert data[at + 4 + size] == 0 and at % 4 == 0
        strings.append((at, data[at + 4:at + 4 + size].decode("utf-8")))
    return chunks, strings


def only_these_changed(before, after, expected):
    """True if in 'after' only the texts expected {position: text} are different, and all the rest is in its place."""
    (old, was), (new, now) = reread(before), reread(after)
    if list(old) != list(new) or len(was) != len(now):
        return False
    for name in old:
        a, b = old[name], new[name]
        same = a == b if name not in ("STRG", "AUDO") else a[0] == b[0] and b[1].startswith(a[1]) if name == "AUDO" \
            else a[0] == b[0] and a[1][4 + 4 * len(was):] == b[1][4 + 4 * len(was):]
        if not same:
            return False
    return all(now[i][1] == expected[i] if i in expected else now[i] == was[i] for i in range(len(was)))


def fingerprints(folder):
    output = {}
    for root, _, files in os.walk(folder):
        for f in files:
            with open(os.path.join(root, f), "rb") as x:
                output[os.path.relpath(os.path.join(root, f), folder)] = hashlib.sha256(x.read()).hexdigest()
    return output


def refused(data):
    """The error of a data.win that must not be touched (None if it is read)."""
    try:
        gamemaker_code.CodeTexts(data)
    except gamemaker.GameMakerError as e:
        return e
    return None


def analysis():
    versions = [("GameMaker Studio 1.4 (15)", dict(version=15, major=1, after=False)),
                ("GameMaker Studio 1.4 (16)", dict(version=16, major=1, after=False)),
                ("GameMaker 2 (17)", dict(version=17, major=2, after=False)),
                ("GameMaker 2.3 or newer (17, functions)", dict(version=17, major=2, after=True))]
    for name, options in versions:
        texts = gamemaker_code.CodeTexts(game(**options).build())
        check("%s: the texts shown to the player, and only those" % name,
              {t for _, t in texts.units} == TRANSLATED and not texts.not_followed)
        kept = {texts.strings[i]: why for i, why in texts.kept.items()}
        wrong = {t: kept.get(t) for t, why in KEPT.items() if kept.get(t) != why}
        check("%s: the others stay, each with its reason" % name, not wrong)
        if wrong:
            print("   ", wrong)
    check("a word that the code replaces in a text is protected", texts.codes == ["@name@"] and "@" not in texts.signs)
    check("two copies of a text, one compared by the code: both stay",
          [texts.strings[i] for i in texts.kept].count("Twice here") == 2)
    check("the texts that are drawn and stay are told among those that the player may see",
          {"Main Menu", "Sword", "Twice here", "Rest here", "Left Arrow"} <= set(texts.uncertain())
          and not {"Best score", "Game Options", "Winner takes all", "@name@"}.intersection(texts.uncertain()))


def array(*items):
    return call("@@NewGMLArray@@", *[text(i) for i in items])


def element(name):
    return call("array_get", variable(name), variable("i"))


def lowercase():
    """The menus written all in lowercase, and the words that only look like them."""
    words = ["new game", "continue", "options", "quit", " coins"]
    strange = ["btn_quit", "slot1", "btnQuit", "quit.png", "x", "enter"]
    code = [("gml_Object_obj_menu_Create_0",
             let("menu", array(*words)) + let("odd", array(*strange)) + let("verb", text("open")) +
             let("state", text("idle")) + let("mood", text("calm")) + let("kind", text("sword")) +
             let("group", array("save", "load")) +
             do("ds_map_add", variable("map"), text("music"), number(1)) + let("tune", text("music")) +
             do("steam_set_stat", variable("medal"), number(1)) + let("medal", text("winner")) + [("exit",)]),
            ("gml_Object_obj_menu_Draw_0",
             draw(element("menu")) + draw(element("odd")) + draw([("s", "Press E to "), *variable("verb"),
                                                                 ("add", "v", "s")]) +
             draw(element("group")) + draw(variable("tune")) + draw(variable("medal")) + draw(variable("kind")) +
             when(equal(variable("mood"), "calm"), draw(variable("mood")), "a") +
             when(equal(element("group"), "save"), do("room_goto", number(1)), "b") + [("exit",)])]
    for name, options in (("GameMaker Studio 1.4", (16, 1, False)), ("GameMaker 2.3", (17, 2, True))):
        built = Game(*options, code, ["sword"])
        texts = gamemaker_code.CodeTexts(built.build())
        units, kept = {t for _, t in texts.units}, {texts.strings[i]: why for i, why in texts.kept.items()}
        check("%s: a menu in lowercase, kept in a list and drawn: all its words are translated" % name,
              set(words) | {"open"} <= units)
        check("%s: ... not what looks like a name for the code or for a key" % name, all(
            kept.get(t) == (gamemaker_code.NO_WORDS if t == "x" else gamemaker_code.UNSURE) for t in strange))
        check("%s: ... nor the words that the code also uses to work, or that are not drawn" % name,
              kept.get("calm") == kept.get("save") == "compared" and kept.get("music") == "key"
              and kept.get("winner") == "given to steam_set_stat" and kept.get("idle") == gamemaker_code.UNSURE
              and kept.get("sword") == gamemaker_code.NAME)
        check("%s: ... and only those compared are told" % name, texts.uncertain() == ["calm", "load", "save"]
              and texts.some_stay())


def told():
    """The texts that the player sees in the original language: how many of them it takes to say it."""
    def texts(items, assets=(), rooms=(), others=()):
        code = [("gml_Object_obj_a_Create_0", let("menu", array(*[t for t in items if t not in others])) +
                 [x for k, t in enumerate(others) for x in let("item%d" % k, text(t))] + [("exit",)]),
                ("gml_Object_obj_a_Draw_0", draw(element("menu")) + draw(text("The night is long, full of noises.")) +
                 [x for k, t in enumerate(others) for x in draw(variable("item%d" % k)) +
                  when(equal(variable("item%d" % k), t), [], "l%d" % k)] + [("exit",)])]
        return gamemaker_code.CodeTexts(Game(code=code, assets=list(assets), rooms=rooms).build())

    menu = ["Start Game", "Settings", "Credits", "Exit"]
    found = texts(menu, others=menu[:3])
    check("drawn, but the code compares them: told, if they are a few", found.some_stay()
          and found.uncertain() == sorted(menu[:3]) and "Exit" in {t for _, t in found.units})
    found = texts(menu, others=menu[:2])
    check("... two are not worth it, but they are counted", not found.some_stay() and len(found.uncertain()) == 2)
    check("drawn, and also names in the game: the same", texts(menu, assets=menu[:3]).some_stay()
          and not texts(menu, assets=menu[:2]).some_stay())
    languages = ["English", "Fran\u00e7ais", "Espa\u00f1ol", "Deutsch", "\u65e5\u672c\u8a9e", "data/", "levels/"]
    check("the names of the languages and the pieces of a path are not told",
          texts(languages, others=languages).uncertain() == [])
    signs = ["Use the arrow keys to walk.", "Press E near a sign to read it.", "Beware of the dog, he bites!"]
    layers = ["Instances", "Background layer", "inst_4F2A", "Walls of the first floor"]
    found = texts(menu, rooms=signs + layers)
    check("the sentences placed in the rooms are told, not the names of the layers", found.some_stay()
          and found.uncertain() == sorted(signs) and {t for _, t in found.units} >= set(menu))
    found = texts(menu, rooms=signs[:2] + layers)
    check("... with the same minimum", not found.some_stay() and found.uncertain() == sorted(signs[:2]))
    check("... and not those that are names of something else", texts(menu, signs, signs).uncertain() == [])


def languages():
    """A label alone says little of its language: it is in the one of the game, unless its letters can't be."""
    def read(shown, others=()):
        """(the texts translated, all that was read). others: where they go is not known."""
        code = [("gml_Object_obj_a_Draw_0", [x for t in shown for x in draw(text(t))] + [("exit",)]),
                ("gml_Object_obj_a_Create_0", [x for t in others for x in let("line", text(t))] + [("exit",)])]
        found = gamemaker_code.CodeTexts(Game(code=code).build())
        return [t for _, t in found.units], found

    japanese = ["設定", "終了", "攻撃力", "はじめから", "魔王を倒しに行こう！", "戦闘開始"]
    chinese = ["开始游戏", "设置", "进入战斗", "选择地图"]
    ukrainian = ["Нова гра", "Меч", "Їжа", "Старий дав мені ключ."]
    russian = ["Выход из игры", "Это мы", "Щиты", "Наши корабли"]
    belarusian = ["Мы ў лесе і бачым яго", "Ты", "Стары ключ і меч", "Меч", "Выхад"]
    check("a Japanese game: the labels of only ideograms are Japanese too", read(japanese)[0] == japanese)
    check("... not the one in Chinese of its language menu", read(japanese + chinese[1:2])[0] == japanese)
    found = read(japanese * 2 + chinese)[1]
    check("... and if the game has Chinese too, they are left and counted", "设置" not in dict(
        map(reversed, found.units)) and "設定" not in dict(map(reversed, found.units))
        and list(found.kept.values()).count(gamemaker_code.OTHER_LANGUAGE) == 8 and not found.some_stay())
    check("a Chinese game", read(chinese)[0] == chinese)
    check("a Ukrainian game: also the texts with the letters of Russian too", read(ukrainian)[0] == ukrainian
          and read(ukrainian + russian[:1])[0] == ukrainian)
    check("a Russian game, one in Belarusian", read(russian)[0] == russian and read(belarusian)[0] == belarusian)
    sentences = ["昔、ある村に勇者がいました。", "从前，村子里有一位英雄。", "옛날 이 마을에 용사가 살았습니다."]
    check("a whole sentence is for the player also without spaces or capitals, wherever it goes",
          all(read([], [t])[0] == [t] for t in sentences))
    nothing = ["設定", "魔王の城", "画像/魔王の城.png", "はい！", "魔王の城の地下の地図", "map_魔王の城の地図。", "file not found.", "용사 이름"]
    check("... not a name, a file, or words without the signs of a sentence", read([], nothing)[0] == [])
    victory = "魔王討伐成功！"
    check("the languages written in the code: not Chinese for a sentence that can be Japanese",
          gamemaker_code.sentence(victory) and not read([victory] + japanese)[1].languages().get("zh-CN"))


def details():
    lines = [("gml_Object_obj_a_Create_0", draw(text("New game#Continue")) +
              draw(text("Item \\#1 found")) + [("exit",)])]
    old = gamemaker_code.CodeTexts(game(16, 1, False, more=lines).build())
    i, shown = next(u for u in old.units if u[1].startswith("New game"))
    check("GameMaker Studio 1: # is a new line, and goes back in its place", shown == "New game\nContinue"
          and old.ready(i, "Nuova partita\nContinua") == ("Nuova partita#Continua", ""))
    check("... and a translation with another # is not written", old.ready(i, "Nuova #1\nContinua")[0] is None)
    check("... but \\# is a sign like the others", any(t == "Item \\#1 found" for _, t in old.units))
    new = gamemaker_code.CodeTexts(game(more=lines).build())
    check("GameMaker 2: # is a sign like the others", any(t == "New game#Continue" for _, t in new.units))
    hashed = [("gml_Object_obj_a_Create_0", draw(call("string_hash_to_newline", text("New game#Continue"))))]
    check("GameMaker 2, game brought from Studio 1: # is a new line where the game says so",
          any(t == "New game\nContinue" for _, t in gamemaker_code.CodeTexts(game(more=hashed).build()).units))

    split = [("gml_Object_obj_a_Create_0", let("page", text("First page|Second page")) + draw(variable("page")) +
              when(equal(call("string_char_at", variable("page"), number(3)), "|"), [], "x") + [("exit",)])]
    texts = gamemaker_code.CodeTexts(game(more=split).build())
    i = next(i for i, t in texts.units if t.startswith("First page"))
    check("a sign that the code looks for must be there as many times",
          "|" in texts.signs and texts.ready(i, "Prima pagina Seconda")[0] is None
          and texts.ready(i, "Prima pagina|Seconda pagina")[0] == "Prima pagina|Seconda pagina")

    broken = [("gml_Object_obj_a_Create_0", [("popz",)] + draw(text("Never seen before")) + [("exit",)])]
    texts = gamemaker_code.CodeTexts(game(more=broken).build())
    check("a piece of code that can't be followed: its texts stay, the others are translated",
          texts.not_followed == ["gml_Object_obj_a_Create_0"] and {t for _, t in texts.units} == TRANSLATED
          and "code not understood" in texts.kept.values())
    dead = [("gml_Object_obj_a_Create_0", draw(text("Before the end")) + [("exit",)] + draw(text("After the end")))]
    texts = gamemaker_code.CodeTexts(game(more=dead).build())
    check("code that is never reached: its texts stay", "Before the end" in {t for _, t in texts.units}
          and "After the end" not in {t for _, t in texts.units})
    risky = [("gml_Object_obj_a_Create_0",
              let("song", text("Boss Theme")) + draw(variable("song")) + do("audio_create_stream", [
                  ("v", "song", SELF), ("s", ".ogg"), ("add", "s", "v")]) +
              let("foe", text("Boss Battle")) + draw(variable("foe")) +
              when(call("string_pos", text("Boss"), variable("foe")) + [("conv", "v", "b")], [], "x") +
              do("ds_list_add", variable("one"), text("Copied away")) +
              do("ds_list_copy", variable("two"), variable("one")) +
              do("file_text_write_string", variable("file"), call("ds_list_find_value", variable("two"), number(0))) +
              draw(call("ds_list_find_value", variable("one"), number(0))) + [("exit",)])]
    texts = gamemaker_code.CodeTexts(game(more=risky).build())
    kept = {texts.strings[i]: why for i, why in texts.kept.items()}
    check("shown, but also the name of a file, looked into or saved: they stay",
          kept.get("Boss Theme") == "given to audio_create_stream" and kept.get("Boss Battle") == "compared"
          and kept.get("Copied away") == "given to file_text_write_string")
    each = [("gml_Object_obj_a_Create_0",
             # array_foreach(["Shown one by one"], say)
             do("array_foreach", call("@@NewGMLArray@@", text("Shown one by one")),
                [("pushfunction", "gml_Script_say"), ("conv", "i", "v")]) + [("exit",)])]
    check("the elements given to a function one by one are followed",
          any(t == "Shown one by one" for _, t in gamemaker_code.CodeTexts(game(more=each).build()).units))
    held = [("gml_Object_obj_a_Create_0",
             # show = say;  show("Kept in a variable")
             [("pushfunction", "gml_Script_say"), ("conv", "i", "v"), ("pop", "show", SELF, "v")] +
             text("Kept in a variable") + variable("self", BUILTIN) + variable("show") + [("callv", 1), ("popz",)] +
             [("exit",)])]
    check("a function kept in a variable is followed too",
          any(t == "Kept in a variable" for _, t in gamemaker_code.CodeTexts(game(more=held).build()).units))
    # function add_level(list, name) { ds_list_add(list, name); string_width(name) }: the same list, from other places
    add = ("gml_GlobalScript_scr_add", [("b", "after"), ("function", "gml_Script_add_level")] +
           do("ds_list_add", variable("argument0", BUILTIN), variable("argument1", BUILTIN)) +
           do("string_width", variable("argument1", BUILTIN)) + [("exit",)] + [("label", "after"), ("exit",)])
    names, cave = variable("names"), text("The Dark Cave")
    first = call("ds_list_find_value", names, number(0))
    used = draw(first) + do("ini_read_real", text("best"), first, number(0)) + [("exit",)]
    level = [("s", "Level "), *call("string", variable("points")), ("add", "v", "s")]
    new = let("names", call("ds_list_create"))
    ways = {"with a text joined to another in it": new + do("ds_list_add", names, level) +
            do("gml_Script_add_level", names, cave),
            "through a map that has it": new + do("ds_map_add", variable("chapters"), text("one"), names) +
            do("gml_Script_add_level", call("ds_map_find_value", variable("chapters"), text("one")), cave),
            "through a list of lists": new + let("pages", call("@@NewGMLArray@@", names, variable("bosses"))) +
            do("gml_Script_add_level", call("array_get", variable("pages"), number(0)), cave),
            "through a variable set by its name": new + do("variable_global_set", text("levels"), names) +
            do("gml_Script_add_level", variable("levels", GLOBAL), cave),
            "with the name of a text of another object": new + do("gml_Script_add_level", names, cave)}
    wrong = []
    for name, way in ways.items():
        more = [add, ("gml_Object_obj_a_Create_0", way + used),
                ("gml_Object_obj_b_Create_0", let("names", text("Old sign")) + [("exit",)])]
        texts = gamemaker_code.CodeTexts(game(more=more).build())
        if {texts.strings[i]: why for i, why in texts.kept.items()}.get("The Dark Cave") != "given to ini_read_real":
            wrong.append(name)
    check("a list filled by a function, whose texts are also keys: they stay (%d ways)%s" % (
        len(ways), " " + str(wrong) if wrong else ""), not wrong)
    # function talk(what) { draw_text(10, 20, string_replace(what, "PLAYER", who)) }, called in a way not followed
    talk = [("gml_Script_talk", draw(call("string_replace", call("string_replace", variable(
        "argument0", BUILTIN), text("PLAYER"), variable("who")), text("it"), variable("what"))) + [("exit",)]),
        ("gml_Object_obj_a_Create_0", do("script_execute", variable("reply"), text(
            "Hello PLAYER, welcome back to the town: it was empty.")) + [("exit",)])]
    texts = gamemaker_code.CodeTexts(game(16, 1, False, more=talk).build())
    check("a word in capitals that the code replaces is always protected, an ordinary one only where it is looked for",
          "PLAYER" in texts.codes and "it" not in texts.codes)
    many = [("gml_Object_obj_a_Create_0", [x for t in (
        "Le jeu est fini, merci pour votre aide.", "Vous avez perdu la partie, mais ce n'est pas la fin.",
        "\u041f\u0440\u0438\u0432\u0435\u0442, \u0433\u0435\u0440\u043e\u0439!") for x in draw(text(t))])]
    more = [("gml_Object_obj_b_Create_0", [x for t in (
        "You have found the key of the castle.", "This is the end of the road, and you are alone.",
        "There is nothing to do here, come back when it is dark.") for x in draw(text(t))])]
    texts = gamemaker_code.CodeTexts(game(more=many + more).build())
    check("more languages in the code: only the main one is translated", texts.source == "en"
          and not any(t[0] in "LV\u041f" for _, t in texts.units) and texts.languages()["fr"] == 2)


def refusals():
    check("compiled with YYC: refused", refused(game(yyc=True).build()) is not None
          and not isinstance(refused(game(yyc=True).build()), gamemaker_code.UnknownCode))
    check("too old a version: refused", isinstance(refused(game(14, 1, False).build()), gamemaker_code.UnknownCode))
    strange = [("gml_Object_obj_a_Create_0", [("bad",), ("exit",)])]
    check("an unknown instruction: refused", isinstance(refused(game(more=strange).build()),
                                                         gamemaker_code.UnknownCode))
    data = bytearray(game().build())
    chunks, _ = reread(bytes(data))
    start = chunks["VARI"][0]
    first = struct.unpack_from("<I", data, start + 12 + 16)[0]
    struct.pack_into("<I", data, start + 12 + 16, first + 4)
    check("a variable whose uses do not match: refused", isinstance(refused(bytes(data)), gamemaker_code.UnknownCode))
    data = bytearray(game().build())
    struct.pack_into("<I", data, chunks["CODE"][0] + 4, len(data) + 100)
    check("a piece of code outside the file: refused", isinstance(refused(bytes(data)), gamemaker_code.UnknownCode))


def writing():
    data = game().build()
    texts = gamemaker_code.CodeTexts(data)
    replacements = {i: "\u00c8 pi\u00f9 lungo di prima: " + t for i, t in texts.units}
    written = texts.serialize(replacements)
    check("written: only the translated strings change, everything else is byte for byte in its place",
          only_these_changed(data, written, replacements))
    check("without translations the file stays as it is", texts.serialize({}) == data)
    again = gamemaker_code.CodeTexts(written)
    check("the translated file is read like the original one", {i for i, _ in again.units} == set(replacements))
    try:
        gamemaker_code.verify(data, written[:-20] + b"\1" + written[-19:], {**replacements, 0: "x"})
        check("a file that does not read back is not accepted", False)
    except gamemaker.GameMakerError:
        check("a file that does not read back is not accepted", True)
    try:
        gamemaker_code.write(data + b"extra", replacements)
        check("something else after the data: not written", False)
    except gamemaker.GameMakerError:
        check("something else after the data: not written", True)


def full_flow(base):
    folder = os.path.join(base, "Code Game")
    os.makedirs(folder)
    path = os.path.join(folder, "data.win")
    original = game(fonts={"fnt_text": ASCII | {"\u00e8"}}).build()
    with open(path, "wb") as f:
        f.write(original)
    with open(os.path.join(folder, "Code Game.exe"), "wb") as f:
        f.write(b"MZ")
    before = fingerprints(folder)
    data_folder = os.path.join(base, "patchsmith")
    os.makedirs(os.path.join(data_folder, "profiles"))
    os.makedirs(os.path.join(data_folder, "memory"))
    project.PROJECT_FOLDER = project.DATA_ROOT = data_folder
    automatic.PROFILES_FOLDER = os.path.join(data_folder, "profiles")
    log = []
    profile, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    with open(path, "rb") as f:
        written = f.read()
    texts = gamemaker_code.CodeTexts(original)
    expected = {i: t for i, t in enumerate(x for _, x in reread(written)[1]) if t.startswith("[it]")}
    check("analyze and translate: the texts are in the game", completed and set(expected) == {i for i, _ in texts.units}
          and only_these_changed(original, written, expected))
    result = outcome["outcome"]
    check("the outcome is of a GameMaker game, with all the texts found", result.engine == "gamemaker"
          and result.written and result.translated_items == len(texts.units) and result.remaining == 0)
    check("... and says that some of those drawn stay in the original language", result.code == "PARTIAL"
          and result.reason == automatic.LEFT_IN_CODE)
    check("the codes of the game are protected", any("@name@" in t for t in expected.values()))
    check("nobody is told to choose a language that the game does not have",
          not any("keep the" in line for line in log))
    shown = window(result)["text"]
    check("nor in the final window", "Start the game as usual" in shown and "language selected" not in shown
          and "text files" not in shown)
    look = dict(log=silent, translator="fake", events=[])
    check("Check: nothing to say", checks.check(profile, **look) == [])
    with open(path, "wb") as f:  # e.g. Steam's "Verify integrity of game files"
        f.write(original)
    real = automatic.reapply  # (the fake translator's texts are only put back in a test)
    automatic.reapply = lambda *a, **k: real(*a, **dict(k, test=True))
    found = [p.code for p in checks.check(profile, **look)]
    automatic.reapply = real
    check("the game puts its file back: Check writes the translation again", found == ["RESTORED_BY_GAME"]
          and open(path, "rb").read() == written)
    with open(profile, encoding="utf-8") as f:
        saved = json.load(f)
    check("game profile: the texts are those of data.win", saved["file"] == [
        {"path": "data.win", "format": "gamemaker-code", "codes": ["@name@"]}])

    check("reapply: the same file", automatic.reapply(folder, silent, test=True)
          and open(path, "rb").read() == written)
    automatic.analyze_and_translate(folder, "auto", "it", "fake", silent)
    check("translated again: it starts from the original, not from the translation", open(path, "rb").read() == written)

    # translations that the game would not show well
    memory = next(os.path.join(root, n) for root, _, names in os.walk(os.path.join(data_folder, "memory"))
                  for n in names if n.endswith(".json") and "Welcome" in open(os.path.join(root, n),
                                                                             encoding="utf-8").read())
    with open(memory, encoding="utf-8") as f:
        items = json.load(f)
    items.update({"Welcome, hero!": "Cos\u00ec \u00e8 pi\u00f9 bello", "Yes, please": "\u0434\u0430",
                  "No, thanks": "No,\ngrazie"})
    with open(memory, "w", encoding="utf-8") as f:
        json.dump(items, f)
    outcome = {}
    automatic.reapply(folder, silent, test=True, outcome=outcome)
    now = [t for _, t in reread(open(path, "rb").read())[1]]
    check("the letters that the game's font lacks are adapted", "Cosi' \u00e8 piu' bello" in now)
    check("impossible characters and other lines: those texts stay in the original, and it is told",
          "Yes, please" in now and "No, thanks" in now and outcome["outcome"].code == "PARTIAL"
          and outcome["outcome"].remaining == 2)

    automatic.restore(folder, silent)
    check("restore: game folder identical to before", fingerprints(folder) == before)
    project.game_open, was_open = (lambda _: True), project.game_open
    check("game open: nothing is written", not automatic.reapply(folder, silent, test=True)
          and fingerprints(folder) == before)
    project.game_open = lambda _: False

    # the game is updated after the translation: the new file is the new original
    automatic.reapply(folder, silent, test=True)
    update = game(fonts={"fnt_text": ASCII}, more=[("gml_Object_obj_new_Create_0", draw(text("A brand new line")))])
    update = update.build()
    with open(path, "wb") as f:
        f.write(update)
    automatic.analyze_and_translate(folder, "auto", "it", "fake", silent)
    now = [t for _, t in reread(open(path, "rb").read())[1]]
    check("after an update of the game the new texts are translated too", "[it] A brand new line" in now)
    automatic.restore(folder, silent)
    check("... and the original is the one of the update", open(path, "rb").read() == update)

    # a text that may be shown or not stays as it is, and it is told
    doubt = os.path.join(base, "Doubt Game")
    os.makedirs(doubt)
    with open(os.path.join(doubt, "data.win"), "wb") as f:
        f.write(game(more=[("gml_Object_obj_new_Create_0", let("mood", text("Quite happy")))]).build())
    with open(os.path.join(doubt, "Doubt Game.exe"), "wb") as f:
        f.write(b"MZ")
    _, _, outcome = automatic.analyze_and_translate(doubt, "auto", "it", "fake", silent)
    check("texts that may also be used by the code: the outcome says that they stay in the original language",
          outcome["outcome"].code == "PARTIAL" and outcome["outcome"].reason == automatic.LEFT_IN_CODE
          and outcome["outcome"].remaining == 0)

    # games that stay as they are
    for name, data, words in (("Yyc Game", game(yyc=True).build(), "YYC"),
                              ("Old Game", game(14, 1, False).build(), "cannot read with certainty"),
                              ("Mute Game", Game(code=[("gml_Object_obj_a_Create_0", do(
                                  "steam_set_achievement", text("Winner takes all")))]).build(), "found none")):
        other = os.path.join(base, name)
        os.makedirs(other)
        with open(os.path.join(other, "data.win"), "wb") as f:
            f.write(data)
        with open(os.path.join(other, name + ".exe"), "wb") as f:
            f.write(b"MZ")
        before = fingerprints(other)
        _, completed, outcome = automatic.analyze_and_translate(other, "auto", "it", "fake", silent)
        check("%s: not supported, with the reason, and nothing changes" % name, not completed
              and outcome["outcome"].code == "NOT_SUPPORTED" and words in outcome["outcome"].reason
              and fingerprints(other) == before)
    project.game_open = was_open
    check("the characters of the font are those of the game", "\u00e8" not in adapter_gamemaker.font_chars(folder))


STORY = ["The keeper of tower %d asks for what the river took from him." % i for i in range(80)]
MENU = ["New Game", "Continue", "Settings menu", "Quit the game", "Master volume", "Full screen", "Key bindings",
        "Are you sure?", "Difficulty level", "Load a saved game", "Back to the menu", "Show the tutorial"]


def letters(base):
    """The letters that the game's font lacks: replaced, or, for another alphabet, said before translating."""
    texts = {"Who locked the cellar door?": {"es": "¿Quién cerró la puerta?", "pl": "Kto zamknął drzwi? ★",
                                             "ru": "Кто запер дверь?", "it": "Chi ha chiuso la «cantina»?",
                                             "de": "Wer hat die Tür verschlossen?"},
             "The big ship leaves at dawn.": {"es": "¡El barco zarpa!", "pl": "Wielki statek odpływa.",
                                              "ru": "Корабль уходит.", "it": "La nave parte.",
                                              "de": "Das große Schiff fährt früh ab."}}
    asked = []

    class Translator(backend.Backend):
        name = "mymemory"

        def translate_lines(self, lines, origin, dest_lang, **_):
            asked.extend(lines)
            return [texts.get(x, {}).get(dest_lang, x) for x in lines]
    real, automatic.create_backend = automatic.create_backend, lambda *_a, **_k: Translator()

    def create(name, fonts, shown=texts):
        code = [("gml_Object_obj_talk_Draw_0", sum((draw(text(t)) for t in shown), []) + [("exit",)])]
        folder = os.path.join(base, name)
        os.makedirs(folder, exist_ok=True)
        for file, data in (("data.win", Game(code=code, fonts=fonts).build()), ("Mill.exe", b"MZ")):
            with open(os.path.join(folder, file), "wb") as f:
                f.write(data)
        return folder

    def translate(folder, dest):
        asked.clear()
        path, _, d = automatic.analyze_and_translate(folder, "en", dest, "mymemory", silent)
        with open(os.path.join(folder, "data.win"), "rb") as f:
            return path, d["outcome"], {t for _, t in reread(f.read())[1]}
    plain = {chr(c) for c in range(32, 127)}
    try:
        folder = create("spanish", {"fnt_main": plain})
        before = fingerprints(folder)
        path, e, shown = translate(folder, "es")
        check("Spanish, a font with plain letters only: every text is written, without ¿ and ¡ (%s)" % e, e.code == "OK"
              and {"Quien cerro la puerta?", "El barco zarpa!"} <= shown)
        now, profile = fingerprints(folder), open(path, encoding="utf-8").read()
        _, e, _ = translate(folder, "ja")
        said = window(e)
        check("then Japanese: it is said at once, nothing is asked and nothing changes (%s)" % e,
              e.code == "NOT_SUPPORTED" and "don't have the letters of this language (Japanese (ja))" in said["text"]
              and ("Restore originals", "restore") in said["buttons"] and not asked
              and fingerprints(folder) == now and open(path, encoding="utf-8").read() == profile)
        automatic.restore(folder, silent)
        check("restored, folder as before", fingerprints(folder) == before)
        folder = create("polish", {"fnt_main": plain})
        path, e, shown = translate(folder, "pl")
        check("Polish: ł -> l, a symbol leaves the original (%s)" % e, (e.code, e.extra["discarded"]) == ("PARTIAL", 1)
              and {"Who locked the cellar door?", "Wielki statek odplywa."} <= shown)
        kana = {chr(c) for c in [*range(0x3040, 0x3100), *map(ord, "日本語")]}
        folder = create("two fonts", {"fnt_main": plain, "fnt_japanese": plain | kana})
        check("Japanese, one of the fonts has its letters: it is not refused",
              translate(folder, "ja")[1].code != "NOT_SUPPORTED" and asked)
        capitals = {c for c in plain if not c.islower()} | {chr(c) for c in range(0x410, 0x430)}
        _, e, shown = translate(create("capitals", {"fnt_main": capitals}), "ru")
        check("Russian, a font with capitals only, as the game writes: it is not refused (%s)" % e,
              e.code == "OK" and {"Кто запер дверь?", "Корабль уходит."} <= shown)
        folder = create("quotes", {"fnt_main": plain - set("\"'")})
        translate(folder, "it")
        again = asked.count("Who locked the cellar door?")
        translate(folder, "it")
        check("a font without quotes of any kind: the sentence is asked again without them, as always (%d, %s)" % (
            again, asked), again == 2 and "Who locked the cellar door?" in asked)
        Translator.free, lines = False, []
        automatic.analyze_and_translate(create("paid", {"fnt_main": plain}), "en", "pl", "mymemory", lines.append)
        check("a translator that costs money: not asked again, and the log doesn't say so",
              not any("redo" in x for x in lines) and any("stay in the original" in x for x in lines))
        Translator.free = True

        # the translated file changed by hand is still the translation, not a new original
        texts["Nobody has seen the key."] = {"de": "Niemand hat den Schlüssel gesehen."}
        folder = create("german", {"fnt_main": plain})
        before = fingerprints(folder)
        shown = translate(folder, "de")[2]
        written = ["Wer hat die Tuer verschlossen?", "Das grosse Schiff faehrt frueh ab.",
                   "Niemand hat den Schluessel gesehen."]
        create("german", {"fnt_main": plain}, [*written, "Changed by hand."])
        translate(folder, "de")
        automatic.restore(folder, silent)
        check("German without its letters, changed by hand, translated again and restored: folder as before",
              set(written) <= shown and fingerprints(folder) == before)
    finally:
        automatic.create_backend = real

    # thousands of translations that the game could not show, left by an earlier version
    path = os.path.join(base, "many.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"name": "many", "game_folder": base, "source_language": "en", "target_language": "ru",
                   "file": []}, f)
    p, sentence = project.Project(path, silent), "Старая мельница сегодня закрыта"
    noted = {"reason": "characters that the game's fonts can't draw: С", "where": "game", "attempts": 1,
             "do_not_use": "".join(dict.fromkeys(sentence.replace(" ", "")))}
    for i in range(3000):
        t = "The old mill number %d is closed" % i
        p.memory[t] = p._read_machine()[t] = "%s %d" % (sentence, i)
        p._problems[t] = dict(noted, value=p.memory[t])
    start = time.perf_counter()
    redo, seconds = p._to_redo(list(p.memory), "ru"), time.perf_counter() - start
    check("that asking thousands of them again is useless is known at once (%.1f s)" % seconds,
          not redo and seconds < 10)


def small_files(base):
    """Text files with only a few of the game's texts (a menu, some tips), and the others in the code."""
    def make(name, files, story=STORY, **options):
        folder = os.path.join(base, name)
        code = ("gml_Object_obj_talk_Draw_0", [x for s in story for x in draw(text(s))] + [("exit",)])
        files = {n: t.encode("utf-8") if isinstance(t, str) else json.dumps(t).encode() for n, t in files.items()}
        files.update({"data.win": game(more=[code], main=[], **options).build(), name + ".exe": b"MZ"})
        for n, data in files.items():
            os.makedirs(os.path.dirname(os.path.join(folder, n)), exist_ok=True)
            with open(os.path.join(folder, n), "wb") as f:
                f.write(data)
        return folder

    def translated(folder, **options):
        profile, _, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", silent, **options)
        with open(profile, encoding="utf-8") as f:
            items = json.load(f)["file"]
        with open(os.path.join(folder, "data.win"), "rb") as f:
            strings = {t for _, t in reread(f.read())[1]}
        return profile, outcome["outcome"], [(e["path"], e["format"]) for e in items if "format" in e], strings

    def read(folder, name):
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            return f.read()

    was_open, project.game_open = project.game_open, lambda _: False
    table = "id,english,german\n" + "".join("k%d,%s,%s auf Deutsch\n" % (i, t, t) for i, t in enumerate(MENU))
    folder = make("Table Game", {"translations.csv": table})
    before = fingerprints(folder)
    profile, result, entries, strings = translated(folder)
    check("a small table and a story in the code: both are translated (%s, %d texts)" % (
        result.code, result.translated_items), result.code == "OK"
          and entries == [("translations.csv", "csv"), ("data.win", "gamemaker-code")]
          and result.translated_items == len(MENU) + len(STORY) + 1  # (and the one of SCRIPTS)
          and {"[it] " + t for t in STORY} <= strings and "Nuova partita" in read(folder, "translations.csv"))
    check("... and the player reads which language to keep", "language selected" in window(result)["text"])
    check("... Check: nothing to say", checks.check(profile, log=silent, translator="fake", events=[]) == [])
    now = fingerprints(folder)
    check("... translated again and reapplied: the same files", translated(folder)[2] == entries
          and fingerprints(folder) == now and automatic.reapply(folder, silent, test=True)
          and fingerprints(folder) == now)
    automatic.restore(folder, silent)
    check("... Restore originals: folder identical to before", fingerprints(folder) == before)

    names = {"k%d" % i: t for i, t in enumerate(MENU + ["Page number %d" % i for i in range(12)])}
    files = {"lang/english.json": names, "lang/german.json": {k: t + " auf Deutsch" for k, t in names.items()}}
    _, result, entries, strings = translated(make("Json Game", files))
    check("a small language file and a story in the code: both are translated (%s, %d texts)" % (
        result.code, result.translated_items), result.code == "OK" and ("data.win", "gamemaker-code") in entries
          and "[it] " + STORY[0] in strings and result.translated_items == len(names) + len(STORY) + 1)
    _, result, entries, strings = translated(make("Whole Game", {"translations.csv": table}, STORY[:20]))
    check("a table and only a few texts in the code: the table, as always", result.code == "OK"
          and entries == [("translations.csv", "csv")] and STORY[0] in strings)
    _, result, entries, _ = translated(make("Unknown Game", {"translations.csv": table}, version=14, major=1,
                                            after=False))
    check("a small table and a code that can't be read: the player reads it (%s)" % result.reason,
          result.code == "PARTIAL" and result.reason == automatic.LEFT_IN_DATA
          and entries == [("translations.csv", "csv")])

    tips = {"tips.json": {"tips": [{"title": "Tip number %d" % i, "text": "Remember to look behind the waterfall, "
                                    "there is a chest number %d." % i} for i in range(12)]}}
    folder = make("Tips Game", tips)
    _, result, entries, strings = translated(folder)
    check("a file that PatchSmith does not know: the code is translated, and the player reads it (%s)" % result.reason,
          result.code == "PARTIAL" and result.reason == automatic.LEFT_IN_OTHER_FILES
          and entries == [("data.win", "gamemaker-code")] and "[it] " + STORY[0] in strings
          and json.loads(read(folder, "tips.json")) == tips["tips.json"])
    folder = make("Tips Game 2", tips)
    for how in ({"force": True}, {}):  # (the second time without asking again)
        _, result, entries, strings = translated(folder, **how)
        check("the same, translated experimentally: both (%s, %d texts)" % (result.code, result.translated_items),
              result.code == "OK" and ("data.win", "gamemaker-code") in entries and "[it] " + STORY[0] in strings
              and "[it] Remember to look" in read(folder, "tips.json"))
    folder = make("Tips Game 3", tips, [])
    check("the same, with fewer texts in the code: as always", automatic.analyze_and_translate(
        folder, "auto", "it", "fake", silent)[2]["outcome"].actions[0] == "experimental")
    project.game_open = was_open


def read_by_the_game(name):
    """handle = file_text_open_read(name); lines[| i] = file_text_read_string(handle)"""
    return ("gml_Object_obj_talk_Create_0",
            let("handle", call("file_text_open_read", text(name))) +
            do("ds_list_add", variable("lines"), call("file_text_read_string", variable("handle"))) + [("exit",)])


def story_files(base):
    """The story in a file that PatchSmith does not translate (.txt, .csv with one language...): the player reads it."""
    messages = ["Press space to continue.", "Inventory", "Game over"]
    code = ("gml_Object_obj_talk_Draw_0", draw(call("ds_list_find_value", variable("lines"), variable("i"))) +
            [x for t in messages for x in draw(text(t))] + [("exit",)])

    def play(name, files, reads, more=(), **options):
        folder = os.path.join(base, name)
        files = {n: t if isinstance(t, bytes) else t.encode("utf-8") for n, t in files.items()}
        files.update({"data.win": Game(code=[read_by_the_game(reads), code] + list(more), fonts={
            "fnt_text": set(map(chr, range(32, 127)))}).build(), name + ".exe": b"MZ"})
        for n, data in files.items():
            os.makedirs(os.path.dirname(os.path.join(folder, n)), exist_ok=True)
            with open(os.path.join(folder, n), "wb") as f:
                f.write(data)
        before, log = fingerprints(folder), []
        profile, _, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append, **options)
        changed = {n for n, h in fingerprints(folder).items() if before.get(n, h) != h}
        automatic.restore(folder, silent)
        check("%s: Restore originals: folder identical to before" % name, fingerprints(folder) == before)
        named = [line for line in log if "files that stay in the original language" in line]
        return outcome["outcome"], changed, named, profile

    was_open, project.game_open = project.game_open, lambda _: False
    table = "id,speaker,text\n" + "".join('t%d,Bob,"Well, %s"\n' % (i, t) for i, t in enumerate(STORY))
    for name, file, reads, content in (
            ("Plain lines", "dialogue.txt", "dialogue.txt", "\r\n".join(STORY)),
            ("Name and line", "dialogue.txt", "dialogue.txt", "\n".join("Bob|" + t for t in STORY)),
            ("In a folder", "texts/dialogue.txt", "texts/dialogue.txt", "\n".join("{c_red}" + t for t in STORY)),
            ("Name without extension", "Dialogue.txt", "dialogue", "\n".join(STORY)),
            ("Another encoding", "dialogue.txt", "dialogue.txt", "\n".join(STORY).encode("utf-16")),
            ("Table of one language", "dialogue.csv", "dialogue.csv", table),
            ("Table with tabs", "dialogue.tsv", "dialogue.tsv", "\n".join("t%d\t%s" % x for x in enumerate(STORY))),
            ("Settings format", "story.ini", "story.ini", "[day1]\n" + "\n".join('s%d="%s"' % x
                                                                                for x in enumerate(STORY)))):
        result, changed, named, _ = play(name, {file: content}, reads)
        check("%s: the texts in the code are translated, and the player reads that the story stays" % name,
              result.code == "PARTIAL" and result.reason == automatic.LEFT_IN_OTHER_FILES
              and changed == {"data.win"} and len(named) == 1 and named[0].endswith(": " + file)
              and not named[0].startswith(automatic.DETAIL))
    dots, start = os.path.join(base, "dots.txt"), time.monotonic()
    with open(dots, "w", encoding="utf-8") as f:
        f.write("Who goes there, so late?! Wait... It is only the wind" + "." * 60000 + "x\n")
    check("a line full of dots: its sentences are counted in no time", adapter_gamemaker._sentences(dots) == 2
          and time.monotonic() - start < 5)
    readme = "\n".join(STORY)
    for name, files, reads in (
            ("Not read by the game", {"manual.txt": readme, "readme.txt": readme, "LICENSE.txt": readme},
             "dialogue.txt"),
            ("Written by the game", {"save_log.txt": readme, "settings.ini": readme}, "save_log.txt"),
            ("Few sentences", {"dialogue.txt": "\n".join(STORY[:19])}, "dialogue.txt"),
            ("Not sentences", {"dialogue.txt": "\n".join("tile %d,%d,wall" % (i, i) for i in range(300))},
             "dialogue.txt"),
            ("Another language", {"story_fr.txt": readme}, "story_fr.txt")):
        result, changed, named, _ = play(name, files, reads)
        check("%s: nothing to say" % name, result.code == "OK" and not result.reason and changed == {"data.win"}
              and not named)
    # the game's own text files are translated, and the story is in another one
    texts = "id,english,german\n" + "".join("k%d,%s,%s auf Deutsch\n" % (i, t, t) for i, t in enumerate(MENU))
    result, changed, named, profile = play("Table and story", {"menu.csv": texts, "story.txt": readme}, "story.txt")
    check("the texts of a table are translated, those of the story are not: the player reads it",
          result.code == "PARTIAL" and result.reason == automatic.LEFT_IN_FILES and changed == {"menu.csv"}
          and len(named) == 1 and named[0].endswith(": story.txt"))
    files = {"lang/english.txt": "".join("%d %s\n" % x for x in enumerate(STORY)),
             "lang/french.txt": "".join("%d %s\n" % x for x in enumerate(STORY))}
    result, changed, named, _ = play("Lines only", files, "lang/english.txt", [(
        "gml_Object_obj_talk_Create_1", do("file_text_open_read", text("lang/french.txt")) + [("exit",)])])
    check("the texts of a game with a file for each language: nothing else stays", result.code == "OK"
          and changed == {"lang/english.txt".replace("/", os.sep)} and not named)
    tips = json.dumps({"tips": [{"title": "Tip number %d" % i, "text": "Remember to look behind the waterfall, "
                                 "there is a chest number %d." % i} for i in range(12)]})
    result, changed, named, _ = play("Experimental", {"tips.json": tips, "story.txt": readme}, "story.txt", force=True)
    check("the same, with a file translated experimentally", result.code == "PARTIAL"
          and result.reason == automatic.LEFT_IN_FILES and changed == {"tips.json"} and len(named) == 1)
    project.game_open = was_open


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    analysis()
    lowercase()
    told()
    languages()
    details()
    refusals()
    writing()
    full_flow(base)
    letters(os.path.join(base, "letters"))
    small_files(os.path.join(base, "small files"))
    story_files(os.path.join(base, "story files"))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
