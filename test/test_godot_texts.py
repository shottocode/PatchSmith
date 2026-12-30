"""Godot 4 games without translation tables: their texts are in the scripts and in the scenes (godot_texts).

Usage: python -I test/test_godot_texts.py <test_folder_that_does_not_exist>
- scripts in text form (4.0-4.2) and compiled (formats 100 of 4.3 and 101 of 4.5): the same texts from both, without
  names of files, nodes, animations and without the messages for the developers;
- texts composed while playing (%s, {name}, "+"): one template each, also with BBCode;
- binary scenes and resources: every type of value is read, the texts are found and the names are not;
- what goes next to the executable: whole texts, expressions that recognize the composed ones, the texts of the
  translation with their codes in the right place, and the ones that lost a code left out;
- flow: Analyze and translate with the fake translator -> files next to the executable, the package not modified;
  the texts seen while playing translated by the check and by the next "Analyze and translate"; Reapply; Restore
  originals with the folder identical;
- the check after playing: files removed, game updated;
- the script for the game: only what every Godot 4 has.
"""
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_godot as godot  # noqa: E402  (packages written like the engine does)
from patchsmith import adapter_godot, auto as automatic, checks, godot_texts, project  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


SCRIPT = r'''extends Control
# "A comment is not a text"
signal clicked
@export_group("Group of the editor")
const NAMES = ["Mud Pit", 'Echo Cave']
var data := {"name": "Old Lamp", "sprite": "res://lamp.png", "kind": "lamp_small"}
@onready var label = $"Box/Title Label"

func _ready() -> void:
	label.text = "Start game"
	label.text = "[center]Pay %s to dig at %s?[/center]" % [
		colored("100 G"), NAMES[0]]
	label.text = "Gold: " + str(gold) + " coins"
	label.text = "Speed +%d%%" % 15
	label.text = "Hello {who}, welcome!".format({"who": player})
	label.text = "Two\nlines and a \"quote\""
	label.text = "Yes" if ok else "Not now"
	label.text = tr("Options menu")
	print("Message for the developers ", describe("another one"))
	push_error("This should never happen")
	$Anim.play("Walk")
	if label.text == "Museum": data["Shown Name"] = 3
	var path = "user://Save Game.dat"
	add_to_group("Enemies"); get_node("Main Menu/Button")
	var long = """Three
quotes"""
	return "%s of %s" % [a, b]
'''
EXPECTED = {"Mud Pit", "Echo Cave", "Old Lamp", "Start game", "Pay {0} to dig at {1}?", "Gold: {0} coins",
            "Speed +{0}%", "Hello {0}, welcome!",
            'Two\nlines and a "quote"', "Yes", "Not now", "Options menu", "Museum",
            "Three\nquotes", "{0} of {1}"}
# numbers of the tokens (gdscript_tokenizer.h of 4.3) for the signs and words of the script above
TOKENS = {"@": 1, "==": 8, "+": 22, "%": 27, "=": 28, "if": 40, "else": 42, "for": 43, "in": 61, "[": 73, "]": 74, "{": 75, "}": 76, "(": 77,
          ")": 78, ",": 79, ";": 80, ".": 81, ":": 83, "$": 84, "->": 85, "\n": 87}


def compiled(source, version=100):
    """A .gdc like the ones of 4.3 (format 100) or 4.5 (101), not compressed, from the tokens of the source."""
    words, constants, tokens = [], [], b""

    def index(items, x):
        if x not in items:
            items.append(x)
        return items.index(x)

    for kind, value in godot_texts.tokens_of_source(source):
        if kind == "name" and value[0] in "$%":  # a node: the sign, then its path
            tokens += struct.pack("<BI", TOKENS["$"] + (version > 100), 1)
            kind, value = "text" if '"' in value else "id", value[1:].strip('"')
        if kind == "text":
            number = 3 | index(constants, value) << 8
        elif kind == "id" and value not in ("for", "in"):
            number = (1 if value[0] == "@" else 2) | index(words, value) << 8
        else:
            number = 87 if kind == "line" else TOKENS.get(value, 82)
            number += version > 100 and number > 82
        # (4 bytes with the highest bit of the first one on, and the line; or 1 byte and the line)
        tokens += struct.pack("<II", number | 0x80, 1) if number > 0x7F else struct.pack("<BI", number, 1)
    count = len(godot_texts.tokens_of_source(source)) + source.count("$")
    body = struct.pack("<3I", len(words), len(constants), 1) + (struct.pack("<I", 0) if version == 100 else b"")
    body += struct.pack("<I", count)
    for w in words:
        body += struct.pack("<I", len(w)) + bytes(b ^ 0xB6 for b in w.encode("utf-32-le"))
    for c in constants:
        raw = c.encode()
        body += struct.pack("<II", 4, len(raw)) + raw + b"\0" * (-len(raw) % 4)
    return b"GDSC" + struct.pack("<2I", version, 0) + body + struct.pack("<4I", 0, 1, 0, 1) + tokens


class Raw(bytes):
    """A value already written."""


class Strings(list):
    """A PackedStringArray."""


_plain_variant = godot._variant


def _variant(v):
    if isinstance(v, Raw):
        return bytes(v)
    if isinstance(v, Strings):
        return struct.pack("<II", 34, len(v)) + b"".join(godot._s(x) for x in v)
    return _plain_variant(v)


def scene(nodes):
    """A compiled scene (.scn): nodes [{property: value}]."""
    names, values, numbers = Strings(), [], []
    for properties in nodes:
        numbers += [-1, -1, 0, 0, -1, len(properties)]
        for name, value in properties.items():
            if name not in names:
                names.append(name)
            values.append(value)
            numbers += [names.index(name), len(values) - 1]
        numbers.append(0)  # groups
    return godot.resource("PackedScene", {"_bundled": {
        "names": names, "variants": tuple(values), "node_count": len(nodes), "nodes": numbers, "version": 3}})


godot._variant = _variant  # (used by godot.resource)


def f32(kind, count):
    return Raw(struct.pack("<I%df" % count, kind, *([1.5] * count)))


SCENE = scene([
    {"text": "Options", "theme_override_font_sizes/font_size": 20, "modulate": f32(20, 4), "position": f32(10, 2)},
    {"text": "new", "tooltip_text": "Opens the museum", "animation": "Idle Pose", "metadata/note": "Editor note"},
    {"dialogues": ("It looks strange...", "It's glowing!"), "xform": f32(18, 6), "big": Raw(struct.pack("<Iq", 40, 5)),
     "path": Raw(struct.pack("<IHHI", 22, 1, 0x8000, 0)), "file": Raw(struct.pack("<II", 24, 0)),
     "box": f32(16, 9), "colors": Raw(struct.pack("<II4f", 36, 1, 1, 1, 1, 1)), "real": f32(4, 1),
     "none": Raw(b"\1\0\0\0"), "vectors": Raw(struct.pack("<II4f", 37, 2, 1, 1, 1, 1)),
     "bytes": b"abc", "name_of": godot.Name("Some Name")},
    {"info": {"title": "Old Lamp", "id": "Lamp Number One"}, "text": "[center]Fee: 5 G[/center]"}])


def sources(texts, seen=()):
    return set(godot_texts.templates(texts, seen))


def check_scripts():
    shown = {t for t in godot_texts.script_texts(godot_texts.tokens_of_source(SCRIPT)) if godot_texts.shown(t)}
    found = sources(shown)
    check("script in text form: its texts, and only those (missing %s, too many %s)" % (
        sorted(EXPECTED - found), sorted(found - EXPECTED)), found == EXPECTED)
    for version in (100, 101):
        data = compiled(SCRIPT, version)
        texts = {t for t in godot_texts.script_texts(godot_texts.tokens_of_binary(data)) if godot_texts.shown(t)}
        found = sources(texts)
        check("compiled script, format %d: the same texts (missing %s, too many %s)" % (
            version, sorted(EXPECTED - found), sorted(found - EXPECTED)), found == EXPECTED)
        check("compiled script, format %d, cut: the reason" % version,
              "damaged" in (godot.error(godot_texts.tokens_of_binary, data[:-7]) or ""))
    crlf = {t for t in godot_texts.script_texts(godot_texts.tokens_of_source(SCRIPT.replace("\n", "\r\n")))
            if godot_texts.shown(t)}
    check("script with Windows line endings: the same number of texts", len(crlf) == len(shown))
    code = ["res://Scenes/Main Menu.tscn", "user://save", "lamp_small", "walk", "Walk2", "#e97050", "icon.png",
            "%d", "%s_%d", "level%d", "", "  ", "shader_type canvas_item;\nvoid fragment() {}"]
    check("not texts: %s" % [t for t in code if godot_texts.shown(t)], not any(map(godot_texts.shown, code)))
    texts = ["Run!!!", "MAXED", "Lv. %d", "%s levels", "[img]res://icon.png[/img] Cost: %s", "\u958b\u59cb", "Relics:"]
    check("texts: %s" % ascii([t for t in texts if not godot_texts.shown(t)]), all(map(godot_texts.shown, texts)))


# what the script puts on the screen: the values of these variables, written in the scenes, are texts
SHOWING = r'''extends HBoxContainer
@export var _option_name: String = ""
@export var option_id: String = ""
@export var choices: Array[String] = []
var heading: String = big_heading
func _ready():
	option_label.text = _option_name
	for choice in choices:
		popup.add_item(choice)
	other.text = "%s!" % heading
	hint.text = first if is_new else item.second
	sound.play(noise)
	kind = "%s" % secret
	counter.text = str(data["Some Key"])
	count(name_of(wanted))
'''


def check_shown_names():
    expected = {"_option_name", "choices", "choice", "heading", "big_heading", "first", "second"}
    for how, tokens in [("text form", godot_texts.tokens_of_source(SHOWING))] + [
            ("compiled, format %d" % v, godot_texts.tokens_of_binary(compiled(SHOWING, v))) for v in (100, 101)]:
        found = godot_texts.shown_names(tokens)
        check("variables whose value the script shows, %s (%s)" % (how, sorted(found)), found == expected)
    data = scene([{"_option_name": "master volume", "option_id": "master_volume", "choices": Strings(["on", "off"]),
                   "noise": "click", "first": "icon_1"}])
    check("the scene's values of those variables are texts, also in lower case",
          godot_texts._file_texts("a.scn", data, expected) == ["master volume", "on", "off"])
    check("without the script, only the one that looks like a text", godot_texts._file_texts("a.scn", data) == [
        "master volume"])
    data = scene([{"item_name": "Iron Sword", "display_name": "Lamp", "bus_name": "Music", "animation_name": "Idle",
                   "node_name": "Main Menu", "resource_name": "Low Pass"}])
    check("names of things are texts, names of the engine's pieces are not",
          godot_texts._file_texts("a.scn", data) == ["Iron Sword", "Lamp"])


def check_scenes():
    found = godot_texts._file_texts("a.scn", SCENE)
    check("compiled scene: texts of the properties, lists and dictionaries, no names (%s)" % found, set(found) == {
        "Options", "new", "Opens the museum", "It looks strange...", "It's glowing!", "Old Lamp",
        "[center]Fee: 5 G[/center]"})


    text = """[gd_scene load_steps=2 format=3 uid="uid://Some Scene"]

[ext_resource type="Script" path="res://Main Menu.gd" id="1"]

[node name="Main Menu" type="Label" parent="."]
theme_override_font_sizes/font_size = 20
text = "Two
lines = \\"three\\""
animation = &"Idle Pose"
popup/item_0/text = "save"
dialogues = Array[String](["It looks strange...", "It's glowing!"])
info = {
"id": "Lamp Number One",
"title": "Old Lamp"
}

[connection signal="Some Signal" from="." to="." method="_on_ready"]
"""
    for name, data in (("a.tscn", text), ("b.tres", text.replace("\n", "\r\n"))):
        found = godot_texts._file_texts(name, data.encode())
        check("scene in text form (%s): the same rules (%s)" % (name, found), found == [
            'Two\nlines = "three"', "save", "It looks strange...", "It's glowing!", "Old Lamp"])


def check_templates():
    def one(text, translated, seen=False):
        t = godot_texts.Template(text, seen=seen)
        new = t.filled(translated)
        return t.source, new, re.compile(t.expression().replace("(?s)", ""), re.S)

    source, new, rule = one("[center]Pay %s to dig at %s?[/center]", "A {1} si scava pagando {0}?")
    m = rule.search("Pay [b]5 G[/b] to dig at Mud Pit?")
    check("composed text: the variable parts, in the order of the translation (%s, %s)" % (source, new),
          source == "Pay {0} to dig at {1}?" and new == "A {1} si scava pagando {0}?"
          and m and m.groups() == ("[b]5 G[/b]", "Mud Pit"))
    source, new, rule = one("Press [b]Start[/b] and wait %d%% more", "Premi {0}Avvia{1} e aspetta il {2}% in pi\u00f9")
    check("BBCode and percent sign put back as they were (%s, %s)" % (source, ascii(new)),
          source == "Press {0}Start{1} and wait {2}% more" and new == "Premi [b]Avvia[/b] e aspetta il {0}% in pi\u00f9"
          and rule.search("Press [b]Start[/b] and wait 15% more").groups() == ("15",))
    source, new, rule = one("Level 0 of 0", "Livello {0} di {1}", seen=True)
    check("text seen while playing: its numbers may change (%s)" % source,
          source == "Level {0} of {1}" and rule.search("Level 3 of 1,000").groups() == ("3", "1,000"))
    found = sorted(godot_texts.templates(["Lv. %d / %d", "Lv. 3 / 10", "%s G/min", "5 G/min", "Lv. 3 of Bob"]))
    check("numbers written in a scene to try it: the template is enough (%s)" % found,
          found == ["Lv. 3 of Bob", "Lv. {0} / {1}", "{0} G/min"])
    found = godot_texts.templates(["Buy %s", "Yes", "[b]Yes[/b]", "OK", "%s: %s", "{0}/{1}"])
    data, lost = godot_texts.dictionary(found, {"Buy {0}": "Compra", "Yes": "S\u00ec", "OK": "OK"})
    check("a translation without its codes stays out, equal texts are known (%s, %s)" % (ascii(data["exact"]), lost),
          lost == ["Buy {0}"] and data["exact"] == {"Yes": "S\u00ec", "OK": "OK"} and not data["templates"]
          and set(found) == {"Buy {0}", "Yes", "OK"})
    same = godot_texts.templates(["%s\nLv. %d"])
    data, lost = godot_texts.dictionary(same, {k: k for k in same})
    check("a template that is the same in the two languages stays: the name inside it can be translated",
          len(same) == 1 and len(data["templates"]) == 1 and not lost)


def check_script():
    script = godot_texts.SCRIPT_GD
    code = "\n".join(line.split("##")[0].split("\t#")[0] for line in script.split("\n"))
    check("script for the game: no typed loop variables (only from 4.2), no lambdas or static variables, tabs only",
          not re.search(r"\bfor \w+\s*:", code) and "static var" not in code and "func(" not in code
          and not re.search(r"^ ", script, re.M) and "@" not in code)
    check("script for the game: brackets closed, the expressions with their backslashes",
          all(code.count(a) == code.count(b) for a, b in ("()", "[]", "{}")) and '"\\\\p{L}{2}|' in script)


def drill(folder, script=SCRIPT):
    files = {"project.binary": godot.settings({"application/config/name": "Drill"}), "main.gd": script.encode(),
             "scenes/main.scn": SCENE, "addons/tool/plugin.gd": b'var a = "Text of an add-on"',
             "data/items.json": json.dumps({"items": [{"name": "Golden Spoon", "icon": "Spoon Icon.png"}],
                                            "sound": ["On", "Off"]}).encode()}
    return godot.write(folder, {"drill.exe": godot.executable(), "drill.pck": godot.package(files, (4, 2, 2))})


def read_json(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return json.load(f)


def check_flow(base):
    folder = drill(os.path.join(base, "Drill"))
    before, lines = godot.fingerprints(folder), []
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    e = outcome["outcome"]
    data = read_json(folder, adapter_godot.DICTIONARY)
    check("Analyze and translate: script and translations next to the executable (%s, %d texts)" % (
        e.code, e.translated_items), completed and e.code == "OK" and "as usual" in e.reason
        and data["languages"] == ["en", "it"] and data["exact"].get("Start game") == "[it] Start game"
        and data["exact"].get("Golden Spoon") and "Text of an add-on" not in data["exact"]
        and any(r[1] == "[it] Pay {0} to dig at {1}?" for r in data["templates"]))
    check("On and Off of an option: a fixed translation, not the one of the lone word",
          data["exact"].get("On") == "S\u00ec" and data["exact"].get("Off") == "No")
    after = godot.fingerprints(folder)
    check("the game's files have not changed", all(after[n] == before[n] for n in before))
    check("check after playing: nothing to say if nothing happened",
          checks._installed(checks._Context(path, automatic._read_profile(path), {}, None, False, None))
          and checks.check(path, log=lines.append, translator="fake", events=[]) == [])

    # texts that the game showed and that were not in its files
    seen = os.path.join(folder, adapter_godot.SEEN)
    with open(seen, "w", encoding="utf-8") as f:
        json.dump(["Wave 0 of 0", "A text from the server", "Start game", "12", 5], f)
    asked = checks.check(path, log=lines.append, translator="fake", events=[], retranslate=False)
    check("check while PatchSmith opens: the new texts are only announced (%s)" % [p.message for p in asked],
          [p.code for p in asked] == ["SENTENCES_TO_RETRANSLATE"] and asked[0].action == "retranslate"
          and "A text from the server" not in read_json(folder, adapter_godot.DICTIONARY)["exact"])
    done = checks.check(path, log=lines.append, translator="fake", events=[])
    data = read_json(folder, adapter_godot.DICTIONARY)
    check("check after playing: the new texts are translated (%s)" % [(p.code, p.state, p.detail) for p in done],
          [(p.code, p.state) for p in done] == [("SENTENCES_TO_REDO", "fixed")]
          and data["exact"].get("A text from the server") == "[it] A text from the server"
          and any(r[1] == "[it] Wave {0} of {1}" for r in data["templates"]))
    check("then there is nothing left to do", checks.check(path, log=lines.append, translator="fake", events=[]) == [])
    automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    os.remove(seen)
    os.remove(os.path.join(folder, adapter_godot.OVERRIDE))
    removed = checks.check(path, apply=False, log=lines.append, translator="fake", events=[])
    check("check after playing: override.cfg removed (%s)" % [p.message for p in removed],
          [p.code for p in removed] == ["TRANSLATION_REMOVED"])
    automatic.reapply(folder, lines.append, test=True, outcome={})
    data = read_json(folder, adapter_godot.DICTIONARY)
    check("Reapply: the texts seen while playing are still there",
          "A text from the server" in data["exact"] and not adapter_godot.missing_files(folder))
    with open(seen, "w", encoding="utf-8") as f:
        f.write("[]")
    automatic.restore(folder, lines.append, outcome={})
    check("Restore originals: folder identical to before", godot.fingerprints(folder) == before)

    automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    drill(folder, script=SCRIPT + '\nvar added = "A brand new sentence"\n')
    updated = checks.check(path, log=lines.append, translator="fake", events=[])
    check("check after playing: the game has been updated (%s)" % [p.message for p in updated],
          [(p.code, p.action) for p in updated] == [("UPDATED", "translate")])
    automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    check("then Analyze and translate adds the new text",
          "A brand new sentence" in read_json(folder, adapter_godot.DICTIONARY)["exact"]
          and checks.check(path, log=lines.append, translator="fake", events=[]) == [])

    italian = "\n".join('var t%d = "%s"' % (i, t) for i, t in enumerate((
        "Questa \u00e8 la storia di un piccolo museo", "Che cosa vuoi fare adesso?",
        "Non ho pi\u00f9 soldi per scavare", "Hai trovato un oggetto molto raro",
        "Torna qui quando avrai finito", "Le luci si sono spente nella sala")))
    folder = godot.write(os.path.join(base, "Italian"), {"drill.exe": godot.executable(), "drill.pck": godot.package(
        {"main.gd": italian.encode()}, (4, 2, 2))})
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    check("game already in Italian: nothing to translate (%s)" % outcome["outcome"].reason,
          outcome["outcome"].code == "NOTHING_TO_DO" and not adapter_godot.manifest_present(folder))


def key_hash(key, start=0x1000193):
    for b in key.encode("utf-8"):
        start = (start * 0x1000193 ^ (b if b < 128 else b - 256)) & 0xFFFFFFFF
    return start


def by_key(messages):
    """An OptimizedTranslation with the keys in their real places (one bucket for each)."""
    size = next(n for n in range(1, 9999) if len({key_hash(k) % n for k in messages}) == len(messages))
    table, buckets, strings = [-1] * size, [], b""
    for key, text in messages.items():
        table[key_hash(key) % size] = len(buckets)
        data = text.encode() + b"\0"
        buckets += [1, 7, key_hash(key, 7), len(strings), len(data), len(data)]
        strings += data
    signed = [n - (1 << 32) if n >= 1 << 31 else n for n in buckets]
    return {"hash_table": table, "bucket_table": signed, "strings": strings}


MENU = {"PLAY": "Play now", "OPTIONS": "Options menu", "COINS": "You have %d coins", "NEXT_LAYER": "Next layer"}
FRENCH = {"PLAY": "Jouer", "OPTIONS": "Menu des options", "COINS": "Vous avez %d pi\u00e8ces", "NEXT_LAYER": "Suivant"}
STORY = ["The old keeper of lighthouse %s is waiting for you" % c * 2 for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + \
        ["Bring the letter %s back to the harbour" % (a + b) for a in "ABCDEFG" for b in "ABCDEFG"]


def check_small_table(base):
    """A small table, often of a menu made by others, next to a story in scenes and scripts."""
    def game(name, tables, story=STORY, add_on="addons/menu/", more=()):
        files = {add_on + "menu.%s.translation" % c: godot.resource(
            "OptimizedTranslation", dict(by_key(m), locale=c)) for c, m in tables.items()}
        files["project.binary"] = godot.settings({"internationalization/locale/translations": [
            "res://" + n for n in files]})
        files["main.gd"] = ("extends Control\nfunc _ready():\n" + "".join(
            '\t$Label.text = "%s"\n' % s for s in [*story, "NEXT_LAYER", "Play now"])).encode()
        files.update(more)
        return godot.write(os.path.join(base, name), {"game.exe": godot.executable(),
                                                      "game.pck": godot.package(files, (4, 2, 2))})

    def translated(folder, dest="it", **options):
        path, _completed, outcome = automatic.analyze_and_translate(folder, "auto", dest, "fake", lines.append,
                                                                    **options)
        there = os.path.exists(os.path.join(folder, adapter_godot.DICTIONARY))
        return path, outcome["outcome"], read_json(folder, adapter_godot.DICTIONARY) if there else {}

    lines = []
    folder = game("Small", {"en": MENU, "fr": FRENCH})
    before = godot.fingerprints(folder)
    path, e, data = translated(folder)
    exact = data["exact"]
    check("a small table and a story in the scripts: both are translated (%s, %d texts)" % (e.code, e.translated_items),
          e.code == "OK" and e.translated_items == len(STORY) + len(MENU) and "as usual" in e.reason
          and all(exact.get(t) == "[it] " + t for t in [*STORY, *MENU.values()]) and data["table_language"] == "en")
    check("small table: its keys are not texts to translate", not set(MENU) & set(exact)
          and "NEXT_LAYER" not in project.Project(path, lines.append).memory)
    rule = next(r for r in data["templates"] if "coins" in r[0])
    check("small table: what a script composes from it is known (%s)" % rule[1],
          re.search(rule[0], "You have 5 coins") and rule[1] == "You have {0} coins"
          and exact["[it] Play now"] == "[it] Play now")
    check("small table: check after playing, nothing to say",
          checks.check(path, log=lines.append, translator="fake", events=[]) == [])
    os.remove(os.path.join(folder, adapter_godot.OVERRIDE))
    automatic.reapply(folder, lines.append, test=True, outcome={})
    check("small table: Reapply puts back the same translation",
          read_json(folder, adapter_godot.DICTIONARY) == data and not adapter_godot.missing_files(folder))
    automatic.restore(folder, lines.append, outcome={})
    check("small table: Restore originals", godot.fingerprints(folder) == before)

    _path, e, data = translated(folder, "fr")
    check("a language that only the small table has is not an official translation (%s)" % e.code,
          e.code == "OK" and data["exact"].get(STORY[0]) == "[fr] " + STORY[0]
          and data["exact"].get("Play now") == "[fr] Play now")
    _path, e, data = translated(game("Not English", {"de": FRENCH, "fr": FRENCH}))
    check("a small table without the language of the story: the story is translated (%s)" % e.code,
          e.code == "OK" and e.translated_items == len(STORY) + 1 and "table_language" not in data)

    folder = game("Codes", {"en": dict(MENU, AMOUNT="%d", NAME="{name}", BOLD="[b]%s[/b]")})
    _path, e, data = translated(folder)
    check("a text of the table that is only a code (%s)" % e.code, e.code == "OK" and all(
        re.search("[a-z]{3}", r[2]) for r in data["templates"]))
    dialogues = {"dialogue/%s.json" % c: json.dumps({"t%d" % i: "%s %s" % (word, s) for i, s in enumerate(
        STORY)}).encode() for c, word in (("en", "Sir,"), ("it", "Signore,"), ("fr", "Monsieur,"))}
    folder = game("Dialogues", {"en": MENU, "it": FRENCH, "fr": FRENCH}, [], more=dialogues)
    check("the menu in the tables and the dialogues in a file per language: the translation of the authors",
          translated(folder)[1].code == "OFFICIAL")
    _path, e, data = translated(folder, "de")
    check("... and into another language only the original ones are translated (%s, %d texts)" % (
        e.code, e.translated_items), e.code == "OK" and "[de] Sir, " + STORY[0] in data["exact"].values()
        and not any("Signore" in t or "Monsieur" in t for t in data["exact"]))
    japanese = {k: "\u3053\u3093\u306b\u3061\u306f " + str(i) for i, k in enumerate(STORY)}
    folder = game("Placeholders", {"en": {k: k for k in STORY}, "ja": japanese}, [*japanese.values()])
    _path, e, data = translated(folder)
    check("the scenes have the texts of a table in another language: only the tables (%s)" % e.reason,
          "keep the English" in e.reason and "exact" not in data)

    # the tables of the whole game: as always
    whole = {"KEY_%d" % i: "Sentence number %d of the whole game" % i for i in range(40)}
    folder = game("Whole", {"en": dict(whole, **MENU), "fr": dict(whole, **FRENCH)})
    check("a language of a table that is not so small is an official translation",
          translated(folder, "fr")[1].code == "OFFICIAL")
    folder = game("Keys", {"en": dict(whole, **MENU), "fr": dict(whole, **FRENCH)}, [*whole, *STORY[:30]])
    _path, e, data = translated(folder)
    check("tables of the whole game, their keys and some words in the scenes: only the tables (%s)" % e.reason,
          e.code == "OK" and "keep the English" in e.reason and "exact" not in data
          and len(data["texts"]) == len(whole) + len(MENU))


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    check_scripts()
    check_scenes()
    check_shown_names()
    check_templates()
    check_script()
    check_flow(base)
    check_small_table(os.path.join(base, "small"))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
