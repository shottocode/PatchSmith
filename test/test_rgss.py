"""RPG Maker XP, VX and VX Ace (ruby_marshal, adapter_rgss).

Usage: python -I test/test_rgss.py <test_folder_that_does_not_exist>
- Marshal: bytes written by Ruby read and written again identical (links to objects and symbols, encodings, numbers);
  cut, changed or endless files refused without a crash;
- each version, full flow with the fake translator: the files are compared with those that Ruby would write for the
  same game translated (fake_rgss), so nothing else changes; messages on more lines (XP: another message after four),
  choices and their labels, names that the scripts look up, notes, switches, scripts, files; second run, Reapply,
  Check, game update, Restore originals;
- the words of the menus in the script Vocab: only the plain strings of its constants;
- the words that the player has to type, which stay in their clues;
- fonts: the letters they lack; a text without a known encoding stays;
- refused with the reason: encrypted archives, a font without the alphabet, data without scripts, two games, 2000/2003.
"""
import json
import os
import random
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_rgss as fake  # noqa: E402
import test_rpgmaker as mv  # noqa: E402
from fake_rgss import Obj, Text, command, message, record  # noqa: E402
from patchsmith import (adapter_rgss as rgss, adapter_rpgmaker as rpg, auto as automatic, checks,  # noqa: E402
                        project, ruby_marshal as ruby)
from patchsmith.backend import Fake  # noqa: E402
from test_rpgmaker import ASCII, OUTCOMES, check, fingerprints, read, write  # noqa: E402


def analyze(folder, dest="it", log=None):
    log = [] if log is None else log
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", dest, "fake", log.append)
    return path, completed, outcome["outcome"]


# --- Marshal ---------------------------------------------------------------------------------------------------------

RUBY = [  # (what Ruby 1.9 or 1.8 writes, what it is)
    (b"\x04\b[\aI\"\x06a\x06:\x06ET@\x06", 's = "a"; [s, s]'),
    (b"\x04\b[\af\b1.5@\x06", "f = 1.5; [f, f]"),
    (b"\x04\b[\ni\x00i\x06i\xf5i\x7fi\x01\xc8", "[0, 1, -6, 122, 200]"),
    (b"\x04\b[\bi\x02\xe8\x03i\xfe\x18\xfci\x04\xff\xff\xff?", "[1000, -1000, 2**30 - 1]"),
    (b"\x04\bl+\b\x00\x00\x00\x00\x01\x00", "2**32"),
    (b"\x04\b{\x06:\x06a;\x00", "{a: :a}"),
    (b"\x04\b}\x06i\x06i\ai\x00", "h = Hash.new(0); h[1] = 2"),
    (b"\x04\bo:\x0bObject\x06:\x07@x@\x00", "an object that contains itself"),
    (b"\x04\bI:\x07\xc3\xa8\x06:\x06ET", "a symbol with an accent"),
    (b"\x04\bI/\x06a\x00\x06:\x06EF", "/a/"),
    (b"\x04\bS:\x06P\x06:\x06xi\x06", "a struct"),
    (b"\x04\bc\x0bString", "a class"),
    (b"\x04\bIu:\x06T\x08abc\x06:\x06ET", "_dump with an encoding"),
    (b"\x04\bU:\x06T[\x06i\x06", "marshal_dump"),
    (b"\x04\bIC:\x06S\"\x06a\x06:\x06ET", "a subclass of String"),
    (b"\x04\b[\x07e:\x06M\"\x06a@\x06", "a string extended by a module"),
]


def test_marshal():
    ok = [ruby.dump(*ruby.load(raw)) == raw for raw, _ in RUBY]
    check("Marshal: %d values written by Ruby come back identical (%s)" % (
        len(RUBY), [what for good, (_, what) in zip(ok, RUBY) if not good]), all(ok))
    numbers = [0, 1, -1, 122, 123, -123, -124, 255, 256, -256, -257, 65535, 65536, -65536, -65537, 2 ** 30 - 1]
    raw = fake.dump(numbers)
    check("integers of every length", [x for x in ruby.load(raw)[0].value] == numbers and ruby.dump(
        *ruby.load(raw)) == raw)
    same = Text("Potion")
    raw = fake.dump([same, fake.table(2, 2), same, Obj("RPG::Item", name=same), "è", b"\x82\xa0", 0.5])
    tree, tail = ruby.load(raw + b"more")
    check("the same object twice is one object; an object with its own _dump is numbered after its content; the bytes "
          "after the value stay", tree.value[0] is tree.value[2] is tree.value[3].get("name") and tail == b"more"
          and ruby.dump(tree, tail) == raw + b"more")
    check("texts: UTF-8, also without a mark (XP and VX); other bytes are not a text",
          [ruby.text(tree.value[i]) for i in (0, 4, 5, 6)] == ["Potion", "è", None, None]
          and ruby.text(ruby.load(b"\x04\bI\"\x07\x82\xa0\x06:\rencoding\"\x0eShift_JIS")[0]) == "あ")
    damaged = []
    source = fake.dump(fake.game_map("VX Ace", {1: fake.event(1, "A", message("VX Ace", "One", "Two"))}, "Town"))
    generator = random.Random(4)
    cut = [source[:n] for n in range(0, len(source), 7)]
    for _ in range(600):
        changed = bytearray(source)
        for _ in range(3):
            changed[generator.randrange(2, 400)] = generator.randrange(256)
        cut.append(bytes(changed))
    cut += [b"", b"\x04", b"\x04\b", b"\x04\t0", b"\x04\b" + b"[\x06" * 5000, b"\x04\b[\x04\xff\xff\xff\x7f0"]
    for raw in cut:
        try:
            tree, tail = ruby.load(raw)
            ruby.dump(tree, tail)
        except ruby.MarshalError:
            damaged.append(raw)
    check("cut, changed or endless files: refused, never a crash (%d of %d refused)" % (len(damaged), len(cut)),
          len(damaged) > len(source) // 7 and all(x in damaged for x in cut[-6:]))


# --- a game of each version ------------------------------------------------------------------------------------------

LONG = "The lighthouse keeper told me that he saw a strange light above the water, right before the wind began."
FOUR = ["The ships have not come back since", "the last storm, and nobody in town",
        "knows why. Some people say that a", "monster lives under the old bridge."]
MAIN = "begin\n  $scene = Scene_Title.new\nrescue Errno::ENOENT\n  print(\"No file\")\nend\n"
ITEMS_CODE = ("module Shop\n  SPECIAL = 'Magic Lamp'\n  # the \"Rope\n  def buy(item) item.name == \"Rusty Key\" end\n"
              "end\n")
VOCAB = '''#==============================================================================
# ** Vocab
#==============================================================================

module Vocab

  # Shop Screen
  ShopBuy         = "Buy"
  ShopSell        = 'Sell it'   # "Sell"
  PartyName       = "%s's Party"
  Quoted          = "He says \\"Stop!\\" and leaves."
  Victory         = "%s has won %d coins!"
  ExpTotal        = "Exp"
  Cursor          = "Cursor_Big"
  LogoFile        = "Graphics/Logo"
  Greeting        = "Hello #{$game_party.leader}"
  Lines           = "First line\\nSecond line"
  Lists           = ["One word", "Two words"]
  if $JAPANESE
    Choice        = "One of two"
  else
    Choice        = "Two of two"
  end
  Colon           = " Score: "
  SpecialItem     = "Magic Lamp"
=begin
  Old             = "Not used"
=end

  # Basic Status
  def self.basic(basic_id)
    $data_system.terms.basic[basic_id]
  end

  module Inner
    Deep          = "Deep inside"
  end
  Last            = "The end"
end
Title             = "Outside"
'''


def names_font(family, chars=ASCII, width=0.5):
    """A font with a name, as Windows wants it (see test_rpgmaker.font)."""
    data = mv.font(chars, width)
    name = family.encode("utf-16-be")
    table = struct.pack(">HHH6H", 0, 1, 18, 3, 1, 0x409, 1, len(name), 0) + name
    count = struct.unpack_from(">H", data, 4)[0]
    head = struct.pack(">IHHHH", 0x00010000, count + 1, 0, 0, 0)
    for k in range(count):
        tag, crc, start, length = struct.unpack_from(">4sIII", data, 12 + 16 * k)
        head += struct.pack(">4sIII", tag, crc, start + 16, length)
    return head + struct.pack(">4sIII", b"name", 0, len(data) + 16, len(table)) + data[12 + 16 * count:] + table


# the words that RPG Maker puts in every game have their translation ready (without "à", which the font lacks)
READY = {"Attack": "Attacco", "Equip": "Equipaggia", "Level": "Livello", "New Game": "Nuova partita", "Fire": "Fuoco",
         "Magic": "Magia", "Heavy Armor": "Armatura pesante", "Agility": "Agilita'", "Weapon": "Arma",
         "Fight": "Combatti"}


def system(version, translated=False):
    def t(text):
        return Text(READY.get(text, "[it] " + text) if translated else text)
    values = {"magic_number": 1234, "party_members": [1], "elements": [None, Text("Fire")],
              "switches": [None, Text("Talked With Sailor")], "variables": [None, Text("Number Of Ships")],
              "title_bgm": fake.audio("Sea Theme")}
    if version == "XP":
        values.update(title_name=Text("Castle View"), words=Obj(
            "RPG::System::Words", gold=t("Gold"), hp=Text("HP"), str=t("Strength"), attack=t("Attack"),
            equip=t("Equip")))
        return Obj("RPG::System", **values)
    if version == "VX":
        values.update(terms=Obj("RPG::System::Terms", level=t("Level"), level_a=Text("Lv"), gold=Text("G"),
                                new_game=t("New Game")))
        return Obj("RPG::System", **values)
    values.update(elements=[Text(""), t("Fire")], skill_types=[None, t("Magic")], weapon_types=[None, t("Long Sword")],
                  armor_types=[None, t("Heavy Armor")], currency_unit=Text("G"), game_title=Text("Harbor Tales"),
                  title1_name=Text("Castle View"), terms=Obj(
                      "RPG::System::Terms", basic=[t("Level"), Text("Lv"), Text("HP")], params=[t("Agility")],
                      etypes=[t("Weapon")], commands=[t("Fight"), Text("")]))
    return Obj("RPG::System", **values)


def items(translated=False, more=()):
    def t(text):
        return "[it] " + text if translated else text
    return [None, record("Item", 1, t("Potion"), t("Restores a little health."), icon_name="Potion Red",
                         price=50),
            record("Item", 2, "Rusty Key", t("An old key."), icon_name="Key"),
            record("Item", 3, "Magic Lamp", "", icon_name="Lamp"),
            record("Item", 4, "-----Books-----", "", icon_name=""),
            record("Item", 5, b"\x96\xf2\x91\x90", b"\x89\xf1\x95\x9c", icon_name="")] + [
                record("Item", 6 + i, t(x), "", icon_name="") for i, x in enumerate(more)]


def talk(version, lines, choices, more=()):
    """A sailor who speaks and asks; 'lines': of the first message, 'more': commands at the end."""
    return message(version, *lines, face="Actor One") + [
        command(102, [Text(c) for c in choices], 0), command(402, 0, choices[0]), command(0, indent=1),
        command(402, 1, choices[1]), command(0, indent=1), command(404),
        command(355, "name = \"Silver Sword\""), command(655, "print(\"It works well enough\")"),
        command(108, "A note of the author"), command(231, 1, "Harbor At Night", 0, 0),
        command(122, 5, 5, 0, 4, "\"Hello World\""), command(118, "Start Again")] + list(more)


def files(version, first, second, choices, more=(), items_=None, system_=None, name="Harbor Town", vocab=VOCAB,
          code=ITEMS_CODE, font="Harbor Font", troop="Goblin*2"):
    sources = [("Vocab", vocab if version != "XP" else "# nothing"), ("Shop", code), ("Main", (
        "Font.default_name = [\"%s\", \"Another One\"]\n" % font if version != "XP" else "Font.default_name = \"%s\"\n"
        % font) + MAIN)]
    return {
        "Data/System": system_ or system(version), "Data/Items": items_ or items(),
        "Data/Scripts": fake.scripts(sources), "Data/MapInfos": {1: Obj("RPG::MapInfo", name=Text("The Old Harbor"))},
        "Data/Actors": [None, Obj("RPG::Actor", id=1, name=Text("Harold"), character_name=Text("Hero"), **(
            {"nickname": Text(first and "Captain" if not system_ else "[it] Captain"),
             "description": Text("He knows the sea." if not system_ else "[it] He knows the sea.")}
            if version == "VX Ace" else {}))],
        "Data/Troops": [None, Obj("RPG::Troop", id=1, name=Text(troop), members=[], pages=[])],
        "Data/Animations": [None, Obj("RPG::Animation", id=1, name=Text("Fire Two"))],
        "Data/Map001": fake.game_map(version, {
            1: fake.event(1, "Guard Of The Gate", talk(version, first, choices, more)),
            3: fake.event(3, "EV003", message(version, *second)),
            4: fake.event(4, "EV004", [])}, name),
        "Fonts/Harbor.ttf": names_font("Harbor Font"), "Graphics/Titles/Castle View.png": b"\x89PNG", "Game.rgssad.txt":
        b"not an archive"}


def messages(folder, name="Data/Map001", number=1):
    """[[lines of a message]] of an event of the map, read from the file."""
    extension = next(e for e in fake.EXTENSIONS.values() if os.path.exists(os.path.join(folder, name + e)))
    tree, _ = ruby.load(read(folder, name + extension))
    page = next(v for k, v in tree.get("events").value if k == number).get("pages").value[0]
    output = []
    for c in page.get("list").value:
        values = [ruby.text(v) for v in c.get("parameters").value]
        if c.get("code") == 101:
            output.append(values[:1] if extension == ".rxdata" else [])
        elif c.get("code") == 401:
            output[-1].append(values[0])
    return output


def test_version(base, version):
    folder, original = os.path.join(base, version), os.path.join(base, "original", version)
    extension = fake.EXTENSIONS[version]
    head = "\\c[6]Old Sailor\\c[0]"
    game = files(version, [head] + FOUR[:3], ["Hello there!"], ["Yes", "Ask about the storm"],
                 message(version, *FOUR, LONG[:34]) if version != "XP" else message(version, *FOUR))
    fake.game(folder, version, game)
    fake.game(original, version, game)
    before, log = fingerprints(folder), []
    path, completed, e = analyze(folder, log=log)
    profile = json.load(open(path, encoding="utf-8")) if path else {}
    settings = profile.get("rpgmaker") or {}
    check("%s: translated (%s %s); font of the scripts, in the folder Fonts" % (version, e.code, e.reason),
          completed and e.code == "OK" and e.engine == "rpgmaker" and settings.get("version") == version
          and settings["font"] == "Fonts/Harbor.ttf")
    after = fingerprints(folder)
    touched = sorted(n for n in before if after[n] != before[n])
    names = {"Items", "System", "Map001"} | ({"Scripts"} if version != "XP" else set()) | (
        {"Actors"} if version == "VX Ace" else set())
    check("%s: only the files with texts change (%s)" % (version, ", ".join(n[5:] for n in touched)),
          set(touched) == {"Data/%s%s" % (n, extension) for n in names})
    rows = messages(folder)
    ruler = rpg.Ruler(settings, rpg.font_widths(os.path.join(folder, "Fonts/Harbor.ttf")))
    words = " ".join(x for r in rows for x in r[r is rows[0]:]).replace("[it] ", "").split()
    check("%s: the sentences joined and wrapped again, at most four lines in XP (%s)" % (
        version, [len(r) for r in rows]), rows[0][0] == "[it] " + head and words == " ".join(
            FOUR[:3] + FOUR + ([LONG[:34]] if version != "XP" else [])).split()
          and (version != "XP" or max(map(len, rows)) <= 4)
          and all(ruler.text(x)[0] <= settings["window"]["message"] for r in rows for x in r))
    more = [c for r in rows[1:] for c in message(version, *r)]
    ready = files(version, rows[0], ["[it] Hello there!"], ["[it] Yes", "[it] Ask about the storm"], more,
                  items(True), system(version, True), "[it] Harbor Town")
    ready["Data/Scripts"] = ruby.load(read(folder, "Data/Scripts" + extension))[0]
    different = [n for n in ("Items", "System", "Map001", "Actors") if read(folder, "Data/" + n + extension)
                 != fake.dump(ready["Data/" + n], version == "VX Ace")]
    check("%s: the files are the ones Ruby would write for the translated game (different: %s)" % (version, different),
          not different)
    check("%s: the log says which names stay (%s)" % (version, [x for x in log if "stay" in x][:1]),
          any("Rusty Key" in x or "2 names stay" in x for x in log))

    check("%s: Check finds nothing wrong" % version, not checks.check(path, apply=False, log=lambda _m: None))
    _p, completed, _e = analyze(folder)
    check("%s: second run: the same files" % version, completed and fingerprints(folder) == after)
    automatic.reapply(folder, lambda _m: None, test=True)
    check("%s: Reapply: the same files" % version, fingerprints(folder) == after)
    log = []
    updated = fake.dump(items(more=["Golden Compass"]), version == "VX Ace")
    for d in (folder, original):
        write(d, {"Data/Items" + extension: updated})
    _p, completed, _e = analyze(folder, log=log)
    check("%s: game update: only the new text is translated" % version,
          completed and any("texts 1-1 of 1" in x for x in log) and read(folder, "Data/Items" + extension)
          == fake.dump(items(True, ["Golden Compass"]), version == "VX Ace"))
    automatic.restore(folder, lambda _m: None, outcome={})
    check("%s: Restore originals: every file identical" % version, fingerprints(folder) == fingerprints(original))


def test_name_boxes(base):
    """The names inside the codes of the plugins with the box of the name (\\n<Blacksmith>)."""
    for version in ("VX Ace", "XP"):
        folder = os.path.join(base, "boxes", version)
        says = [["\\n<Blacksmith>I can repair your sword by tomorrow."], ["\\n<Eileen>Nobody was at home."],
                ["\\nc<\\c[2]Blacksmith\\c[0]>...", "..."]]
        game = files(version, says[0], says[1], ["Yes", "No"], message(version, *says[2]))
        fake.game(folder, version, game)
        before = fingerprints(folder)
        _path, completed, e = analyze(folder)
        rows = [" ".join(r) for r in messages(folder) + messages(folder, number=3)]
        check("%s: the name in the box is translated if it is made of ordinary words (%s)" % (version, rows),
              completed and e.code == "OK" and "\\n<[it] Blacksmith>" in rows[0] and "repair your sword" in rows[0]
              and rows[1] == "\\nc<\\c[2][it] Blacksmith\\c[0]>... ..." and "\\n<Eileen>" in rows[2])
        automatic.restore(folder, lambda _m: None, outcome={})
        check("%s, names: Restore originals" % version, fingerprints(folder) == before)


def script_words(folder, extension):
    return [s for _node, s in rgss.sections(ruby.load(read(folder, "Data/Scripts" + extension))[0])]


def test_vocab(base):
    folder = os.path.join(base, "Words")
    fake.game(folder, "VX Ace", files("VX Ace", ["Hello."], ["Hi."], ["Yes", "Go away"]))
    raw = read(folder, "Data/Scripts.rvdata2")
    analyze(folder)
    found, _shop, _main = script_words(folder, ".rvdata2")
    changed = {a.split("=")[0].strip(): b.split("=", 1)[1].strip() for a, b in zip(
        VOCAB.split("\n"), found.split("\n")) if a != b}
    check("Vocab: only the constants that are a plain string (%s)" % ", ".join(changed), changed == {
        "ShopBuy": '"Compra"', "ShopSell": '"[it] Sell it"   # "Sell"', "PartyName": '"Gruppo di %s"',
        "Quoted": '"[it] He says \\"Stop!\\" and leaves."', "Victory": '"[it] %s has won %d coins!"',
        "Colon": '" [it] Score: "', "Last": '"[it] The end"'})
    before, after = ruby.load(raw)[0].value, ruby.load(read(folder, "Data/Scripts.rvdata2"))[0].value
    check("Vocab: the other scripts keep their compressed bytes",
          [s.value[2].value for s in before[1:]] == [s.value[2].value for s in after[1:]] and len(before) == 3)
    f = rgss.VocabFile(os.path.join(folder, "Data", "Scripts.rvdata2.patchsmith-originale"))
    pos = {f.key_of(p): p for p, _ in f.texts()}["vocab.Victory"]
    check("Vocab: values in another order or a missing one are refused; quotes and #{ in a translation are escaped",
          f.arrange(pos, "%d monete per %s!", None) is None and f.arrange(pos, "%s vince!", None) is None
          and f.arrange(pos, "%s vince %d monete!", None) and f.room(pos, None) is None
          and rgss._unquoted(rgss._quoted('#{a} \\ "b" #c')) == '#{a} \\ "b" #c'
          and "\\#{a}" in rgss._quoted("#{a}"))
    written = f.serialize({pos: 'Il "Re" #{x} %s \\ %d'})
    words = {n: t for n, _a, _b, t in rgss.vocab(rgss.sections(ruby.load(written)[0])[0][1])}
    check("Vocab: read back the same", words["Victory"] == 'Il "Re" #{x} %s \\ %d' and words["Quoted"].count('"') == 2)


def test_script_sentences(base):
    """Sentences written in the scripts, outside of Vocab: they stay as they are, and the player is told."""
    quests = ["Go to the lighthouse and talk with the keeper number %d." % i for i in range(30)]
    for name, code, told in (
            ("quests", "module Quests\n  ALL = [\n%s  ]\nend\n" % "".join('    "%s",\n' % q for q in quests), True),
            ("comments", "".join('# "%s"\n' % q for q in quests) + "=begin\n%s\n=end\n" % "\n".join(
                "'%s'" % q for q in quests), False),
            ("messages for the developers", "".join('raise "%s"\nmsgbox("%s")\n' % (q, q) for q in quests), False)):
        folder = os.path.join(base, "Scripts " + name)
        fake.game(folder, "VX Ace", files("VX Ace", ["Hello."], ["Hi."], ["Yes", "Go away"], code=ITEMS_CODE + code))
        e = analyze(folder)[2]
        check("sentences in the scripts, %s: %s" % (name, e.reason or e.code), e.written and not e.remaining
              and (e.code, e.reason) == (("PARTIAL", automatic.LEFT_IN_CODE) if told else ("OK", ""))
              and quests[0] in script_words(folder, ".rvdata2")[1])


def test_pieces(base):
    """Details of a file, without the whole flow."""
    def one(name, value, version="VX Ace", **settings):
        write(base, {name: fake.dump(value, version == "VX Ace")})
        return rgss.RgssFile(os.path.join(base, name), dict(rgss.default_settings(version), **settings), name)
    ruler = rpg.Ruler(rgss.default_settings("VX"))
    f = one("Skills.rvdata", [None, record("Skill", 1, "Fire", "It burns.", message1=" casts fire!")], "VX")
    long = "Una fiamma molto grande che colpisce tutti i nemici sullo schermo e li lascia senza forze per tre turni"
    check("VX: a description has a single line", f.arrange((1, "description"), "Brucia un nemico.", ruler)
          == "Brucia un nemico." and f.arrange((1, "description"), long, ruler) is None
          and f.room((1, "description"), ruler) > 20)
    f = one("Items.rvdata2", [None, record("Item", 1, "Book", "First line of it.\r\nThe second line.")])
    check("VX Ace: a description on two lines keeps the kind of line break it had",
          f.arrange((1, "description"), "Prima riga.\nSeconda riga.", ruler) == "Prima riga.\r\nSeconda riga.")
    f = one("CommonEvents.rvdata2", [None, Obj("RPG::CommonEvent", id=1, name=Text("Story"), list=[
        command(105, 2, False), command(405, "Many years ago the sea was calm"), command(405, "and people were happy."),
        command(320, 1, "the Captain"), command(324, 1, "The Brave One"), command(0)])])
    kinds = {f.units[p].kind for p, _ in f.texts()}
    lines = f.arrange(f.texts()[0][0], "Tanti anni fa il mare era calmo e la gente era felice e nessuno sapeva niente "
                      "della tempesta che stava per arrivare.", ruler)
    out = f.serialize({f.texts()[0][0]: lines})
    check("VX Ace: scrolling text, name and nickname given by an event (%d lines)" % len(lines),
          kinds == {"scroll", "actor", "nickname"} and len(lines) >= 3 and [
              ruby.text(c.get("parameters").value[0]) for c in ruby.load(out)[0].value[1].get("list").value
              if c.get("code") == 405] == lines)
    # only a backslash begins a code in these versions: a name between < and > takes its place on the line
    told = "Ho sentito che <Capitan Barbanera> e <Il Grande Mago> si incontreranno domani notte al faro."
    sizes = [rpg.Ruler({"version": v, "font_size": 24}).code("\\" + c, 1.0)[1] * 24
             for v in ("VX Ace", "MZ") for c in "{}"]
    check("VX Ace: \\{ and \\} change the letters by 8 pixels, not by 12 as in MV and MZ (%s)" % sizes,
          [round(x) for x in sizes] == [32, 16, 36, 12])
    for version in ("XP", "VX", "VX Ace"):
        settings = rgss.default_settings(version)
        rows, _ = rpg.wrap(told, settings["widths"]["message"], rpg.Ruler(settings))
        check("%s: <words> are measured, no line goes past the window (%s)" % (version, [len(x) for x in rows]),
              " ".join(rows) == told and max(map(len, rows)) * 0.5 <= settings["widths"]["message"])
    # an object used twice: changed in one place only, the other keeps the original
    same = Text("Twice the same text")
    f = one("Weapons.rvdata2", [None, Obj("RPG::Weapon", name=same, description=Text("")),
                                Obj("RPG::Weapon", name=same, description=Text(""))])
    out = ruby.load(f.serialize({(2, "name"): "Due volte lo stesso testo"}))[0].value
    check("a string that two objects share: only the chosen one changes",
          [ruby.text(x.get("name")) for x in out[1:]] == ["Twice the same text", "Due volte lo stesso testo"])
    # XP: a message that becomes longer goes on in another one, before the choices that follow it
    f = one("CommonEvents.rxdata", [None, Obj("RPG::CommonEvent", id=1, name=Text("Story"), list=message(
        "XP", *FOUR) + [command(102, [Text("Yes"), Text("No")], 2), command(0)])], "XP")
    out = f.serialize({f.texts()[0][0]: ["Riga %d" % i for i in range(6)]})
    codes = [(c.get("code"), ruby.text(c.get("parameters").value[0]) if c.get("code") in (101, 401) else None)
             for c in ruby.load(out)[0].value[1].get("list").value]
    check("XP: after four lines another message, then the choices", codes == [
        (101, "Riga 0"), (401, "Riga 1"), (401, "Riga 2"), (401, "Riga 3"), (101, "Riga 4"), (401, "Riga 5"),
        (102, None), (0, None)])
    for name, value in (("Items.rvdata2", Obj("RPG::Item", name=Text("x"))), ("Map002.rvdata2", [None]),
                        ("System.rvdata2", [1])):
        try:
            one(name, value)
            wrong = True
        except rpg.RpgMakerError:
            wrong = False
        check("a file of another form is refused (%s)" % name, not wrong)


def test_fonts(base):
    folder = os.path.join(base, "Accents")
    game = files("VX", ["He says: è vero!"], ["Hello there!"], ["Yes", "Go away"])
    fake.game(folder, "VX", game)
    before = fingerprints(folder)
    path, _completed, _e = analyze(folder)
    p = project.Project(path, lambda _m: None, test=True)
    p.memory["Hello there!"], p.memory["Yes"] = "Perché no? È così.", "Да, да"
    p.apply()
    choices = ruby.load(read(folder, "Data/Map001.rvdata"))[0]
    text = messages(folder, number=3)[0][0]
    check("letters that the font lacks: adapted, or the text stays in the original (%s)" % ascii(text),
          text in ("Perche' no? E' cosi'.", "Perche no? E cosi.") and "Да" not in ruby.dump(choices).decode(
              "utf-8", "replace") and p.last_apply["discarded"] == 1)
    automatic.restore(folder, lambda _m: None, outcome={})
    check("restored identical", fingerprints(folder) == before)

    folder = os.path.join(base, "Alphabet")
    fake.game(folder, "VX", game)
    before = fingerprints(folder)
    path, completed, e = analyze(folder, "ja")
    check("a font without the letters of the language: %s, nothing written" % e.code,
          path is None and e.code == "NOT_SUPPORTED" and "fonts" in e.reason and fingerprints(folder) == before)
    folder = os.path.join(base, "Unknown font")
    fake.game(folder, "VX", files("VX", ["Hello."], ["Hi."], ["Yes", "Go away"], font="Font Nobody Has"))
    path, completed, _e = analyze(folder)
    check("a font that is not on this PC: the game is translated, without a limit on the letters",
          completed and json.load(open(path, encoding="utf-8"))["rpgmaker"]["font"] == "")


def test_refused(base):
    def refused(name, *words, code="NOT_SUPPORTED"):
        folder = os.path.join(base, name)
        before = fingerprints(folder)
        path, completed, e = analyze(folder)
        check("%s: %s, not translated and nothing written (%s...)" % (name, e.code, e.reason[:70]),
              path is None and not completed and e.code == code and all(w in e.reason for w in words)
              and fingerprints(folder) == before)
    for version, archive in (("XP", "Game.rgssad"), ("VX", "Game.rgss2a"), ("VX Ace", "Game.rgss3a")):
        fake.game(os.path.join(base, "Encrypted " + version), version, {archive: b"RGSSAD\0\3" + b"\0" * 50})
        refused("Encrypted " + version, archive, "encrypted", "does not override the protections")
    game = files("VX Ace", ["Hello."], ["Hi."], ["Yes", "Go away"])
    fake.game(os.path.join(base, "Both"), "VX Ace", dict(game, **{"Game.rgss3a": b"RGSSAD\0\3" + b"\0" * 50}))
    refused("Both", "Game.rgss3a")
    fake.game(os.path.join(base, "No scripts"), "VX Ace", {k: v for k, v in game.items() if k != "Data/Scripts"})
    refused("No scripts", "(data)")
    fake.game(os.path.join(base, "Closed scripts"), "VX Ace", dict(game, **{"Data/Scripts": b"\x04\b[\x06"}))
    refused("Closed scripts", "Data/Scripts.rvdata2")
    write(os.path.join(base, "No data"), {"Game.exe": b"MZ", "RGSS102E.dll": b"MZ", "Game.ini": "[Game]\n"})
    refused("No data", "(Data)")
    for name in ("Chapter 1", "Chapter 2"):
        fake.game(os.path.join(base, "Two", name), "VX Ace", game)
    refused("Two", "2 RPG Maker games", code="WRONG_FOLDER")
    write(os.path.join(base, "Old"), {"RPG_RT.exe": b"MZ", "RPG_RT.ldb": b"\x0bLcfDataBase", "RPG_RT.ini": "[RPG_RT]\n",
                                      "Map0001.lmu": b"\x0aLcfMapUnit"})
    refused("Old", "2000 or 2003", "XP, VX, VX Ace, MV and MZ")

    # without the engine's own .dll (e.g. a game that runs on mkxp), and with a manual made of web pages
    folder = os.path.join(base, "Other engine")
    fake.game(folder, "VX Ace", dict(game, **{"manual/index.html": b"<!DOCTYPE html><html><body></body></html>"}))
    os.remove(os.path.join(folder, "System", "RGSS301.dll"))
    _path, completed, e = analyze(folder)
    check("a game recognized from its data alone (%s)" % e.code, completed and e.engine == "rpgmaker")

    # a file that cannot be read stays as it is; a file of scripts with another name; a game in a folder below
    folder = os.path.join(base, "Outer")
    inner = os.path.join(folder, "The Game")
    game = {k: v for k, v in game.items() if k != "Data/Scripts"}
    game.update({"Data/Weapons.rvdata2": b"\x04\b[\x07broken", "Data/Code.rvdata2": fake.dump(fake.scripts(
        [("Vocab", VOCAB)])), "Game.ini": b"[Game]\r\nScripts=Data\\Code.rvdata2\r\n"})
    fake.game(inner, "VX Ace", game)
    before, log = fingerprints(folder), []
    _path, completed, e = analyze(folder, log=log)
    after = fingerprints(folder)
    check("a damaged file is left as it is and said, the others are translated; scripts of another name (%s)" % e.code,
          completed and any("Weapons.rvdata2" in x and "not readable" in x for x in log)
          and after["The Game/Data/Weapons.rvdata2"] == before["The Game/Data/Weapons.rvdata2"]
          and after["The Game/Data/Code.rvdata2"] != before["The Game/Data/Code.rvdata2"])
    automatic.restore(inner, lambda _m: None, outcome={})
    check("and restored identical", fingerprints(folder) == before)


def test_typed(base, version):
    """The word that the events compare with a typed name stays as it is in the message that says it."""
    compared = (command(111, 4, 2, 1, "ember"), command(111, 12, "$game_actors[2].name.downcase == 'ember'"),
                command(111, 12, '["ember", "embers"].include?($game_actors[2].name)'))
    real = Fake.translate_lines
    for n, condition in enumerate(compared):
        folder = os.path.join(base, "%s %d" % (version, n))
        door = [*message(version, "Who goes there? Speak."), command(303, 2, 8), condition,
                *message(version, "The stone slides away.", indent=1), command(0, indent=1), command(412)]
        fake.game(folder, version, files(version, ["The word is ember, and", "the door will open for you."],
                                         ["Hello there, my friend!"], ["Yes", "Ask about the storm"], door))
        before, log = fingerprints(folder), []
        Fake.translate_lines = lambda self, lines, *a, **k: [
            r and r.replace("ember", "brace") for r in real(self, lines, *a, **k)]
        try:
            _path, completed, e = analyze(folder, log=log)
        finally:
            Fake.translate_lines = real
        clue = " ".join(messages(folder)[0])
        automatic.restore(folder, lambda _m: None, outcome={})
        check("%s: a word to type (%s) stays in its clue (%s), and the player is told" % (
            version, condition.values["parameters"][-1], clue), completed and e.code == "OK"
              and "word is ember, and" in clue and e.extra.get("typed") == automatic.NOTE_TYPED % "English (en)"
              and fingerprints(folder) == before)
    folder = os.path.join(base, version + " hero")
    fake.game(folder, version, files(version, ["The word is ember, and", "the door will open for you."],
                                     ["Hello there, my friend!"], ["Yes", "Ask about the storm"],
                                     [command(303, 1, 8), command(111, 4, 1, 1, "ember"), command(412)]))
    path, _completed, e = analyze(folder)
    check("%s: the name of the hero is not a word to type" % version, "typed" not in e.extra
          and "typed_words" not in json.load(open(path, encoding="utf-8")))


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    test_marshal()
    test_pieces(os.path.join(base, "pieces"))
    for version in fake.EXTENSIONS:
        test_version(base, version)
        test_typed(os.path.join(base, "typed"), version)
    test_name_boxes(base)
    test_vocab(base)
    test_script_sentences(base)
    test_fonts(os.path.join(base, "fonts"))
    test_refused(os.path.join(base, "refused"))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
