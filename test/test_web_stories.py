"""Web games: the names the game looks up in its data, the stories written in ink, the texts of Construct, the files
that are too large and the sentences drawn one line at a time. Everything is fake and written here.

Usage: python -I test/test_web_stories.py <test_folder_that_does_not_exist>
"""
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import adapter_ink, adapter_webjson, adapter_webui, auto as automatic, menu_words  # noqa: E402
from patchsmith import cli, project, web_names  # noqa: E402
from test_web_archive import ELECTRON, asar, asar_files, fingerprints, read, restored, translate, write  # noqa: E402
import test_web_archive as packed  # noqa: E402

check, OUTCOMES = packed.check, packed.OUTCOMES
RUNTIME = {"Game.exe": b"MZ", "nw.dll": b"MZ", "package.json": b'{"name": "game", "main": "index.html"}'}


def dump(data):
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def page(*scripts, body=""):
    return ("<!doctype html><html><head><meta charset=utf-8><title>The Long Road</title></head><body>%s%s</body></html>"
            % (body, "".join('<script src="%s"></script>' % s for s in scripts))).encode()


def dictionary(folder):
    script = read(folder, adapter_webui.SCRIPT_NAME).decode("utf-8")
    return json.loads(re.search(r"var DICTIONARY = (\{.*?\});\r?\n", script, re.S).group(1))


def loaded(*parts):
    return json.loads(read(*parts).decode("utf-8-sig"))


# --- 1. names ---------------------------------------------------------------------------------------------------------

PLACES = ["Dark Forest", "Old Mill", "Stone Bridge", "Ruined Tower", "Silent Lake", "Hidden Cave", "Market Square"]


def world():
    rooms = {n: {"description": "You are standing in the %s. The wind moves the leaves around you." % n.lower(),
                 "exits": {"north": PLACES[(i + 1) % len(PLACES)], "south": PLACES[i - 1]}}
             for i, n in enumerate(PLACES)}
    return {"start": "Dark Forest", "rooms": rooms, "labels": {"Start Game": "Start Game", "Load Game": "Load Game"},
            "items": [{"name": "Rusty Key", "room": "Old Mill", "opens": "Ruined Tower"},
                      {"name": "Hero's Lamp", "room": "Hidden Cave", "opens": "Silent Lake"},
                      {"name": "Oil Lamp", "room": "Hidden Cave", "opens": "Silent Lake"},
                      {"name": "Magic Rope", "room": "Hidden Cave", "opens": "Silent Lake"},
                      {"id": "Green Gem", "name": "Shining Emerald"}, {"needs": "Green Gem", "name": "Golden Door"}]}


GAME = r"""fetch('data/world.json').then(r => r.json()).then(w => {
  let here = w.start;
  function go(d) { here = w.rooms[here].exits[d]; document.getElementById('t').textContent = w.rooms[here].description }
  if (w.items[0].name === "Rusty Key") go('north');
  const icons = {'Hero\'s Lamp': 3};
  document.getElementById('x').textContent = "Oil Lamp";
  document.getElementById('y').textContent = t("Start Game");
});"""
LANGUAGE = {t: t for t in (
    "Start Game", "Load Game", "Dark Forest", "Quit", "Do you want to leave the game?", "The game has been saved.",
    "Choose the place where you want to go.", "You cannot carry anything else.", "The door is locked.",
    "Your lamp has gone out.", "Press any key to go on.", "Are you sure?",
    *("Read the page number %d of the diary." % i for i in range(1, 15)))}


def test_commands(base):
    """addCommand and drawText only show their texts in RPG Maker: elsewhere they give a name to a command."""
    folder = os.path.join(base, "commands")
    write(folder, {"index.html": page("game.js"), "game.js": b"parser.addCommand('Open Door', f);sprite.drawText('Old "
                   b"Mill', 1);x.textContent = 'Dark Cave';"})
    found = web_names.in_code(folder, {"Open Door", "Old Mill", "Dark Cave"})
    check("names given to a command of the game stay as they are (%s)" % sorted(found), found == {
        "Open Door", "Old Mill"})


def test_names(base):
    print("== The names the game looks up")
    files = {"index.html": page("game.js", body="<p id=t></p>"), "game.js": GAME.encode(),
             "data/world.json": dump(world()), "lang/en.json": dump(LANGUAGE)}
    game = os.path.join(base, "names", "Game")
    write(game, {**RUNTIME, **files})
    before, original = fingerprints(game), world()

    protect, web_names.protect = web_names.protect, lambda *a, **k: None  # as version 0.7.1 did
    try:
        translate(game)
    finally:
        web_names.protect = protect
    old = loaded(game, "data", "world.json")
    check("names: without the guard the first room is no longer among the rooms", old["start"] not in old["rooms"])

    outcome, path, log = translate(game)
    new = loaded(game, "data", "world.json")
    shown = dictionary(game)
    check("names: a game translated by an older version gets them back", outcome.code == "OK" and
          new["start"] == "Dark Forest" and [r["exits"] for r in new["rooms"].values()] ==
          [r["exits"] for r in original["rooms"].values()])
    check("names: the sentences are translated in the file", all(
        r["description"].startswith("[it] ") for r in new["rooms"].values()))
    check("names: those of the data and of the code are translated where they are shown", all(
        shown.get(n) == "[it] " + n for n in PLACES[:3] + ["Rusty Key", "Hero's Lamp", "Green Gem"]))
    names = [i["name"] for i in new["items"]]
    check("names: compared in the code, or used as a key there (also with an escape): original",
          names[:2] == ["Rusty Key", "Hero's Lamp"])
    check("names: only shown by the code, or nowhere: translated in the file",
          names[2:4] == ["[it] Oil Lamp", "[it] Magic Rope"])
    check("names: a value that is the id of another object: original", new["items"][5]["needs"] == "Green Gem" and
          new["items"][5]["name"] == "[it] Golden Door")
    check("names: a key that is the sentence itself is not a name", new["labels"]["Start Game"] == "Inizia partita")
    check("names: the language file is translated as before", all(
        v in ("[it] " + k, menu_words.translation(k, "it")) for k, v in loaded(game, "lang", "en.json").items()))
    check("names: how many they are is in the log", re.search(r"\b10 names that the game also uses", log))
    first = read(game, "data", "world.json")
    translate(game)
    check("names: the second time nothing changes", read(game, "data", "world.json") == first)
    check("names: Restore originals gives back the same files", restored(game, before))
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    code = cli.main(["scan", game, "--name", "names-by-hand"])
    with open(os.path.join(automatic.PROFILES_FOLDER, "names-by-hand.json"), encoding="utf-8") as f:
        entries = {f["path"]: f for f in json.load(f)["file"]}
    check("names: the 'scan' command keeps them too", code == 0 and
          "Dark Forest" in entries["data/world.json"]["keep"] and "Dark Forest" in entries["index.html"]["names"])
    check("names: the data are not taken for a language file", not any(
        f.get("localization") for f in profile["file"] if f["path"] == "data/world.json"))

    # only objects, with the exits directly in the room: it has the look of a language file
    game = os.path.join(base, "names-flat", "Game")
    flat = {"start": "Dark Forest", "rooms": {n: {"north": PLACES[i - 1], "south": PLACES[(i + 1) % len(PLACES)],
            "description": "You are standing in the %s. The wind moves the leaves." % n.lower()}
            for i, n in enumerate(PLACES)}}
    write(game, {**RUNTIME, **files, "data/world.json": dump(flat)})
    before = fingerprints(game)
    names_its_objects, web_names.names_its_objects = web_names.names_its_objects, lambda data: False  # as 0.7.1 did
    web_names.protect = lambda *a, **k: None
    try:
        translate(game)
    finally:
        web_names.names_its_objects, web_names.protect = names_its_objects, protect
    old = loaded(game, "data", "world.json")
    outcome, path, log = translate(game)
    new = loaded(game, "data", "world.json")
    check("names: data made only of objects are not a language file (%s)" % outcome.code, old["start"] not in
          old["rooms"] and outcome.code == "OK" and all(r["north"] in new["rooms"] and r["south"] in new["rooms"] and
          r["description"].startswith("[it] ") for r in new["rooms"].values()) and new["start"] in new["rooms"])
    check("names: a menu whose titles are the names of their sections is a language file",
          not web_names.names_its_objects({n: {"title": n, "help": "Read this."} for n in PLACES}))
    check("names: data made only of objects, Restore originals", restored(game, before))

    game = os.path.join(base, "names-other-page", "Game")
    write(game, {**ELECTRON, "resources/app/package.json": b'{"name": "game", "main": "main.js"}',
                 "resources/app/main.js": b"win.loadFile('game.html')",
                 **{"resources/app/" + k.replace("index.", "game."): v for k, v in files.items()}})
    outcome, path, log = translate(game)
    new = loaded(game, "resources", "app", "data", "world.json")
    check("names: without a page that PatchSmith knows they stay in the original, and it is said (%s)" % outcome.code,
          outcome.code == "PARTIAL" and new["start"] == "Dark Forest" and new["items"][0]["name"] == "Rusty Key" and
          automatic.LEFT_IN_CODE in log and "on the screen" not in log)

    game = os.path.join(base, "names-packed", "Game")
    write(game, {**ELECTRON, "resources/app.asar": asar({"package.json": RUNTIME["package.json"], **files})})
    before = fingerprints(game)
    for _ in range(2):  # the second time, from an archive already translated
        outcome, path, log = translate(game)
        inside = asar_files(read(game, "resources", "app.asar"))
        new = json.loads(inside["data/world.json"])
        check("names in app.asar: the same", outcome.code == "OK" and new["start"] == "Dark Forest" and
              new["items"][0]["name"] == "Rusty Key" and new["items"][2]["name"] == "[it] Oil Lamp" and
              b'"[it] Dark Forest"' in inside[adapter_webui.SCRIPT_NAME])
    check("names in app.asar: Restore originals", restored(game, before))


def test_names_outside(base):
    """The names written in the data files that are not translated, and those of the pictures."""
    print("== The names in the other files of the game")
    beasts = {"Forest Wolf": True, "Cave Bear": True, "Raven": True, "River Snake": False, "Snow Fox": False,
              "Old Ghost": False, "Lost Monk": False}  # {name: does it have to stay in the file?}
    goods = {"Iron Axe": True, "Oak Plank": True, "Copper Ring": True, "Silk Rope": False, "Blue Ribbon": False,
             "Glass Eye": False}
    story = "All it wants is the %s, so keep your distance and wait for the night."
    files = {
        "index.html": page("game.js", body="<p id=t></p>"), "game.js": b"start(load('data/all.json'));",
        "data/all.json": dump({
            "beasts": [{"id": n, "key": "snow_fox" if name == "Snow Fox" else "", "name": name,
                        "picture": "old_ghost.png" if name == "Old Ghost" else "", "description": story % name.lower()}
                       for n, name in enumerate(beasts)],
            "goods": [{"name": name, "description": story % name.lower()} for name in goods]}),
        # too few texts to be translated: they ask for the goods by name
        "data/recipes.json": dump([{"result": "Iron Axe", "needs": ["Oak Plank:2"]}]),
        "data/prices.csv": b"item;price\nCopper Ring;30\n",
        "data/hats.json": dump([{"en": "Blue Ribbon", "de": "Blaues Band"}]), "package.json": RUNTIME["package.json"],
        "data/readme.txt": b"Silk Rope\n", "words/en.json": dump({"a": "Glass Eye"}),
        "words/de.json": dump({"a": "Glass Eye"}),
        "img/forest_wolf.png": b"1", "img/CaveBear.webp": b"2", "img/Raven.png": b"3", "sound/card_river.ogg": b"4",
        "img/snow_fox.png": b"5", "img/old_ghost.png": b"6", "node_modules/a/lost_monk.png": b"7"}
    for name, packed_game in (("loose", False), ("in app.asar", True)):
        game = os.path.join(base, "names-outside" + "-packed" * packed_game, "Game")
        write(game, {**ELECTRON, "resources/app.asar": asar(files)} if packed_game else {**RUNTIME, **files})
        before = fingerprints(game)

        def data(rel):
            return json.loads(asar_files(read(game, "resources", "app.asar"))[rel] if packed_game else
                              read(game, *rel.split("/")))

        def names(group):
            return [x["name"] for x in data("data/all.json")[group]]

        functions = [(n, getattr(web_names, n, None)) for n in ("in_other_files", "of_files")]
        for n, _ in functions:  # as version 0.16.0 did
            setattr(web_names, n, lambda *a, **k: set())
        try:
            translate(game)
        finally:
            for n, function in functions:
                setattr(web_names, n, function)
        check("names outside, %s: without looking there they were all translated" % name, all(
            n.startswith("[it] ") for n in names("beasts") + names("goods")))
        for _ in range(2):
            outcome, path, log = translate(game)
            check("names outside, %s: those that have their picture stay, also in a game translated before (%s)" % (
                name, names("beasts")), outcome.code == "OK" and names("beasts") == [
                    n if stays else "[it] " + n for n, stays in beasts.items()])
            check("names outside, %s: those of the recipes and of the prices stay (%s)" % (name, names("goods")),
                  names("goods") == [n if stays else "[it] " + n for n, stays in goods.items()])
        script = asar_files(read(game, "resources", "app.asar"))[adapter_webui.SCRIPT_NAME].decode("utf-8") \
            if packed_game else read(game, adapter_webui.SCRIPT_NAME).decode("utf-8")
        check("names outside, %s: translated on the screen, and the log says how many" % name, all(
            '"%s"' % n in script and '"[it] %s"' % n in script for n in (
                "Forest Wolf", "Cave Bear", "Raven", "Iron Axe", "Oak Plank", "Copper Ring"))
            and "6 names that the game also uses in its code" in log)
        check("names outside, %s: the sentences are translated" % name, all(
            x["description"].startswith("[it] ") for group in data("data/all.json").values() for x in group))
        check("names outside, %s: Restore originals" % name, restored(game, before))

    game = os.path.join(base, "names-outside-other-page", "Game")
    write(game, {**ELECTRON, "resources/app/package.json": b'{"name": "game", "main": "main.js"}',
                 "resources/app/main.js": b"win.loadFile('game.html')", **{
                     "resources/app/" + k.replace("index.", "game."): v for k, v in files.items()}})
    outcome, path, log = translate(game)
    new = [x["name"] for x in loaded(game, "resources", "app", "data", "all.json")["beasts"]]
    check("names outside, without a page that PatchSmith knows: one word with a picture is not enough (%s)" % new[:4],
          new[:4] == ["Forest Wolf", "Cave Bear", "[it] Raven", "[it] River Snake"])


# --- 2. ink -----------------------------------------------------------------------------------------------------------

def story():
    """As ink compiles it: texts, choices, tags of both kinds, variables, conditions, the orders for the game."""
    choice = ["ev", "str", {"f()": ".^.s"}, "/str", "str", "^ and run away", "/str", {"VAR?": "mood"}, "str", "^angry",
              "/str", "==", "/ev", {"*": "0.c-0", "flg": 23},
              {"s": ["^Open the door", {"->": "$r", "var": True}, None]}]
    single = ["ev", "str", "^Wait in silence", "#", "^slow", "/#", "/str", "/ev", {"*": "0.c-1", "flg": 20}, None]
    inline = ["^You have ", "ev", {"VAR?": "coins"}, "out", "/ev", "^ coins left.", "\n",
              "ev", {"VAR?": "seen"}, "/ev", [{"->": ".^.b", "c": True},
                                             {"b": ["^The guard remembers you.", {"->": "0.5"}, None]}], "nop", "\n"]
    first = ["^They are keeping me waiting.", "#", "^music: calm", "/#", "\n", {"#": "portrait sad"},
             "^Lisa: Where were you?", "\n", "^Lisa: I looked everywhere.", "\n", "^Lisa: Come in.", "\n",
             "^Note: the lamp is off.", "\n", "^>>> camera shake", "\n", "^Yes.", "\n", "<>",
             "ev", "str", "^The door ", "ev", {"VAR?": "door"}, "out", "/ev", "^ is closed.", "/str", "out", "/ev",
             "\n",
             "ev", "str", "^Play sound", "/str", {"x()": "play", "exArgs": 1}, "pop", "/ev", "\n"]
    declared = ["ev", "str", "^The Captain", "/str", {"VAR=": "speaker"}, "str", "^angry", "/str", {"VAR=": "mood"},
                "/ev", "end", None]
    return {"inkVersion": 21, "root": [[*first, *inline, choice, single, None], "done",
                                       {"ending": ["^It is over, at last.", "\n", "end", {"#f": 1}],
                                        "global decl": declared}], "listDefs": {}}


SHOWN = ["They are keeping me waiting.", "Where were you?", "I looked everywhere.", "Come in.",
         "Note: the lamp is off.", "Yes.", "The door", "is closed.", "You have", "coins left.",
         "The guard remembers you.", "Open the door", "and run away", "Wait in silence", "It is over, at last."]
HIDDEN = ["^music: calm", "^slow", "^angry", "^>>> camera shake", "^Play sound", "^The Captain", "portrait sad"]


def strings(data):
    return [v for _, _, v in adapter_webjson.leaves(data)]


def test_ink(base):
    print("== Stories written in ink")
    check("ink: only what the player reads, without the sign of the texts",
          sorted(t for _, t in adapter_ink.texts(story())) == sorted(SHOWN))
    check("ink: the strings of the calculations are known apart",
          set(adapter_ink.other_texts(story())) >= {"The Captain", "angry", "Play sound"})
    check("ink: data that only look like a story", not any(map(adapter_ink.is_story, (
        [], {"inkVersion": "21", "root": []}, {"inkVersion": 21, "root": {}}, {"root": []}))))

    game = os.path.join(base, "ink-json", "Game")
    write(game, {**RUNTIME, "index.html": page("ink.js", "main.js"), "ink.js": b"var inkjs={};",
                 "main.js": b"fetch('story.json').then(r=>r.text()).then(t=>new inkjs.Story(t))",
                 "story.json": b"\xef\xbb\xbf" + dump(story())})
    before = fingerprints(game)
    is_story, adapter_ink.is_story = adapter_ink.is_story, lambda data: False  # as version 0.7.1 did
    try:
        _, path, _ = translate(game)
    finally:
        adapter_ink.is_story = is_story
    for name in ("after an older version", "again"):
        outcome, path, log = translate(game)
        new, entry = loaded(game, "story.json"), [f for f in loaded(path)["file"] if f["path"] == "story.json"]
        texts = strings(new)
        check("ink in a .json file, %s: every text translated, with its sign and its spaces" % name,
              outcome.code == "OK" and len(entry) == 1 and entry[0].get("ink") and
              {"^[it] They are keeping me waiting.", "^[it] You have ", "^ [it] coins left.", "^ [it] and run away",
               "^[it] Open the door", "^[it] Wait in silence", "^Lisa: [it] Come in.", "^[it] Yes."} <= set(texts))
        check("ink in a .json file, %s: tags, variables, comparisons and orders as they were" % name,
              all(texts.count(h) == strings(story()).count(h) for h in HIDDEN))
    check("ink in a .json file: a small story is enough", outcome.translated_items >= len(SHOWN))
    check("ink in a .json file: Restore originals", restored(game, before))

    text = dump(story()).decode()
    forms = {"an object": "var storyContent = \ufeff%s;" % text,
             "JSON.parse": "const s=JSON.parse('%s');" % text.replace("\\", "\\\\").replace("'", "\\'"),
             "a compressed object": "e.exports=" + re.sub(r'"(inkVersion|root|listDefs)":', r"\1:", text)}
    for name, code in forms.items():
        game = os.path.join(base, "ink-" + name.replace(" ", "-"), "Game")
        code += 'b.textContent="Load the last game";c.textContent="Turn the sound off"'  # (on the same line)
        write(game, {**RUNTIME, "index.html": page("story.js"), "story.js": code.encode("utf-8")})
        before = fingerprints(game)
        outcome, _, _ = translate(game)
        found = dictionary(game)
        check("ink in the JavaScript as %s: the texts of the menu after the story too" % name,
              {"Load the last game", "Turn the sound off"} <= set(found))
        check("ink in the JavaScript as %s: the lines in the dictionary, as the page shows them" % name,
              outcome.code == "OK" and all("[it] " + t == found.get(t) for t in (
                  "They are keeping me waiting.", "Lisa: Where were you?", "Open the door", "Yes.")) and
              not any(k[:1] == "^" for k in found))
        check("ink in the JavaScript as %s: the code stays the same" % name,
              read(game, "story.js") == code.encode("utf-8") and restored(game, before))


# --- 3. Construct -----------------------------------------------------------------------------------------------------

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.,;:?!-_"


def construct(texts, pictures=()):
    """The project data of a Construct 3 game, with the shape of the real exports."""
    def placed(kind, properties, variables=()):
        return [[10, 10, 0, 100, 20, 0, 0, 1, 0, 0, 0, 0, []], kind, 1, [list(variables)], [], properties, [1]]
    objects = [placed(0, [t, True, "Arial", 12, 0, False, False, [0, 0, 0], 0, 0, 0, 0, -1, True, 4, False])
               for t in texts]
    objects += [placed(1, [t, True, 5, 7, LETTERS, "", 1, 0, 0, 0, 0, 0, True, 0, False]) for t in pictures]
    objects += [placed(2, [True, "Walking Slowly", 0, True], ["closed", "You need the silver key to open this door"]),
                placed(3, [0, "Press Here", "Starts the game", True, True, ""])]
    layer = ["Layer Of Clouds", 0, 1, True, [255, 255, 255], True, 1, 1, 1, False, False, 1, 0, 0, objects, [], 1]
    types = [["Title Text", 0, False, [], 0, 0, None, None, [], False, False, 1, [], None],
             ["Score Letters", 1, False, [], 0, 0, None, None, [], False, False, 2, [], None],
             ["Hero", 2, False, [], 0, 0, None, [["Walking Slowly", 5, True, 1, 0, False, 3, []]], [["Tween", 0, 4]]],
             ["Start Button", 3, False, [], 0, 0, None, None, [], False, False, 5, [], None]]
    sheets = [["Event Sheet One", [[0, None, False, None, 6, [[-1, 7, None, 1]], [
        [0, 8, None, 9, False, [[1, [2, "The older games write this"]], [1, [2, "Walking Slowly"]],
                                [2, ["wind over the hills", False]]]]]]]]]
    return {"project": ["The Long Road", "First Layout", [[0, False]], types, [],
                        [["First Layout", 800, 600, False, False, 0, 0, "Event Sheet One", 1, [layer]]], sheets,
                        [["wind over the hills", 1000]], "media/", False] + [None] * 8}


ENGINE = """'use strict';C3.X=class{Fail(){throw new Error("The runtime could not be started here")}};
self.C3_GetObjectRefTable = function () { return [] };
self.C3_ExpressionFuncs = [
 () => "Game over, try again", p => { const n0 = p._GetNode(0); return () => n0.ExpObject() },
 () => "You win the match"];"""


def construct_game(folder, data):
    write(folder, {**RUNTIME, "index.html": page("scripts/main.js"), "data.json": dump(data),
                   "scripts/main.js": b'alert("Failed to load the project of the game");',
                   "scripts/c3runtime.js": ENGINE.encode()})
    return fingerprints(folder)


SIMULATED = r"""
const fs = require('fs'), vm = require('vm'), drawn = [];
function Ctx() {} Ctx.prototype.fillText = function (t) { drawn.push(t) };
const win = {CanvasRenderingContext2D: Ctx, OffscreenCanvas: function () {}};
const doc = {readyState: 'complete', documentElement: null, addEventListener() {}};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {window: win, document: doc,
  MutationObserver: function () { this.observe = function () {} }, NodeFilter: {}, Map, WeakMap, Set, Object, Array});
new Ctx().fillText('Press any key');
console.log(JSON.stringify([typeof win.OffscreenCanvas, drawn]));"""


def test_construct(base):
    print("== Games made with Construct")
    texts = ["Press any key", "Use the arrows to move and Z to jump", "PLAY"]
    game = os.path.join(base, "construct", "Game")
    before = construct_game(game, construct(texts))
    outcome, _, _ = translate(game)
    found = dictionary(game)
    check("Construct: the texts of its objects, buttons, variables and events are in the dictionary",
          outcome.code == "OK" and set(found) >= {
              *texts, "Press Here", "Starts the game", "You need the silver key to open this door",
              "The older games write this", "Game over, try again", "You win the match"})
    check("Construct: names of the project and messages of the engine are not", not set(found) & {
        "Walking Slowly", "Layer Of Clouds", "First Layout", "Title Text", "Event Sheet One", "wind over the hills",
        "Tween", "Hero", "The runtime could not be started here", "Failed to load the project of the game"})
    check("Construct: data.json stays the same", read(game, "data.json") == dump(construct(texts)))
    if shutil.which("node"):
        r = subprocess.run(["node", "-e", SIMULATED, os.path.join(game, adapter_webui.SCRIPT_NAME)],
                           capture_output=True, text=True, timeout=60)
        check("Construct: it runs in the page, where its texts are translated",
              json.loads(r.stdout) == ["undefined", ["Premi un tasto qualsiasi"]])
    check("Construct: only its games run in the page", b"if (true)" in read(game, adapter_webui.SCRIPT_NAME) and
          "if (true)" not in adapter_webui.generate_script({"a": "b"}))
    check("Construct: Restore originals", restored(game, before))

    game = os.path.join(base, "construct-letters", "Game")
    construct_game(game, construct(texts, ["Dark Mountain", "Blue Sky"]))
    outcome, path, log = translate(game)
    check("Construct: texts drawn with pictures of the letters: said, and not translated for nothing",
          outcome.code == "PARTIAL" and loaded(path)["texts_left_in"] == "letters" and
          automatic.LEFT_IN_LETTERS in log and not set(dictionary(game)) & {"Dark Mountain", "Blue Sky"})


# --- 4. large files ---------------------------------------------------------------------------------------------------

def test_line_ends(base):
    game = os.path.join(base, "line-ends", "Game")
    write(game, {**RUNTIME, "index.html": page("game.js"), "game.js":
                 b'a.textContent = "Once there was \\\r\na king without a crown";\r\n'
                 b'b.textContent = "Start a new game";\r\n'})
    translate(game)
    check("a text that goes on in the next line of a Windows file is whole",
          {"Once there was a king without a crown", "Start a new game"} <= set(dictionary(game)))


def test_large(base):
    print("== Large JavaScript files")
    texts = ["Chapter %d: the captain asks you to find the missing map" % i for i in range(20)]
    code = "const T=%s;const IMG='data:image/png;base64,%s';const END='The very last words';" % (
        json.dumps(texts), "iVBORw0KGgo/+" * (11 * 1024 * 1024 // 13))
    game = os.path.join(base, "large", "Game")
    write(game, {**RUNTIME, "index.html": page("bundle.js"), "bundle.js": code.encode()})
    before = fingerprints(game)
    outcome, path, _ = translate(game)
    found = dictionary(game)
    check("a file made large by its pictures is read", outcome.code == "OK" and "The very last words" in found and
          all(t in found for t in texts) and "texts_left_in" not in loaded(path))
    check("large file: Restore originals", restored(game, before))

    limit, adapter_webui.MAX_SIZE = adapter_webui.MAX_SIZE, 100_000
    try:
        words = random.Random(3).choices(["let", "of", "road", "river", "stone", "night"], k=40_000)
        write(game, {"bundle.js": ("const T=%s;/* %s */" % (json.dumps(texts), " ".join(words))).encode()})
        outcome, path, log = translate(game)
        check("a file too large to be read: said at the end", outcome.code == "PARTIAL" and
              outcome.reason == automatic.LEFT_IN_LARGE and loaded(path)["texts_left_in"] == "large" and
              automatic.LEFT_IN_LARGE in log)
    finally:
        adapter_webui.MAX_SIZE = limit
    outcome, path, _ = translate(game)
    check("the note goes away with its cause", outcome.code == "OK" and "texts_left_in" not in loaded(path))


# --- 5. sentences drawn one line at a time ----------------------------------------------------------------------------

LONG = ["The old captain looks at the sea and tells you that the island has disappeared during the night.",
        "Take this lantern with you, because the caves under the village are darker than you think.",
        "Welcome to the shop of the village!\nWhat would you like to buy today, before the next ship\nleaves?"]
SCENE = "class S extends Phaser.Scene{create(){const T=%s;this.add.text(10,10,T[0],{wordWrap:{width:400}})}}"
WRAP = """function wrap(ctx,text,x,y,w){let line="";for(const word of text.split(" ")){const t=line+word+" ";
if(ctx.measureText(t).width>w){ctx.fillText(line,x,y);line=word+" ";y+=20}else line=t}ctx.fillText(line,x,y)}"""
LINES = """const lines=(c,s,w)=>{const o=[];let l="";for(const a of s.split(" ")){
if(c.measureText(l+a).width>w){o.push(l);l=""}l+=a+" "}return o.concat(l)};
function draw(c){lines(c,story[n],300).forEach((l,i)=>c.fillText(l,10,i*20))}"""
# as in the code of Phaser, which many games have in their own file
PHASER_CODE = """updateText:function(){if(s.align==='justify'){var e=c.measureText(' ').width,a=t.split(' ')}
c.fillText(t,0,0)},
runWordWrap:function(t){return this.basicWordWrap(t,c,w)},basicWordWrap:function(t,c,w){var r=t.split(' ');
return c.measureText(r[0]).width},bitmapText:function(x,y,f,t,s){return this.add(new BitmapText(this.scene,x,y,f,t,s))},
draw:function(){c.fillText(this.text,0,0);this.scene.add.bitmapText(0,0,f,t)};"""


def gdevelop(text, sprite=False):
    """The data.js of a GDevelop game with three long sentences; the size of a text, or of a picture, was changed."""
    return b"gdjs.projectData = %s;\ngdjs.runtimeGameOptions = {};" % dump({"layouts": [{
        "name": "Village", "objects": [{"name": "Talk%d" % i, "type": "TextObject::Text", "content": {"text": t}}
                                       for i, t in enumerate(LONG)] + [{"name": "Hero", "type": "Sprite"}],
        "instances": [{"name": "Talk1", "customSize": text, "width": 200}, {"name": "Hero", "customSize": sprite}]}]})


LIBRARY = """var Phaser={Game:function(){}};
console.warn("The texture could not be found in the cache of the game, sorry.");
console.warn("ParticleEmitterManager was removed in Phaser 3.60. See documentation for details");"""


def test_drawn(base):
    print("== Sentences drawn one line at a time")
    cases = {
        "long sentences in the code of a Phaser game": ({"game.js": (SCENE % json.dumps(LONG)).encode()}, True),
        "long sentences that the game never wraps": (
            {"game.js": ("function f(){this.add.text(9,9,%s);this.add.text(9,30,%s);this.add.text(9,50,%s)}" % tuple(
                json.dumps(t.replace("\n", " ")) for t in LONG)).encode()}, False),
        "a page with a label drawn by PixiJS": (
            {"game.js": ("n=new PIXI.Text('60',{fontSize:12});e.jsx('p',{children:[%s]})" % ",".join(
                json.dumps(t.replace("\n", " ")) for t in LONG)).encode()}, False),
        "only short texts": ({"game.js": (SCENE % '["Start game", "Options menu", "Quit"]').encode()}, False),
        "long sentences in a data file, which is translated itself": (
            {"game.js": (SCENE % '["Start game"]').encode(),
             "data.json": dump({"lines": [{"text": "%s (%d)" % (LONG[i % 2], i)} for i in range(12)]})}, False),
        "a game on canvas that divides its sentences": (
            {"game.js": ("%s;const story=%s" % (WRAP, json.dumps(LONG))).encode()}, True),
        "a game on canvas with a function for the lines": (
            {"game.js": ("%s;const story=%s" % (LINES, json.dumps(LONG))).encode()}, True),
        "long sentences beside the functions of Phaser": (
            {"game.js": ("%s;const story=%s" % (PHASER_CODE, json.dumps(LONG))).encode()}, False),
        "long sentences in the page, and a label divided on canvas": (
            {"game.js": ("%s;e.jsx('div',{children:[%s]})" % (WRAP, ",".join(
                "e.jsx('p',{children:%s})" % json.dumps(t) for t in LONG))).encode()}, False),
        "GDevelop, a text that goes on a new line": ({"data.js": gdevelop(True), "game.js": b"start()"}, True),
        "GDevelop, an event that says it": (
            {"data.js": gdevelop(False), "game.js": b"gdjs.VillageCode.GDTalk1Objects1[i].setWrapping(true);"}, True),
        "GDevelop, only a picture was resized": (
            {"data.js": gdevelop(False, True),
             "game.js": b"gdjs.Text=class{init(e){e.customSize?this.setWrapping(true):0}}"}, False),
        "long sentences in the page": ({"game.js": ("const T=%s;document.body.textContent=T[0]"
                                                    % json.dumps(LONG)).encode()}, False)}
    for n, (name, (files, expected)) in enumerate(cases.items()):
        game = os.path.join(base, "drawn-%d" % n, "Game")
        write(game, {**RUNTIME, "index.html": page("lib/phaser.min.js", "data.js", "game.js"),
                     "lib/phaser.min.js": LIBRARY.encode(), **files})
        outcome, path, log = translate(game)
        said = loaded(path).get("texts_left_in") == "drawn" and automatic.LEFT_IN_DRAWN in log
        check("%s: %s" % (name, "said" if expected else "nothing to say"),
              said == expected and outcome.code == ("PARTIAL" if expected else "OK"))
    check("every note has its sentence", all(automatic._left_in_note(k) == v for k, v in automatic.LEFT_IN.items()) and
          "package.nw" in automatic._left_in_note("package.nw"))


def test_pictures(base):
    print("== Texts drawn with pictures of the letters, and games without texts")
    start = time.time()
    adapter_webui._wraps_on_canvas("".join("function w%d(t){return t.split(' ').map(x=>c.measureText(x).width)}" % i
                                           for i in range(4000)) + "c.fillText(a)")
    check("thousands of functions that measure a text: looked at in a short time", time.time() - start < 10)
    drawn = ["Start a new game", "The bridge is broken.", "You found a silver key."]
    scene = "class S extends Phaser.Scene{create(){%s}};" + PHASER_CODE
    pictures = "".join("this.add.bitmapText(9,9,'Desert Font',%s,16);" % json.dumps(t) for t in drawn)
    others = "this.add.text(9,9,'Options and sounds');"
    title = automatic._reason_no_text({"main_engine": "Web"}, "")
    for n, (name, code, expected) in enumerate([
            ("some of the texts: said, and not translated for nothing", pictures + others,
             ("PARTIAL", automatic.LEFT_IN_LETTERS)),
            ("all the texts: it can't be translated", pictures, ("NOT_SUPPORTED", automatic.REASON_LETTERS)),
            ("PixiJS, and Phaser in the other ways", "a=new PIXI.BitmapText('Dark Mountain',s);"
             "b=new Phaser.GameObjects.BitmapText(this,1,2,'Desert Font','Blue Sky');"
             "this.make.bitmapText({text:'Gold: '+n,font:'f'});" + others,
             ("PARTIAL", automatic.LEFT_IN_LETTERS)),
            ("many, but the other texts are more than a few", "".join(
                "this.add.bitmapText(9,9,'f','The sign of the %s road');" % w for w in itertools.islice(
                    map("".join, itertools.product("abcdefgh", repeat=2)), 60)) + others + "".join(
                "this.add.text(9,9,%s);" % json.dumps("The road goes to the %s." % p) for p in PLACES[:6]),
             ("PARTIAL", automatic.LEFT_IN_LETTERS)),
            ("only one of them: nothing to say", "this.add.bitmapText(1,2,'f','Blue Sky');" + others, ("OK", "")),
            ("Phaser's own functions: nothing to say", others, ("OK", "")),
            ("no text but the title: said", "start()", ("NOT_SUPPORTED", title))]):
        game = os.path.join(base, "pictures-%d" % n, "Game")
        write(game, {**RUNTIME, "index.html": page("game.js"), "game.js": (scene % code).encode()})
        before = fingerprints(game)
        outcome, _, _ = translate(game)
        found = dictionary(game) if outcome.written else {}
        check("pictures of the letters: %s" % name, (outcome.code, outcome.reason) == expected and
              not {*drawn, "Dark Mountain", "Blue Sky" if expected[0] != "OK" else "", "Desert Font"} & set(found) and
              (outcome.code == "NOT_SUPPORTED" or "Options and sounds" in found) and
              (outcome.code != "NOT_SUPPORTED" or fingerprints(game) == before))
    game = os.path.join(base, "pictures-update", "Game")
    write(game, {**RUNTIME, "index.html": page("game.js"), "game.js": others.encode()})
    before = fingerprints(game)
    translate(game)
    write(game, {"game.js": b"start()"})
    outcome, _, _ = translate(game)
    write(game, {"game.js": others.encode()})
    check("a translated game that no longer has texts: it can go back to the original",
          outcome.code == "NOT_SUPPORTED" and "restore" in outcome.actions and restored(game, before))


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    for test in (test_commands, test_names, test_names_outside, test_ink, test_construct, test_line_ends, test_large,
                 test_drawn, test_pictures):
        test(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
