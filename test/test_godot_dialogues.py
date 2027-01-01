"""Godot games whose dialogues are in files of their own (godot_dialogues): Dialogic 2, Dialogue Manager, tables, ink.

Usage: python -I test/test_godot_dialogues.py <test_folder_that_does_not_exist>
- timelines of Dialogic (.dtl): only what the player reads, without names, effects, conditions and events; the
  characters (.dch) with a name made of ordinary words;
- Dialogue Manager: the lines with an ID get the translation, or their text if there is none, never the ID;
- .csv files: the cells of the game's language; stories of ink: also the sentences with a value in the middle;
- flow: everything is translated, the package is not modified, Restore originals with the folder identical;
- a game with big translation tables and a story outside them: the story is translated too, or the player is told;
- the scripts for the game: a translation that comes back from the game is not translated again.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_godot as godot  # noqa: E402  (packages written like the engine does)
from test_godot_texts import by_key  # noqa: E402
from patchsmith import adapter_godot, auto as automatic, checks, godot3, godot_dialogues as dialogues  # noqa: E402
from patchsmith import godot_texts, project  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


TIMELINE = r'''join Marta (smile) left [animation="Bounce In"]
Marta (smile): You finally made it to the harbour![pause=1]
"Old Man": The boat leaves at dawn.[n]Do not be {Player.Mood}.
Two roads lead\
to the lighthouse.
- I will be there | [if {courage} < 3] [else="hide" alt_text="You are too scared"]
	Marta: Good.[br]Bring a [b]warm[/b] coat\: it is cold.
- Maybe another day
	set {courage} += 1
if {courage} > 2:
	[signal arg="open_the_door"]
	[text_input text="What is your name?" var="Player.Name"]
else:
	do Game.leave("Not a text at all")
# A note for the writers
label The End
jump Another Timeline
return
'''
SAID = ["You finally made it to the harbour!", "The boat leaves at dawn.", "Do not be {Player.Mood}.",
        "Two roads lead\nto the lighthouse.", "You are too scared", "I will be there",
        "Good.\nBring a [b]warm[/b] coat: it is cold.", "Maybe another day", "What is your name?"]
MANAGER = '''[gd_resource type="Resource" format=3]

[resource]
lines = {
"1": {
&"id": "1",
&"character": "Nathan",
&"text": "The mill burned down last night.",
&"translation_key": "MILL_1",
&"type": "dialogue"
},
"2": {
&"text": "Did anyone see {{thief}} near the well?",
&"translation_key": "WELL_7"
},
"3": {
&"text": "I saw nothing",
&"translation_key": "I saw nothing"
}
}
'''
STORY = {"inkVersion": 21, "listDefs": {}, "root": [[
    "^Rain falls on the roof.", "\n", "^You have ", "ev", {"VAR?": "coins"}, "out", "/ev", "^ coins left.", "\n",
    "#", "^sound: rain", "/#", "ev", "str", "^Open the window", "/str", "/ev", {"*": "0.c-0", "flg": 20},
    {"c-0": ["^Cold air fills the room.", "\n", "end", None]}], "done", None]}
TALK = 'id,who,en,de\na1,Otto,"Wait, is that your ship?","Warte, ist das dein Schiff?"\n' \
       "a2,Ida,It was my father's ship,Es war das Schiff meines Vaters\n"


def check_readers():
    found = dialogues.timeline(TIMELINE)
    check("Dialogic: only what the player reads (%s)" % (set(found) ^ set(SAID)), sorted(found) == sorted(SAID))
    names = {n: dialogues.character('{\n"display_name": "%s",\n"nicknames": [""]\n}' % n)
             for n in ("Old Man", "Marta", "\u8001\u4eba", "")}
    check("Dialogic: the characters with a name of ordinary words (%s)" % sorted(n for n in names if names[n]),
          names == {"Old Man": ["Old Man"], "Marta": [], "\u8001\u4eba": ["\u8001\u4eba"], "": []})
    check("Dialogue Manager: its files", dialogues.has_lines(".godot/imported/mill.dialogue-0a1f.tres")
          and dialogues.has_lines("talk/mill.dialogue.res") and not dialogues.has_lines("ui/dialogue_box.tres"))
    lines = [("1", [("id", "1"), ("text", "Hello there"), ("static_id", "HI")]), ("2", {"text": "Bye", "x": [1, None]})]
    check("Dialogue Manager: the IDs, also in a binary resource",
          dialogues.line_ids(lines) == {"HI": "Hello there"} and dialogues.line_ids([1, "a", {}]) == {})
    check(".csv with a column for each language: only the game's", dialogues.cells(TALK) == [
        "Wait, is that your ship?", "It was my father's ship"] and dialogues.cells(TALK, "de")[1].startswith("Es war"))
    check(".csv: no column of a language, another separator, lines that are not a table",
          dialogues.cells("key;text\nA;Hello, you\nB;Bye\n") == ["A", "Hello, you", "B", "Bye"]
          and dialogues.cells("The bell rings\nNobody answers\n") is None
          and dialogues.cells("Well, well\nNobody, I say, answers\nA door opens\nIt is dark, here\n") is None
          and dialogues.cells('a,b\n"never closed,x\n') is None)
    check(".csv without a column in the game's language: the first one", dialogues.cells(
        "key,de,fr\nA,Der alte Mann,Le vieil homme\nB,Das Haus,La maison\n") == ["Der alte Mann", "Das Haus"])
    found = dialogues.story(STORY)
    check("ink: the sentences, also those with a value in the middle (%s)" % found, {
        "You have {x} coins left.", "Rain falls on the roof.", "Cold air fills the room.", "Open the window"} <= set(
            found) and "sound: rain" not in found)


def read_json(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return json.load(f)


def translated(folder, log):
    path, _completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    return path, outcome["outcome"], read_json(folder, adapter_godot.DICTIONARY)


def check_flow(base):
    files = {"project.binary": godot.settings({"application/config/name": "Harbour"}),
             "main.gd": b'extends Control\nfunc _ready():\n\t$L.text = tr("Found %d shells") % 3\n'
                        b'\t$M.text = "Start the voyage"\n',
             "talk/harbour.dtl": TIMELINE.encode(), "talk/man.dch": b'{\n"display_name": "Old Man"\n}',
             "addons/dialogic/example.dtl": b"Jowan: This one is an example of the plugin",
             ".godot/imported/mill.dialogue-00ff.tres": MANAGER.encode(), "data/talk.csv": TALK.encode(),
             "data/night.ink.json": json.dumps(STORY).encode()}
    folder = godot.write(os.path.join(base, "Harbour"), {
        "harbour.exe": godot.executable(), "harbour.pck": godot.package(files, (4, 4, 1)),
        "bonus.pck": godot.package({"bonus.gd": b'var a = "A new island"'}, (4, 4, 1))})
    before, log = godot.fingerprints(folder), []
    path, e, data = translated(folder, log)
    exact, rules = data["exact"], data["templates"]
    shown = [t for t in SAID if "{" not in t and "\n" not in t] + [
        "Old Man", "Wait, is that your ship?", "Rain falls on the roof.", "Open the window", "Start the voyage"]
    check("flow: dialogues, tables and stories are translated (%s, missing: %s)" % (
        e.code, [t for t in shown if exact.get(t) != "[it] " + t]),
        e.code == "OK" and all(exact.get(t) == "[it] " + t for t in shown))
    check("flow: nothing of the plugin's examples, of the other language, of the events", not any(
        w in t for t in exact for w in ("Jowan", "example of", "Schiff", "Not a text", "note for", "open_the_door")))

    def shows(text):
        return [r[1] for r in rules if re.search(r[0], text)]
    check("flow: the sentences with a value in the middle (%s)" % shows("You have 12 coins left."),
          shows("You have 12 coins left.") and shows("Do not be late."))
    check("Dialogue Manager: the ID gives the translation, with its variable as the plugin writes it",
          exact["MILL_1"] == "[it] The mill burned down last night."
          and exact["WELL_7"] == "[it] Did anyone see {{thief}} near the well?" and "I saw nothing" in exact)
    # (the script looks for a text without the tags at its ends, and "[it]" looks like one)
    check("... and once filled it is not translated again", "Did anyone see {0} near the well?" in shows(
        "Did anyone see Bruno near the well?"))
    check("a text with a number that the game takes with tr(): translated, and the same when a label shows it (%s)" %
          shows("Found 7 shells"), exact["Found %d shells"] == "[it] Found %d shells"
          and "[it] Found {0} shells" in shows("Found 7 shells"))
    texts = {t.source: t for t in map(godot_texts.Template, ("%s owes %d coins", "%d%% of {name}"))}
    given = {"{0} owes {1} coins": "{1} monete da {0}", "{0}% of {1}": "{1}: {0}% fatto"}
    data_, lost = godot_texts.dictionary(texts, given)
    check("... unless its values would be exchanged, and with its percent sign (%s)" % data_["exact"],
          not lost and data_["exact"] == {"%s owes %d coins": "%s owes %d coins",
                                          "%d%% of {name}": "{name}: %d%% fatto"})
    done = [r[1] for r in data_["templates"] if re.search(r[0], "mulino: 50% fatto")]
    check("... and once filled it is not translated again (%s)" % done, "{0}: {1}% fatto" in done)
    check("other packages in the folder: only said in the log", any("bonus.pck" in x for x in log)
          and "A new island" not in exact)
    check("check after playing: nothing to say", checks.check(path, log=log.append, translator="fake", events=[]) == [])
    ids = godot_texts.line_ids(adapter_godot.find_pck(folder))
    data, _lost = godot_texts.dictionary({}, {}, ids=ids)
    check("an ID without a translation: the text, never the ID (%s)" % data["exact"],
          data["exact"] == {"MILL_1": "The mill burned down last night.",
                            "WELL_7": "Did anyone see {{thief}} near the well?"})
    automatic.restore(folder, log.append, outcome={})
    check("Restore originals: folder identical to before", godot.fingerprints(folder) == before)


PLACES = ["harbour", "mill", "castle", "forest", "bridge", "market", "cellar", "tower", "island", "lighthouse"]
TOLD = ["The keeper of the %s lost the %s key" % (a, b) for a in PLACES for b in (
    "old", "golden", "broken", "little", "heavy", "secret", "rusty", "last")]


def check_big_tables(base):
    """The tables have the menus, or the whole game: the story is outside them."""
    def game(name, count, more, languages=(("en", "Words number %d of the menu"),)):
        files = {}
        for code, words in languages:
            messages = {"UI_%d" % i: words % i for i in range(count)}
            files["ui.%s.translation" % code] = godot.resource(
                "OptimizedTranslation", dict(by_key(messages), locale=code))
        files["project.binary"] = godot.settings({"internationalization/locale/translations": [
            "res://" + n for n in files]})
        files["main.gd"] = b'extends Control\nfunc _ready():\n\t$L.text = tr("UI_1")\n'
        files.update(more)
        return godot.write(os.path.join(base, name), {"game.exe": godot.executable(),
                                                      "game.pck": godot.package(files, (4, 2, 2))})
    log = []
    timeline = {"story/one.dtl": "\n".join("Marta: " + t for t in TOLD).encode()}
    script = {"more.gd": "\n".join('var t%d = "%s"' % (i, t) for i, t in enumerate(TOLD)).encode()}
    folder = game("Story", 310, dict(timeline, **{"test.gd": b'var a = "Only to try the game"'}))
    path, e, data = translated(folder, log)
    check("big tables and a story in the files of a plugin: both (%s, %d texts)" % (e.code, e.translated_items),
          e.code == "OK" and e.translated_items == 310 + len(TOLD) and "Only to try the game" not in data["exact"]
          and data["exact"].get(TOLD[0]) == "[it] " + TOLD[0])
    automatic.reapply(folder, log.append, test=True, outcome={})
    check("... Reapply puts back the same translation, and the check after playing has nothing to say",
          read_json(base, "Story", adapter_godot.DICTIONARY) == data
          and checks.check(path, log=log.append, translator="fake", events=[]) == [])
    _path, e, data = translated(game("Scripts", 310, script), log)
    check("big tables and sentences in the scripts: only the tables, and the player is told (%r)" % e.reason,
          e.code == "OK" and "exact" not in data and "%d sentences" % len(TOLD) in e.reason
          and "original language" in e.reason)
    _path, e, data = translated(game("Medium", 120, script), log)
    check("tables with fewer sentences than twice those outside: everything (%d texts)" % e.translated_items,
          e.code == "OK" and e.translated_items == 120 + len(TOLD) and "sentences" not in e.reason)
    _path, e, data = translated(game("Only", 120, {}), log)
    check("only tables: nothing to add (%r)" % e.reason, e.code == "OK" and "exact" not in data
          and "sentences" not in e.reason)
    both = (("en", "Words number %d of the menu"), ("it", "Parole numero %d del menu"))
    story = ["Part %d. %s" % (n, t) for n in range(13) for t in TOLD]
    outcomes = []
    for name, column in (("Official", ",Il custode ha perso la chiave %d"), ("Unfinished", ",")):
        rows = ["K%d,%s%s" % (i, t, column.replace("%d", str(i))) for i, t in enumerate(story)]
        found = automatic.analyze_and_translate(
            game(name, 310, {"story.csv": "\n".join(["key,en,it"] + rows).encode()}, both), "auto", "it", "fake",
            log.append)[2]["outcome"]
        outcomes.append((found.code, found.translated_items))
    check("a story that the game already has in the language, in a column of its table, is left to the game (%s)" %
          outcomes, outcomes[0][0] == "OFFICIAL" and outcomes[1][0] == "OK" and outcomes[1][1] > len(story))


def check_scripts():
    for name, script in (("Godot 4", godot_texts.SCRIPT_GD), ("Godot 3", godot3.SCRIPT_TEXTS)):
        look = script[script.index("func _look("):]
        look = look[:look.index("\nfunc ")]
        check("%s: what the script gave comes back as it is, after the texts of the game and before the rules" % name,
              "_given[output] = true" in script
              and look.index("_exact.has(text)") < look.index("_given.has(text)") < look.index("_exact.has(body)")
              < look.index("_given.has(body)") < look.index("_templates"))


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    check_readers()
    check_scripts()
    check_flow(base)
    check_big_tables(os.path.join(base, "big"))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
