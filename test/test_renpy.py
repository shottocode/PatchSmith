"""Ren'Py games (adapter_renpy). No real game nor Ren'Py itself: the games are built here, in the formats of the engine.

Usage: python -I test/test_renpy.py <test_folder_that_does_not_exist>
- reading: .rpy (dialogues, menus, screens, marked texts, comments, strings in triple quotes), .rpyc (pickles of the
  engine's classes, recreated here under the same names, protocol 2), RPA-3.0 archives; the same texts from all three;
- refused: pickles that call a function (never run), archives and scripts in a format of their own, unknown or too old
  versions, fonts without the letters of the language: no file is written;
- flow: Analyze and translate with the fake translator -> scripts, start script and manifest. What the engine does with
  them is recreated here: the pairs are read back, the start script is run on imitations of Ren'Py's objects and every
  text of the game is looked up like the engine does;
- a line said by a character written on the spot; the words that the player has to type, which stay in their clues;
- second run, update of the game, Reapply, Restore originals with the folder identical, check after playing;
- a translation of the game in the same language: official (a real one), ignored (only the menus, or empty).
"""
import ast
import collections
import glob
import hashlib
import io
import json
import os
import pickle
import random
import re
import struct
import sys
import time
import types
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import (adapter_renpy as renpy, auto as automatic, checks, cli, corrections,  # noqa: E402
                        language, outcome as outcomes, project, report, speakers, typed_words)
from patchsmith.backend import Fake  # noqa: E402
from patchsmith.text import DETAIL  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


# --- the engine's classes, only to write the .rpyc files -----------------------------------------------------------

def _class(module, name, slots, base=object, **others):
    c = type(name, (base,), dict({"__slots__": tuple(slots.split())} if base is object else {}, **others))
    c.__module__ = module
    return c


def _node(self, **fields):
    for k in self.__slots__:
        setattr(self, k, fields.get(k))


class _PyExpr(str):
    def __new__(cls, s, filename="game/script.rpy", linenumber=1, py=3):
        o = str.__new__(cls, s)
        o.place = (filename, linenumber, py)
        return o

    def __getnewargs__(self):
        return (str(self),) + self.place

    def __getstate__(self):
        return None


class _PyCode:
    def __init__(self, source, mode="exec"):
        self.state = (1, source, ("game/script.rpy", 1), mode, 3)

    def __getstate__(self):
        return self.state


_LOC = "filename linenumber name next "
_CLASSES = {
    "renpy.ast": {
        "Say": "who who_fast what with_ interact attributes arguments temporary_attributes identifier",
        "Label": "block parameters hide", "Init": "block priority", "Menu": "items set with_ has_caption arguments",
        "If": "entries", "Jump": "target expression", "Pass": "", "Python": "code hide store", "Define":
        "varname code store operator index", "Translate": "identifier language block", "EndTranslate": "",
        "TranslateSay": "who what identifier language alternate", "TranslateString": "language old new newloc",
        "TranslateBlock": "block language", "Screen": "screen", "Default": "varname code store",
        "Style": "style_name parent properties clear take", "Scene": "imspec layer atl",
        "UserStatement": "line block parsed", "ParameterInfo":
        "parameters positional extrapos extrakw"},
    "renpy.parameter": {"Signature": "parameters", "Parameter": "name kind default"},
    "renpy.sl2.slast": {"SLScreen": "keyword children tag modal", "SLDisplayable":
                        "displayable positional keyword children name style"},
}


class Engine:
    """The modules of a fake Ren'Py, only while the pickles are written: PatchSmith must not find them when reading."""

    def __enter__(self):
        self.modules = {}
        for name in ("renpy", "renpy.ast", "renpy.parameter", "renpy.sl2", "renpy.sl2.slast", "renpy.text",
                     "renpy.text.text", "renpy.ui"):
            self.modules[name] = types.ModuleType(name)
        for module, classes in _CLASSES.items():
            for name, slots in classes.items():
                c = _class(module, name, _LOC + slots, __init__=_node)
                setattr(self.modules[module], name, c)
        for c, name in ((_PyExpr, "PyExpr"), (_PyCode, "PyCode")):
            c.__module__, c.__name__, c.__qualname__ = "renpy.ast", name, name
            setattr(self.modules["renpy.ast"], name, c)
        for module, names in (("renpy.text.text", ["Text"]), ("renpy.ui", ["_textbutton", "_label"])):
            for name in names:
                def shown():
                    pass
                shown.__module__, shown.__name__, shown.__qualname__ = module, name, name
                setattr(self.modules[module], name, shown)
        sys.modules.update(self.modules)
        self.ast, self.sl = self.modules["renpy.ast"], self.modules["renpy.sl2.slast"]
        self.text, self.ui = self.modules["renpy.text.text"], self.modules["renpy.ui"]
        self.parameter = self.modules["renpy.parameter"]
        return self

    def __exit__(self, *_):
        for name in self.modules:
            sys.modules.pop(name, None)


def rpyc(statements, source=None, second=None, mark=b""):
    """A .rpyc like the engine writes: header, table of the pieces (1: as written; 2: prepared), md5 of the .rpy (since
    8.4 of the .rpy and RPYC_MAGIC)."""
    pieces = [zlib.compress(pickle.dumps(({"version": 5003000, "key": "unlocked"}, s), 2))
              for s in (statements, second if second is not None else statements)]
    table, start = b"", len(b"RENPY RPC2") + 12 * 3
    for n, p in enumerate(pieces):
        table += struct.pack("<III", n + 1, start, len(p))
        start += len(p)
    return b"RENPY RPC2" + table + struct.pack("<III", 0, 0, 0) + b"".join(pieces) + \
        hashlib.md5((source or b"") + mark).digest()


def rpa(files, header=b"RPA-3.0 %016x %08x\n", key=0x42424242, index=None):
    data, entries = b"", {}
    start = len(header % (0, 0)) if b"%08x" in header else len(header % 0)
    for name, content in files.items():
        entries[name] = [((start + len(data)) ^ key, len(content) ^ key, "")]
        data += content
    offset = start + len(data)
    head = header % (offset, key) if b"%08x" in header else header % offset
    return head + data + (index if index is not None else zlib.compress(pickle.dumps(entries, 2)))


def ttf(chars):
    """A font with only the cmap table (format 4), as far as the characters are concerned."""
    segments = [(ord(c), ord(c)) for c in sorted(set(chars))] + [(0xFFFF, 0xFFFF)]
    n = len(segments)
    body = struct.pack(">%dH" % n, *(e for _, e in segments)) + b"\0\0"
    body += struct.pack(">%dH" % n, *(s for s, _ in segments))
    body += struct.pack(">%dh" % n, *([0] * n)) + struct.pack(">%dH" % n, *([0] * n))
    table = struct.pack(">HHHHHHH", 4, 14 + len(body), 0, n * 2, 0, 0, 0) + body
    cmap = struct.pack(">HHHHI", 0, 1, 3, 1, 12) + table
    return b"\0\1\0\0" + struct.pack(">HHHH", 1, 16, 0, 0) + struct.pack(">4sIII", b"cmap", 0, 28, len(cmap)) + cmap


# --- a fake game ----------------------------------------------------------------------------------------------------

SCRIPT = r'''# The story
define config.name = _("Night Train")
define e = Character(_("Eileen"), color="#c8ffc8")
define gui.text_font = "fonts/Story.ttf"
default points = 0

label start:

    scene bg room  # "not a dialogue"
    "You wake up in the middle of the night."
    e happy "Hello, [player!t]! {b}Welcome{/b} back.{w} Are you ready?"
    e "It costs 100%% of \"everything\",\nreally."
    extend " Or not."
    "Do you know 50%% of them?"
    "..."
    menu:
        "Where do you want to go?"
        "To the station" if points > 2:
            jump station
        "Stay in bed":
            pass
    menu:
        "It's late."
        "The last train leaves soon."
        "Run":
            "You run
             as fast as you can."
    if points:
        e """
        First thought.

        Second thought,
        a longer one.
        """
    $ renpy.notify(_("Saved to the diary"))
    $ secret = "do not translate me"
    "You wake up in the middle of the night."
    return

translate french start_1:
    e "Bonjour"
'''

SCREENS = r'''screen navigation():
    vbox:
        textbutton _("Start") action Start()
        textbutton "Old diary" action ShowMenu("diary") tooltip "Read what you wrote"
        text "Day [day]"
        text _("Items: %d") % count
        text "[points]"
        label _("Main Menu")
        textbutton "Italiano" action Language("italian")

init python:
    config.help = "README.html"
    about = _p("""
        A story about
        trains.

        Made with {a=https://www.renpy.org/}Ren'Py{/a}.
        """)
'''

COMMON = {
    "00gui.rpy": 'init -1 python:\n    gui.QUIT = _(u"Are you sure you want to quit?")\n\n'
                 'screen confirm(message):\n    textbutton _("Yes") action yes\n    textbutton _("No") action no\n',
    "00action_file.rpy": 'init python:\n    a = _("{#file_time}%A, %B %d %Y, %H:%M")\n    b = _("{#weekday}Monday")\n',
    "00console.rpy": 'init python:\n    c = _("Console for developers")\n',
}

# the engine's texts, as the launcher writes them for the game's own language: the developers may change them
DEFAULT = """translate None strings:

    # renpy/common/00gui.rpy:1
    old "Are you sure you want to quit?"
    new "Do you really want to leave the train?"
"""

NIGHT = "You wake up in the middle of the night."
HELLO = "Hello, [player!t]! {b}Welcome{/b} back.{w} Are you ready?"
COST = 'It costs 100%% of "everything",\nreally.'  # as Ren'Py keeps it: %% is turned into % when it is shown
ABOUT = "A story about trains.\n\nMade with {a=https://www.renpy.org/}Ren'Py{/a}."
DIALOGUES = [NIGHT, HELLO, COST, " Or not.", "Do you know 50%% of them?", "...", "You run as fast as you can.",
             "First thought.", "Second thought, a longer one."]


def statements(k):
    """The same script and screens as in SCRIPT and SCREENS, as the engine keeps them in the .rpyc."""
    a, x = k.ast, _PyExpr

    def say(who, what):
        return a.Say(who=x(who) if who else None, what=what, interact=True, linenumber=7, filename="game/script.rpy")

    def define(store, name, source):
        return a.Init(priority=0, block=[a.Define(store=store, varname=name, code=_PyCode(x(source), "eval"))])
    story = [
        a.Scene(imspec=(("bg", "room"), None, None, [], None, None, []), layer=None),
        say(None, NIGHT), say("e", HELLO), say("e", COST), say("extend", " Or not."), say(None, DIALOGUES[4]),
        say(None, "..."),
        a.Menu(items=[("Where do you want to go?", "True", None),
                      ("To the station", x("points > 2"), [a.Jump(target="station")]),
                      ("Stay in bed", "True", [a.Pass()])]),
        a.Menu(items=[("It's late.", "True", None), ("The last train leaves soon.", "True", None),
                      ("Run", "True", [say(None, DIALOGUES[6])])]),
        a.If(entries=[(x("points"), [say("e", DIALOGUES[7]), say("e", DIALOGUES[8])])]),
        a.Python(code=_PyCode(' renpy.notify(_("Saved to the diary"))'), hide=False),
        a.Python(code=_PyCode(' secret = "do not translate me"'), hide=False), say(None, NIGHT)]
    script = [define("store.config", "name", '_("Night Train")'),
              define("store", "e", 'Character(_("Eileen"), color="#c8ffc8")'),
              define("store.gui", "text_font", '"fonts/Story.ttf"'),
              a.Label(name="start", block=story, hide=False),
              a.Translate(identifier="start_1", language="french", block=[say("e", "Bonjour")])]

    def shown(displayable, name, *positional, **keyword):
        return k.sl.SLDisplayable(displayable=displayable, name=name, positional=[x(p) for p in positional],
                                  keyword=[(n, x(v)) for n, v in keyword.items()], children=[])
    screen = k.sl.SLScreen(tag=None, children=[
        shown(k.ui._textbutton, None, '_("Start")', action="Start()"),
        shown(k.ui._textbutton, None, '"Old diary"', action='ShowMenu("diary")', tooltip='"Read what you wrote"'),
        shown(k.text.Text, None, '"Day [day]"'), shown(k.text.Text, "text", '_("Items: %d") % count'),
        shown(k.text.Text, "text", '"[points]"'), shown(k.ui._label, "label", '_("Main Menu")'),
        shown(k.ui._textbutton, "textbutton", '"Italiano"', action='Language("italian")')])
    source = SCREENS.split("init python:\n")[1]
    screens = [a.Init(priority=-500, block=[a.Screen(screen=screen)]),
               a.Init(priority=0, block=[a.Python(code=_PyCode(source), hide=False)])]
    return script, screens


def write(folder, name, data):
    path = os.path.join(folder, *name.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data.encode("utf-8") if isinstance(data, str) else data)


LETTERS = "".join(chr(c) for c in range(32, 127))
ACCENTED = LETTERS + "\u00e0\u00e8\u00ec\u00f2\u00f9"


def game(folder, kind, version="8.3.7.25031702", font=ACCENTED, script=SCRIPT, others=None):
    """kind: "rpy" (sources), "both" (the .rpyc made from them too), "rpyc" or "rpa" (only the .rpyc)."""
    write(folder, "NightTrain.exe", b"MZ")
    write(folder, "lib/py3-windows-x86_64/python.exe", b"MZ")
    write(folder, "renpy/vc_version.py", "branch = 'fix'\nversion = '%s'\n" % version)
    for name, text in COMMON.items():
        write(folder, "renpy/common/" + name, text)
    files = {"fonts/Story.ttf": ttf(font)}
    if kind in ("rpy", "both"):
        files.update({"script.rpy": script, "screens.rpy": SCREENS, "tl/None/common.rpym": DEFAULT})
    if kind != "rpy":
        with Engine() as k:
            one, two = statements(k)
            quit_text = k.ast.TranslateString(language=None, old="Are you sure you want to quit?",
                                              new="Do you really want to leave the train?")
            files.update({"script.rpyc": rpyc(one, script.encode("utf-8")),
                          "screens.rpyc": rpyc(two, SCREENS.encode("utf-8")),
                          "tl/None/common.rpymc": rpyc([k.ast.Init(priority=0, block=[quit_text])],
                                                       DEFAULT.encode("utf-8"))})
    files.update(others or {})
    if kind == "rpa":
        write(folder, "game/archive.rpa", rpa({n: d.encode("utf-8") if isinstance(d, str) else d
                                               for n, d in files.items()}))
    else:
        for name, data in files.items():
            write(folder, "game/" + name, data)
    return folder


def fingerprints(folder):
    output = {}
    for root, dirs, files in os.walk(folder):
        for n in files + [d + "/" for d in dirs]:
            p = os.path.join(root, n)
            with open(p, "rb") if not n.endswith("/") else io.BytesIO(b"") as f:
                output[os.path.relpath(p, folder)] = hashlib.sha256(f.read()).hexdigest()
    return output


# --- what the engine does with the added files ----------------------------------------------------------------------

class Playing:
    """The added scripts at work: the pairs of "translate ... strings" go into the language's table (an Exception on a
    repeated one, like StringTranslator.add), then the start script runs; 'show' looks a text up like the engine."""

    def __init__(self, folder, language="it", default=None, preferences=None, dialogues=None, **options):
        self.tables = collections.defaultdict(lambda: types.SimpleNamespace(translations={}))
        self.tables[None].translations.update(default or {})
        self.preferences = types.SimpleNamespace(language=preferences)
        self.languages = {"french", "patchsmith_" + language} | {k[1] for k in dialogues or ()}  # (known_languages)
        # {(identifier, language): text} as the engine keeps the dialogues of the translations inside the game
        self.dialogues = {k: types.SimpleNamespace(what=t) for k, t in (dialogues or {}).items() if k[1]}
        self.originals = {k[0]: types.SimpleNamespace(what=t) for k, t in (dialogues or {}).items() if not k[1]}
        self.files = sorted(os.listdir(os.path.join(folder, "game", "patchsmith")))
        for name in self.files:
            with open(os.path.join(folder, "game", "patchsmith", name), encoding="utf-8", newline="") as f:
                text = f.read()
            if name.startswith("patchsmith_texts_"):
                self.pairs(text, "patchsmith_" + language)
        with open(os.path.join(folder, "game", "patchsmith", "patchsmith_start.rpy"), encoding="utf-8") as f:
            start = f.read()
        body = start.split("init 1999 python hide:\n")[1]
        engine = types.SimpleNamespace(
            game=types.SimpleNamespace(script=types.SimpleNamespace(translator=types.SimpleNamespace(
                strings=self.tables, languages=self.languages, language_translates=self.dialogues,
                default_translates=self.originals))),
            config=types.SimpleNamespace(**dict({"say_menu_text_filter": None, "default_language": None}, **options)))
        self.config = engine.config
        # "python hide": globals of the store, separate locals
        exec(compile("if True:\n" + body, "start", "exec"), {"renpy": engine, "_preferences": self.preferences}, {})

    def pairs(self, text, name):
        assert "\t" not in text and "\r" not in text
        lines = [r for r in text.split("\n") if r.strip() and not r.startswith("#")]
        assert lines[0] == "translate %s strings:" % name, lines[0]
        old, table = None, self.tables[name].translations
        for line in lines[1:]:
            m = re.match(r'    (old|new) (".*")$', line)
            assert m, line
            value = ast.literal_eval(m.group(2))
            if m.group(1) == "old":
                assert old is None and value not in table, value
                old = value
            else:
                table[old], old = value, None
        assert old is None

    def show(self, text, spoken=False):
        if spoken:  # renpy.exports.say and menu, with config.old_substitutions
            if self.config.say_menu_text_filter:
                text = self.config.say_menu_text_filter(text)
            text = text % collections.defaultdict(str, name="Bob")
        table = self.tables[self.preferences.language].translations
        return table.get(text, table.get(re.sub(r"\{#.*?\}", "", text), text))

    def say(self, identifier):  # a dialogue of the script: the one of the language, or the original
        node = self.dialogues.get((identifier, self.preferences.language)) or self.originals[identifier]
        return self.show(node.what, spoken=True)


def translate(folder, dest="it", **k):
    lines = []
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", dest, "fake", lines.append, **k)
    return path, completed, outcome["outcome"], lines


def it(text):
    """The answer of the fake translator, line by line, as PatchSmith writes it for Ren'Py."""
    return "\n".join("(it) " + r if any(c.isalpha() for c in r) else r for r in text.split("\n"))


def refused_whole(folder, message, code="NOT_SUPPORTED"):
    before = fingerprints(folder)
    path, completed, outcome, lines = translate(folder)
    ok = outcome.code == code and not completed and message in outcome.reason and fingerprints(folder) == before
    if not ok:
        print("      ", outcome.code, outcome.reason, lines[-3:])
    return ok


class Evil:
    """A pickle that runs a program when it is opened with the ordinary pickle.load."""

    def __init__(self, path):
        self.path = path

    def __reduce__(self):
        return (exec, ("open(%r, 'w').close()" % self.path,))


def test_strings():
    s = renpy.script_string
    check("strings of a statement: escapes, spaces collapsed, triple quotes split into paragraphs", (
        s(r'"a \"b\"  c\n\[d\] \{e\} 5\% \u00e8"')[0] == ['a "b" c\n[[d] {{e} 5%% \u00e8']
        and s('"one\n     two"')[0] == ["one two"] and s('"""one\n two\n\n three """')[0] == ["one two", "three"]
        and s("r'a\\n'")[0] == ["a\\n"] and s("hello")[0] is None))
    odd = ['a\tb', 'quote " and \\ slash', "two\nlines", "__name and x__y___z", "\u2028\ufeff\x85\x01", "\U0001f600",
           "trailing \\", "caf\u00e9 #no comment", "", "(["]
    lines = renpy.logical_lines("translate x strings:\n" + "".join("    old %s\n" % renpy.quote(t) for t in odd))
    check("texts written on one line, without private names, and read back identical", (
        [ast.literal_eval(r[2][4:]) for r in lines[1:]] == odd
        and "__" not in "".join(renpy.quote(t) for t in odd)))
    bad = 0
    for text in ('x = "never closed\n', "a\tb\n", "f(1,\n"):
        try:
            renpy.logical_lines(text)
        except renpy.RenpyError:
            bad += 1
    check("scripts that Ren'Py would refuse are refused (open string, tab, open bracket)", bad == 3)
    pairs = {"Yes": "S\u00ec", "a\nb": "c\nd"}
    text = renpy.text_scripts(pairs, "it")[0]
    renpy.check_scripts([text], pairs, "it")
    bad = 0
    for wrong in (text + '\n    old "Yes"\n    new "Si"\n', text.replace('"Yes"', '"No"'), text + '\n    old "x"\n',
                  text.replace('    new "c', '  new "c'), text.replace("patchsmith_it", "french")):
        try:
            renpy.check_scripts([wrong], pairs, "it")
        except renpy.RenpyError:
            bad += 1
    check("the added files are read back before writing: repeated, missing, changed or misplaced texts are noticed",
          bad == 5)
    check("languages written from right to left: turned on in the game",
          "renpy.config.rtl = True" in renpy.start_script("ar") and "rtl" not in renpy.start_script("it"))
    font, broken = renpy.OtherFont("a.ttf", "a.ttf", set(ACCENTED), {"c0-ff": ["b.ttf"]}), []
    for dest in ("it", "ar", "he", "hi", "th", "ja", "pt-br"):
        for other in (None, font):
            for every in (False, True):
                script = renpy.start_script(dest, other, every)
                try:
                    compile("if True:\n" + script.split("init 1999 python hide:\n")[1], "start", "exec")
                except SyntaxError as e:
                    broken.append((dest, bool(other), every, str(e)))
    check("the start script is valid Python for every language, font and game %s" % broken, not broken)
    seen = {}
    menus = ('action Language("english")', 'action Function(renpy.change_language, "english")',
             'action SetField(_preferences, "language", "english")', "for i in renpy.known_languages():",
             "define config.language = persistent.language")
    for code in menus + ('define config.language = "english"', "define config.default_language = None",
                         'text "Language"'):
        texts = renpy.Texts()
        texts.code(code)
        seen[code] = texts.language_menu
    check("the ways of writing a language menu are recognized, and nothing else", [
        c for c, menu in seen.items() if menu] == list(menus))
    fits = renpy.lost_codes
    check("translations with a variable or a tag lost, added or out of place are recognized", (
        not fits(HELLO, "Ciao, [player!t]! {b}Bentornato{/b}.{w} Pronto?") and fits(HELLO, "Ciao! {b}Ben{/b}.{w}")
        and fits("{b}a{/b} b", "{/b}a{b} b") and fits("a", "a [b") and fits("a", "a {b") and fits("a", "a [[b")
        and fits("{b}a{/b} {i}b{/i}", "{b}a{i} b{/b}{/i}") and not fits("{b}a{/b} {i}b{/i}", "{i}b{/i} {b}a{/b}")
        and fits("%d of %s", "%s di %d") and not fits("%(a)s of %(b)s", "%(b)s di %(a)s")
        and fits("%d items", "100% di %d") and not fits("100% sure", "sicuro al 100%")))


def test_hostile():
    """Files made to block the computer: each one is refused at once, before the memory is taken."""
    mega = 1024 * 1024
    hostile = {
        "ten bytes that ask for a list of 2 billion elements": b"\x80\x02Nr\xf0\xff\xff\x7f.",
        "the same, as text": b"\x80\x02Np2147483632\n.",
        "millions of empty dictionaries": b"\x80\x02" + b"}" * (8 * mega) + b".",
        "millions of sets": b"\x80\x04(" + b"\x8f" * (8 * mega) + b"l.",
        "a long list copied thousands of times": b"\x80\x02c__builtin__\nlist\nq\x00(" + b"N" * mega + b"lq\x01("
        + b"h\x00h\x01\x85R" * 5000 + b"l.",
        "an unknown operation": b"\x80\x02\xffN.", "no end": b"\x80\x02N",
        "a text longer than the file": b"\x80\x04\x8d" + b"\xff" * 8 + b"abc.",
        "a line without its end": b"\x80\x02crenpy"}
    passed = []
    for name, data in hostile.items():
        try:
            renpy.safe_load(data)
            passed.append(name)
        except renpy.RenpyError:
            pass
    check("pickles made to fill the memory are refused at once", not passed)
    if passed:
        print("       read:", passed)
    r, same = random.Random(5), True
    things = [None, True, -5, 300, 70000, 2 ** 80, 2 ** 3000, 0.5, "", "a(]}.", "\u4e00" * 300, b"", b"\x00.}" * 200,
              (), (1,), (1, 2), [1, [2]], {"a": {"b": ()}}, {1, 2}, frozenset("ab"), collections.OrderedDict(a=1)]
    for n in range(200):
        value = [things[r.randrange(len(things))] for _ in range(r.randrange(40))]
        for protocol in range(2, 6):
            same = same and renpy.safe_load(pickle.dumps(value, protocol))[0] == value
    check("the ordinary ones are read identical, in every format of today's Python", same)
    line = "chapter" + "  word" * 60 + " ="
    texts = renpy.Texts()
    renpy.read_script("label start:\n    %s\n    e happy -sad @ angry \"Hello.\"\n" % line, texts)
    check("a long line that is not a dialogue does not block the reading", texts.events == [("say", False, "Hello.")])


PASSWORD = """define k = Character("Keeper")
default guess = ""
label start:
    k "Listen well, child. When the guard stops you, say the word lantern and nothing else."
    k "The safe opens only with \\"ORCHID\\", my wife loved that flower."
    k "What follows you all day and leaves you at night?"
label gate:
    $ guess = renpy.input("Say the word:", length=20)
    $ guess = guess.strip().lower()
    if guess == "lantern":
        jump safe
    "The guard shakes his head and pushes you back into the street."
    jump gate
label safe:
    python:
        code = renpy.input("Which word opens the safe?").strip().upper()
    if code in ["ORCHID", "ORCHIDS"]:
        "The safe opens with a soft click and the letters fall out."
    $ last = renpy.input("Your answer:").lower()
    if "shadow" not in last:
        jump safe
    "You are free to go, the road is yours."
"""


def typed(base, lines, script="", screens=None):
    """What PatchSmith finds to type (words, {text: words kept}) in a game with these lines."""
    typed.number = getattr(typed, "number", 0) + 1
    body = "".join("    %s\n" % r for r in lines)
    folder = game(os.path.join(base, "Typed %d" % typed.number), "rpy", script="%s\nlabel start:\n%s" % (script, body),
                  others=screens)
    found = renpy.read_texts(renpy.Game(folder), "it").typed
    return (found["words"], {t: w for t, w in found["kept"]}) if found else ([], {})


def test_typed(base):
    """The words that the player has to type (typed_words)."""
    ask = '$ word = renpy.input("What is it?")'
    compared = (  # how the game compares them, and the words
        ([ask, 'if word == "Lantern":', '    "Yes."'], ["Lantern"]),
        ([ask, 'if "lantern" != word.strip().lower():', '    "No."'], ["lantern"]),
        (["$ word = str(renpy.input('What?', length=9)).strip()", "$ word = word.title()",
          "if word in ('Old Oak', 'Oak'):", '    "Yes."'], ["Oak", "Old Oak"]),
        (['if renpy.input("What is it?").upper() == "LAMP":', '    "Yes."'], ["LAMP"]),
        (['$ given = renpy.input("What is it?")', "$ tried = given.lower()", "if (tried) not in right:", '    "No."'],
         ["lamp", "light"]),
        ([ask, 'if word == secret or word == "" or word == "12":', '    "Yes."'], ["moonlight"]),
        (["python:", "    word = renpy.input('What?')", "    if word.lower() == 'lamp' and not done:",
          "        done = 1"], ["lamp"]),
        (["call screen ask", 'if riddle.answer == "piano":', '    "Yes."'], ["piano"]),
        # the name of the player, and what is not typed
        (['$ who = renpy.input("Your name?")', 'if who == "Merlin":', '    "Like the wizard!"', '"Hello, [who]."'], []),
        (['$ player_name = renpy.input("Your name?")', 'if player_name.lower() == "merlin":', '    "Ah!"'], []),
        (['$ x = renpy.input("Your name?")', '$ hero = x.strip() or "Alex"', 'if x == "Merlin":', '    "Ah!"',
          '"Hello, [hero!t]."'], []),
        (['$ mc = renpy.input("Your name?")', 'if mc == "Merlin":', '    "Ah!"', 'm "I am here."'], []),
        (['$ x = renpy.input("Your name?")', 'if x == "Merlin":', '    "Ah!"', '$ renpy.notify("Hello " + x)'], []),
        (['$ x = renpy.input("Your name?")', 'if x == "Merlin":', '    "Ah!"', '"[x]" "I am here."'], []),
        (['$ x = renpy.input("Your name?")', 'if x == "Merlin":', '    "Ah!"', 'Character(x) "I am here."'], []),
        (['$ x = renpy.input("Your name?")', 'if x == "Merlin":', '    "Ah!"', 'menu:', '    "[x!t]" "Where?"',
          '    "Home":', '        "Good."'], []),
        (['$ x = renpy.input("Your name?")', 'if x == "Merlin":', '    "Ah!"', '$ renpy.notify(_("Hi ") + x)'], []),
        (['$ x = renpy.input("Your name?")', 'if x == "Merlin":', '    "Ah!"', '$ show(_("Hi, %s") % x)'], []),
        (['$ x = renpy.input("How many?")', "call screen fight", "$ x = _return", 'if x == "run":', '    "Ah!"'], []),
        (['$ x = renpy.input("A, B or C?")', 'if x == "A" or x in ["b", "B"]:', '    "Right."'], []),
        (['$ x = renpy.input("Who did it?")', 'if x == "Eileen":', '    "Ah!"'], []),
        (['$ x = renpy.input("Which one?", default="none")', 'if x == "":', '    "Ah!"'], []),
        (['$ x = renpy.input("How many?")', 'if x == "42":', '    "Ah!"', 'if mood == "happy":', '    "Ah!"'], []),
        (['$ x = renpy.input("What?")', 'if x[0] == "a" or items[x] == "lamp" or find(x) == "lamp":', '    "Ah!"'], []))
    script = ('define m = Character("[mc]")\ndefine e = Character("Eileen")\ndefine right = ["lamp", "light"]\n'
              'default secret = "moonlight"\n')
    screen = {"ask.rpy": 'screen ask():\n    input value FieldInputValue(riddle, "answer")\n'}
    wrong = [(lines, words) for lines, words in compared if typed(base, lines, script, screen)[0] != words]
    check("the words that the player has to type, not the name of the player nor what is only compared (wrong: %s)"
          % wrong, not wrong)
    often = ["The %s light is on." % w for w in ("red", "blue", "green", "white", "yellow")]
    lines = ['"%s"' % t.replace('"', '\\"') for t in (
        "The password of the cellar, my friend, is Light.", 'They only know "light" here.', "Just say LIGHT.",
        "Follow the {color=#f00}light{/color}!", "Type light, then wait.", "Light: that is the password.",
        "No, lighthouses are old.", "We keep the lamp here. Yes?", "I say yes.", *often)]
    words, kept = typed(base, [ask, 'if word in ("light", "lamp", "yes"):', '    "Well done."', *lines,
                               "menu:", '    "Lamp":', '        "Good."'])
    expected = {"The password of the cellar, my friend, is Light.": ["Light"],
                'They only know "light" here.': ["light"], "Just say LIGHT.": ["LIGHT"],
                "Follow the {color=#f00}light{/color}!": ["light"],
                "Type light, then wait.": ["light"], "Light: that is the password.": ["Light"],
                "We keep the lamp here. Yes?": ["lamp"]}
    check("they stay as they are where they are said as words to type, or in very few texts; not in the other "
          "sentences nor on a button (%r)" % kept, words == ["lamp", "light", "yes"] and kept == expected)
    words, kept = typed(base, [ask, "if word == secret:", '    "Yes."', '"The password is [secret]."'], script)
    found = renpy.read_texts(renpy.Game(os.path.join(base, "Typed %d" % typed.number)), "it")
    check("a word shown by a sentence that takes it from a variable: its value is not translated (%s)" % found.values,
          words == ["moonlight"] and "secret" not in found.values)

    real = Fake.translate_lines

    def secret(self, lines, *a, **k):  # a translator that changes these words, as a real one does
        return [r and r.replace("lantern", "lanterna").replace("ORCHID", "ORCHIDEA")
                for r in real(self, lines, *a, **k)]
    folder = game(os.path.join(base, "Typed"), "rpy", script=PASSWORD)
    before = fingerprints(folder)
    Fake.translate_lines = secret
    try:
        path, completed, e, log = translate(folder)
    finally:
        Fake.translate_lines = real
    added = "".join(io.open(p, encoding="utf-8").read() for p in sorted(glob.glob(
        os.path.join(folder, "game", "patchsmith", "patchsmith_texts_*.rpy"))))
    text = outcomes.window(e)["text"]
    check("a game with passwords: the clues keep them, and the final window says that words are typed in the original "
          "language, without saying which (%s)" % e.extra.get("typed"), (
              completed and e.code == "OK" and "say the word lantern and nothing else" in added
              and "ORCHID\\\"," in added and e.extra["typed"] == automatic.NOTE_TYPED % "English (en)"
              and e.extra["typed"] in text and not re.search("lantern|orchid|shadow", text, re.I)
              and not any(re.search("lantern|orchid|shadow", r, re.I) for r in log if not r.startswith(DETAIL))))
    outcome = {}
    automatic.reapply(folder, lambda _m: None, test=True, outcome=outcome)
    check("... also after Reapply", outcome["outcome"].extra.get("typed") == e.extra["typed"])
    automatic.restore(folder, lambda _m: None, outcome={})
    check("... and Restore originals gives back the game as it was", fingerprints(folder) == before)
    plain = translate(game(os.path.join(base, "Typed nothing"), "rpy"))
    check("nothing is said of a game that only asks for a name, or for nothing", "typed" not in plain[2].extra
          and "typed_words" not in json.loads(io.open(plain[0], encoding="utf-8").read()))

    # the translations saved by 0.16.0, without these words
    profile = json.loads(io.open(path, encoding="utf-8").read())
    clue = next(t for t, w in profile["typed_words"]["kept"] if "lantern" in w)
    other = "You are free to go, the road is yours."
    italian = "Ascolta bene. Quando la guardia ti ferma, di' la parola %s e nient'altro."
    saved = {clue: italian % "lanterna",
             other: "Sei libero di andare, la strada e' tua."}
    for tail in (".json", ".automatiche.json"):
        with io.open(project.memory_path(profile)[:-5] + tail, "w", encoding="utf-8") as f:
            json.dump(saved, f)

    class Italian(Fake):
        def translate_lines(self, lines, *_a, **_k):
            return [italian % ("[[0]]" if "[[0]]" in r else "lanterna") for r in lines]
    p = project.Project(path, lambda _m: None)
    p.translate_texts([clue, other], Italian(), "en", "it")
    check("a clue translated by an earlier version is asked again, the other sentences are not (%r)" % p.memory[clue],
          p.memory[clue] == italian % "lantern" and p.memory[other] == saved[other] and p.redone == 1)
    with io.open(project.memory_path(profile), "w", encoding="utf-8") as f:
        json.dump(saved, f)  # (the automatic translation is now another one: this was written by hand)
    p = project.Project(path, lambda _m: None)
    p.translate_texts([clue, other], Italian(), "en", "it")
    check("... not if it was fixed by hand", p.memory[clue] == saved[clue])
    p.set_typed({"words": ["orchid"], "kept": [["Say ORCHID!", ["ORCHID"]]]})
    p.fix({"Say ORCHID!": "Di' ORCHID!", "Open the safe": "Apri la cassaforte"})
    with io.open(project.shared_path("en", "it"), encoding="utf-8") as f:
        shared = json.load(f)
    check("... nor does its fix go to the other games, where the word is an ordinary one (%r)" % shared,
          shared == {"Open the safe": "Apri la cassaforte"})

    class First(Fake):
        def translate_lines(self, lines, *_a, **_k):
            return ["[[0]] apre la cassaforte." for _ in lines]
    p.set_typed({"words": ["orchid"], "kept": [["The safe opens with orchid.", ["orchid"]]]})
    again = []
    for _ in range(2):
        p.translate_texts(["The safe opens with orchid."], First(), "en", "it")
        again.append((p.memory["The safe opens with orchid."], p.redone))
    check("... and a translation that starts with the word to type keeps its small letter (%r)" % again,
          again == [("orchid apre la cassaforte.", 0)] * 2)
    items = corrections.load(path)
    row = next(x for x in items.entries if x.text == clue)
    check("... and 'Fix translations' says what is missing (%s)" % row.reasons(), "lantern" in row.reasons()
          and corrections.warnings(clue, saved[clue], items.protected_in(clue))
          and not corrections.warnings(other, saved[other], items.protected_in(other)))
    start = time.process_time()  # (not the time of the other programs: the limit is for minutes, not for a busy PC)
    hostile = ["(" * 20000, "str(" * 5000, "a == (" * 9000, "[" + "'a'," * 20000, "x = renpy.input(" * 6000,
               "a.b == " * 9000, "[" + "'a' + b, _('a') % b, " * 4000 + "]", "{" + "'k': f'a {b}', " * 4000 + "}",
               "f(" + "('a' + b), " * 4000 + ")"]
    for source in hostile:
        code = renpy.renpy_code.Collector()
        code.code("x = 1 == " + source)
        renpy.renpy_code.answers(code, {}, [], [])
    typed_words.clues(["lantern"], ["say lantern " * 3000, "{" * 20000 + "lantern", "password " * 3000 + "LANTERN"])
    took = time.process_time() - start
    check("code made on purpose does not stop the reading (%.1f s)" % took, took < 15)


def test_on_the_spot(base):
    """A line said by a character written on the spot, in the sources as in the compiled scripts."""
    lines = (('Character("???")', "Who is there?"), ('Character("Old man", color="#fff")', "I saw you (twice)."),
             ('chars["mara"]', "Hi."), ('_("Old woman")', "Good evening."), ('people[0]["x"].voice', "Hello, you."),
             ('Character("A (strange) man", kind=e, what_prefix="[")', "Go away."), ("e", "I am here."))
    source = "label start:\n" + "".join('    %s "%s"\n' % x for x in lines) + """    python:
        show_it("No text for you")
    menu:
        Character("Guard") "Where are you going?"
        "Home":
            Character("Guard") happy "Good." with dissolve
"""
    texts = renpy.Texts()
    renpy.read_script(source, texts)
    read = [texts]
    with Engine() as k:
        a, x = k.ast, _PyExpr

        def say(who, what):
            return a.Say(who=x(who), what=what, interact=True, linenumber=7, filename="game/script.rpy")
        story = [say(*r) for r in lines] + [
            a.Python(code=_PyCode('show_it("No text for you")'), hide=False),
            say('Character("Guard")', "Where are you going?"),
            a.Menu(items=[("Home", "True", [say('Character("Guard")', "Good.")])])]
        texts = renpy.Texts()
        renpy.read_compiled(rpyc([a.Label(name="start", block=story, hide=False)]), texts)
        read.append(texts)
    said = [sorted((t.speakers[n] or "", e[2]) for n, e in enumerate(t.events) if e[0] == "say") for t in read]
    strings = [{e[1] for e in t.events if e[0] == "string"} for t in read]
    check("a line said by Character(\"...\") or chars[\"...\"] is read from the sources as from the compiled "
          "scripts (%r)" % [s for s in said[0] if s not in said[1]],
          said[0] == said[1] and len(said[0]) == len(lines) + 2
          and strings[0] == strings[1] == {"Old woman"})
    names = [renpy.speaker_name(who, {}, {}) for who, _ in lines]
    check("... and who says it (%r)" % names, names[:2] + names[3:4] == ["???", "Old man", "Old woman"]
          and names[5] == "A (strange) man")
    refused = ('f("x"', 'f("x"]) "y"', 'show f("x") "y"', 'f("x") + "y"', 'f("x") = "y"', 'f("x"), "y"', 'f("x")',
               'f(`a`) "b"')
    start = time.perf_counter()
    wrong = [t for t in refused if renpy._say_parts(t)]
    for t in ('f("x"' * 9000, "f(" * 30000 + '"x"', 'f("x")' + "(" * 30000, 'f("x")' + " a" * 15000,
              'f("x")' + ".a" * 15000):
        wrong += [t[:20]] if renpy._say_parts(t) else []
    took = time.perf_counter() - start
    check("... not what is not a dialogue, also when it is made to waste time (%.1f s, wrong: %s)" % (took, wrong),
          not wrong and took < 5)


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    test_strings()
    test_hostile()
    test_on_the_spot(base)
    test_typed(os.path.join(base, "typed"))

    # --- the same texts from sources, compiled scripts and archives
    read = {}
    for kind in ("rpy", "rpyc", "rpa", "both"):
        g = renpy.Game(game(os.path.join(base, "Read " + kind), kind))
        found = renpy.read_texts(g, "it")
        read[kind] = found
        expected = {NIGHT, HELLO, 'It costs 100% of "everything",\nreally.', COST, " Or not.",
                    "Do you know 50% of them?", DIALOGUES[4], "Where do you want to go?", "To the station",
                    "Stay in bed", "It's late.",
                    "The last train leaves soon.", "Run",
                    "It's late.\nThe last train leaves soon.", DIALOGUES[6], DIALOGUES[7], DIALOGUES[8],
                    'It costs 100% of "everything",\nreally.{fast} Or not.', "Saved to the diary", "Eileen", "Start",
                    "Old diary", "Read what you wrote", "Day [day]", "Items: %d", "Main Menu", ABOUT,
                    "Are you sure you want to quit?", "Yes", "No", "{#weekday}Monday"}
        ok = set(found.entries) == expected and found.dialogues[:4] == DIALOGUES[:4] \
            and found.titles == {"Night Train"} and found.variable == 0 and g.version == (8, 3, 7) and not found.unread
        if not ok:
            print("       missing", expected - set(found.entries), "unexpected", set(found.entries) - expected,
                  found.dialogues, found.titles, found.variable, found.unread)
        check("texts read from a game with %s: dialogues, menus, screens, marked texts and the engine's own menus; not "
              "the code, the names of the files, the title, the variables alone" % kind, ok)
        said = [t for t, name in found.said if name == "Eileen"]
        check("who speaks (%s): the character's name, also after 'extend'; nobody for the narrator (%r)" % (kind, said),
              len(said) == len(found.said) == 5 and set(said) == {
                  HELLO, COST.replace("%%", "%"), " Or not.", *DIALOGUES[7:]} and set(said) <= set(found.sources()))
    cases = (  # a script, and the names of who says "Hi."
        ('define e = Character("Eileen", color="#fff")', "e", "Eileen"),
        ("define e = Character(None, kind=nvl)", "e", None), ("define e = Character(kind=adv, name=None)", "e", None),
        ('$ e = Character(name="Eileen")', "e", "Eileen"), ('"Hi."', "", None), ("", "narrator", None),
        ('default who = "???"\ndefine t = DynamicCharacter("who")\nlabel met:\n    $ who = "Tom"', "t", "Tom"),
        ("define t = Character(who)", "t", "t"), ('define t = Character("who", dynamic=True)\n$ who = _("Tom")', "t",
                                                  "Tom"),
        ('define e = Character("Eileen")\ndefine t = Character(kind=e, what_italic=True)', "t", "Eileen"),
        ("define e = Character(None, kind=nvl)\ndefine t = Character(kind=e)", "t", None),
        ('define t = Character(what_prefix=")", color=c("#fff", name="x"), name=_("Tom"))', "t", "Tom"),
        ("define a = Character(kind=b)\ndefine b = Character(kind=a)", "a", "a"),
        ("", '"A voice"', "A voice"), ('define ch.e = Character(_("Eileen"))', "ch.e", "Eileen"), ("", "m", "m"))
    wrong = []
    for n, (script, who, expected) in enumerate(cases):
        folder = game(os.path.join(base, "Who %d" % n), "rpy", script="%s\nlabel start:\n    %s \"Hi.\"\n" % (
            script, who))
        said = dict(renpy.read_texts(renpy.Game(folder), "it").said)
        if said.get("Hi.") != expected:
            wrong.append((script, who, said))
    check("the names of the characters, however they are defined (wrong: %s)" % wrong, not wrong)
    texts = renpy.Texts()
    with Engine() as k:
        def assigned(kind, name, source):
            return kind(store="store", varname=name, code=_PyCode(_PyExpr(source), "eval"))
        renpy.read_compiled(rpyc([
            assigned(k.ast.Default, "who", '"Tom"'), assigned(k.ast.Default, "e", 'Character("Eileen")'),
            assigned(k.ast.Define, "t", 'DynamicCharacter("who")')]), texts)
    named = [renpy.speaker_name(n, texts.characters, texts.strings) for n in ("t", "e")]
    check("...also with 'default', in a compiled script (%r)" % named, named == ["Tom", "Eileen"])
    check("the text to translate is the one the original language shows (translate None strings)", (
        read["rpa"].entries["Are you sure you want to quit?"][0][0] == "Do you really want to leave the train?"
        and read["rpa"].entries["{#weekday}Monday"][0][0] == "luned\u00ec"))
    names = [language.calendar_names(c) for c in ("it", "pt-BR", "ja", "en", "zz")]
    check("days and months of the dates come from Windows, not from the translator (\"Sun\" is not the star, \"March\" "
          "not a walk); nothing for English and for an unknown language", (
              [names[0][n] for n in ("Sun", "Sunday", "March", "May", "Aug", "Nov")]
              == ["dom", "domenica", "marzo", "maggio", "ago", "nov"] and names[1]["Sunday"] == "domingo"
              and names[2]["Mar"] == names[2]["March"] == "3\u6708" and names[3:] == [{}, {}]
              and "Monday" not in read["rpa"].sources()))
    help_screen = "".join('    label _("%s")\n' % t for t in ("Arrow Keys", "Page Up", "Escape", "Tab", "Q.Save"))
    keys = []
    for n, (screen, story) in enumerate((
            (help_screen, ""), (help_screen, '\nlabel cave:\n    menu:\n        "Escape":\n            "Tab"\n'),
            ('    label _("Escape")\n    label _("Q.Save")\n', ""), ('    label _("History")\n', ""))):
        g = renpy.Game(game(os.path.join(base, "Keys %d" % n), "rpy", script=SCRIPT + story, others={
            "keys.rpy": ("screen keys():\n" + screen).encode()}))
        keys.append(renpy.read_texts(g, "it"))
    hints = [f.hints() for f in keys]
    check("the labels of Ren'Py's standard help reach the local translator with what they are (a key, a button); the "
          "keys not in a game without that help, 'History' not in one without the quick menu", (
              [set(h) for h in hints] == [{"Arrow Keys", "Page Up", "Q.Save"}] * 2 + [{"Q.Save"}, set()]
              and hints[0]["Page Up"]["key"] == "keyboard key" and all(c["own"] for c in hints[0].values())))
    check("in the standard help, what is printed on the keys stays; not the choice 'Escape' of a story, nor in a game "
          "without that help", [[f.entries[t][0] for t in ("Escape", "Tab") if t in f.entries] for f in keys] == [
              [("Esc", renpy.READY), ("Tab", renpy.READY)], [("Escape", renpy.TRANSLATE), ("Tab", renpy.TRANSLATE)],
              [("Escape", renpy.TRANSLATE)], []])
    dates = renpy.Found()
    dates.entries.update({"{#weekday}Monday": [("luned\u00ec", renpy.READY)], "Yes": [("Yes", renpy.TRANSLATE)]})
    check("a day's name uses the letters that the game's font has; without any translation nothing is written", [
        renpy.usable(dates, {"Yes": "S"}, allowed, "it")[0].get("{#weekday}Monday")
        for allowed in (None, set("lunedi'S"), set("xyzS"))] == ["luned\u00ec", "lunedi'", None]
        and renpy.usable(dates, {}, None, "it") == ({}, {}))

    # how Python 2 (Ren'Py 6 and 7) writes the same things: bytes for the names, containers rebuilt from their base
    py2 = (b"\x80\x02}](crenpy.ast\nSay\n)\x81N}(U\x03whocrenpy.ast\nPyExpr\n"
           b"(X\x01\x00\x00\x00eU\x0fgame/script.rpyK\x07t\x81U\x04whatX\x09\x00\x00\x00Caf\xc3\xa9 one"
           b"U\x0aattributesccopy_reg\n_reconstructor\n(crenpy.python\nRevertableList\nc__builtin__\nlist\n]tR"
           b"U\x04seenc__builtin__\nset\n]\x85Ru\x86be\x86.")
    texts = [renpy.Texts(), renpy.Texts()]
    renpy.read_compiled(zlib.compress(py2), texts[0])
    piece = zlib.compress(py2)
    table = struct.pack("<IIIIII", 1, 34, len(piece), 0, 0, 0)
    renpy.read_compiled(b"RENPY RPC2" + table + piece + b"\0" * 16, texts[1])
    check("scripts compiled by Python 2, in the old format (a single piece) and in today's one",
          texts[0].events == texts[1].events == [("say", False, "Caf\u00e9 one")])

    # default values with a marked text: screen message(title=_("Warning"))
    found = []
    with Engine() as k:
        for value in (k.parameter.Signature(parameters=[
                k.parameter.Parameter(name="title", kind=1, default='_("Warning")'),
                k.parameter.Parameter(name="n", kind=1, default="3")]),
                k.ast.ParameterInfo(parameters=[("title", '_("Warning")'), ("n", None)])):
            found.append(rpyc([k.ast.Label(name="message", block=[], parameters=value)]))
    texts = [renpy.Texts(), renpy.Texts()]
    for data, t in zip(found, texts):
        renpy.read_compiled(data, t)
    check("texts marked in the default values of a screen or label, in the compiled scripts of 8.x and of before",
          [t.events for t in texts] == [[("string", "Warning")]] * 2)

    # since 8.4 the fingerprint of the .rpy has a mark of the engine: with it the .rpyc is known to be the right one
    source = 'label start:\n    "From the source."\n'
    with Engine() as k:
        compiled = rpyc([k.ast.Say(what="From the compiled one.")], source.encode(), mark=b"_2025-07-06")
    folder = game(os.path.join(base, "Mark"), "rpy", version="8.4.1.25072401", script=source,
                  others={"script.rpyc": compiled})
    first = renpy.read_texts(renpy.Game(folder), "it")
    write(folder, "renpy/script.py", 'import os\n\nRPYC_MAGIC = b"_2025-07-06"\n')
    renpy._LAST.clear()
    second = renpy.read_texts(renpy.Game(folder), "it")
    check("a .rpyc of Ren'Py 8.4 or newer is recognized as made from its .rpy", (
        "From the source." in first.entries and "From the compiled one." in second.entries
        and "From the source." not in second.entries))

    # a .rpyc older than its .rpy: the .rpy counts, as for the engine
    g = game(os.path.join(base, "Edited"), "both")
    write(g, "game/script.rpy", SCRIPT.replace("middle of the night", "middle of the day"))
    found = renpy.read_texts(renpy.Game(g), "it")
    check("a .rpy changed after its .rpyc is read from the .rpy", "You wake up in the middle of the day."
          in found.entries and NIGHT not in found.entries)
    write(g, "game/script.rpy", SCRIPT.replace("middle of the night", "middle of the sea"))  # as long as before
    stat = os.stat(os.path.join(g, "game", "script.rpy"))
    os.utime(os.path.join(g, "game", "script.rpy"), ns=(stat.st_atime_ns, stat.st_mtime_ns + 10 ** 9))
    found = renpy.read_texts(renpy.Game(g), "it")
    check("... and read again after another change of the same length",
          "You wake up in the middle of the sea." in found.entries)

    # an archive whose index asks for the same bytes many times
    folder = game(os.path.join(base, "Pieces"), "rpy")
    data = b"x" * 1000
    entries = {"many.rpyc": [(34, 1000, b"")] * 100_000, "one.rpyc": [(34, 1000, b"")]}
    offset = 34 + len(data)
    write(folder, "game/pieces.rpa", b"RPA-3.0 %016x %08x\n" % (offset, 0) + data + zlib.compress(
        pickle.dumps(entries, 2)))
    archive = renpy.Archive(os.path.join(folder, "game", "pieces.rpa"))
    try:
        archive.read("many.rpyc")
        ok = False
    except renpy.RenpyError:
        ok = True
    check("a file of an archive made of too many pieces is refused; an index with empty bytes is read",
          ok and archive.read("one.rpyc") == data)

    # --- full flow, from the archive
    folder = game(os.path.join(base, "Night Train", "game-1.0-pc"), "rpa")
    before = fingerprints(folder)
    path, completed, outcome, lines = translate(os.path.dirname(folder))
    profile = json.load(open(path, encoding="utf-8")) if path else {}
    added = sorted(set(fingerprints(folder)) - set(before))
    playing = Playing(folder)
    check("Analyze and translate, from the folder above: renpy profile, only new files, manifest", (
        completed and outcome.code == "OK" and profile.get("engine") == "renpy" and profile["file"] == []
        and os.path.normpath(profile["game_folder"]) == folder
        and {k: v for k, v in fingerprints(folder).items() if k in before} == before
        and playing.files == ["patchsmith_start.rpy", "patchsmith_texts_01.rpy"]
        and [a.replace(os.sep, "/") for a in added] == [
            "game/patchsmith", "game/patchsmith/patchsmith_start.rpy", "game/patchsmith/patchsmith_texts_01.rpy",
            "patchsmith-renpy.json"]))
    check("the game's title and names stay as they are (%s)" % ", ".join(profile.get("do_not_translate", [])),
          "Night Train" in profile.get("do_not_translate", []))
    check("who is a woman, from the name; the log says it", speakers.recognized(speakers.path(profile, True)) == {
        "Eileen": "woman"} and any("women Eileen; men -." in r for r in lines))
    say = {t: playing.show(t, spoken=True) for t in DIALOGUES}
    check("dialogues: looked up like Ren'Py does, all translated, with variables, tags, quotes and line breaks", (
        say[NIGHT] == it(NIGHT) and say[HELLO] == it(HELLO) and say[DIALOGUES[8]] == it(DIALOGUES[8])
        and say[COST] == it('It costs 100% of "everything",\nreally.') and say["..."] == "..."
        and say[DIALOGUES[4]] == it("Do you know 50% of them?")))
    check("'extend' repeats the line before it: the whole text is translated too", playing.show(
        COST + "{fast} Or not.", spoken=True) == it('It costs 100% of "everything",\nreally.') + "{fast} (it) Or not.")
    check("choices and questions of the menus, together too (Ren'Py joins them)", (
        playing.show("Stay in bed", True) == "(it) Stay in bed"
        and playing.show("It's late.\nThe last train leaves soon.", True)
        == "(it) It's late.\n(it) The last train leaves soon."))
    check("screens and engine menus; the text with %d keeps it; not the language's own name", (
        playing.show("Start") == "(it) Start" and playing.show("Items: %d") % 3 == "(it) Items: 3"
        and playing.show("Read what you wrote") == "(it) Read what you wrote" and playing.show("Yes") == "(it) Yes"
        and playing.show("Are you sure you want to quit?") == "(it) Do you really want to leave the train?"
        and playing.show("{#weekday}Monday") == "luned\u00ec" and playing.show("Italiano") == "Italiano"
        and playing.show(ABOUT) == it(ABOUT)))
    default = {"Yes": "Aye"}
    playing = Playing(folder, default=default, preferences="french")
    check("the language chosen by the player is not changed, and another language shows its own texts", (
        playing.preferences.language == "french" and playing.show("Yes") == "Yes"))
    check("PatchSmith's name is not among the languages a game can put in its menu", playing.languages == {"french"})
    playing.preferences.language = None
    check("the game's original language shows the translation", playing.show("Yes") == "(it) Yes")
    playing = Playing(folder, say_menu_text_filter=lambda s: s.replace("...", "\u2026").replace("It's", "It\u2019s"))
    check("a game that changes the dialogues before showing them (curved quotes): found all the same",
          playing.show("It's late.", True) == "(it) It\u2019s late.")

    # --- second run, reapply, restore
    first = fingerprints(folder)
    path2, completed, outcome, lines = translate(folder)
    second = fingerprints(folder)
    check("second run: same profile, same scripts, nothing translated again", (
        path2 == path and completed and {k: v for k, v in first.items() if not k.endswith(".json")}
        == {k: v for k, v in second.items() if not k.endswith(".json")}
        and any("to translate: 0" in r for r in lines)))
    write(folder, "game/patchsmith/patchsmith_texts_01.rpyc", b"compiled by Ren'Py")  # what a first start leaves
    write(folder, "game/patchsmith/patchsmith_start.rpyc", b"compiled by Ren'Py")
    os.remove(os.path.join(folder, "game", "patchsmith", "patchsmith_texts_01.rpy"))
    problems = checks.check(path, apply=False, events=[])
    check("check after playing: a missing file is noticed", [p.code for p in problems] == ["TRANSLATION_REMOVED"])
    result = {}
    check("Reapply: the scripts are back, without translating", automatic.reapply(folder, lambda _m: None, test=True,
                                                                                  outcome=result)
          and result["outcome"].code == "OK"
          and fingerprints(folder)[os.path.join("game", "patchsmith", "patchsmith_texts_01.rpy")]
          == first[os.path.join("game", "patchsmith", "patchsmith_texts_01.rpy")])
    check("check after playing: no problems", checks.check(path, apply=False, events=[]) == [])
    later = os.path.getmtime(os.path.join(folder, renpy.MANIFEST)) + 60
    for name, text in (("traceback.txt", 'File "game/script.rpy", line 3'),
                       ("errors.txt", 'File "game/patchsmith/patchsmith_texts_01.rpy", line 9')):
        write(folder, name, text)
        os.utime(os.path.join(folder, name), (later, later))
    problems = checks.check(path, apply=False, events=[])
    check("an error page of Ren'Py after the translation is a problem, and Restore originals is offered", (
        [(p.code, p.action) for p in problems] == [("GAME_ERROR", "restore")] * 2
        and ["in the translation files" in p.message for p in problems] == [False, True]))
    with zipfile.ZipFile(report.create(folder, os.path.join(base, "reports"))) as z:
        inside = z.namelist()
    check("the report has the error pages and the list of the added files",
          {"renpy/traceback.txt", "renpy/errors.txt", "game/patchsmith-renpy.json"} <= set(inside))
    for name in ("traceback.txt", "errors.txt"):
        os.remove(os.path.join(folder, name))
    name = os.path.splitext(os.path.basename(path))[0]
    check("command line: 'status' and 'apply' with the name of the profile; without translations nothing changes",
          cli.main(["status", name]) == 0 and cli.main(["apply", name]) == 2
          and cli.main(["apply", name, "--test"]) == 0 and checks.check(path, apply=False, events=[]) == []
          and fingerprints(folder)[os.path.join("game", "patchsmith", "patchsmith_texts_01.rpy")]
          == first[os.path.join("game", "patchsmith", "patchsmith_texts_01.rpy")])
    result = {}
    automatic.restore(os.path.dirname(folder), lambda _m: None, outcome=result)
    check("Restore originals: the folder is identical, also without the .rpyc made by Ren'Py",
          result["outcome"].code == "OK" and fingerprints(folder) == before)

    # --- the game is updated
    folder = game(os.path.join(base, "Updated"), "rpy")
    path, *_ = translate(folder)
    write(folder, "game/script.rpy", SCRIPT.replace("really.", "really!") + '\nlabel more:\n    "A new chapter."\n')
    write(folder, "game/bonus.rpy", 'label bonus:\n    "A bonus."\n')
    problems = checks.check(path, apply=False, events=[])
    check("update of the game: noticed", [(p.code, p.action) for p in problems] == [("UPDATED", "translate")])
    path2, completed, outcome, lines = translate(folder)
    playing = Playing(folder)
    check("update of the game: the new texts are translated, the old ones stay, the removed ones go away", (
        path2 == path and completed and playing.show("A new chapter.", True) == "(it) A new chapter."
        and playing.show("A bonus.", True) == "(it) A bonus." and playing.show(NIGHT, True) == it(NIGHT)
        and not any("really." in t for t in playing.tables[None].translations)
        and checks.check(path, apply=False, events=[]) == []))

    # files changed by hand stay; a write stopped halfway is removed whole
    start = os.path.join(folder, "game", "patchsmith", "patchsmith_start.rpy")
    with open(start, "a", encoding="utf-8") as f:
        f.write("# mine\n")
    automatic.restore(folder, lambda _m: None)
    check("Restore originals leaves a script changed by hand",
          os.listdir(os.path.dirname(start)) == ["patchsmith_start.rpy"] and not os.path.exists(
              os.path.join(folder, renpy.MANIFEST)))
    write(folder, "game/patchsmith/patchsmith_start.rpy", renpy.HEADER)
    translate(folder)
    manifest = json.load(open(os.path.join(folder, renpy.MANIFEST), encoding="utf-8"))
    write(folder, renpy.MANIFEST, json.dumps(dict(manifest, in_progress=True)))
    write(folder, "game/patchsmith/patchsmith_texts_01.rpy", "translate")
    automatic.restore(folder, lambda _m: None)
    check("a write stopped halfway is removed too", not os.path.exists(os.path.dirname(start)))
    write(folder, renpy.MANIFEST, json.dumps({"patchsmith": True, "file": {
        "game/script.rpy": hashlib.sha256(open(os.path.join(folder, "game", "script.rpy"), "rb").read()).hexdigest()}}))
    renpy.uninstall(folder, lambda _m: None)
    check("a manifest changed by hand can't make PatchSmith remove a file of the game",
          os.path.exists(os.path.join(folder, "game", "script.rpy")))

    # the list of the added files lost or damaged (an update of the game, a computer switched off while writing)
    folder = game(os.path.join(base, "No list"), "rpy")
    before = fingerprints(folder)
    said = []
    for damage in (None, b"", b'{"patchsmith": true, "file": []}'):
        path, *_ = translate(folder)
        os.remove(os.path.join(folder, renpy.MANIFEST))
        if damage is not None:
            write(folder, renpy.MANIFEST, damage)
        result = {}
        automatic.restore(folder, lambda _m: None, outcome=result)
        said.append(result["outcome"].code == "OK" and fingerprints(folder) == before)
        automatic.restore(folder, lambda _m: None, outcome=result)
        said.append(result["outcome"].code == "ALREADY_ORIGINAL")
    check("Restore originals removes the scripts also without their list, or with a damaged one", said == [True] * 6)
    several, renpy.PAIRS_PER_FILE = renpy.PAIRS_PER_FILE, 10
    said = []
    for lost in (True, False):  # translated again into fewer files: a text in two of them would stop the game
        renpy.PAIRS_PER_FILE = 10
        translate(folder)
        first = len(Playing(folder).files)
        if lost:
            os.remove(os.path.join(folder, renpy.MANIFEST))
            write(folder, "game/patchsmith/patchsmith_texts_03.rpyc", b"compiled by Ren'Py")
            os.remove(os.path.join(folder, "game", "patchsmith", "patchsmith_texts_03.rpy"))
        else:
            with open(os.path.join(folder, "game", "patchsmith", "patchsmith_texts_03.rpy"), "ab") as f:
                f.write(b"# mine\n")
        renpy.PAIRS_PER_FILE = several
        translate(folder)
        said.append((first > 3, Playing(folder).files))
    automatic.restore(folder, lambda _m: None)
    check("translated again into fewer files: none of the old ones stays", said == [
        (True, ["patchsmith_start.rpy", "patchsmith_texts_01.rpy"])] * 2 and fingerprints(folder) == before)

    # the files that a developer marks for each language keep their names, or the game would not find them
    folder = game(os.path.join(base, "Files"), "rpy", script=(
        'init python:\n    logo = __("images/title en.png")\n    hello = __("hello.ogg")\nlabel start:\n'
        '    "The picture is in the old book."\n    "Open the file: diary.txt"\n'))
    translate(folder)
    playing = Playing(folder)
    check("names of images and sounds marked for translation stay as they are", (
        playing.show("images/title en.png") == "images/title en.png" and playing.show("hello.ogg") == "hello.ogg"
        and playing.show("Open the file: diary.txt", True) == "(it) Open the file: diary.txt"))

    # --- repeated texts: once each, whatever their origin
    folder = game(os.path.join(base, "Repeated"), "rpy", script=SCRIPT + '\nlabel again:\n    "Yes"\n    "Start"\n'
                  '    e "Yes"\n    "Yes{nw}"\n    extend " or no"\n    "Yes{nw}"\n    extend " or no"\n')
    translate(folder)
    playing = Playing(folder)  # (it stops at a repeated pair)
    check("a text repeated in dialogues, menus and screens is written once", playing.show("Yes") == "(it) Yes"
          and playing.show("Yes{nw}{fast} or no", True) == "(it) Yes{nw}{fast} (it) or no")

    folder = game(os.path.join(base, "Branches"), "rpy", script=(
        'label start:\n    "The door."\n    if key:\n        extend " It opens."\n    else:\n'
        '        extend " It is locked."\n        extend " Again."\n'))
    translate(folder)
    playing = Playing(folder)
    check("'extend' in the two ways of an 'if': each one continues the same line", (
        playing.show("The door.{fast} It opens.", True) == "(it) The door.{fast} (it) It opens."
        and playing.show("The door.{fast} It is locked.", True) == "(it) The door.{fast} (it) It is locked."))

    # --- what stays in the original language is said
    plain = 'label start:\n    "You wake up in the middle of the night."\n'
    damaged = b"RENPY RPC2" + struct.pack("<IIIIII", 1, 34, 400, 0, 0, 0) + b"\x99" * 400
    said = []
    for name, script, others in (
            ("One damaged", plain, {"b.rpyc": damaged}), ("Two damaged", plain, {"b.rpyc": damaged, "c.rpyc": damaged}),
            ("Own archive", plain, {"extra.rpa": b"RPA-9.9 " + damaged}),
            ("Variable", plain + '    "Hello %(name)s."\n', {}), ("Whole", plain, {})):
        folder = game(os.path.join(base, name), "rpy", script=script, others=others)
        _path, completed, outcome, _ = translate(folder)
        said.append((outcome.code, completed, "original language" in outcome.reason,
                     Playing(folder).show(NIGHT, True)))
        if name == "Variable":
            check("a dialogue with an old variable, whose text is known only while playing, stays as it is",
                  Playing(folder).show("Hello %(name)s.", True) == "Hello Bob.")
    check("scripts that can't be read, archives left closed, dialogues with old variables: the translation is partial "
          "and the reason says it", said == [("PARTIAL", False, True, it(NIGHT))] * 4 + [
              ("OK", True, False, it(NIGHT))])

    # --- fonts
    folder = game(os.path.join(base, "Icons"), "rpy", others={"fonts/icons.ttf": ttf("\uf000\uf001\uf002")},
                  script=SCRIPT + '\ndefine gui.icon_font = "fonts/icons.ttf"\n')
    check("a font of icons does not count among those of the texts", renpy.font_chars(
        renpy.Game(folder), renpy.read_texts(renpy.Game(folder), "it")) == set(ACCENTED) and translate(folder)[1])
    folder = game(os.path.join(base, "Font"), "rpy", font=LETTERS)
    g = renpy.Game(folder)
    found = renpy.read_texts(g, "it")
    allowed = renpy.font_chars(g, found)
    pairs, refused = renpy.usable(found, {NIGHT: "Perch\u00e9 \u00e8 notte\u2026", "Run": "Corri \u2603"}, allowed,
                                  "it")
    same = {}
    renpy.usable(found, {NIGHT: "Notte", "Run": "Run"}, allowed, "it", same)
    check("a text that stays the same is kept aside, for the other languages of the game", same.get("Run") == "Run"
          and NIGHT not in same)
    check("letters missing from the game's font are replaced; a text that can't be drawn is left out", (
        allowed == set(LETTERS) and pairs == {NIGHT: "Perche' e' notte...", "{#weekday}Monday": "lunedi'"}
        and list(refused) == ["Run"]
        and refused["Run"][1] == "\u2603"))
    before = fingerprints(folder)
    _path, completed, outcome, _ = translate(folder, "ja")
    check("a font without the alphabet of the language: clear reason, nothing written", (
        outcome.code == "NOT_SUPPORTED" and "fonts" in outcome.reason and fingerprints(folder) == before))

    # --- translations inside the game
    lines_it = "translate italian start_%d:\n    # comment\n    e \"%s\"\n\n"
    real = "".join(lines_it % (n, t) for n, t in enumerate(["Ti svegli.", "Ciao", "Costa tutto", "Corri", "Primo"]))
    menus = {"tl/ita/common.rpy": "translate ita strings:\n\n" + "".join(
        '    old "%s"\n    new "%s"\n\n' % (a, b) for a, b in (("Yes", "S\u00ec"), ("No", "No!"), ("Start", "Via")))}
    check("a real translation in the same language: official, nothing written", refused_whole(
        game(os.path.join(base, "Official"), "rpy", others={"tl/italian/script.rpy": real}), "official", "OFFICIAL"))
    empty = game(os.path.join(base, "Empty"), "rpy", others=dict(
        menus, **{"tl/ita/script.rpy": re.sub(r'e ".*"', 'e ""', real).replace("italian", "ita")}))
    _path, completed, outcome, _ = translate(empty)
    check("a folder with only the engine's menus and empty dialogues is not a translation: the game is translated",
          completed and outcome.code == "OK" and Playing(empty).show(NIGHT, True) == it(NIGHT))
    # (I don't know where we are. What do you want from me?)
    script = ('define config.default_language = "english"\nlabel start:\n    "\u042f \u043d\u0435 \u0437\u043d\u0430'
              '\u044e, \u0433\u0434\u0435 \u043c\u044b."\n    "\u0427\u0442\u043e \u0442\u044b '
              '\u0445\u043e\u0447\u0435\u0448\u044c \u043e\u0442 \u043c\u0435\u043d\u044f?"\n')
    russian = game(os.path.join(base, "Russian"), "rpy", script=script, others={
        "tl/english/script.rpy": real.replace("italian", "english"), "screens.rpy": ""})
    _path, completed, outcome, _ = translate(russian)
    text = outcomes.window(outcome)["text"]
    check("a game that starts in one of its languages, without a menu: start it as usual, nothing to select", (
        completed and "as usual" in outcome.reason and "language menu" not in text))
    said = ("\u042f \u043d\u0435 \u0437\u043d\u0430\u044e, \u0433\u0434\u0435 \u043c\u044b.",
            "\u0427\u0442\u043e \u0442\u044b \u0445\u043e\u0447\u0435\u0448\u044c "
            "\u043e\u0442 \u043c\u0435\u043d\u044f?")
    lines = {("a", None): said[0], ("b", None): said[1], ("c", None): "New",
             ("a", "english"): "I don't know where we are.", ("c", "english"): "Brand new",
             ("a", "german"): "Ich weiss nicht, wo wir sind.", ("b", "german"): "Was?"}
    seen = Playing(russian, preferences="english", dialogues=lines, default_language="english")
    check("...its dialogues give way to the translation, those without one stay", [seen.say(i) for i in "abc"]
          == [it(said[0]), it(said[1]), "Brand new"] and seen.preferences.language == "english")
    check("...in all its languages, since the player can't choose", Playing(
        russian, preferences="german", dialogues=lines, default_language="english").say("a") == it(said[0]))
    menu = game(os.path.join(base, "Russian with a menu"), "rpy", script=script, others={
        "tl/english/script.rpy": real.replace("italian", "english"), "screens.rpy": (
            'screen preferences():\n    vbox:\n        textbutton "English" action Language("english")\n')})
    _path, completed, outcome, _ = translate(menu)
    text = outcomes.window(outcome)["text"]
    check("...with a language menu: the final window says which two languages give way", completed
          and "as usual" in outcome.reason and "takes the place of Russian" in text and "and of English" in text)
    seen = Playing(menu, preferences="english", dialogues=lines, default_language="english")
    other = Playing(menu, preferences="german", dialogues=lines, default_language="english")
    check("...the others stay as they are for who chooses them", seen.say("a") == it(said[0])
          and other.say("a") == "Ich weiss nicht, wo wir sind.")
    late = Playing(menu, preferences="english", dialogues=lines, default_language="english", defer_tl_scripts=True,
                   language_callbacks=collections.defaultdict(list))
    # (until then nothing goes in its table: the engine stops at a text that is already there)
    check("...nothing in the table of a language whose scripts are still to be read",
          not late.tables["english"].translations)
    late.dialogues["b", "english"] = types.SimpleNamespace(what="What do you want?")  # read when it is chosen
    for call in late.config.language_callbacks["english"]:
        call()
    check("...also when the engine reads its scripts later", late.say("b") == it(said[1])
          and list(late.config.language_callbacks) == ["english"])
    # (Ren'Py takes the language of config.default_language even if the game has no translation with that name)
    named = game(os.path.join(base, "English by name"), "rpy", script='define config.default_language = "english"\n'
                 + SCRIPT)
    _path, completed, outcome, _ = translate(named)
    seen = Playing(named, preferences="english", default_language="english")
    late = Playing(named, preferences="english", default_language="english", defer_tl_scripts=True,
                   language_callbacks=collections.defaultdict(list))
    for call in late.config.language_callbacks["english"]:
        call()
    check("a game that starts in 'english' without a translation called so: the texts are translated", completed
          and seen.show(NIGHT, True) == it(NIGHT) == late.show(NIGHT, True) and "as usual" in outcome.reason)

    # the font of the language the game starts in is the one of the translation
    fancy = 'translate english python:\n    gui.text_font = "%s"\n'
    for name, font in (("fonts/Fancy.ttf", "fonts/Fancy.ttf"), ("tl/english/Fancy.ttf", "tl/english/Fancy.ttf"),
                       ("Fancy.ttf", "tl/english/Fancy.ttf"), ("Fancy.ttf", "tl/english/fonts/Fancy.ttf")):
        folder = game(os.path.join(base, "Font of the start", font, name), "rpy", script=script, others={
            "tl/english/script.rpy": real.replace("italian", "english"), "screens.rpy": "",
            "tl/english/style.rpy": fancy % name, font: ttf(LETTERS)},
            font="".join(map(chr, range(0x400, 0x460))) + ACCENTED)
        g = renpy.Game(folder)
        found = renpy.read_texts(g, "it")
        fonts = renpy._all_fonts(g)
        check("the font of the language the game starts in counts (%s, called %s)" % (font, name),
              renpy.font_chars(g, found) == set(LETTERS) and fonts.get(name.lower()) == set(LETTERS)
              and renpy.usable(found, {said[0]: "Perch\u00e9"}, renpy.font_chars(g, found), "it")[0].get(said[0])
              == "Perche'")
    plain = game(os.path.join(base, "Russian first"), "rpy", script=script.split("\n", 1)[1], others={
        "tl/english/script.rpy": real.replace("italian", "english"), "screens.rpy": (
            'screen preferences():\n    vbox:\n        textbutton "English" action Language("english")\n')})
    _path, completed, outcome, _ = translate(plain)
    text = outcomes.window(outcome)["text"]
    check("a game with a language menu: the original language to select is named, also in the final window", (
        completed and "Russian" in outcome.reason and "Russian" in text and "Italian" in outcome.reason))
    italian = game(os.path.join(base, "Italian"), "rpy", others={"screens.rpy": ""}, script=(
        'label start:\n    "Non so che cosa sia questo posto, ma \u00e8 il mio."\n    "La casa della strega \u00e8 '
        'nel bosco e non si vede."\n    "Che cosa vuoi da me? Non ho pi\u00f9 niente."\n'))
    before = fingerprints(italian)
    _path, completed, outcome, _ = translate(italian)
    check("a game already in the language: nothing to do", outcome.code == "NOTHING_TO_DO"
          and fingerprints(italian) == before)

    # --- refused
    mark = os.path.join(base, "opened.txt")
    evil = pickle.dumps(({"version": 1}, [Evil(mark)]), 2)
    pickle.loads(evil)
    ran = os.path.exists(mark)
    os.remove(mark)
    bad = zlib.compress(evil)
    piece = b"RENPY RPC2" + struct.pack("<IIIIII", 1, 34, len(bad), 0, 0, 0) + bad + b"\0" * 16
    folder = game(os.path.join(base, "Evil script"), "rpa")
    os.remove(os.path.join(folder, "game", "archive.rpa"))
    write(folder, "game/script.rpyc", piece)
    ok = refused_whole(folder, "can read")
    write(folder, "game/archive.rpa", rpa({}, index=zlib.compress(pickle.dumps(Evil(mark), 2))))
    ok = refused_whole(folder, "does not bypass") and ok
    check("a pickle that would run a program (script or archive index) is refused, and does not run",
          ran and ok and not os.path.exists(mark))
    names = [("builtins", "eval"), ("os", "system"), ("subprocess", "Popen"), ("builtins", "getattr"),
             ("importlib", "import_module"), ("patchsmith.system", "game_open"), ("copyreg", "_inverted_registry")]
    stopped = 0
    for module, name in names:
        try:
            renpy.safe_load(b"\x80\x02c%s\n%s\n." % (module.encode(), name.encode()))
        except renpy.RenpyError:
            stopped += 1
    bomb = zlib.compress(b"\0" * (renpy.MAX_SCRIPT + 10))
    for data in (bomb, bomb[:-20], b"\x78\x9cxxxxxxx"):
        try:
            renpy._inflate(data, renpy.MAX_SCRIPT)
        except renpy.RenpyError:
            stopped += 1
    try:  # a state for a class, not for an object: it must not change the reader itself
        renpy.safe_load(b"\x80\x02crenpy.ast\nSay\n}X\x04\x00\x00\x00nameX\x01\x00\x00\x00xsb.")
    except renpy.RenpyError:
        stopped += 1
    check("names outside Ren'Py's own, too much data and damaged data are refused", stopped == len(names) + 4)

    good = {"script.rpyc": b"x"}
    shuffled = random.Random(7).randbytes(400)
    for title, data in (("another header", rpa(good, header=b"RPA-3.2 %016x %08x\n")),
                        ("an encrypted index", rpa(good, index=shuffled)),
                        ("another key", rpa(good).replace(b"42424242", b"42424200"))):
        folder = game(os.path.join(base, "Archive with " + title), "rpa")
        write(folder, "game/archive.rpa", data)
        check("archive with %s: refused with a clear reason, nothing written" % title,
              refused_whole(folder, "does not bypass"))
    folder = game(os.path.join(base, "Encrypted"), "rpa")
    os.remove(os.path.join(folder, "game", "archive.rpa"))
    write(folder, "game/script.rpyc", b"RENPY RPC2" + struct.pack("<IIIIII", 1, 34, 400, 0, 0, 0) + shuffled)
    write(folder, "game/screens.rpyc", b"MYGAME\0" + shuffled)
    check("encrypted scripts: refused with a clear reason, nothing written", refused_whole(folder, "does not bypass"))
    check("a Ren'Py older than 6.18: refused", refused_whole(game(os.path.join(base, "Old"), "rpy", "6.17.6.512"),
                                                             "too old"))
    folder = game(os.path.join(base, "Unknown"), "rpy")
    os.remove(os.path.join(folder, "renpy", "vc_version.py"))
    check("version unknown: refused", refused_whole(folder, "which version"))
    write(folder, "renpy/__init__.py", "version_tuple = (6, 99, 14, vc_version)\n")
    check("version of the old engines read from renpy/__init__.py", renpy.Game(folder).version == (6, 99, 14)
          and translate(folder)[1])
    write(folder, "renpy/__init__.py", "if PY2:\n    version_tuple = (7, 5, 3, vc_version)\nelse:\n"
                                       "    version_tuple = (8, 0, 3, vc_version)\n")
    third = renpy.Game(folder).version
    os.rename(os.path.join(folder, "lib", "py3-windows-x86_64"), os.path.join(folder, "lib", "py2-windows-x86_64"))
    check("version of 8.0 and 7.5, which are written in the same file", (third, renpy.Game(folder).version)
          == ((8, 0, 3), (7, 5, 3)))

    # the copy for macOS inside the same folder does not count, two games do
    folder = game(os.path.join(base, "Mac", "Train"), "rpy")
    game(os.path.join(folder, "Train.app", "Contents", "Resources", "autorun"), "rpy")
    check("the macOS copy (*.app) is left alone", renpy.find_games(os.path.dirname(folder)) == [folder]
          and renpy.find_games(os.path.join(folder, "game")) == [folder])
    game(os.path.join(base, "Mac", "Second"), "rpy")
    check("two games in the folder: one must be chosen", refused_whole(os.path.join(base, "Mac"), "2 Ren'Py games",
                                                                       "WRONG_FOLDER"))

    passed = sum(ok for _, ok in OUTCOMES)
    print("\nRESULT: %d/%d checks passed" % (passed, len(OUTCOMES)))
    return passed == len(OUTCOMES)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
