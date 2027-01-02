"""The texts of a Ren'Py game that its developer did not mark for translation (renpy_code). No real game nor Ren'Py.

Usage: python -I test/test_renpy_unmarked.py <test_folder_that_does_not_exist>
- one by one: the texts given to the engine, those in the data, the names of the characters; and what is not a text;
- a whole game, from the sources and from the compiled scripts: the same texts, all of them translated, also where a
  variable shows them ("I feel [mood].");
- texts put together by the code while playing: counted in the log, and from 20 on said to the player; those that the
  game shows are noted by the added script, which runs here on an imitation of the engine, and translated the next time.
"""
import ast
import atexit
import json
import os
import re
import sys
import time
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(1, os.path.dirname(os.path.abspath(__file__)))

import test_renpy as T  # noqa: E402

from patchsmith import (adapter_renpy as renpy, auto as automatic, backend, checks, names, project,  # noqa: E402
                        renpy_code, shared_translation)

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


STORY = '''define s = Character("Shopkeeper")
define mom = Character("Mom", color="#fab")
define r = Character("Rose")
define items = {"rope": ("Old rope", "A rope that has seen better days."), "lamp": ("Oil lamp", "It still works.")}
default objective = "Find a way out of the cellar."
default mood = "Very tired"
default coins = 3
init python:
    class Quest(object):
        def __init__(self, title, text):
            """A thing to do, with its title."""
            self.title = title
            self.text = text
    journal = [Quest("The broken bridge", "Ask the carpenter to repair the bridge."),
               Quest("Lost cat", "The cat was last seen near the well.")]
    slot = "save_slot_one"
    renpy.log("The journal has been read.")
    def hint():
        return "Try the door on the left."
label start:
    show screen hud("Your journal", note="Written by hand")
    "The rain has not stopped for three days."
    s "We are closed, come back tomorrow."
    r "I feel [mood]."
    "Stranger" "You should not be here at night."
    show text "The next morning, at the harbor." at truecenter
    $ renpy.notify("Your journal was updated.")
    "You found [journal[0].title], and [coins] coins."
    $ player = renpy.input("How should we call you?", default="Alex", length=12)
    $ s("Hi!")
    $ renpy.say(mom, "You have %d coins, my dear." % coins)
    $ answer = renpy.display_menu([("Pay the full price.", "all"), ("Haggle", "half")])
    play music "music/Night Song.ogg"
    return
'''
SCREENS = '''screen hud(title, note="Nothing new"):
    label title
    text note
    text objective
    text "[mood]"
    text ("Hide the map" if coins else "on")
    text hint()
    textbutton "Give up" action Confirm("Do you really want to give up?", Return())
    for q in journal:
        text q.title
        text q.text
    for key, (name, about) in items.items():
        text name
        text about
'''
UNMARKED = {
    "Shopkeeper", "Mom", "Stranger", "Old rope", "A rope that has seen better days.", "Oil lamp", "It still works.",
    "Find a way out of the cellar.", "Very tired", "The broken bridge", "Ask the carpenter to repair the bridge.",
    "Lost cat", "The cat was last seen near the well.", "Try the door on the left.", "Your journal",
    "Written by hand", "The next morning, at the harbor.", "Your journal was updated.", "How should we call you?",
    "Hi!",
    "Pay the full price.", "Haggle", "Nothing new", "Hide the map", "on", "Do you really want to give up?"}
SAID = {"The rain has not stopped for three days.", "We are closed, come back tomorrow.", "I feel [mood].",
        "You should not be here at night.", "You found [journal[0].title], and [coins] coins.", "Give up"}


def compiled():
    """STORY and SCREENS as the engine keeps them in the .rpyc."""
    T._CLASSES["renpy.ast"].update(Show="imspec layer atl", ArgumentInfo="arguments starred_indexes")
    T._CLASSES["renpy.sl2.slast"].update(SLScreen="keyword children tag modal parameters",
                                         SLFor="variable expression children", SLPython="code")
    with T.Engine() as k:
        a, sl, x = k.ast, k.sl, T._PyExpr

        def say(who, what):
            return a.Say(who=x(who) if who else None, what=what, interact=True)

        def assigned(kind, line):
            name, value = line.split(" ", 1)[1].split(" = ", 1)
            return a.Init(priority=0, block=[kind(store="store", varname=name, code=T._PyCode(x(value), "eval"))])

        def python(source):
            return a.Python(code=T._PyCode(source), hide=False)
        head, rest = STORY.split("init python:\n")
        code, rest = rest.split("label start:\n")
        block = []
        for line in rest.strip("\n").split("\n"):
            line = line.strip()
            if line.startswith("$ "):
                block.append(python(" " + line[2:]))
            elif line.startswith("show text"):
                block.append(a.Show(imspec=(("text", x('"The next morning, at the harbor."')), None, None, [], None,
                                            None, []), layer=None))
            elif line.startswith(("show screen", "play")):
                block.append(a.UserStatement(line=line, block=[], parsed=None))
            elif line != "return":
                who, said, _ = renpy._say_parts(line)
                block.append(say(who, said[0]))
        story = [assigned(a.Define if line.startswith("define") else a.Default, line) for line in head.split("\n")
                 if line] + [a.Init(priority=0, block=[python(code)]),
                             a.Label(name="start", block=block, hide=False)]

        def shown(displayable, *positional, **keyword):
            return sl.SLDisplayable(displayable=displayable, name="text", positional=[x(p) for p in positional],
                                    keyword=[(n, x(v)) for n, v in keyword.items()], children=[])
        text = k.text.Text
        screen = sl.SLScreen(name="hud", tag=None, parameters=k.parameter.Signature(parameters={
            "title": k.parameter.Parameter(name="title"),
            "note": k.parameter.Parameter(name="note", default='"Nothing new"')}), children=[
                shown(k.ui._label, "title"), shown(text, "note"), shown(text, "objective"), shown(text, '"[mood]"'),
                shown(text, '("Hide the map" if coins else "on")'), shown(text, "hint()"),
                shown(k.ui._textbutton, '"Give up"', action='Confirm("Do you really want to give up?", Return())'),
                sl.SLFor(variable="q", expression=x("journal"), children=[shown(text, "q.title"),
                                                                          shown(text, "q.text")]),
                sl.SLFor(variable="_sl2_i", expression=x("items.items()"), children=[
                    sl.SLPython(code=T._PyCode("key, (name, about) = _sl2_i")), shown(text, "name"),
                    shown(text, "about")])])
        return {"script.rpyc": T.rpyc(story), "screens.rpyc": T.rpyc([a.Init(priority=-500, block=[
            a.Screen(screen=screen)])])}


def game(folder, files):
    T.write(folder, "Cellar.exe", b"MZ")
    T.write(folder, "lib/py3-windows-x86_64/python.exe", b"MZ")
    T.write(folder, "renpy/vc_version.py", "branch = 'fix'\nversion = '8.3.7.25031702'\n")
    T.write(folder, "renpy/common/00library.rpy", "init python:\n    pass\n")
    for name, data in dict(files, **{"fonts/Story.ttf": T.ttf(T.ACCENTED)}).items():
        T.write(folder, "game/" + name, data)
    return folder


def found_in(code, characters=None, speaking=(), texts=(), common=(), screens=()):
    c = renpy_code.Collector()
    c.code(code)
    for s in screens:
        c.screen(s)
    return renpy_code.settle(c, characters or {}, speaking, texts, set(common))


def speakers(base):
    """Who speaks, in games written in other languages than English; and a game translated only in part."""
    def left(name, who, lines, dest="it"):
        folder = game(os.path.join(base, name), {"script.rpy": "".join(
            'define c%d = Character("%s")\n' % x for x in enumerate(who)) + "label start:\n" + "".join(
                '    c%d "%s"\n' % (i % len(who), t) for i, t in enumerate(lines)) + "    return\n"})
        _path, _completed, outcome = automatic.analyze_and_translate(folder, "auto", dest, "fake", lambda _m: None)
        written = "".join(open(os.path.join(f, n), encoding="utf-8").read() for f, _, names_ in os.walk(
            os.path.join(folder, "game")) for n in names_ if n.endswith(".rpy") and n != "script.rpy")
        return [t for t in [*who, *lines] if 'old "%s"' % t not in written], outcome["outcome"]

    games = {
        "de": (["Mutter", "Wächter", "Alter Mann", "Bäcker", "Lena", "Anna"], [
            "Guten Morgen, mein Schatz. Hast du gut geschlafen?", "Halt! Der Bäcker ist nicht in der Stadt.",
            "Ich kenne dich, und ich war mit der Anna auf dem Markt.", "Ich habe nicht viel Zeit für Anna.",
            "Ist das nicht die Frau, die Lena kennt?", "Ich weiß nicht, was ich sagen soll."]),
        "fr": (["Mère", "Garde", "Marchand", "Vieil homme", "Léna"], [
            "Bonjour, mon chéri. Tu as bien dormi ?", "Halte ! Vous ne pouvez pas entrer dans la ville.",
            "J'ai les meilleurs produits de tout le marché.", "Je te connais, et je connaissais ton père.",
            "Je ne sais pas quoi dire."]),
        "es": (["Madre", "Guardia", "Anciano", "Guerrero", "Lena"], [
            "Buenos días. ¿Has dormido bien?", "Nadie entra en la ciudad sin un pase.",
            "Te conozco, y conocía a tu padre.", "No es para ti, pero lo puedes ver.", "No sé qué decir."]),
        "pt": (["Mãe", "Guarda", "Velho", "Lena"], [
            "Bom dia, querido. Você dormiu bem?", "Ninguém entra na cidade sem um passe.",
            "Eu te conheço, e não é para você.", "Não sei o que dizer."])}
    stay = {code: left(code, *texts)[0] for code, texts in games.items()}
    check("who speaks is translated in the other languages too, people's names and surnames are not (%r)" % stay,
          stay == {"de": ["Lena", "Anna"], "fr": ["Marchand", "Léna"], "es": ["Guerrero", "Lena"], "pt": ["Lena"]})
    english = ["I do not know what to say.", "Is that the key of the tower?", "You have to go with all of them."]
    check("... only the words of the language of the game",
          left("en", ["Guardia", "Servant", "Baker", "Lena"], english)[0] == ["Guardia", "Baker", "Lena"])
    japanese = ["昔、この村に勇者がいた。", "魔王を倒してくれ！"]
    half = [t[:-1] + " %s" % w + t[-1] for t in english for w in ("today", "tonight", "tomorrow")]
    rest = [w + t for t in japanese for w in ("母、", "父、", "兄、")]
    stay, outcome = left("half", ["Lena"], half + rest, "en")
    check("a game half in English: only what is in Japanese is translated, and nothing is left (%r)" % stay,
          stay == ["Lena"] + half and outcome.code == "OK" and outcome.remaining == 0
          and left("few", ["Lena"], half + rest[:2], "en")[1].code == "NOTHING_TO_DO")


class Engine:
    """A game being played: the pairs and the start script, as in test_renpy.Playing, on what the engine does with a
    text (StringTranslator.translate, substitute, the field where the player types). show() is what gets drawn."""
    NAMES = ("renpy.substitutions", "renpy.display.behavior")

    def __init__(self, folder, store=None, default=None, missing=()):
        class Table:
            def __init__(self):
                self.translations = {}

            def translate(self, text):
                return self.translations.get(text, text)

        class Input:
            def update_text(self, content, editable=True):
                self.content = content

        slots = {name: Table() for name in (None, "patchsmith_it", "french", "english")}
        slots["french"].translations["Yes"] = "Oui"
        self.slots, self.input, self.exit = slots, Input(), []
        preferences = types.SimpleNamespace(language=default)
        self.store = dict(store or {}, _preferences=preferences, renpy=types.SimpleNamespace(
            game=types.SimpleNamespace(script=types.SimpleNamespace(translator=types.SimpleNamespace(
                strings=slots, languages={"patchsmith_it"}, language_translates={}, default_translates={}))),
            config=types.SimpleNamespace(basedir=folder, default_language=default, say_menu_text_filter=None)))

        def substitute(s, scope=None, force=False, translate=True):
            def value(m):
                found = str(eval(m.group(1), {}, self.store))
                return slots[preferences.language].translate(found) if m.group(2) else found
            s = slots[preferences.language].translate(s) if translate else s
            new = re.sub(r"(?<!\[)\[([\w.]+)(!t)?\]", value, s)
            return new, new != s

        modules = {"renpy.substitutions": types.SimpleNamespace(substitute=substitute),
                   "renpy.display.behavior": types.SimpleNamespace(Input=Input)}
        self.substitutions = modules["renpy.substitutions"]
        sys.modules.update({n: m for n, m in modules.items() if n not in missing})
        register, atexit.register = atexit.register, self.exit.append
        try:
            added = os.path.join(folder, "game", "patchsmith")
            for name in sorted(os.listdir(added)):
                with open(os.path.join(added, name), encoding="utf-8") as f:
                    text = f.read()
                if name.startswith("patchsmith_texts_"):
                    lines = [ast.literal_eval(r[8:]) for r in text.split("\n")
                             if r.startswith(("    old ", "    new "))]
                    slots["patchsmith_it"].translations.update(zip(lines[::2], lines[1::2]))
            with open(os.path.join(added, "patchsmith_start.rpy"), encoding="utf-8") as f:
                code = "if True:\n" + f.read().split("init 1999 python hide:\n")[1]
            exec(compile(code, "start", "exec"), self.store, {})
        finally:
            atexit.register = register
            for name in self.NAMES:
                sys.modules.pop(name, None)

    def show(self, text, **options):
        return self.substitutions.substitute(text, **options)[0]

    def say(self, text):  # the engine looks for a dialogue, replaces its variables and draws it: once more the same
        said = self.show(text)
        self.store.setdefault("_history_list", []).append(types.SimpleNamespace(who=None, what=said))
        return self.show(said)

    def close(self):
        for f in self.exit:
            f()


PLAYED = '''define s = Character("Shopkeeper")
default player_name = "Alex"
default mood = "Very tired"
init python:
    class Item(object):
        def __init__(self, name):
            self.name = name
    items = [Item(_("Old lamp")), Item(_("Silver key"))]
    def given(item, who):
        renpy.notify(f"You gave the {item.name} to {who}")
label start:
    $ player_name = renpy.input("How should we call you?")
    s "We are closed, [player_name]: come back tomorrow."
    s "I feel [mood]."
    $ renpy.notify("%d days left" % days)
    $ renpy.notify("The lamp " + state)
'''


def seen_in(folder):
    path = os.path.join(folder, renpy.SEEN)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return [t for t in json.load(f) if isinstance(t, str)]


def test_typed_before(base):
    """What the player typed another day and the game kept in a list, where nobody can find it."""
    folder = game(os.path.join(base, "Diary"), {"script.rpy": PLAYED})
    T.translate(folder)
    first = Engine(folder)
    for text in ("Dear", "Dear diary, today I kissed John behind the school", ""):  # (then the field is emptied)
        first.input.update_text(text)
    first.input.update_text("Madelyn")
    first.show("3 days left")
    first.close()
    with open(os.path.join(folder, renpy.SEEN), encoding="utf-8") as f:
        written = f.read()
    later = Engine(folder)
    for text in ("Page 1: \u201cdear diary, today I kissed John...\u201d", "John behind the school", "Madelyn is tired",
                 "I kissed nobody", "The lamp is broken"):
        later.show(text)
    later.input.update_text("lamp")  # (a word of the game's own texts)
    later.close()
    again = Engine(folder)
    again.show("The lamp is heavy")
    again.show("She loves John behind the school")
    again.close()
    check("what the player typed another day is neither noted nor in the file (%r)" % seen_in(folder),
          not re.search("dear|diary|kissed|john|madelyn", written, re.I) and seen_in(folder) == [
              "[0] days left", "I kissed nobody", "The lamp is broken", "The lamp is heavy"])
    folder = game(os.path.join(base, "Diary in Japanese"), {"script.rpy": PLAYED})
    T.translate(folder)
    first = Engine(folder)
    first.input.update_text("\u79c1\u306f\u5f7c\u304c\u597d\u304d")
    first.close()
    later = Engine(folder)
    for text in ("\u65e5\u8a18\uff1a\u79c1\u306f\u5f7c\u304c\u597d\u304d\u3067\u3059",
                 "\u79c1\u306f\u5b66\u751f\u3067\u3059"):
        later.show(text)
    later.close()
    check("... nor in a language without spaces (%r)" % seen_in(folder),
          seen_in(folder) == ["\u79c1\u306f\u5b66\u751f\u3067\u3059"])


def test_seen(base):
    """The texts that the code puts together: noted while playing, translated the next time."""
    folder = game(os.path.join(base, "Played"), {"script.rpy": PLAYED})
    before, lines = T.fingerprints(folder), []
    path, done, _, log = T.translate(folder)
    playing = Engine(folder, {"player_name": "Alex", "message": "You gave the Old lamp to Shopkeeper"})
    playing.input.update_text("Dan")
    playing.input.update_text("Danny")
    playing.store["player_name"] = "Danny"
    first = [playing.show(t) for t in ("3 days left", "4 days left", "[message]", "Danny, you have 12 coins",
                                       "{b}7{/b}", "Danny", "C:\\Users\\Danny\\file is missing", "HP 30",
                                       "The lamp is broken")]
    playing.say("We are closed, [player_name]: come back tomorrow.")
    playing.say("Something new, [player_name].")
    playing.show("The big door of the cellar", translate=False)
    playing.slots[None].translate("The code of the game looks for this.")
    playing.show("What was said before{fast} and what comes now.")
    playing.store["_preferences"].language = "french"
    playing.show("Il reste trois jours")
    playing.close()
    noted = seen_in(folder)
    check("the game shows the texts it puts together as they are, and notes them once, without numbers, what the "
          "player typed and what is translated (%r)" % noted,
          first[:3] == ["3 days left", "4 days left", "You gave the Old lamp to Shopkeeper"] and noted == [
              "[0] days left", "You gave the Old lamp to Shopkeeper", "[0], you have [1] coins", "HP [0]",
              "The lamp is broken", "Something new, [player_name]."])
    check("...and the log says so", any("PatchSmith notes them" in r for r in log))

    past = "A translation that was changed, Danny"
    old = Engine(folder, {"_history_list": [types.SimpleNamespace(who="Shopkeeper", what=past)]})
    for text in (past, "(it) We are closed, Danny: come back tomorrow."):
        old.show(text)
    old.close()
    check("a saved game: its past dialogues, already translated, are not new texts", seen_in(folder) == noted)

    asked = checks.check(path, log=lines.append, translator="fake", events=[], retranslate=False)
    check("check while PatchSmith opens: the new texts are only announced (%s)" % [p.message for p in asked],
          [p.code for p in asked] == ["SENTENCES_TO_RETRANSLATE"] and asked[0].extra["sentences"] == 5)
    redone = checks.check(path, log=lines.append, translator="fake", events=[])
    check("check after playing: they are translated (%s)" % [(p.code, p.state, p.detail) for p in redone],
          [(p.code, p.state) for p in redone] == [("SENTENCES_TO_REDO", "fixed")]
          and checks.check(path, log=lines.append, translator="fake", events=[]) == [])
    playing = Engine(folder, {"player_name": "Zoe", "message": "You gave the Silver key to Bob", "coins": 3})
    shown = [playing.show(t) for t in (
        "5 days left", "1,200 days left", "[message]", "Zoe, you have 9 coins", "The lamp is broken",
        "Something new, [player_name].", "HP 30", "You gave 3 coins")]
    check("the next time they are translated, also with other values (%r)" % shown, shown == [
        "(it) 5 days left", "(it) 1,200 days left", "(it) You gave the (it) Silver key to Bob",
        "(it) Zoe, you have 9 coins", "(it) The lamp is broken", "(it) Something new, Zoe.", "HP 30",
        "You gave 3 coins"])
    playing.close()
    automatic.reapply(folder, lines.append, test=True, outcome={})
    check("Reapply and a new analysis keep them", Engine(folder).show("5 days left") == "(it) 5 days left"
          and T.translate(folder)[1] and Engine(folder).show("5 days left") == "(it) 5 days left")
    asleep = Engine(folder, default="french"), Engine(folder, default="english")
    check("a game that starts in its own language called by name too; not in another translation of it", [
        e.show("5 days left") for e in asleep] == ["5 days left", "(it) 5 days left"])
    saved = project.Project(path, lines.append, test=True)
    saved.memory.update({"The old lamp is here.": "La vecchia lamp \u00e8 qui.", "We are closed.": "Siamo chiusi."})
    saved._save_memory()
    user_names, shared_translation._user_names = shared_translation._user_names, lambda: re.compile("lamp")
    try:
        left = shared_translation.export(path, os.path.join(base, "shared"), lines.append, test=True)["personal"]
    finally:
        shared_translation._user_names = user_names
    check("a shared translation leaves out the noted texts with a name of the user, not those of the scripts (%d)"
          % left, left == 1)

    with open(os.path.join(folder, renpy.SEEN), "w", encoding="utf-8") as f:
        f.write('{"damaged": [')
    playing = Engine(folder)
    check("a damaged list: the game goes on, and starts another one", renpy.read_seen(folder) == []
          and playing.show("A box with 3 cats") == "A box with 3 cats" and playing.close() is None
          and seen_in(folder) == ["A box with [0] cats"])
    read = []
    for damaged in ("[" * 200_000, '["Half of an emoji: \\ud83d", "A whole one: \\ud83d\\ude00", 3, ["x"]]'):
        with open(os.path.join(folder, renpy.SEEN), "w", encoding="utf-8") as f:
            f.write(damaged)
        read.append(renpy.read_seen(folder))
        T.translate(folder)
    check("...and the analysis does not stop: a list without end, texts that no file can have (%a)" % read,
          read == [[], ["A whole one: \U0001f600"]])
    os.remove(os.path.join(folder, renpy.SEEN))
    os.makedirs(os.path.join(folder, renpy.SEEN))  # (it can't be written)
    playing = Engine(folder)
    check("a folder that can't be written: nothing happens", playing.show("A box with 3 cats") == "A box with 3 cats"
          and playing.close() is None and playing.show("5 days left") == "(it) 5 days left")
    os.rmdir(os.path.join(folder, renpy.SEEN))
    for name in Engine.NAMES:
        playing = Engine(folder, missing=[name])
        check("an engine without %s: the translation is there, and nothing is noted" % name, (
            playing.show("How should we call you?") == "(it) How should we call you?"
            and playing.show("5 days left") == "5 days left" and not playing.exit))
    playing = Engine(folder, {"id": 3})
    playing.input.update_text("Dan")
    playing.store["len"] = 5
    check("a game with variables called like the functions of Python: it goes on, translated",
          playing.input.content == "Dan" and playing.show("How should we call you?") == "(it) How should we call you?")
    searches = []
    playing = Engine(folder, {"any": lambda found: searches.append(1) or any(found)})
    for n in range(50):
        playing.show("(it) How should we call you? %d" % n)
    check("a timer beside a translated text: the translations are searched only once (%d)" % len(searches),
          len(searches) == 1)
    playing = Engine(folder)
    for n in range(renpy.MAX_SEEN + 50):
        playing.show("A new kind of thing: " + "".join(chr(97 + int(c)) for c in "%05d" % n))
    start = time.time()
    for n in range(20_000):
        playing.show("How should we call you?")
        playing.show("A new kind of thing: aaaaa")
    spent = time.time() - start
    playing.close()
    check("the list has a limit, and the texts already met cost nothing (%.3f s for 40,000)" % spent,
          len(seen_in(folder)) == renpy.MAX_SEEN and spent < 2)
    automatic.restore(folder, lines.append)
    check("Restore originals: the folder is as before, without the list", T.fingerprints(folder) == before)

    found = renpy.Found()
    found.entries, found.names = {"Chapter 2": [("Chapter 2", renpy.TRANSLATE)]}, {"Eileen"}
    found.dialogues = ["The box is in the cellar."]
    found.together = ["You gave {} to {}", "You gave {a} to {b} and smiled", "%s: %s"]
    added = [t for t in renpy.with_seen(found, [
        "Chapter [0]", "Eileen", "Madelyn Crane", "[0] PM", "New Box", "item_name", "http://example.com", "left.png",
        "show eileen happy",
        "Image 'side eileen' not found.", "You gave it to her and smiled", "You gave [0] coins to him, [1] times",
        "Very tired", "Weather: rainy"]).entries if t not in found.entries]
    check("what goes to the translator: not the names, the code and what is already in the scripts (%r)" % added,
          added == ["New Box", "You gave [t0] to [t1] and smiled", "You gave [t0] to [t1]", "Very tired",
                    "Weather: rainy"])
    found.entries = {"Day 2": [("Day 2", renpy.TRANSLATE)]}
    found.together = ["Day %d", "You received {a}", "You received {a} from {b}"]
    added = [t for t in renpy.with_seen(found, ["Day [0]", "You received the rope"]).entries if t not in found.entries]
    check("a text put together by the code is not one of the scripts with another number; with a pattern also those "
          "that the game would mistake for it (%r)" % added,
          added == ["Day [0]", "You received [t0] from [t1]", "You received [t0]"])
    start = time.time()
    found.together = ["The " + "{x} " * 40 + "is the end"]
    renpy.with_seen(found, ["The " + "word " * 400 + "is not the end", "The " + "word " * 380 + "is the end"] * 50)
    check("a text put together from many values: no time is lost (%.2f s)" % (time.time() - start),
          time.time() - start < 1)


def test_seen_games(base):
    """Noted texts of games with names in objects, patterns alike, and something that stays in the original language."""
    lines, script = [], PLAYED + '''    $ player.name = renpy.input("What is your name?").strip() or "Alex"
    s "Hello %(player_name)s, how are you?"
    $ renpy.notify(f"You received {item}")
    $ renpy.notify(f"You received {item} from {who}")
'''
    folder = game(os.path.join(base, "Patterns"), {"script.rpy": script})
    path, _, outcome, _ = T.translate(folder)
    playing = Engine(folder, {"player": types.SimpleNamespace(name="Danny")})  # (a saved game: nothing typed today)
    for text in ("Danny, you have 12 coins", "You received the rope"):
        playing.show(text)
    playing.close()
    check("the player's name is not noted either when it is in an object (%r)" % seen_in(folder),
          seen_in(folder) == ["[0], you have [1] coins", "You received the rope"])
    redone = [(p.code, p.state) for p in checks.check(path, log=lines.append, translator="fake", events=[])]
    check("a game where something stays in the original language (%s): the new texts are translated, and the check "
          "says so (%s)" % (outcome.code, redone),
          outcome.code == "PARTIAL" and redone == [("SENTENCES_TO_REDO", "fixed")])
    playing = Engine(folder)
    table = playing.slots["patchsmith_it"].translations
    shown = {t: table[t] for t in table if t.startswith("You received")}
    for name in (list(shown), list(shown)[::-1]):  # (whichever comes first in the file)
        with open(os.path.join(folder, "game", "patchsmith", "patchsmith_texts_1.rpy"), "w", encoding="utf-8") as f:
            f.write(renpy.text_scripts({t: "%d: %s" % (len(t), t) for t in name}, "it")[0])
        shown[name[0]] = Engine(folder).show("You received the lamp from Zoe")
    check("of two patterns, the one with more words of its own (%r)" % shown,
          list(shown.values()) == ["%d: You received the lamp from Zoe" % len("You received [t0] from [t1]")] * 2)

    translate = backend.Fake.translate_lines
    backend.Fake.translate_lines = lambda self, asked, *k: [
        t if "You gave" in t else new for t, new in zip(asked, translate(self, asked, *k))]
    try:
        folder, said = game(os.path.join(base, "Left"), {"script.rpy": PLAYED}), []
        path = T.translate(folder)[0]
        for thing in ("lamp", "rope", "bell"):
            playing = Engine(folder)
            playing.show("You gave the %s to Bob" % thing)
            playing.close()
            said.append([p.state for p in checks.check(path, log=lines.append, translator="fake", events=[])])
    finally:
        backend.Fake.translate_lines = translate
    check("a pattern that could not be translated is not a new text again with every other value (%s)" % said,
          said == [["fixed"], [], []])
    playing = Engine(folder)
    playing.show("The cellar is empty")
    playing.close()
    os.remove(os.path.join(folder, "game", "script.rpy"))
    redone = [p.code for p in checks.check(path, log=lines.append, translator="fake", events=[])]
    check("a game uninstalled, with only the added files left: the check goes on (%s)" % redone, redone == ["UPDATED"])


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")

    # --- one by one: (code, texts found)
    shown = (
        ('renpy.notify("Saved")', ["Saved"]), ("renpy.notify(message='Saved')", ["Saved"]),
        ('Function(renpy.notify, "Saved")', ["Saved"]), ('Confirm("Leave?", yes=Return())', ["Leave?"]),
        ('renpy.input("Your name:", "Alex")', ["Your name:"]),
        ('renpy.confirm(("Stay" if here else "Go back") )', ["Stay", "Go back"]),
        ('renpy.display_menu([("Yes", "y"), ("No", "n")])', ["Yes", "No"]),
        ('lore = ["The king left at dawn, alone.", "Nobody\\\nknows why he did it."]',
         ["The king left at dawn, alone.", "Nobodyknows why he did it."]),
        ('a = Item("Old rope",\n  # "a comment"\n  "It is" " very long and heavy.")',
         ["Old rope", "It is very long and heavy."]),
        ('a = Item(key="rope", title="Rope")', ["Rope"]), ('def add(hint, x): pass\nadd("Rope", "Left")', ["Rope"]),
        ("t = '\u30ed\u30fc\u30d7'", ["\u30ed\u30fc\u30d7"]), ('SetVariable("message", "Well done")', ["Well done"]),
        ('interface.error("The file can\'t be saved.")', ["The file can't be saved."]))
    wrong = [(c, found_in(c)[0]) for c, texts in shown if sorted(found_in(c)[0]) != sorted(texts)]
    check("texts that the code shows without marking them (wrong: %s)" % wrong, not wrong)
    nothing = (
        '"""The explanation of a module, for who reads it."""', 'def f():\n    "What this function does for you."\n',
        '_("This one is already marked.")', 'raise Exception("The file of the game is missing.")',
        'print("The value is not the one expected.")', 'renpy.log("The value is not the one expected.")',
        'logging.error("The value is not the one expected.")', 'config.help = "The help of the game is here."',
        'x = names["Old Man"]', 'if x == "Old Man": pass', 'x = "Left"', 'x = "left_side"', 'x = ["Left", "Right"]',
        'renpy.sound.play("The door opens slowly.ogg")', 'x = Image("The door of the cellar.png")',
        'renpy.show("eileen happy")', 'x = {"Old Man": 3}', 're.compile("The (.+) of the (.+?) is here.")',
        "it's not python, \"really", 'x = b"The bytes are not a text at all."', '# x = "A comment is not a text."')
    wrong = [(c, found_in(c)[0]) for c in nothing if found_in(c)[0]]
    check("...and what is not a text for the player, or is already marked (wrong: %s)" % wrong, not wrong)
    drawn = [found_in('sides = ["Left", "Right"]\nside = random.choice(sides)', screens=[s])[0]
             for s in ("side", "other", "names[side]", '"a" if side else other')]
    check("a short text in a list counts only if a screen shows it, also through another variable (%r)" % drawn,
          drawn[0] == ["Left", "Right"] and all("Left" not in d for d in drawn[1:]))
    persons = {n: names.ordinary(renpy_code.plain(n), {"captain", "may", "will", "rose", "the"}) for n in (
        "Mom", "Old Harold", "Captain", "{b}Stranger{/b}", "\u5e97\u4e3b", "\u0410\u043d\u044f", "Guard 2", "Eileen",
        "Rose", "Will", "Kate the Great", "Dr. May", "???", "[player]", "Sylvie")}
    check("a name is translated only if it is made of ordinary words, or in another alphabet (%r)" % persons,
          [n for n, yes in persons.items() if not yes] == ["Eileen", "Rose", "Will", "Kate the Great", "Dr. May", "???",
                                                         "[player]", "Sylvie"])
    speakers(os.path.join(base, "speakers"))
    known = {"title", "mood"}
    values = {t: renpy_code.with_values(t, known) for t in (
        "[mood]", "I feel [mood].", "[quests[0].title]: [name]", "[[mood]", "[mood!u]", "[mood!t]", "No", "[title:>9]")}
    check("a variable whose value is translated asks the engine for it (%r)" % values, list(values.values()) == [
        "[mood!t]", "I feel [mood!t].", "[quests[0].title!t]: [name]", "[[mood]", "[mood!u]", "[mood!t]", "No",
        "[title:>9]"])
    typed = [found_in('items = [Item(name="Old Rope", title="Found in the cellar.")]\n' + more, screens=["item.name"],
                      texts=["Hello, [name]!"])[1] for more in (
        "", 'name = renpy.input("What is your name?")', 'answer = renpy.input("Your name?")\nname = answer.strip()',
        'x = VariableInputValue("name")')]
    check("what the player writes is not to be translated, even if an object has the same name (%r)" % typed,
          "name" in typed[0] and not any("name" in t for t in typed[1:]))
    rooms = ('ROOMS = {"maid": {"kitchen": _("You find the maid at the sink."), "hall": None}}\n'
             'def intro(who):\n    line = ROOMS.get(who, {}).get(room)\n    if line is None:\n        return None\n'
             '    return line\n')
    marked = [found_in(rooms + more, texts=["[context]", "[room]"])[:2] for more in (
        'context = intro("maid")', 'context = other("maid")')]
    check("a marked text that reaches a sentence through a function and a variable: its value is translated (%r)" %
          marked, "context" in marked[0][1] and marked[1] == ([], set()) and not marked[0][0])
    start = time.time()
    open_ = 'x = f"{"(".join(y)}"\ndef f():\n    return "The door is locked now."\n'
    found = found_in(open_)[0]
    for hostile in (open_ + "def g(a):\n    return h(a)\nfor a in b:\n    c = 1\n" * 5000, " return (a,\n" * 5000,
                    "for x in (a,\n" * 5000):
        found_in(hostile)
    check("a bracket never closed: the next lines are read all the same, in little time (%r)" % found,
          found == ["The door is locked now."] and time.time() - start < 30)
    built = [found_in(c)[2] for c in (
        'renpy.notify("You have %d coins" % n)', 'renpy.notify("You have {} coins".format(n))',
        'renpy.notify(f"You have {n} coins")', 'renpy.notify("You have " + n)', 'renpy.notify(_("Coins: %d") % n)',
        'renpy.notify(_("Coins: ") + n)', 'renpy.notify(__("Coins: %d") % n)',
        'path = "%s/%s.png" % (a, b)', 'renpy.notify("You have coins")')]
    check("texts put together while playing are counted, except those that the code itself translates (%r)" % built,
          built == [1, 1, 1, 1, 1, 1, 0, 0, 0])

    # --- a whole game
    read = {}
    for kind, files in (("sources", {"script.rpy": STORY, "screens.rpy": SCREENS}), ("compiled", compiled())):
        folder = game(os.path.join(base, "Cellar " + kind), files)
        read[kind] = found = renpy.read_texts(renpy.Game(folder), "it")
        texts = set(found.sources())
        check("a game with %s: all its unmarked texts, and nothing else (missing %s, unexpected %s)" % (
            kind, UNMARKED - texts, texts - UNMARKED - SAID), texts == UNMARKED | SAID and found.built == 1)
    check("...with the same variables to translate (%s)" % sorted(read["sources"].values),
          read["sources"].values == read["compiled"].values and {"mood", "title"} <= read["sources"].values)
    folder = os.path.join(base, "Cellar sources")
    before = T.fingerprints(folder)
    _, done, outcome, lines = T.translate(folder)
    playing = T.Playing(folder)
    check("translated, and the game shows them: names, screens, and the values inside a sentence", (
        done and outcome.code == "OK" and playing.show("Mom") == "(it) Mom" and playing.show("Rose") == "Rose"
        and playing.show("The broken bridge") == "(it) The broken bridge" and playing.show("[mood]") == "[mood!t]"
        and playing.show("I feel [mood].") == "(it) I feel [mood!t]."
        and playing.show("You found [journal[0].title], and [coins] coins.")
        == "(it) You found [journal[0].title!t], and [coins] coins."))
    check("the single text put together by the code is only in the log",
          any("puts together while playing" in r and r.endswith(": 1") for r in lines)
          and "put together" not in outcome.reason)
    automatic.restore(folder, lines.append)
    check("Restore originals: the folder is as before", T.fingerprints(folder) == before)
    many = "label many:\n" + "".join('    $ renpy.notify("You have %%d coins of the kind %d" %% n)\n' % n
                                     for n in range(25))
    _, done, outcome, lines = T.translate(game(os.path.join(base, "Many"), {"script.rpy": STORY + many}))
    check("many of them: the outcome says that they stay in the original language (%s, %r)" % (
        outcome.code, outcome.reason), outcome.code == "PARTIAL" and outcome.reason.startswith("26 texts are put"))

    test_seen(base)
    test_typed_before(base)
    test_seen_games(base)

    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2 or os.path.exists(sys.argv[1]):
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
