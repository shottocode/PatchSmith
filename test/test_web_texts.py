"""The texts a web game puts together while playing: reading them from its code, and recognizing them in the page.
Everything is fake and written here; with node.js, if present, also the real script of the page.

Usage: python -I test/test_web_texts.py <test_folder_that_does_not_exist>
"""
import json
import os
import random
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from patchsmith import adapter_webui, auto as automatic, project, web_texts  # noqa: E402
import test_web_archive as packed  # noqa: E402
from test_web_archive import fingerprints, restored, translate, write  # noqa: E402
from test_web_stories import RUNTIME, dictionary, page  # noqa: E402

check, OUTCOMES = packed.check, packed.OUTCOMES

# --- 1. reading the code ----------------------------------------------------------------------------------------------

# what is checked: [(code, texts to translate)]
CODE = {
    "values joined with +": [
        ('el.textContent = "Coins: " + coins;', ["Coins: {0}"]),
        ('say("You need " + (price - coins) + " more coins");', ["You need {0} more coins"]),
        ('"Time: " + Math.floor(t / 60) + " min"', ["Time: {0} min"]),
        ('n + " visitors/min"', ["{0} visitors/min"]),
        ('"The cave " + "is dark"', ["The cave is dark"]),
        ('a = b\n"The cave is dark"\nc = "It is cold"', ["The cave is dark", "It is cold"])],
    "a text whose pieces are its lines: also each of them, as a game on canvas draws them": [
        ('"Arrows to move\\n" + "Space to jump"', ["Arrows to move Space to jump", "Arrows to move", "Space to jump"]),
        ('"Score: " + s + "\\nBest: " + b', ["Score: {0} Best: {1}", "Score: {0}", "Best: {0}"]),
        ('"Arrows to move\\nSpace to jump"', ["Arrows to move Space to jump"])],
    "messages for the player, also from a function named after errors": [
        ('showError("Not enough gold here"); throw new GameError("Not this one")', ["Not enough gold here"])],
    "values inside `...`": [
        ("log(`You bought the ${item} for ${price}.`);", ["You bought the {0} for {1}."]),
        ("`Wave ${fmt(`w${n}`, {a: '}'})} begins`", ["Wave {0} begins"]),
        ("`Nested ${ok ? `very ${good ? 'good' : 'bad'} day` : 'night'} here`",
         ["Nested very good day here", "Nested very bad day here", "Nested night here"])],
    "places for the values": [
        ('t("{0} hits left", hits)', ["{0} hits left"]),
        ('t("Hello {name}, you have %s coins")', ["Hello {0}, you have {1} coins"]),
        ('t("%d%% complete today")', ["{0}% complete today"]),
        ('t("Level {{ level }} of the tower")', ["Level {0} of the tower"]),
        ('t("You gain 50% dodge and 20% speed")', ["You gain 50% dodge and 20% speed"])],
    "words chosen on the spot": [
        ('"You are " + (rich ? "rich" : "poor") + "!"', ["You are rich!", "You are poor!"]),
        ('`${n} coin${n > 1 ? "s" : ""} left`', ["{0} coins left", "{0} coin left"]),
        ('el.textContent = on ? "STOP" : "GO";', ["STOP", "GO"]),
        ('f("a" in b ? "Hello there" : c)', ["Hello there"]),
        ('(name ?? "No one") + " wins the match"', ["No one", "{0} wins the match"])],
    "pieces of HTML": [
        ('box.innerHTML = "<h2>Rules</h2><p>Draw a card</p>";', ["Rules", "Draw a card"]),
        ("html`<p title='Buy it'>You have <b>${n}</b> coins &amp; more</p>`", ["You have", "coins & more", "Buy it"]),
        ('x.innerHTML += "<li>" + name + " sleeps</li>"', ["{0} sleeps"]),
        ('"</b> is hungry<br>"', ["is hungry"]),
        ('"<style>.a { color: red }</style><script>var b = \'Not this one\'</script><i>quit</i>"', ["quit"])],
    "what is not for the player": [
        ('ctx.font = "bold " + size + "px Arial"', []),
        ('console.log("The value is " + x); throw new Error("Bad thing " + x)', []),
        ('throw new SaveError("Bad thing here"); showError("You cannot open it.")', ["You cannot open it."]),
        ('"img/" + name + ".png"; "item_" + n; n + "Hidden"; "box|" + a + "|" + b', []),
        ('"rotate(" + a + "deg)"; w + "px solid red"; "/api/save?id=" + id', []),
        ('el.className = "card " + kind; {className: "big " + x}', []),
        ('["uniform float amount;", "if (a > b) {", "vec4 c = texture(s, uv);", "return value + a * b"]', [])],
    "the texts without values stay as they were": [
        ('{label: "play", id: "play"}', ["play"]),
        ('"SMASH!"; "Game over"; "gameOver"; "game-over"', ["SMASH!", "Game over"]),
        ('/"Not this one"/.test(a); // "Nor this"\n/* "Nor that" */ "But this"', ["But this"])],
}


def test_reading(base):
    for name, cases in CODE.items():
        for code, expected in cases:
            found = list(dict.fromkeys(t for t, _ in web_texts.in_code(code)))
            if sorted(found) != sorted(expected):
                print("   %s\n      read: %s" % (code, found))
        check("code: %s" % name, all(
            sorted({t for t, _ in web_texts.in_code(code)}) == sorted(set(expected)) for code, expected in cases))
    texts, code = web_texts.in_page(
        "<title>The Cave</title><!-- <p>Old text</p> --><p>You have <b>5</b> coins</p><img alt='A lamp'>"
        "<script>el.textContent = 'Coins: ' + n</script><script type='application/json'>{\"a\": \"Some data\"}</script>"
        "<script type='text/template'><p>Level <%= level %> done</p></script>")
    check("page: its texts, attributes, models and the code written in it",
          set(texts) == {"The Cave", "You have", "coins", "A lamp", "Level {0} done"}
          and [t for t, _ in web_texts.in_code(code)] == ["Coins: {0}"])
    texts, code = web_texts.in_page("<script>\n<!--\na = '<!--'; say('It is cold')\n//-->\n</script><p>The Cave</p>"
                                    "<script>b = '<!--'</script><p>A lamp</p><!-- <script>say('Old text')</script> -->")
    check("page: a comment inside a script, and a script inside a comment",
          texts == ["The Cave", "A lamp"] and [t for t, _ in web_texts.in_code(code)] == ["It is cold"])

    pieces = ["'a b'", '"c"', "`x${y+'q'}z`", "${", "/", "/re/g", "(", ")", "[", "]", "{", "}", "?", ":", "+", "=", "x",
              "return", ",", ";", "\n", "//c\n", ".", "`", "\\", "'", "<b>", "||"]
    chance, start = random.Random(7), time.time()
    for _ in range(3000):
        list(web_texts.in_code("".join(chance.choice(pieces) for _ in range(chance.randint(1, 40)))))
    check("code cut or wrong: read without errors", True)
    for hostile in ("(" * 20000, "`${" * 300, "a ? 'b c' : " * 3000, "'a b' + (c ? 'd' : 'e') + " * 2000,
                    "'<b " * 5000, '"' + "<a" * 20000 + '"', '"' + "{" * 20000 + '"', '"' + "a " * 20000 + ';"',
                    '"Some text"+a+' * 100000 + "b", '"<b>' + "<% " * 30000 + '"'):
        list(web_texts.in_code(hostile))
    web_texts.in_page("<!-- " * 100000)
    check("hostile code: read in a short time (%.1f s)" % (time.time() - start), time.time() - start < 30)


# --- 2. recognizing them in the page ----------------------------------------------------------------------------------

DICTIONARY = {
    "Coins: {0}": "Monete: {0}", "You bought the {0} for {1}.": "Per {1} hai preso {0}.",
    "{0} hits left": "Restano {0} colpi", "Iron Sword": "Spada", "{0} of {1}": "{0} di {1}",
    "Welcome, {0}!": "Ciao, {0}!", "You have {0} coins": "Hai {0} monete",
    "\u00b7 \u221225% cash": "\u00b7 \u221225% soldi",
    "Level": "Livello", "Golden": "Dorata", "You win!": "Hai vinto!", "Press a key.": "Premi un tasto.",
    ". At {0}%, they stay away": ". Al {0}% restano lontani", "$& {0} cash now": "$& {0} soldi ora",
    "Same {0}": "Same {0}", "Lost {0} value": "Valore perso", "\u91d1": "Oro", "\u5263": "Spada",
    "\u52dd\u3061": "Vittoria"}
# what is checked: [(text of the game, what is on the screen)]
SCREEN = {
    "a text with its values": [
        ("Coins: 12", "Monete: 12"), ("Coins: 1.5K", "Monete: 1.5K"), (" 3/10 hits left ", " Restano 3/10 colpi "),
        ("$& 3 cash now", "$& 3 soldi ora")],
    "values in another order, translated if they are texts of the game": [
        ("You bought the Iron Sword for 30.", "Per 30 hai preso Spada."),
        ("You bought the old lamp for 30.", "Per 30 hai preso old lamp.")],
    "few words: only numbers and names are values": [
        ("2 of 5", "2 di 5"), ("Lots of love", "Lots of love"), ("Welcome, Ann!", "Ciao, Ann!"),
        ("Welcome, to the jungle!", "Welcome, to the jungle!"),
        ("You have " + "very " * 20 + "many coins", "You have " + "very " * 20 + "many coins")],
    "a number beside a text": [("Level 5", "Livello 5"), ("Golden x3", "Dorata x3"), ("12 Golden", "12 Dorata")],
    "signs around a text": [
        ("\u26a1 Iron Sword", "\u26a1 Spada"), ("\U0001f576\ufe0f Level 85%", "\U0001f576\ufe0f Livello 85%"),
        ("(Golden)", "(Dorata)"), ("\U0001f600 You have 5 coins!", "\U0001f600 Hai 5 monete!")],
    "more texts on a line, if they are all known": [
        ("Iron Sword: Golden", "Spada: Dorata"), ("Iron Sword, 6/6", "Spada, 6/6"), ("Fire, Golden", "Fire, Golden"),
        ("You win! Press a key.", "Hai vinto! Premi un tasto."), ("Ann: You win!", "Ann: Hai vinto!"),
        ("Level 85% \u00b7 \u221225% cash", "Livello 85% \u00b7 \u221225% soldi"),
        ("You have 3 coins. At 60%, they stay away", "Hai 3 monete. Al 60% restano lontani")],
    "Japanese and Chinese": [
        ("\u91d1\uff1a12", "Oro\uff1a12"), ("\u91d1\u3001\u5263", "Oro\u3001Spada"),
        ("\u52dd\u3061\uff01\u91d1", "Vittoria\uff01Oro")],
    "the parts of a text, drawn alone: they may be a line of another one": [(t, t) for t in ("You have ", " coins")],
    "a translation without its value is not used": [("Lost 5 value", "Lost 5 value")],
    "signs only, or nothing": [(t, t) for t in (": ", ", , x", "...", "", " ", ": Nothing here", "1, 2, 3")],
}
PAGE = r"""
var fs = require("fs"), vm = require("vm"), data = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
function Canvas() {}
Canvas.prototype.fillText = function (t) { this.drawn = t; };
var document = { readyState: "loading", addEventListener: function () {}, documentElement: null };
var w = { CanvasRenderingContext2D: Canvas, document: document, NodeFilter: {}, setInterval: function () {},
          MutationObserver: function () { this.observe = function () {}; } };
w.window = w;
vm.runInNewContext(data.script, w);
var c = new Canvas(), start = Date.now();
var drawn = data.texts.map(function (t) { c.fillText(t); return c.drawn; });
console.log(JSON.stringify({ drawn: drawn, time: Date.now() - start }));
"""


# a page whose element changes while the game runs: [[how, text], ...] -> what is in it at the end of each change
LIVE = r"""
var fs = require("fs"), vm = require("vm"), data = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
var changes = [], notify, text = {
  get nodeValue() { return this.v; },
  set nodeValue(v) { this.v = v; changes.push({ type: "characterData", target: this }); } };
function node(v) { return Object.assign(Object.create(text, {}), { nodeType: 3, v: v, isConnected: true }); }
var p = { nodeType: 1, nodeName: "P", childNodes: [], getAttribute: function () { return null; } };
var button = { nodeType: 1, nodeName: "INPUT", type: "button", getAttribute: p.getAttribute, childNodes: [], v: "",
               get value() { return this.v; },
               set value(v) { this.v = v; changes.push({ type: "attributes", target: this }); } };
function put(list) {
  changes.push({ type: "childList", addedNodes: list, removedNodes: p.childNodes });
  list.forEach(function (n, i) { n.parentNode = p; n.previousSibling = list[i - 1]; n.nextSibling = list[i + 1]; });
  p.childNodes = list;
}
function inside() { return p.childNodes.map(function (n) { return n.v; }).join("|"); }
function settle() { for (var i = 0; changes.length && i < 50; i++) notify(changes.splice(0)); return i < 50; }
var w = { document: { readyState: "loading", addEventListener: function () {} }, NodeFilter: {},
          MutationObserver: function (f) { notify = f; this.observe = function () {}; } };
w.window = w;
Object.assign(w.document, { createTreeWalker: function () { return { nextNode: function () { return null; } }; } });
vm.runInNewContext(data.script, w);
console.log(JSON.stringify({ drawn: data.texts.map(function (step) {
  var how = step[0], text = step[1];
  if (how === "typed") { // one letter at a time, each after what is in the page: textContent += letter
    put([]); settle();
    text.split("").forEach(function (c) { put([node(inside() + c)]); settle(); });
  } else if (how === "button") { button.value = text; return settle() ? button.v : "endless"; }
  else if (how === "again") { put(p.childNodes.map(function (n) { return node(n.v); }).concat(node(text))); }
  else put(text.split("|").map(node));
  return settle() ? inside() : "endless";
}) }));
"""


def on_screen(base, name, script, texts, page=PAGE):
    path = os.path.join(base, name + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"script": script, "texts": texts}, f)
    r = subprocess.run(["node", "-e", page, path], capture_output=True, timeout=100)
    if r.returncode:
        print("   node:", r.stderr.decode("utf-8", "replace")[-600:])
    return json.loads(r.stdout.decode("utf-8"))


def test_screen(base):
    rules, pieces = web_texts.rules({k: v for k, v in DICTIONARY.items() if web_texts.has_values(k)})
    check("rules: the most precise first, and only if the translation has every value",
          [r[0][0] for r in rules[:2]] == [". At ", "You bought the "] and rules[1][1] == "Per {1} hai preso {0}."
          and "Lost " not in [r[0][0] for r in rules] and pieces["You have"] == "Hai"
          and "You bought the" not in pieces)
    script = adapter_webui.generate_script(DICTIONARY)
    check("script: nothing that the browser of the older RPG Maker games does not know",
          "\\p{" not in script.replace("(no \\p{L} here", "") and "=>" not in script and "__/[]" not in script)
    if not shutil.which("node"):
        print("(node.js not found: the script of the page is checked only in the code)")
        return
    for name, cases in SCREEN.items():
        drawn = on_screen(base, "screen", script, [t for t, _ in cases])["drawn"]
        for (text, expected), seen in zip(cases, drawn):
            if seen != expected:
                print("   %r -> %r instead of %r" % (text, seen, expected))
        check("screen: %s" % name, drawn == [expected for _, expected in cases])
    chance = random.Random(3)
    many = {"Rule number %d: {0} of {1} things" % i: "Regola %d: {0} di {1} cose" % i for i in range(1500)}
    words = list(DICTIONARY) + ["1", "2", "foo bar", "6/6", ""]
    texts = ["".join(chance.choice(words) + chance.choice([", ", ": ", ". ", " (", ")", "/", " - "])
                     for _ in range(chance.randint(1, 12))) for _ in range(1500)]
    texts += ["1, " * 300 + "foo", "((" * 300, "a. " * 300, ", " * 300] + ["Score %d" % i for i in range(5000)]
    outcome = on_screen(base, "many", adapter_webui.generate_script({**DICTIONARY, **many}), texts)
    check("screen: thousands of new texts take a short time (%d ms)" % outcome["time"], outcome["time"] < 20000)


def test_live(base):
    """The page that changes while the game runs, and the script that reads its own translations."""
    words = {"You have a long way to go.": "La strada \u00e8 lunga.", "You have {0} coins": "Hai {0} monete",
             "Stage {0}": "Stage Livello {0}", "Come": "Vieni", "Golden": "Dorata", "Old key": "Chiave"}
    found = web_texts.inside_translations(words, [
        ("How?", "Come?"), ("Hi, friend", "Golden, amico"), ("Take: Old key!", "Prendi: Old key!")])
    check("words that are also in the translations of the files: those that the script would find there, and not the "
          "names that are the same in both", found == {"Come"})
    if not shutil.which("node"):
        return
    script = adapter_webui.generate_script(words, only_whole=found)
    check("... they are translated only as they are", on_screen(base, "whole", script, [
        "Come", "Come?", "Ann: Come?", "Come 5", "Golden?"])["drawn"] == [
        "Vieni", "Come?", "Ann: Come?", "Come 5", "Dorata?"])
    for name, steps in {
        "a text written one letter at a time after what is in the page": [
            (("typed", "You have a long way to go."), "La strada \u00e8 lunga."),
            (("typed", "You have 12 coins"), "Hai 12 monete"), (("typed", "You have a dog"), "You have a dog")],
        "the parts of a text whose value is in a tag": [
            (("put", "You have |5| coins"), "Hai |5| monete"), (("put", "You have "), "You have ")],
        "a text that begins like the translation of the one before is another text": [
            (("put", "Golden"), "Dorata"), (("put", "Dorata is my name today"), "Dorata is my name today")],
        "what the game reads in the page and writes again is not translated twice": [
            (("put", "Stage 1"), "Stage Livello 1"), (("again", "Stage 2"), "Stage Livello 1|Stage Livello 2"),
            (("button", "Stage 3"), "Stage Livello 3"), (("put", "x|Stage Livello 1"), "x|Stage Livello 1")],
    }.items():
        seen = on_screen(base, "live", script, [s for s, _ in steps], LIVE)["drawn"]
        if seen != [e for _, e in steps]:
            print("   ", seen)
        check("live: %s" % name, seen == [e for _, e in steps])


# --- 3. a whole game --------------------------------------------------------------------------------------------------

GAME = """
const t = (s, ...v) => s.replace(/\\{(\\d)\\}/g, (_, i) => v[i]);
title.textContent = "Coins: " + coins;
log(`You bought the ${item} for ${price} coins.`);
hint.textContent = t("{0} hits left before the wall falls", hits);
box.innerHTML = "<h2>Rules of the game</h2><p class='a'>Draw a card</p>";
say("Welcome to the old cave, traveler");
score.textContent = "Score: " + (parseInt(score.textContent.replace("Score: ", "")) + 10);
button.textContent = button.textContent === "Pause" ? "Resume" : "Pause";
say("Pause the game"); say("Score: 0");
"""


def test_game(base):
    game = os.path.join(base, "whole", "Game")
    write(game, {**RUNTIME, "index.html": page("game.js"), "game.js": GAME.encode()})
    before = fingerprints(game)
    outcome, _, _ = translate(game)
    found = dictionary(game)
    check("game: texts with values and those written as HTML are in the dictionary", outcome.code == "OK" and {
        "Coins: {0}", "You bought the {0} for {1} coins.", "{0} hits left before the wall falls", "Rules of the game",
        "Draw a card", "Welcome to the old cave, traveler"} <= set(found))
    check("game: the pieces between the values are not texts of their own",
          not {"You bought the", "coins.", "Coins:"} & set(found))
    check("game: what its code reads in the page stays as it is, or it would not find it",
          not {"Score: {0}", "Score:", "Score: 0", "Pause"} & set(found) and {"Resume", "Pause the game"} <= set(found))
    if shutil.which("node"):
        with open(os.path.join(game, adapter_webui.SCRIPT_NAME), encoding="utf-8") as f:
            drawn = on_screen(base, "game", f.read(), ["Coins: 7", "You bought the lamp for 3 coins.", "Draw a card"])
        check("game: they are translated on the screen", drawn["drawn"] == [
            "[it] Coins: 7", "[it] You bought the lamp for 3 coins.", "[it] Draw a card"])
    script = packed.read(game, adapter_webui.SCRIPT_NAME)
    translate(game)
    check("game: translated again, the same script", packed.read(game, adapter_webui.SCRIPT_NAME) == script)
    check("game: Restore originals", restored(game, before))


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    for test in (test_reading, test_screen, test_live, test_game):
        test(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
