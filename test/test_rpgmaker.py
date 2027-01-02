"""RPG Maker MV and MZ (adapter_rpgmaker).

Usage: python -I test/test_rpgmaker.py <test_folder_that_does_not_exist>
- text: the lines written by hand in the editor joined into sentences (also in Japanese), wrapping with codes, icons
  and the widths of the font, descriptions with a fixed number of rows;
- MV, full flow with the fake translator: only the player's texts change, everything else (pictures, sounds, scripts,
  plugin commands, comments, notes, event names, switches) stays identical, line layout included; the labels of the
  choices follow them; names the plugins look up stay; second run, game update, Restore originals identical;
- a game translated by the old experimental procedure: first back to the original, with the translations kept;
- MZ: speaker's name, font and sizes from System.json, plugin that wraps by itself, files with BOM, \\u or indentation;
- the words that the player has to type (Name Input Processing), which stay in their clues;
- refused with the reason: encrypted data, game in a single file, two games, anti-cheat; the game's own Italian; the
  game open.
The texts of the plugins: test_rpgmaker_plugins. XP, VX and VX Ace: test_rgss.
"""
import hashlib
import json
import os
import re
import struct
import sys
import time
import unicodedata
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_unity  # noqa: E402
from patchsmith import (adapter_rpgmaker as rpg, auto as automatic, checks, corrections,  # noqa: E402
                        outcome as outcomes, people, project, scan, speakers, system as computer)
from patchsmith.backend import Fake, Local, create_backend  # noqa: E402
from patchsmith.text import DETAIL  # noqa: E402

OUTCOMES = []
FACE = ["Actor1", 0, 0, 2]
NO_FACE = ["", 0, 0, 2]
SOUND = {"name": "Bell Tower", "volume": 90, "pitch": 100, "pan": 0}


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


# --- a fake game, with the layout of the files the editor writes -----------------------------------------------------

def command(code, *parameters, indent=0):
    return {"code": code, "indent": indent, "parameters": list(parameters)}


def message(*lines, head=NO_FACE, indent=0):
    return [command(101, *head, indent=indent)] + [command(401, x, indent=indent) for x in lines]


END = [command(0)]


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def records(items):
    """A database file: one record per line."""
    return "[\n" + ",\n".join(compact(x) for x in items) + "\n]"


def map_file(display_name, events, note=""):
    head = {"autoplayBgm": True, "battleback1Name": "Old Harbor", "bgm": dict(SOUND, name="Sad Town"),
            "displayName": display_name, "encounterList": [], "height": 2, "note": note, "parallaxName": "Blue Sky",
            "scrollType": 0, "tilesetId": 1, "width": 2}
    data = [2816, 2816, 2817, 0] * 6
    return "{\n" + compact(head)[1:-1] + ",\n\"data\":" + compact(data) + ",\n\"events\":[\n" + ",\n".join(
        compact(e) for e in events) + "\n]\n}"


def event(number, name, commands, note=""):
    image = {"tileId": 0, "characterName": "People One", "direction": 2, "pattern": 1, "characterIndex": 3}
    page = {"conditions": {"actorId": 1, "switch1Id": 1, "variableValue": 0}, "directionFix": False, "image": image,
            "list": commands, "moveRoute": {"list": [command(0)], "repeat": True}, "trigger": 0}
    return {"id": number, "name": name, "note": note, "pages": [page], "x": 5, "y": 6}


SAILOR = ["\\c[6]Old Sailor\\c[0]", "Welcome to the harbor, stranger! The ships have not",
          "come back since the last storm, and nobody in town", "knows why. \\!Do you want to hear the whole story?"]
LONG = ["The lighthouse keeper told me that he saw a strange", "light above the water, right before the wind began."]


def map_events():
    talk = message(*SAILOR) + [
        command(102, ["Yes", "No", "Ask about the storm", "Magic Lamp"], 1, 0, 2, 0),
        command(402, 0, "Yes"),
        *message(*LONG, head=FACE, indent=1),
        command(0, indent=1),
        command(402, 1, "No"),
        command(0, indent=1),
        command(402, 2, "Ask about the storm"),
        command(102, ["Go back", "Stay"], 1, 0, 2, 0, indent=1),
        command(402, 0, "Go back", indent=1),
        command(0, indent=2),
        command(402, 1, "Stay", indent=1),
        command(0, indent=2),
        command(404, indent=1),
        command(0, indent=1),
        command(402, 3, "Magic Lamp"),
        command(0, indent=1),
        command(404)]
    code = [
        command(108, "This is a note of the author"), command(408, "<Label: Dusty Book>"),
        command(355, "var name = \"Silver Sword\";"), command(655, "$gameParty.gainItem(name, 1);"),
        command(356, "OpenQuest Lost_Ship Show The Text"),
        command(231, 1, "Harbor At Night", 0, 0, 0, 0, 100, 100, 255, 0), command(250, dict(SOUND)),
        command(111, 4, 1, 1, "Marsha"), command(0, indent=1), command(412),
        command(118, "Start Again"), command(119, "Start Again"),
        command(122, 5, 5, 0, 4, "\"Hello World\""),
        command(205, -1, {"list": [{"code": 41, "indent": None, "parameters": ["People Two", 1]}, command(0)],
                          "repeat": False}),
        command(505, {"code": 41, "indent": None, "parameters": ["People Two", 1]})]
    more = [command(105, 2, False), command(405, "Many years ago the sea was calm and the people were"),
            command(405, "happy."), command(405, ""), command(405, "Then the storm came."),
            command(320, 1, "Harold"), command(324, 1, "the Brave"),
            command(325, 1, "A young sailor who lost his ship and is looking for\nhis old friends.")]
    return [None, event(1, "Guard Of The Gate", talk + END, "<Item: Rusty Key>"),
            event(2, "EV002", code + more + message("...") + END)]


def item(number, name, description="", note="", **others):
    return dict({"id": number, "animationId": 41, "damage": {"formula": "a.atk * 4", "type": 0},
                 "description": description, "iconIndex": 176, "name": name, "note": note, "price": 50}, **others)


ITEMS = [None, item(1, "Potion", "Restores a little health to one ally."), item(2, "Rusty Key", "An old key."),
         item(3, "Magic Lamp", "It shines in the dark."), item(4, "Silver Sword"), item(5, "Elixir"),
         item(6, "-----Books-----"), item(7, "Dusty Book", "A heavy book.", "<Color: Dark Red>"), item(8, "")]


def system(**others):
    terms = {"basic": ["Level", "Lv", "HP", "HP", "MP", "MP", "TP", "TP", "EXP", "EXP"],
             "commands": ["Fight", "Escape", "Attack", None, "New Game"], "params": ["Max HP", "Agility"],
             "messages": {"actorDamage": "%1 took %2 damage!", "obtainGold": "%1\\G found!", "file": "File"}}
    return dict({"airship": {"characterName": "Vehicle", "bgm": dict(SOUND, name="Ship Song")},
                 "armorTypes": ["", "Heavy Armor"], "battleBgm": dict(SOUND, name="Battle One"), "currencyUnit": "G",
                 "elements": ["", "Physical", "Fire"], "equipTypes": ["", "Weapon", "Shield"],
                 "gameTitle": "Harbor Tales", "locale": "en_US", "skillTypes": ["", "Magic"],
                 "sounds": [dict(SOUND, name="Cursor One")], "switches": ["", "Talked With Sailor"], "terms": terms,
                 "title1Name": "Castle View", "variables": ["", "Number Of Ships"],
                 "weaponTypes": ["", "Long Sword"]}, **others)


def font(chars, width=0.5):
    """A TrueType font with these characters, all of the same width (tables cmap, head, hhea, hmtx)."""
    cmap = fake_unity.ttf(chars)[28:]
    tables = [(b"cmap", cmap), (b"head", struct.pack(">18xH", 1000) + b"\0" * 34),
              (b"hhea", b"\0" * 34 + struct.pack(">H", 2)),
              (b"hmtx", struct.pack(">HhHh", 1000, 0, int(width * 1000), 0))]
    head, body = struct.pack(">IHHHH", 0x00010000, len(tables), 0, 0, 0), b""
    for tag, data in tables:
        head += struct.pack(">4sIII", tag, 0, 12 + 16 * len(tables) + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    return head + body


def woff(ttf):
    """The same font compressed as .woff (version 1)."""
    ntab = struct.unpack_from(">H", ttf, 4)[0]
    head, body = b"", b""
    for k in range(ntab):
        tag, check_, off, length = struct.unpack_from(">4sIII", ttf, 12 + 16 * k)
        packed = zlib.compress(ttf[off:off + length])
        packed = packed if len(packed) < length else ttf[off:off + length]
        head += struct.pack(">4sIIII", tag, 44 + 20 * ntab + len(body), len(packed), length, check_)
        body += packed + b"\0" * (-len(packed) % 4)
    return struct.pack(">4s4sIHHIHHIIIII", b"wOFF", ttf[:4], 0, ntab, 0, len(ttf), 1, 0, 0, 0, 0, 0, 0) + head + body


def write(folder, files):
    for name, data in files.items():
        path = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))


ASCII = "".join(map(chr, range(32, 127)))
PLUGINS = ("// Generated by RPG Maker.\nvar $plugins =\n[\n"
           "{\"name\":\"Quest\",\"status\":true,\"description\":\"Quests\",\"parameters\":"
           "{\"Reward\":\"[\\\"{\\\\\\\"Name\\\\\\\":\\\\\\\"Elixir\\\\\\\"}\\\"]\","
           "\"Text\":\"Open the quest log\"}}\n];\n")
QUEST = "// it's a plugin\n(function() { if (item.name === 'Magic Lamp') { return \"Yes\"; } })();\n"


def mv_game(folder, events=None, plugins=PLUGINS):
    write(folder, {
        "Game.exe": b"MZ" + b"\0" * 200, "nw.dll": b"MZ", "package.json": "{\"name\":\"\",\"main\":\"www/index.html\"}",
        "www/index.html": "<!DOCTYPE html><html><body><script src=\"js/main.js\"></script></body></html>",
        "www/js/rpg_core.js": "// rpg_core.js v1.6.2\n", "www/js/main.js": "", "www/js/plugins.js": plugins,
        "www/js/plugins/Quest.js": QUEST,
        "www/fonts/gamefont.css": "@font-face {\n    font-family: GameFont;\n    src: url(\"game-font.ttf\");\n}\n",
        "www/fonts/game-font.ttf": font(ASCII),
        "www/data/Map001.json": map_file("Harbor Town", events or map_events(), "<Weather: Heavy Rain>"),
        "www/data/Map002.json": map_file("", [None, event(1, "Door Of The House", [command(230, 60)] + END)]),
        "www/data/MapInfos.json": records([None, {"id": 1, "name": "The Old Harbor", "parentId": 0, "order": 1}]),
        "www/data/Items.json": records(ITEMS),
        "www/data/Weapons.json": records([None, item(1, "Wooden Bow", "A light bow.")]),
        "www/data/Armors.json": records([None, item(1, "Leather Cap", "It protects the head.")]),
        "www/data/Skills.json": records([None, item(1, "Fire Storm", "Burns all the enemies.",
                                                    message1=" casts %1!", message2="")]),
        "www/data/States.json": records([None, dict(item(1, "Poison"), message1=" is poisoned!", message2="",
                                                    message3="", message4=" is no longer poisoned!")]),
        "www/data/Classes.json": records([None, {"id": 1, "name": "Sailor", "note": "", "expParams": [30, 20]}]),
        "www/data/Enemies.json": records([None, {"id": 1, "battlerName": "Sea Monster One", "name": "Sea Monster",
                                                 "note": ""}]),
        "www/data/Actors.json": records([
            None, {"id": 1, "battlerName": "Actor1_1", "characterName": "Actor1", "name": "Harold",
                   "nickname": "Captain", "note": "", "profile": "He knows the sea better than anyone."},
            {"id": 2, "battlerName": "Actor1_2", "characterName": "Actor1", "name": "Marsha", "nickname": "",
             "note": "", "profile": ""}]),
        "www/data/CommonEvents.json": records([None, {"id": 1, "list": message(
            "\\n[1] found the \\i[176]lantern of the old lighthouse!") + END, "name": "Found The Lantern",
            "switchId": 1, "trigger": 0}]),
        "www/data/Troops.json": records([None, {"id": 1, "members": [{"enemyId": 1, "x": 400}], "name": "Sea Monster*2",
                                                "pages": [{"conditions": {"turnA": 0}, "list": message(
                                                    "You will never leave this place!") + END, "span": 0}]}]),
        "www/data/Animations.json": records([None, {"id": 1, "animation1Name": "Fire Two", "name": "Hit Physical"}]),
        "www/data/Tilesets.json": records([None, {"id": 1, "name": "Outside World", "tilesetNames": ["Outside A"]}]),
        "www/data/System.json": compact(system())})


# --- comparing the game before and after -----------------------------------------------------------------------------

def fingerprints(folder):
    output = {}
    for root, _, files in os.walk(folder):
        for n in files:
            with open(os.path.join(root, n), "rb") as f:
                output[os.path.relpath(os.path.join(root, n), folder).replace(os.sep, "/")] = \
                    hashlib.sha256(f.read()).hexdigest()
    return output


def read(folder, name):
    with open(os.path.join(folder, *name.split("/")), "rb") as f:
        return f.read()


def data_of(folder, name):
    return json.loads(read(folder, name).decode("utf-8-sig"))


def runs(commands):
    """The commands with every message in a single entry: [code, indent, parameters or text]."""
    output = []
    for c in commands:
        if c["code"] in (401, 405) and output and output[-1][0] == c["code"]:
            output[-1][2] += "\n" + c["parameters"][0]
        else:
            values = c.get("parameters")  # (the steps of a movement route may have none)
            output.append([c["code"], c.get("indent"), values[0] if c["code"] in (401, 405) else values])
    return output


def differences(a, b, path=""):
    """[(path, before, after)] of the values that differ (the lists of commands with the messages whole)."""
    if isinstance(a, list) and a and isinstance(a[0], dict) and "parameters" in a[0] and isinstance(b, list):
        a, b = runs(a), runs(b)
    if isinstance(a, dict) and isinstance(b, dict) and list(a) == list(b):
        return [d for k in a for d in differences(a[k], b[k], path + "/" + k)]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [d for i in range(len(a)) for d in differences(a[i], b[i], path + "/%d" % i)]
    return [] if a == b else [(path, a, b)]


def changed(folder, original, name):
    return differences(data_of(original, name), data_of(folder, name))


def plain(text):
    return " ".join(text.split())


def test_text():
    ruler = rpg.Ruler(rpg.default_settings())
    joined = [g.text for g in rpg.join_lines(SAILOR, 55)]
    check("lines of the editor joined into sentences, the speaker's name on its own",
          joined == [SAILOR[0], " ".join(SAILOR[1:])])
    items = ["Potion of Healing", "Potion of Strength", "- a rope", "- a lamp"]
    check("lists, blank lines and sentences ended on purpose are not joined",
          [g.text for g in rpg.join_lines(items, 55)] == items
          and [g.text for g in rpg.join_lines(["Stop!", "", "Who is there?", "Answer me."], 55)]
          == ["Stop!", "", "Who is there?", "Answer me."])
    japanese = ["ハロルド", "港へようこそ、旅の方。この町の船は最後の嵐の", "日から戻ってきません。", "「なぜだ？」"]
    groups = [g.text for g in rpg.join_lines(japanese, 55)]
    check("Japanese: joined without spaces, the name and the quoted sentence on their own (%s)" % ascii(groups[1:2]),
          groups == [japanese[0], japanese[1] + japanese[2], japanese[3]])
    korean = ["항구에 오신 것을 환영합니다 배들은 지난 폭풍", "이후로 돌아오지 않았습니다"]
    check("Korean: joined with a space", rpg.join_lines(korean, 55)[0].text == " ".join(korean))
    text = "The \\c[2]very long\\c[0] road to the \\i[12]castle of \\n[1], paid %1 \\G and \\n<Old Man>so on and on."
    lines, _ = rpg.wrap(text, 10, ruler)
    codes = [c for x in lines for c in rpg.CODE.findall(x)]
    check("wrapping: no code split, nothing lost, no line wider than the limit (%d lines)" % len(lines),
          " ".join(lines) == text and codes == rpg.CODE.findall(text) and len(lines) > 3
          and all(ruler.text(x)[0] <= 10.01 for x in lines))
    check("widths: codes zero, an icon about two letters or more, wide characters double, \\{ enlarges",
          ruler.text("\\c[2]ab\\!\\c[0]")[0] == ruler.text("ab")[0] == 1.0 and 1.0 < ruler.text("\\i[5]")[0] < 1.5
          and ruler.text("漢字")[0] == 2.0 and ruler.text("\\{ab")[0] > 1.3 and ruler.text("\\{ab\\}ab")[1] == 1.0)
    lines, _ = rpg.wrap("港へようこそ、旅の方。この町の船は、嵐の日から「戻って」きません。", 8, ruler)
    check("Japanese wrapped between the characters, never starting with punctuation (%d lines)" % len(lines),
          all(ruler.text(x)[0] <= 9.01 for x in lines) and len(lines) > 3
          and not any(x[0] in "、。」" or x[-1] == "「" for x in lines))
    chars = font(ASCII + "è", 0.6)
    check("font: characters and widths, also from a .woff",
          rpg.font_unity.ttf_advances(chars).get("è") == 0.6
          and rpg.font_unity.unpack_woff(woff(chars)) is not None
          and rpg.font_unity.ttf_advances(rpg.font_unity.unpack_woff(woff(chars)))
          == rpg.font_unity.ttf_advances(chars) and rpg.font_unity.ttf_advances(b"no") is None)


def one_file(base, name, data, settings=None):
    path = os.path.join(base, name)
    write(base, {name: data})
    return rpg.RpgMakerFile(path, dict(rpg.default_settings(), **settings or {}))


def test_file(base):
    ruler = rpg.Ruler(rpg.default_settings())
    says = ("\\n<Eileen>I'm tired.", "\\C[2]\\nc<\\c[3]Old man\\c[0]>Good night.", "\\n[1] is here.", "Nobody speaks.",
            "\\nr<\\n[1]>I'm Reid.")
    f = one_file(base, "Map009.json", map_file("", [None, event(1, "E", [c for t in says for c in message(t)] + END)]))
    said = speakers.collect(f.said(), {1: "Reid"})
    check("MV: who speaks, in the codes of the plugins with the name (%r)" % said, sorted(said.values()) == [
        ["Eileen"], ["Old man"], ["Reid"]] and all(t.split(">")[-1] in ("I'm tired.", "Good night.", "I'm Reid.")
                                                   for t in said))
    boxes = dict(rpg.default_settings(), boxes=["Old man", "Cook"])
    says += ("\\n<Cook>...", "\\n<Cook>Soup, \\c[3]\\n<Cook>soup\\c[0]!")
    f = one_file(base, "Map009.json", map_file("", [None, event(1, "E", [c for t in says for c in message(t)] + END)]),
                 boxes)
    names = {"Old man": "Vecchio", "Cook": "Cuoco"}
    found = {pos: t for pos, t in f.texts() if f.units[pos].kind == "box"}
    check("the names inside the codes, each once for each message (%s)" % sorted(found.values()),
          sorted(found.values()) == ["Cook", "Cook", "Old man"] and {f.key_of(p) for p in found} == {"actors.name"})
    new = {pos: f.arrange(pos, names[t], ruler) for pos, t in found.items()}
    new.update({pos: f.arrange(pos, t.replace("Good night.", "Buona notte."), ruler) for pos, t in f.texts()
                if "Good night." in t})
    lines = [c["parameters"][0] for c in json.loads(f.serialize(new))["events"][1]["pages"][0]["list"]
             if c["code"] == 401]
    check("... translated inside their codes, with the colours, also where the message is not (%s)" % lines[-2:],
          lines == [says[0], "\\C[2]\\nc<\\c[3]Vecchio\\c[0]>Buona notte.", *says[2:5], "\\n<Cuoco>...",
                    "\\n<Cuoco>Soup, \\c[3]\\n<Cuoco>soup\\c[0]!"])
    check("... and a name that would close its code is not written",
          f.arrange(next(iter(found)), "Il <Vecchio>", ruler) is None and f.room(next(iter(found)), ruler) is None)
    f = one_file(base, "Map009.json", map_file("", []), {"actors": {"1": "Reid", "None": "Mary", "2.0": "Ann"}})
    check("the actors with a strange number are left out (%r)" % f.actors(), f.actors() == {1: "Reid"})
    f = one_file(base, "Items.json", records([None, item(1, "Potion", "Restores a little health to one ally.")]))
    pos = (1, "description")
    check("description: two rows at most, otherwise it is not written",
          f.arrange(pos, "Ripristina un po' di salute " * 3, ruler).count("\n") == 1
          and f.arrange(pos, "Ripristina un po' di salute " * 8, ruler) is None)
    f = one_file(base, "Skills.json", records([None, item(1, "攻撃", "敵一体を攻撃する。" * 5, message1="の攻撃！")]))
    short = f.arrange(pos, "Attacca un nemico alla volta con tutta la forza rimasta " * 4, ruler)
    check("Japanese game: a description too long is shortened (better than unreadable), the battle message of MV gets "
          "the space after the name", short.count("\n") == 1 and short.endswith("…")
          and f.arrange((1, "message1"), "attacca!", ruler) == " attacca!")
    whole = "Tutte le navi del porto sono rimaste ferme per la tempesta e nessuno dei marinai sa ancora il perche'."
    f = one_file(base, "Map004.json", map_file("", [None, event(1, "E", message("Bob", *["x" * 48] * 3) + END)]),
                 {"widths": {"message": 25.0}})
    pos = f.texts()[0][0]
    rows = f.arrange(pos, "Bob\n" + whole + " " + whole[:49], ruler)
    check("one line too many: first the few letters left to the edge of the window are used (%d lines)" % len(rows),
          len(rows) == 4 and 25.0 < max(ruler.text(x)[0] for x in rows) <= 27.86)
    events = [None, event(1, "EV001", message("Hello there, my friend!", "It is nice to see you again.") + END),
              event(2, "EV002", message("One.", "Two.", "Three.", "Four.") + END)]
    raw = map_file("Town", events)
    f = one_file(base, "Map001.json", raw)
    (one, _), (two, text) = [u for u in f.texts() if u[0] != ("displayName",)]
    check("a file with no translation is written identical", f.serialize({}) == raw.encode("utf-8"))
    rows = f.arrange(two, "\n".join(["La prima frase, un po' piu' lunga di quella di prima.", "Due.", "Tre.",
                                     "La quarta frase, anche questa molto piu' lunga di prima."]), ruler)
    check("a message that would need more than four lines gives up the line breaks between the sentences first (%d)"
          % len(rows), text == "One.\nTwo.\nThree.\nFour." and len(rows) <= 4)
    very_long = f.arrange(one, "Ciao, amico mio! " * 14 + "\nE' bello rivederti.", ruler)
    new = json.loads(f.serialize({one: very_long, two: ["Una sola riga."]}).decode("utf-8"))
    first, second = (e["pages"][0]["list"] for e in new["events"][1:])
    check("more lines than before: new 401 commands (the engine opens another page); fewer: removed (%d, %d)"
          % (len(first) - 2, len(second) - 2),
          [c["parameters"][0] for c in first[1:-1]] == very_long and len(very_long) > 4
          and [c["code"] for c in second] == [101, 401, 0])
    f._message_edits = lambda *_a: []  # a wrong rewriting must be noticed
    try:
        f.serialize({one: ["x"]})
        noticed = False
    except rpg.RpgMakerError:
        noticed = True
    check("the rewritten file is read back: if it does not match it is not written", noticed)
    thai = ("ยินดีต้อนรับสู่ท่าเรือคนแปลกหน้าเรือยังไม่\\C[2]กลับมาตั้งแต่พายุ\\C[0]"
            "ครั้งล่าสุดและไม่มีใครในเมืองรู้ว่าทำไมคุณอยากฟังเรื่องราว")
    rows = rpg.wrap(thai, 20, ruler)[0]
    check("a language without spaces between the words (Thai): divided at the letters, never before a vowel or an "
          "accent, instead of going past the edge of the window (%d lines)" % len(rows),
          "".join(rows) == thai and len(rows) > 2 and all(ruler.text(x)[0] <= 20.01 for x in rows)
          and not any(unicodedata.category(x[0]) == "Mn" or x[0] in "ะาำ" for x in rows))
    f = one_file(base, "Map005.json", map_file("", [None, event(1, "E", message("Hello there, stranger.") + END)]),
                 {"word_wrap": "on", "widths": {"message": 15}})
    chinese = "港口的船自从上次暴风雨以后就再也没有回来过，镇上没有人知道为什么。"
    one, = f.arrange(f.texts()[0][0], chinese, ruler)
    check("a plugin that wraps, only at the spaces: in Chinese the line breaks are written with its own <br>",
          one.count("<br>") >= 2 and one.replace("<br>", "") == chinese
          and f.arrange(f.texts()[0][0], "Ciao, straniero. " * 5, ruler) == ["Ciao, straniero. " * 5])
    f = one_file(base, "Items.json", "[\nnull,\n{\"id\":1,\"name\":\"Broken \\ud83d name\",\"description\":\"Good "
                                     "text\",\"note\":\"\"}\n]")
    check("a text with half a character (it cannot be saved) is left alone, the others are read",
          [t for _, t in f.texts()] == ["Good text"])
    big = [json.loads(map_file("Town", [None, event(1, "E", message("Hello there, stranger.") + END)]))]
    big[0]["data"] = [2816, 2817, 0] * 100000  # (a map of 224 x 223 tiles)
    f = one_file(base, "Map006.json", compact(big[0]))
    calls, skeleton = [], f._skeleton
    f._skeleton = lambda value, key=None: calls.append(1) or skeleton(value, key)
    f.serialize({f.texts()[0][0]: "Citta'"})
    check("the tiles of a big map are not read one by one (%d values)" % len(calls), len(calls) < 1000)
    check("a word divided at the end of a line is joined again ('well-' + 'known'), a dash is not",
          [g.text for g in rpg.join_lines(["The captain of this ship is a very well-", "known sailor of the north -",
                                           "he said."], 45)]
          == ["The captain of this ship is a very well-known sailor of the north - he said."])
    f = one_file(base, "Map003.json", map_file("", [None, event(1, "E", message(
        "One line of text that goes", "on here.") + END)]), {"word_wrap": "mixed", "widths": {"message": 10}})
    pos = f.texts()[0][0]
    check("word wrap turned on by the events: every line ends with a space, the plugin joins them",
          all(x.endswith(" ") for x in f.arrange(pos, "Una riga di testo che continua qui sotto", ruler)[:-1]))


def test_mv(base):
    folder, original = os.path.join(base, "Harbor"), os.path.join(base, "original", "Harbor")
    mv_game(folder)
    mv_game(original)
    before, log = fingerprints(folder), []
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    e = outcome["outcome"]
    profile = json.load(open(path, encoding="utf-8")) if path else {}
    formats = {v["format"] for v in profile.get("file", [])}
    check("MV: translated without the experimental question (%s, %s)" % (e.code, sorted(formats)),
          completed and e.code == "OK" and e.engine == "rpgmaker" and "experimental" not in e.actions
          and formats == {"rpgmaker", "web-ui"} and automatic.game_supported(outcome) == (True, True))
    after = fingerprints(folder)
    touched = sorted(n for n in before if after.get(n) != before[n])
    page = {"www/index.html"}  # (for the names that stay in the files: see auto._page_entry)
    check("MV: only files of data/ with texts change (%d) and the page, no other file of the game" % len(touched),
          all(n.startswith("www/data/") for n in set(touched) - page) and len(touched) == 13
          and not {"MapInfos.json", "Animations.json", "Tilesets.json", "Map002.json"} & {n[9:] for n in touched}
          and all(".patchsmith-" in n or n == "www/patchsmith-traduzione.js" for n in after if n not in before))
    script = read(folder, "www/patchsmith-traduzione.js").decode("utf-8")
    check("the names that stay in the files are translated on the screen, not those of the characters",
          '"Elixir": "[it] Elixir"' in script.replace('":"', '": "') and "Harold" not in script
          and "RPGMAKER = true" in script)

    # every value that changed, one by one
    d = {p: (a, b) for p, a, b in changed(folder, original, "www/data/Map001.json")}
    talk, more = data_of(original, "www/data/Map001.json"), "/events/2/pages/0/list/"
    code_kept = [runs(talk["events"][2]["pages"][0]["list"])[int(p.split("/")[6])][0] for p in d if p.startswith(more)]
    expected_paths = {
        "/displayName", "/events/1/pages/0/list/1/2", "/events/1/pages/0/list/2/2/0/0",
        "/events/1/pages/0/list/2/2/0/1", "/events/1/pages/0/list/2/2/0/2"}
    check("map: dialogues, choices, their labels, scrolling text, nickname and profile; scripts, plugin commands, "
          "comments, pictures, sounds, labels, routes and event names stay (%s)" % sorted(set(code_kept)),
          expected_paths <= set(d) and set(code_kept) == {405, 324, 325}
          and not any("/image" in p or "/note" in p or p.endswith("/name") or "bgm" in p.lower() for p in d))
    commands = data_of(folder, "www/data/Map001.json")["events"][1]["pages"][0]["list"]
    pairs, stack = [], []
    for c in commands:
        if c["code"] == 102:
            stack.append(c["parameters"][0])
        elif c["code"] == 402:
            pairs.append((stack[-1][c["parameters"][0]], c["parameters"][1]))
        elif c["code"] == 404:
            stack.pop()
    check("choices and labels of their branches identical, the one a plugin looks up in the original (%d)" % len(pairs),
          len(pairs) == 6 and all(a == b for a, b in pairs) and ("Magic Lamp", "Magic Lamp") in pairs
          and ("[it] Yes", "[it] Yes") in pairs and ("[it] Go back", "[it] Go back") in pairs)
    lines = [c["parameters"][0] for c in commands if c["code"] == 401]
    longest = max(len(rpg.visible(x)) for x in SAILOR + LONG)
    check("messages wrapped again within the longest line of the game, whole words and codes (%d lines, %d letters)"
          % (len(lines), max(len(rpg.visible(x)) for x in lines)),
          plain(" ".join(lines)) == plain(" ".join(
              ["[it] " + SAILOR[0], "[it] " + " ".join(SAILOR[1:]), "[it] " + " ".join(LONG)]))
          and max(len(rpg.visible(x)) for x in lines) <= max(longest, 55) and lines[0] == "[it] " + SAILOR[0])
    names = {i["id"]: i["name"] for i in data_of(folder, "www/data/Items.json") if i}
    check("database: names translated, except those a plugin, a script or a note looks up, and the titles of the list "
          "(%s)" % names, names == {1: "[it] Potion", 2: "Rusty Key", 3: "Magic Lamp", 4: "Silver Sword", 5: "Elixir",
                                    6: "-----Books-----", 7: "Dusty Book", 8: ""}
          and {p.split("/")[-1] for p, _a, _b in changed(folder, original, "www/data/Items.json")}
          == {"name", "description"})
    check("the log says which names stay as they are in the files",
          any("may look up: 5 (e.g. " in x and "Elixir" in x for x in log))
    names = [a["name"] for a in data_of(folder, "www/data/Actors.json")[1:]]
    check("actors: names left, nickname and profile translated; the names are among those not to translate (%s)"
          % profile.get("do_not_translate"),
          names == ["Harold", "Marsha"] and {"Harold", "Marsha"} <= set(profile["do_not_translate"])
          and {p for p, _a, _b in changed(folder, original, "www/data/Actors.json")} == {"/1/nickname", "/1/profile"})
    d = {p: b for p, _a, b in changed(folder, original, "www/data/System.json")}
    check("System: menu words, messages with %%1 and types; title, sounds, switches, variables, HP and G stay (%d)"
          % len(d),
          d.get("/terms/messages/actorDamage") == "%1 subisce %2 danni!" and d.get("/terms/basic/0") == "Livello"
          and d.get("/weaponTypes/1") == "[it] Long Sword"  # (the others: see test_rpgmaker_terms)
          and all(p.startswith(("/terms/", "/elements/", "/equipTypes/", "/skillTypes/", "/weaponTypes/",
                                "/armorTypes/")) for p in d)
          and not {"/terms/basic/%d" % n for n in range(1, 10)} & set(d))
    d = [b for n in ("Skills", "States") for p, _a, b in changed(folder, original, "www/data/%s.json" % n)
         if "message" in p]
    check("battle messages of MV keep the space after the name (%s)" % d,
          d == [" [it] casts %1!", " [it] is poisoned!", " [it] is no longer poisoned!"])
    check("common events and battle events translated",
          [p for p, _a, _b in changed(folder, original, "www/data/CommonEvents.json")] == ["/1/list/1/2"]
          and [p for p, _a, _b in changed(folder, original, "www/data/Troops.json")] == ["/1/pages/0/list/1/2"])
    same = all(read(folder, "www/data/" + n).count(b"\n") == read(original, "www/data/" + n).count(b"\n")
               and read(folder, "www/data/" + n)[:12] == read(original, "www/data/" + n)[:12]
               for n in ("Map001.json", "Items.json", "System.json", "Troops.json"))
    check("layout of the files kept (one record per line, no spaces, no BOM)", same)

    # second run and Reapply: nothing new, identical files
    log = []
    _p, completed, _o = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    check("second run: nothing to translate again, identical files",
          completed and any("to translate: 0" in x for x in log) and fingerprints(folder) == after)

    real = project.Project(path, lambda _m: None, test=True)  # (a letter that nothing can replace)
    real.memory.update({"Potion": "Perché così", "You will never leave this place!": "Mai più, Łukasz"})
    real.apply()
    check("a letter without a replacement: all the texts keep the real letters, which the engine draws with a font of "
          "Windows", data_of(folder, "www/data/Items.json")[1]["name"] == "Perché così")

    # letters the font lacks, a wrong number of lines, a description too long, written by hand
    p = project.Project(path, lambda _m: None, test=True)
    memory = dict(p.memory)
    p.memory["Potion"] = "Perché così"
    p.memory["Restores a little health to one ally."] = "Ripristina molta salute a un alleato. " * 6
    p.memory["You will never leave this place!"] = "Prima riga\nseconda riga"
    done = p.apply()
    potion = data_of(folder, "www/data/Items.json")[1]
    check("letters the game's font lacks adapted; a description that does not fit and a message with other lines stay "
          "in the original (%r)" % potion["name"],
          not done and potion["name"] == "Perche' cosi'" and potion["description"] == ITEMS[1]["description"]
          and p.last_apply["missing"] == 2 and p.last_apply["discarded"] == 2
          and fingerprints(folder)["www/data/Troops.json"] == before["www/data/Troops.json"])
    text = "Restores a little health to one ally."
    room = p.problems()[text].get("width")
    check("the translator is told how long the description can be (%s characters)" % room,
          80 <= room <= 115 and p._with_fixes([text], {})[text]["width"] == room)
    first, second = "Restores a little health to one ally.", "It can also be used in the middle of a battle."
    two = first + "\n" + second
    p._problems[two] = dict(p._problems[text], width=100)
    parts = {two: [("", first, ""), ("", second, "")]}
    found = project._core_contexts(parts, [first, second], p._with_fixes([two], {}))
    del p._problems[two]
    prompt = Local._context_text(Local, found[1], "it")
    check("also for a description of two sentences: each one with its share (%s)" % [c["width"] for c in found],
          [c["width"] for c in found] == [44, 55] and "at most 55 characters" in prompt and "label" not in prompt)
    p.memory.clear()
    p.memory.update(memory)

    # the game open: nothing is written
    real, project.game_open = project.game_open, lambda _f: True
    try:
        state = fingerprints(folder)
        p.apply()
        check("game open: nothing written", p.last_apply["is_open"] and fingerprints(folder) == state)
    finally:
        project.game_open = real
    p.apply()
    check("everything back as after the translation", fingerprints(folder)["www/data/Items.json"]
          == after["www/data/Items.json"])
    items = {x.text: x.memory for x in corrections.load(path, test=True).entries}
    check("Fix translations: the whole sentences of the messages, with their translation (%d)" % len(items),
          items.get("\n".join([SAILOR[0], " ".join(SAILOR[1:])])) == "\n".join(
              ["[it] " + SAILOR[0], "[it] " + " ".join(SAILOR[1:])]) and items.get("Potion") == "[it] Potion")
    write(folder, {"www/data/Items.json": records(ITEMS)})  # e.g. Steam's "Verify integrity of game files"
    found = checks.check(path, apply=False, log=lambda _m: None, events=[])
    check("check after playing: the file put back by the game is noticed (%s)" % [x.code for x in found],
          [x.code for x in found] == ["RESTORED_BY_GAME"])
    e = {}
    automatic.reapply(folder, lambda _m: None, test=True, outcome=e)
    check("Reapply writes it again; the final window says what to do",
          fingerprints(folder)["www/data/Items.json"] == after["www/data/Items.json"] and e["outcome"].code == "OK"
          and "Start the game as usual" in outcomes.window(e["outcome"], "reapply")["text"])

    # a game update changes the map: the new version becomes the original, only the new sentences are translated
    events = map_events()
    events.append(event(3, "New Event", message("A brand new sentence of the update.") + END))
    update = map_file("Harbor Town", events)
    write(folder, {"www/data/Map001.json": update})
    log = []
    _p, completed, _o = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    new = data_of(folder, "www/data/Map001.json")["events"]
    check("game update: the new sentence translated, the others from the saved translations",
          completed and any("to translate: 1" in x for x in log)
          and new[3]["pages"][0]["list"][1]["parameters"] == ["[it] A brand new sentence of the update."]
          and new[1]["pages"][0]["list"] == commands)
    automatic.restore(folder, log.append, outcome={})
    expected = dict(before, **{"www/data/Map001.json": hashlib.sha256(update.encode("utf-8")).hexdigest()})
    check("Restore originals: every file identical (the map is the updated one), nothing left behind",
          fingerprints(folder) == expected)


def test_experimental(base):
    """A game translated by the old experimental procedure (generic rules)."""
    folder, original = os.path.join(base, "Old", "Harbor Old"), os.path.join(base, "original", "Harbor")
    mv_game(folder)
    before = fingerprints(folder)
    candidates, _ = scan.scan_folder(folder, lambda _m: None)
    profile = scan.create_profile("harbor-old", folder, candidates, "en", "it", "fake", log=lambda _m: None)
    path = os.path.join(automatic.profiles_folder(), "harbor-old.json")
    scan.save_json(path, profile)
    p = project.Project(path, lambda _m: None, test=True)
    p.translate(create_backend("fake", lambda _m: None))
    wrong = [x for n in ("Map001", "Items", "System", "Tilesets") for x in changed(folder, original,
                                                                                 "www/data/%s.json" % n)
             if re.search(r"bgm|/image|/name$|title1Name|switches|Name$", x[0])]
    memory = json.load(open(project.memory_path(p.profile, True), encoding="utf-8"))
    log = []
    new_path, completed, _o = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    profile = json.load(open(new_path, encoding="utf-8"))
    clean = os.path.join(base, "Harbor Clean")
    mv_game(clean)
    automatic.analyze_and_translate(clean, "auto", "it", "fake", lambda _m: None)
    now, wanted = fingerprints(folder), fingerprints(clean)
    kept = json.load(open(project.memory_path(profile, True), encoding="utf-8"))
    check("old experimental translation (it had changed %d names, e.g. %s): back to the original first, then as a new "
          "game; the saved translations stay" % (len(wrong), wrong[0][:1] if wrong else None),
          wrong and completed and new_path == path
          and {v["format"] for v in profile["file"]} == {"rpgmaker", "web-ui"}
          and all(now[n] == wanted[n] for n in before) and all(kept.get(k) == v for k, v in memory.items())
          and any("put back to the original" in x for x in log))
    automatic.restore(folder, log.append, outcome={})
    check("and Restore originals gives back the game as it was", fingerprints(folder) == before)


def test_external(base):
    """The dialogues in a file of their own, that only a plugin reads: the player is told."""
    rows = "id,message\n" + "".join("talk_%d,\"The sailor number %d tells you about the storm.\"\n" % (i, i)
                                     for i in range(40))
    for name, files, told in (
            ("a table that a plugin names", {"www/data/ExternMessage.csv": rows,
                                             "www/js/plugins/Extern.js": "var F = 'ExternMessage.csv';"}, True),
            ("a table that a plugin names without its extension", {
                "www/data/Quests.csv": rows,
                "www/js/plugins/Quests.js": "load('data/' + (p.file || \"Quests\") + ext)"}, True),
            ("the notes of the developer in the data folder", {
                "www/data/todo.txt": rows, "www/js/plugins/Any.js": "// the todo list is long"}, False),
            ("a file that a plugin names", {"www/story/chapters.txt": rows,
                                            "www/js/plugins/Story.js": "load('story/chapters.txt')"}, True),
            ("a file that no plugin names", {"www/story/chapters.txt": rows}, False),
            ("the licences, and a few notes", {"www/data/License.txt": rows, "www/data/notes.txt": "\n".join(
                rows.split("\n")[:9])}, False),
            ("a table with a column for each language", {"www/data/Texts.csv": "id,english,german\n" + "".join(
                "t%d,The sailor number %d tells you.,Der Seemann %d.\n" % (i, i, i) for i in range(40))}, False)):
        folder = os.path.join(base, name, "Harbor")
        mv_game(folder)
        write(folder, files)
        before = {n: read(folder, n) for n in files}
        path, _completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lambda _m: None)
        e = outcome["outcome"]
        check("texts outside the data files, %s: %s" % (name, e.reason or e.code), e.written and not e.remaining
              and (e.code, e.reason) == (("PARTIAL", automatic.LEFT_IN_EXTERNAL) if told else ("OK", ""))
              and (not told or before == {n: read(folder, n) for n in files}))


def mz_game(folder, plugins=None, **changes):
    speaker = ["", 0, 0, 2, "Village Elder"]
    events = [None, event(1, "EV001", message(
        "Our village needs a hero like you, my friend.", "Will you help us?", head=speaker) + [
        command(102, ["Of course!", "Not now"], 1, 0, 2, 0), command(402, 0, "Of course!"), command(0, indent=1),
        command(402, 1, "Other label"), command(0, indent=1), command(404),
        command(357, "QuestSystem", "AddQuest", "Add Quest", {"title": "The Lost Hero", "item": "Holy Water"}),
        command(657, "title = The Lost Hero")] + message("\\FS[20]I am ready.", head=[
            "People1", 1, 0, 2, "\\N[1]"]) + message("Reid is here.", head=["", 0, 0, 2, "Reid"]) + END)]
    advanced = {"gameId": 1, "screenWidth": 816, "uiAreaWidth": 816, "fontSize": 26, "fallbackFonts": "Verdana",
                "mainFontFilename": "main-font.woff", "numberFontFilename": "numbers.woff"}
    actor = {"id": 1, "characterName": "Actor1", "name": "Reid", "nickname": "", "note": "", "profile": ""}
    files = {
        "Game.exe": b"MZ" + b"\0" * 200, "nw.dll": b"MZ", "package.json": "{\"main\":\"index.html\"}",
        "index.html": "<!DOCTYPE html><html><body></body></html>", "js/rmmz_core.js": "// rmmz_core.js v1.4.4\n",
        "js/plugins.js": plugins or "var $plugins =\n[\n];\n",
        "fonts/main-font.woff": woff(font(ASCII + "àèéìòù", 0.6)),
        "data/Map001.json": map_file("", events),
        "data/MapInfos.json": records([None, {"id": 1, "name": "MAP001"}]),
        "data/Items.json": json.dumps([None, item(1, "Holy Water"), item(2, "Café Latte")], indent=2),
        "data/Actors.json": records([None, actor]),
        "data/States.json": records([None, dict(item(1, "Poison"), message1="%1 is poisoned!")]),
        "data/CommonEvents.json": b"\xef\xbb\xbf" + records([None, {"id": 1, "name": "", "list": message(
            "One sentence.") + END}]).encode("utf-8"),
        "data/Troops.json": json.dumps([None, {"id": 1, "name": "Slime*2", "pages": [{"list": message(
            "Two slimes appear from the bushes and they look", "very hungry.") + END}]}], indent=2),
        "data/System.json": compact(system(advanced=advanced, currencyUnit="Gold"))}
    files.update(changes)
    write(folder, {k: v for k, v in files.items() if v is not None})


def test_mz(base):
    folder, original = os.path.join(base, "Village"), os.path.join(base, "original", "Village")
    mz_game(folder)
    mz_game(original)
    before, log = fingerprints(folder), []
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    settings = json.load(open(path, encoding="utf-8"))["rpgmaker"] if path else {}
    check("MZ: translated; font and sizes from System.json (%s, %s px)" % (settings.get("font"),
                                                                           settings.get("font_size")),
          completed and outcome["outcome"].code == "OK" and settings["version"] == "MZ"
          and settings["font"] == "fonts/main-font.woff" and settings["font_size"] == 26)
    d = {p: b for p, _a, b in changed(folder, original, "data/Map001.json")}
    commands = data_of(folder, "data/Map001.json")["events"][1]["pages"][0]["list"]
    boxes = [c["parameters"][4] for c in commands if c["code"] == 101]
    check("MZ: speaker's name translated, not a code nor an actor's name (%s); plugin command and its text stay"
          % boxes, boxes == ["[it] Village Elder", "\\N[1]", "Reid"]
          and [c for c in commands if c["code"] in (357, 657)]
          == [c for c in data_of(original, "data/Map001.json")["events"][1]["pages"][0]["list"]
              if c["code"] in (357, 657)])
    check("MZ: a branch label different from its choice (written by the author) stays",
          "Other label" in [c["parameters"][1] for c in commands if c["code"] == 402] and len(d) == 7)
    items = read(folder, "data/Items.json").decode("utf-8")
    troops = json.loads(read(folder, "data/Troops.json"))
    texts = [c["parameters"][0] for c in troops[1]["pages"][0]["list"] if c["code"] == 401]
    check("MZ: names of plugin commands stay; files indented, with \\u or with BOM keep their form",
          "\"Holy Water\"" in items and "[it] Caf\\u00e9 Latte" in items and items.isascii()
          and json.dumps(troops, indent=2) == read(folder, "data/Troops.json").decode("utf-8") and texts
          and read(folder, "data/CommonEvents.json").startswith(b"\xef\xbb\xbf["))
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    file = speakers.path(profile, True)
    said = speakers.read(file)[1]
    check("MZ: who says each sentence, with the actors' names (%r)" % said, said == {
        "Our village needs a hero like you, my friend. Will you help us?": ["Village Elder"],
        "\\FS[20]I am ready.": ["Reid"], "Reid is here.": ["Reid"]})
    os.remove(file)
    real, given = people.recognize, []
    people.recognize = lambda texts, *rest: given.append((texts, rest)) or {"Reid": "man"}
    try:
        project.Project(path, log.append, test=True).read_speakers()
    finally:
        people.recognize = real
    check("...also read again without translating", speakers.read(file)[1] == said)
    check("...and the characters are looked for in all the texts", "Caf\u00e9 Latte" in given[0][0] and given[0][1] == (
        said, "en", {1: "Reid"}) and speakers.recognized(file) == {"Reid": "man"})
    automatic.restore(folder, log.append, outcome={})
    check("MZ: Restore originals identical", fingerprints(folder) == before)

    # a plugin that wraps by itself: one line, the plugin's own breaks kept
    folder = os.path.join(base, "Village Wrap")
    nested = compact({"EnableWordWrap": "", "MessageWindow:eval": "true", "HelpWindow:eval": "false"})
    plugins = "var $plugins =\n[\n" + compact({"name": "VisuMZ_1_MessageCore", "status": True, "description": "",
                                             "parameters": {"General:struct": compact({"MessageRows:num": "4"}),
                                                            "WordWrap:struct": nested}}) + "\n];\n"
    lines = ["The first line of a long message that the plugin", "wraps by itself.<br>And this is", "a new one."]
    mz_game(folder, plugins, **{"data/Troops.json": records([None, {"id": 1, "name": "", "pages": [{
        "list": message(*lines) + END}]}])})
    automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    commands = data_of(folder, "data/Troops.json")[1]["pages"][0]["list"]
    check("a plugin that wraps the messages: a single line without line breaks, its <br> kept",
          [c["parameters"][0] for c in commands if c["code"] == 401] == ["[it] " + " ".join(lines)])

    # lines next to a picture, where 39 letters of this font fit: with 40 the author did not see the last one cut;
    # with 50 the window is wider (a plugin)
    for letters, most in ((40, 39), (50, 50)):
        folder = os.path.join(base, "Village %d" % letters)
        line = ("Every evening the old sailor tells us the same story again, slowly")[:letters - 3]
        said = [c for n in range(20) for c in message(
            "%s %d" % (line, 10 + n), "and nobody listens to him %d." % n, head=["Actor1", 0, 0, 2, ""])]
        mz_game(folder, "var $plugins =\n[\n];\n", **{"data/Troops.json": records([None, {
            "id": 1, "name": "", "pages": [{"list": said + [dict(c) for c in said] + END}]}])})
        path = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)[0]
        with open(path, encoding="utf-8") as f:
            width = json.load(f)["rpgmaker"]["widths"]["face"]
        rows = [c["parameters"][0] for c in data_of(folder, "data/Troops.json")[1]["pages"][0]["list"]
                if c["code"] == 401]
        check("lines of %d letters next to a picture: translated, they have at most %d (%d lines, %d letters, %s)" % (
            letters, most, len(rows), max(map(len, rows)), width),
            len(rows) >= 80 and int(width / 0.6 + 0.01) == most >= max(map(len, rows)) >= most - 12)


def test_refused(base):
    def refused(name, files, *words, code="NOT_SUPPORTED"):
        folder = os.path.join(base, name)
        files(folder) if callable(files) else write(folder, files)
        before = fingerprints(folder)
        path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lambda _m: None)
        e = outcome["outcome"]
        check("%s: %s, not translated and nothing written (%s...)" % (name, e.code, e.reason[:60]),
              path is None and not completed and e.code == code and "experimental" not in e.actions
              and all(w in e.reason for w in words) and fingerprints(folder) == before)

    secret = b"RPGMV\0\0\0" + bytes(range(256)) * 4
    refused("Encrypted", lambda d: mz_game(d, **{"data/%s.json" % n: secret for n in (
        "Map001", "Items", "Actors", "States", "CommonEvents", "Troops", "System")}), "encrypted")
    refused("Encrypted JSON", lambda d: mz_game(d, **{"data/System.json": "{\"uid\":\"1\",\"data\":\"U2FsdGVk\"}"}),
            "encrypted", "System.json")
    packed = os.path.join(base, "packed.zip")
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("www/js/rpg_core.js", "// rpg_core.js")
        z.writestr("www/data/System.json", "{}")
    with open(packed, "rb") as f:
        zipped = f.read()
    refused("Single exe", {"Adventure.exe": b"MZ" + b"\0" * 5000 + zipped, "nw_100_percent.pak": b"\0"},
            "Adventure.exe")
    refused("Package nw", {"Game.exe": b"MZ", "nw.dll": b"MZ", "package.nw": zipped}, "package.nw")
    enigma = b"MZ" + b"\0" * 600 + b".enigma1" + b"\0" * 6000 + "rmmz_core.js".encode("utf-16-le") + b"\0" * 50
    refused("Virtual box", {"Tale.exe": enigma, "nw.dll": b"MZ"}, "Tale.exe")
    refused("VX Ace", {"Game.exe": b"MZ", "Game.rgss3a": b"RGSSAD\0\3" + b"\0" * 50, "Game.ini": "[Game]\n",
                       "System/RGSS301.dll": b"MZ"}, "Game.rgss3a", "encrypted")

    def two(folder):
        mz_game(os.path.join(folder, "Chapter 1"))
        mz_game(os.path.join(folder, "Chapter 2"))
    refused("Two games", two, "2 RPG Maker games", code="WRONG_FOLDER")

    def with_languages(folder, **languages):
        mz_game(folder)
        write(folder, {"translations/%s.json" % c: compact({"line_%d" % n: "%s (%d)" % (t, n) for n in range(30)})
                       for c, t in languages.items()})
    refused("Own Italian", lambda d: with_languages(d, en="Hello my friend", it="Ciao amico mio"), code="OFFICIAL")
    folder = os.path.join(base, "Own French")
    with_languages(folder, en="Hello my friend", fr="Bonjour mon ami")
    french = fingerprints(folder)["translations/fr.json"]
    _p, completed, _o = automatic.analyze_and_translate(folder, "auto", "it", "fake", lambda _m: None)
    check("sentences in a file for each language: the English file translated with the rest, not the French one",
          completed and data_of(folder, "translations/en.json")["line_7"] == "[it] Hello my friend (7)"
          and data_of(folder, "data/Items.json")[2]["name"].startswith("[it]")
          and fingerprints(folder)["translations/fr.json"] == french)

    # one unreadable file is skipped, the others are translated
    folder, log = os.path.join(base, "One broken"), []
    mz_game(folder, **{"data/Items.json": secret})
    _p, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    check("a single unreadable file: said in the log and left as it is, the others are translated",
          completed and outcome["outcome"].code == "OK" and read(folder, "data/Items.json") == secret
          and any("is not readable" in x and "Items.json" in x for x in log))


def test_guard(base):
    folder = os.path.join(base, "Guard", "data")
    names = {"Potion", "Iron Sword", "Yes", "Guard", "Fire", "Elder", "Holy Water"}
    commands = [command(356, "ShopAdd iron sword 3"), command(108, "the Guard walks"), command(108, "<Icon: Fire>"),
                command(357, "P", "x", "x", {"a": "[\"Holy Water\"]"}), command(355, "f('Elder')")]
    f = one_file(folder, "CommonEvents.json", records([None, {"id": 1, "name": "", "list": commands + END}]))
    found = rpg.code_names(names, [f], os.path.join(base, "Guard"), [])
    check("names looked up by plugin commands (any case), tags of the comments and scripts; not those in a comment's "
          "sentence (%s)" % sorted(found), found == {"Iron Sword", "Fire", "Holy Water", "Elder"})
    # the forms of the popular plugins: a name on each line between two tags, also in comments; names with an
    # apostrophe, a bracket, a colon, many words; the script of an event's own route
    names = {"Potion", "Iron Ore", "Goblin", "Hero's Sword", "Thief's Gloves", "Key (Rusty)", "Skill Book: Fire",
             "Ring of the Seven Kings of Old", "Lantern", "Dagger", "Water", "King's Crown"}
    notes = ["<Synthesis Ingredients>\nitem potion: 2\nIRON ORE: 3\n</Synthesis Ingredients>",
             "<Require: Key (Rusty)>", "<Learn: Skill Book: Fire>", "<Need Ring of the Seven Kings of Old>",
             "<Help Description>\nA good dagger of the old kings, cooled in the lake's water.\n</Help Description>"]
    items = [dict(item(n + 1, "x"), note=x) for n, x in enumerate(notes)]
    f = one_file(folder, "Items.json", records([None] + items))
    commands = [command(108, "<Drops>"), command(408, "Goblin 50%"), command(408, "</Drops>")]
    walk = event(1, "", commands + END)
    walk["pages"][0]["moveRoute"]["list"].insert(0, {"code": 45, "parameters": ["this.wants('Lantern')"]})
    g = one_file(folder, "Map001.json", map_file("", [None, walk]))
    write(os.path.join(base, "Guard"), {
        "js/plugins/Shop.js": "var a = \"Hero's Sword\"; var b = 'Thief\\'s Gloves'; // the King of the Crown"})
    found = rpg.code_names(names, [f, g], os.path.join(base, "Guard"), [])
    check("names between two tags (also in the comments), with apostrophes, brackets or many words, in the route of an "
          "event; not those of a description (still translated: %s)" % sorted(names - found),
          names - found == {"Dagger", "Water", "King's Crown"})
    start = time.time()
    rpg._CONDITION.search("Go " + "if(a=1) " * 23 + "z")
    check("many conditions after a choice do not block the reading", time.time() - start < 1
          and rpg._CONDITION.search("Leave if(s[3]) en(v[2]>1)").group() == " if(s[3]) en(v[2]>1)"
          and not rpg._CONDITION.search("Open(a=1)"))
    choice = [command(356, "ShopAdd iron sword 3"),
              command(102, ["Yes", "Leave if(s[3])", "Elder"], 1, 0, 2, 0)]
    f = one_file(folder, "CommonEvents.json", records([None, {"id": 1, "name": "", "list": choice + END}]),
                 {"keep": ["Yes", "Elder"]})
    f_texts = [t for _, t in f.texts()]
    pos = [p for p, t in f.texts() if t == "Leave"]
    check("choices: plain answers are translated anyway, a plugin's condition stays (%s)" % f_texts,
          f_texts == ["Yes", "Leave"] and f.arrange(pos[0], "Vattene", rpg.Ruler()) == "Vattene if(s[3])")


def test_folders(base):
    """Where the game is in the folder chosen by the player, and where its program is."""
    def run(folder):
        log = []
        path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
        profile = json.load(open(path, encoding="utf-8")) if path else {}
        return completed, outcome["outcome"], os.path.normcase(profile.get("game_folder", "")), log, profile

    # Electron: the program is two folders above the texts
    folder = os.path.join(base, "Tale")
    mz_game(os.path.join(folder, "resources", "app"), **{"Game.exe": None, "nw.dll": None})
    write(folder, {"Tale.exe": b"MZ", "LICENSE.electron.txt": "x"})
    before = fingerprints(folder)
    real, computer.windows_processes = computer.windows_processes, lambda: [os.path.join(folder, "Tale.exe")]
    try:
        completed, e, _game, _log, _p = run(folder)
        check("program above the texts (Electron): the open game is noticed, nothing written (%s)" % e.code,
              not completed and e.code == "GAME_OPEN" and all(fingerprints(folder)[n] == before[n] for n in before))
    finally:
        computer.windows_processes = real
    completed, e, game, _log, _p = run(os.path.join(folder, "resources", "app"))
    check("with the game closed it is translated, also choosing the inner folder", completed and e.code == "OK"
          and game == os.path.normcase(folder.replace(os.sep, "/")))
    automatic.restore(folder, lambda _m: None, outcome={})
    check("and restored identical", fingerprints(folder) == before)

    # the engine of MV draws the messages one letter at a time, the one of MZ does not
    folders = [os.path.join(base, n) for n in ("Letters MV", "Letters MZ")]
    mv_game(folders[0])
    mz_game(folders[1])
    asked = [[p.code for p in automatic.preflight_checks(f, "fake", "translate", "auto", a) if p.code == "WRITING"]
             for f in folders for a in ("he", "it")]
    check("Hebrew in MV: asked before starting; not in MZ, nor for Italian", asked == [["WRITING"], [], [], []])

    # a copy of www/ made by the player is not another game
    folder = os.path.join(base, "Harbor Copy")
    mv_game(folder)
    mv_game(os.path.join(folder, "backup"))
    copied = {n: h for n, h in fingerprints(folder).items() if n.startswith("backup/")}
    completed, e, _game, log, _p = run(folder)
    check("a copy of the game inside its folder: the game is translated, the copy stays as it is",
          completed and e.code == "OK" and any("Other copies" in x and "backup/www" in x for x in log)
          and {n: h for n, h in fingerprints(folder).items() if n.startswith("backup/")} == copied)

    # never with the generic rules, however deep the game is
    folder = os.path.join(base, "Deep")
    mv_game(os.path.join(folder, "a", "b", "c", "d", "Harbor"))
    completed, e, _game, _log, profile = run(folder)
    check("a game some folders below the chosen one: its own procedure (%s)" % sorted(
        {v["format"] for v in profile.get("file", [])}), completed and {v["format"] for v in profile["file"]} == {
            "rpgmaker", "web-ui"})
    folder = os.path.join(base, "Too deep")
    mv_game(os.path.join(folder, *"abcdefghi", "Harbor"))
    before = fingerprints(folder)
    completed, e, _game, _log, _p = run(folder)
    check("too many folders below: said, and nothing written (%s)" % e.code,
          not completed and e.code == "WRONG_FOLDER" and fingerprints(folder) == before)

    # packed by a program that is not recognized: MV's saved games tell it is not an old RPG Maker
    folder = os.path.join(base, "Packed")
    write(folder, {"Adventure.exe": b"MZ" + b"\0" * 5000, "Setup.exe": b"MZ", "www/save/config.rpgsave": "N4Ig"})
    completed, e, _game, _log, _p = run(folder)
    check("only the saved games of MV next to the program: packed, not 'an older RPG Maker' (%s...)" % e.reason[:55],
          not completed and e.code == "NOT_SUPPORTED" and "Adventure.exe" in e.reason and "XP" not in e.reason)

    # the old experimental procedure had the outer folder in its profile, and its script in the page
    folder = os.path.join(base, "Library", "Harbor Outer")
    inner = os.path.join(folder, "Harbor Inner")
    mv_game(inner)
    before = fingerprints(folder)
    candidates, _ = scan.scan_folder(folder, lambda _m: None)
    profile = scan.create_profile("harbor-outer", folder, candidates, "en", "it", "fake",
                                  ["Harbor Inner/www/index.html"], log=lambda _m: None)
    path = os.path.join(automatic.profiles_folder(), "harbor-outer.json")
    scan.save_json(path, profile)
    project.Project(path, lambda _m: None, test=True).translate(create_backend("fake", lambda _m: None))
    page = "Harbor Inner/www/index.html"
    script = "Harbor Inner/www/patchsmith-traduzione.js"
    injected = b"RPGMAKER = /*__RPGMAKER__*/false" in read(folder, script)
    completed, e, game, _log, _p = run(folder)
    after = fingerprints(folder)
    check("old experimental translation registered with the outer folder: its script is replaced by the new one",
          injected and completed and game.endswith("harbor inner") and b"RPGMAKER = true" in read(folder, script)
          and all(n.startswith("Harbor Inner/www/data/") or n in (page, script) or ".patchsmith-" in n
                  for n in after if after[n] != before.get(n)))
    automatic.restore(folder, lambda _m: None, outcome={})
    check("and Restore originals gives back the game as it was", fingerprints(folder) == before)


def typed(base, number, commands, before=(), party=()):
    """(words, {text: those kept in it}) that the player has to type, in a game with these commands."""
    folder = os.path.join(base, "Game %d" % number)
    mv_game(folder, [None, event(1, "Talk", list(before) + END), event(2, "Door", list(commands) + END)])
    system_ = data_of(folder, "www/data/System.json")
    write(folder, {"www/data/System.json": compact(dict(system_, partyMembers=list(party)))})
    found = rpg.analyse(folder, os.path.join(folder, "www"), "MV").typed
    return (found["words"], {t: w for t, w in found["kept"]}) if found else ([], {})


def test_typed(base):
    """The words that the player has to type: the name of a character that the events ask for and compare."""
    ask, door = command(303, 2, 12), command(111, 4, 2, 1, "moonlight")

    def script(code, number=111):
        return command(number, 12, code) if number == 111 else command(number, code)
    cases = (  # commands, sentences, party, words
        ([ask, door], (), [1], ["moonlight"]), ([ask, door, command(111, 4, 2, 1, "")], (), [1], ["moonlight"]),
        ([ask, script("$gameActors.actor(2).name().toLowerCase() === 'moonlight'")], (), [1], ["moonlight"]),
        ([ask, script("\"Old Oak\" == $gameActors.actor( 2 ).name()")], (), [1], ["Old Oak"]),
        ([ask, script("['oak', \"elm\"].includes($gameActors.actor(2).name().trim())")], (), [1], ["elm", "oak"]),
        ([ask, script("if ($gameActors.actor(2)._name != 'oak') {", 355)], (), [1], ["oak"]),
        # the hero, the name of a character, numbers; a comparison without anything typed, or with another character
        ([ask, door], (), [1, 2], []), ([ask, command(129, 2, 0, 1), door], (), [1], []),
        ([ask, door], message("Your name is \\N[2], then."), [1], []), ([door], (), [1], []),
        ([ask, door], [command(101, "", 0, 0, 2, "\\N[2]"), command(401, "Hello, my old friend.")], [1], []),
        ([ask, door, command(102, ["\\n[2]!", "No"], 1, 0, 2, 0)], (), [1], []),
        ([ask, command(111, 4, 2, 1, "A")], (), [1], []),
        ([ask, command(111, 4, 2, 1, "harold"), command(111, 4, 2, 1, "1234")], (), [1], []),
        ([ask, command(111, 4, 1, 1, "moonlight"), command(111, 4, 2, 0)], (), [1], []),
        ([ask, script("$gameActors.actor(3).name() == 'oak' && $gameVariables.value(2) == 'elm'")], (), [1], []))
    wrong = [(n, words) for n, (commands, before, party, words) in enumerate(cases)
             if typed(base, n, commands, before, party=party)[0] != words]
    check("the words that the player has to type, not the name of the hero (wrong: %s)" % wrong, not wrong)
    says = ("Say the word \\C[2]Lantern\\C[0], my friend.", "I lost my \\C[3]lantern\\C[0] near the lake.",
            "\\.An old lantern\\. is on the table.", "He needs a lantern to read.", "Without a lantern it is dark.")
    sentences = [c for t in says for c in message(t)] + [command(102, ["Lantern", "Ask about it"], 1, 0, 2, 0)]
    words, kept = typed(base, 50, [ask, command(111, 4, 2, 1, "lantern")], sentences, party=[1])
    check("they stay as they are in the sentences that say what to type, not in the others nor in a choice (%r)" % kept,
          words == ["lantern"] and kept == {says[0]: ["Lantern"], says[1]: ["lantern"]})

    folder = os.path.join(base, "Cellar")
    clue = ["The old captain whispered: the password of the cellar", "is moonlight. Do not forget it."]
    mv_game(folder, [None, event(1, "Captain", message(*clue) + END), event(2, "Door", [
        ask, door, *message("The door opens with a long creak.", indent=1), command(0, indent=1), command(412)] + END)])
    before, real, log = fingerprints(folder), Fake.translate_lines, []
    Fake.translate_lines = lambda self, lines, *a, **k: [
        r and r.replace("moonlight", "chiaro di luna") for r in real(self, lines, *a, **k)]
    try:
        _path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", log.append)
    finally:
        Fake.translate_lines = real
    e, events = outcome["outcome"], data_of(folder, "www/data/Map001.json")["events"]
    shown = " ".join(c["parameters"][0] for c in events[1]["pages"][0]["list"] if c["code"] == 401)
    check("a game with a password: the clue keeps it (%s), and the final window says to write it in the original "
          "language, without saying the word" % shown, (
              completed and e.code == "OK" and "is moonlight. Do not" in shown
              and e.extra["typed"] == automatic.NOTE_TYPED % "English (en)" and e.extra["typed"] in log[-2]
              and e.extra["typed"] in outcomes.window(e)["text"] and "moonlight" not in outcomes.window(e)["text"]
              and not any("moonlight" in r for r in log if not r.startswith(DETAIL))
              and [c for c in events[2]["pages"][0]["list"] if c["code"] in (303, 111)] == [ask, door]))
    outcome = {}
    automatic.reapply(folder, lambda _m: None, test=True, outcome=outcome)
    check("... also after Reapply", outcome["outcome"].extra.get("typed") == e.extra["typed"])
    automatic.restore(folder, lambda _m: None, outcome={})
    check("... and Restore originals gives back the game as it was", fingerprints(folder) == before)


def test_in_part(base):
    """A game that someone has already translated into the chosen language, but not all of it."""
    pairs = [("昔、この村に一人の勇者がいた。", "Long ago, there was a hero in this village."),
             ("こんにちは、旅の人。", "Hello there, traveler."), ("宿屋はあっちだよ。", "The inn is over there."),
             ("今夜は嵐になりそうだ。", "It looks like there will be a storm tonight."),
             ("洞窟の鍵は老人が持っている。", "The old man has the key to the cave."),
             ("妹を助けてくれてありがとう。", "Thank you for saving my sister."),
             ("もう少しで港に着くぞ。", "We will reach the harbor soon."),
             ("誰かが扉をたたいている。", "Someone is knocking at the door."),
             ("地図をなくしてしまった。", "I have lost my map."),
             ("昔のことは忘れてくれ。", "Please forget about the past.")]

    def game(name, english, left=0):
        folder = os.path.join(base, name)
        lines = [en if i < english else ja for i, (ja, en) in enumerate(pairs)]
        mv_game(folder, [None, event(1, "a", [c for t in lines for c in message(t)] + END)])
        write(folder, {"www/data/Items.json": records([None] + [item(
            i + 1, name if i >= left else "Herb %s" % "ABCDEFGHIJKL"[i]) for i, name in enumerate(
                "薬草 毒消し 聖水 木の剣 鉄の剣 革の盾 銀の鍵 古い地図 赤い宝石 魔法の杖 黒い羽 手紙".split())])})
        return folder

    def shown(folder):
        return [c["parameters"][0] for c in data_of(folder, "www/data/Map001.json")["events"][1]["pages"][0]["list"]
                if c["code"] == 401] + [i["name"] for i in data_of(folder, "www/data/Items.json")[1:]]

    folder, log = game("Half", 7), []
    before, texts = fingerprints(folder), shown(folder)
    wanted = [t if t.isascii() else "[en] " + t for t in texts]
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "en", "fake", log.append)
    e = outcome["outcome"]
    check("a game half in English: only what is in Japanese is translated", completed and shown(folder) == wanted)
    check("... the log says it, and the English texts are not counted as left", e.code == "OK" and e.remaining == 0
          and any("already in English (en): I only translate the " in r and "still in Japanese (ja)" in r for r in log)
          and "English" not in " ".join(e.remaining_examples))
    check("... nor are they in \"Fix translations\"", "Hello there, traveler." not in {
        x.text for x in corrections.load(path, test=True).entries} and corrections.load(path, test=True).orig == "ja")
    fixed = pairs[8][0]
    project.Project(path, lambda _m: None, test=True).fix({fixed: "I can't find my map."})
    wanted[8] = "I can't find my map."
    outcome = {}
    automatic.reapply(folder, lambda _m: None, test=True, outcome=outcome)
    check("Reapply does the same, with the correction", shown(folder) == wanted
          and outcome["outcome"].code == "OK" and outcome["outcome"].remaining == 0)
    _path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "en", "fake", lambda _m: None)
    check("... and so does translating it again", shown(folder) == wanted and outcome["outcome"].code == "OK")
    automatic.restore(folder, lambda _m: None, outcome={})
    check("... and Restore originals gives back the game as it was", fingerprints(folder) == before)
    folder = game("Whole", 7)
    automatic.analyze_and_translate(folder, "ja", "en", "fake", lambda _m: None)
    now = shown(folder)
    automatic.analyze_and_translate(folder, "auto", "en", "fake", lambda _m: None)
    check("a game translated before from Japanese keeps all its translations", shown(folder) == now
          and now[1] == "[en] Hello there, traveler.")
    folder, places = os.path.join(base, "Spanish"), "village castle river tower forest harbor bridge inn".split()
    english = ["You have to go to the %s %s." % (p, t) for p in places for t in ("now", "today", "at night", "with me")]
    spanish = ["No es para ti, pero lo puedes ver en la %s %s." % (p, t) for p in ("torre", "casa", "cueva", "plaza")
               for t in ("ahora", "hoy", "de noche", "conmigo", "mañana", "también")]
    mv_game(folder, [None, event(1, "a", [c for t in [*english, *spanish, "Hola"] for c in message(t)] + END)])
    _path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "en", "fake", log.append)
    e, now = outcome["outcome"], shown(folder)
    check("partly in English, partly in Spanish: only the sentences surely in Spanish are translated, and the player "
          "is told", completed and "[en] You" not in " ".join(now) and "Hola" in now
          and " ".join(now).count("[en] No es para ti") == len(spanish) == e.translated_items
          and e.code == "PARTIAL" and e.remaining == 0 and log[-1] == "Partly done. " + e.reason
          and e.reason == automatic.LEFT_IN_PART % ("English (en)", "Spanish (es)"))
    folder, says = os.path.join(base, "German"), [
        "\\n<Mutter>Guten Morgen! Hast du nicht gut geschlafen?", "\\n<Anna>Ich war mit dem Bäcker auf dem Markt.",
        "\\n<Bäcker>Das ist nicht für dich, und sie weiß es."] + [
            "Ich weiß es nicht, und du bist %s auch nicht der König." % t for t in ("heute", "morgen", "jetzt", "hier")]
    mv_game(folder, [None, event(1, "a", [c for t in says for c in message(t)] + END)])
    automatic.analyze_and_translate(folder, "de", "it", "fake", lambda _m: None)
    names = re.findall(r"n<([^>]*)>", " ".join(shown(folder)))
    check("the names in the messages of a game in German: the ordinary words, not the people (%s)" % names,
          [n.startswith("[it] ") for n in names] == [True, False, True])
    folder = game("Few", 10, 9)
    texts = shown(folder)
    _path, _completed, outcome = automatic.analyze_and_translate(folder, "auto", "en", "fake", lambda _m: None)
    check("a game in English with three Japanese texts: nothing to do, and they stay as they are",
          outcome["outcome"].code == "NOTHING_TO_DO" and shown(folder) == texts)


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    test_text()
    test_file(os.path.join(base, "files"))
    test_guard(base)
    test_mv(base)
    test_experimental(base)
    test_external(os.path.join(base, "external"))
    test_mz(base)
    test_refused(os.path.join(base, "refused"))
    test_folders(os.path.join(base, "folders"))
    test_typed(os.path.join(base, "typed"))
    test_in_part(os.path.join(base, "in part"))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
