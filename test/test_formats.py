"""Tests of the language file formats of the new games (not Unity) and of the limits of their engines.

Usage: python -I test/test_formats.py <empty_temp_folder>
Fake games and files built here, modeled on real ones seen read-only (no texts from real games):
- JSON with // and /* */ comments, trailing commas and sections (Another Door: localization/stringsEN.json): read,
  translated and rewritten identical byte for byte except the translated texts; language code attached to the name;
- CSV tables with one column per language (Megaloot: translations.csv, split by hand on commas; and a table with
  quotes the CSV way), also inside a GameMaker game, with the official translation recognized;
- a GameMaker game without recognized language files: the generic search's game profile has the engine, one-word
  labels are translated too and the characters are adapted to the fonts; the same for XNA;
- GameMaker fonts: those for another script and the libraries' fallback ones do not count;
- web page with the PLAY and OK buttons (test/web/index-inline.html) and JavaScript strings that are surely visible;
- Construct game: the project data (data.json, names the game looks up) is never translated, and when an older version
  translated it, the original goes back; the texts table next to it is translated;
- Unreal without .locres and with an unreadable pak;
- skipped files written to the log;
- files with a key=text for each line and the language in their path (Minecraft: texts/en_US.lang): read, translated and
  rewritten identical except the texts; the game's own translation recognized; settings and launchers left alone;
- the same in Java's .properties files, in .cfg and .xml ones: every way to write a text, and the whole road (a second
  time, another language, an update of the game, restore);
- one JSON file with all the languages: only the original language is translated, the game's own translation is
  recognized, and a file translated in every language by an older version goes back to the right state;
- many small JSON files (a file for each room, for each part of the menus), with the names that the game looks up, and
  lists of texts in a language file;
- the language menu written in the code of a web game.
Writes only in the temporary folder (PatchSmith's data included); no network (fake translator).
"""
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from patchsmith import (adapter_csv, adapter_gamemaker, adapter_lines, adapter_properties, adapter_unreal,
                        adapter_webjson, adapter_webui, adapter_xml, adapter_xna, auto as automatic, backend,
                        interruption, official_language, project, scan, steam, web_languages)
from patchsmith.characters import ASCII  # noqa: E402
import test_gamemaker  # noqa: E402  (data.win builder)
import test_unreal as fake_unreal  # noqa: E402  (pak and .locres builder)

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def fingerprints(folder):
    return {os.path.relpath(os.path.join(r, n), folder): hashlib.sha256(read_bytes(os.path.join(r, n))).hexdigest()
            for r, _, fs in os.walk(folder) for n in fs if "patchsmith" not in n}


# --- fake translator -------------------------------------------------------------------------------

ITALIAN = {
    "Play": "Gioca", "QUIT": "ESCI", "quit": "esci", "OK": "Va bene", "return": "indietro", "English": "Italiano",
    "Invite \"friends\"": "Invita gli \"amici\"",
    "Push a button to join the game.\n(Esc. or Start to leave the game)":
        "Premi un pulsante per entrare: è così.\n(Esc. o Start per uscire, può capitare)",
    "Push a button to join the game.": "Premi un pulsante per entrare: è così.",
    "(Esc. or Start to leave the game)": "(Esc. o Start per uscire, può capitare)",
    "VULTURE TOKEN": "GETTONE AVVOLTOIO",
    "Each time a player dies, receive [[0]][[1]][[2]] HP.":
        "Ogni volta che un giocatore muore, ricevi [[0]][[1]][[2]] PS.",
    "Hello traveler; welcome to the shop": "Ciao viaggiatore, benvenuto nel negozio",
    "Your bag is full": "La tua borsa è piena", "wood": "legno", "stone": "pietra", "PLAY": "GIOCA",
    "Coal": "Carbone", "Everything is saved": "È tutto salvato",
    "Open the old chest": "Apri il\nvecchio forziere",  # an extra line break: it cannot be written in a table
}


def mock(r):
    """Recognizable fake translation: words reversed (no common English words, placeholders intact)."""
    return re.sub(r"[A-Za-z]{2,}", lambda m: m.group(0)[::-1].lower() + "o", r)


class Translator(backend.Backend):
    name = "dictionary"

    def __init__(self):
        self.received = []

    def translate_lines(self, lines, origin, dest_lang, *_a, **_k):
        interruption.check()
        self.received += list(lines)
        return [ITALIAN.get(r, mock(r)) for r in lines]


def prepare_data(base):
    project.DATA_ROOT = os.path.join(base, "data_folder")  # never the real data
    automatic.PROFILES_FOLDER = None
    os.environ["LOCALAPPDATA"] = os.path.join(base, "appdata")
    steam.steam_folder = lambda: None
    steam.game_installed = lambda folder, steam=None: None
    steam.identify_from_executables = lambda folder: None
    automatic.create_backend = lambda name, log=print: Translator()


# --- 1. Lenient JSON --------------------------------------------------------------------------------

def _door(values, language_name):
    """A language file in the style of Another Door (CRLF, tabs, comments, trailing commas, sections). 'values':
    {(section, key): text}; the literals written as json.dumps, except an identifier written by hand with an
    unusual escape (it must stay identical) and some numbers written in a particular way (1.50, 1e5)."""
    def s(section, key):
        return json.dumps(values[(section, key)], ensure_ascii=False)
    lines = ["{", "", "\"meta\": {", "\t\"_langNameLocal\":%s," % json.dumps(language_name, ensure_ascii=False),
             "},", "",
             "// Menu principale: i nomi dei tasti restano come sono (grazie ad Ana \u00c1valos)", "\"menu\": {"]
    for key in ("_play", "_quit", "_ok", "_return", "_inviteFriends", "_clickToJoin", "_site"):
        lines.append("\t\"%s\":%s," % (key, s("menu", key)))
    lines += ["\t\"_id\":\"Structure\\u002ENuclearFurnace\",", "\t\"_scala\": [1.50, 1e5, true, null],", "},",
              "/* sezione delle carte", "   (commento su piu' righe, con \"virgolette\" e // dentro) */",
              "\"cards\": {"]
    for key in sorted(k for (sec, k) in values if sec == "cards"):
        lines.append("\t\"%s\":%s," % (key, s("cards", key)))
    lines += ["\t}", "}", "", "", "//Comments like this technically violate the JSON standard, but the game filters "
              "them out", ""]
    return "\r\n".join(lines).encode("utf-8")


EN_DOOR = {("menu", "_play"): "Play", ("menu", "_quit"): "QUIT", ("menu", "_ok"): "OK", ("menu", "_return"): "return",
            ("menu", "_inviteFriends"): "Invite \"friends\"",
            ("menu", "_clickToJoin"): "Push a button to join the game.\n(Esc. or Start to leave the game)",
            ("menu", "_site"): "Visit https://example.com // not a comment",
            ("cards", "_vulture"): "VULTURE TOKEN",
            ("cards", "_vultureDesc"): "Each time a player dies, receive [yellow1]{0}[/c] HP."}
EN_DOOR.update({("cards", "_card%02d" % i): "Card number %d does something to the dungeon" % i for i in range(15)})
FR_DOOR = {k: "Le texte français %d de la carte" % n for n, k in enumerate(EN_DOOR)}
DE_DOOR = {k: "Der deutsche Text %d der Karte" % n for n, k in enumerate(EN_DOOR)}
IT_DOOR = {k: "Il testo italiano %d della carta è qui" % n for n, k in enumerate(EN_DOOR)}


def _port_values(data):
    return {(sec, k): v for sec in ("menu", "cards") for k, v in data[sec].items() if isinstance(v, str)
            and not k.startswith("_id")}


def test_lenient_json(base):
    folder = os.path.join(base, "json")
    p = os.path.join(folder, "stringsEN.json")
    original = _door(EN_DOOR, "English")
    write_bytes(p, original)
    try:
        json.loads(original.decode("utf-8"))
        strict = True
    except ValueError:
        strict = False
    f = adapter_webjson.JSONFile(p)
    check("JSON with comments and trailing commas: not strict JSON, but it is read (sections included)",
              not strict and f.lenient and f.data["menu"]["_play"] == "Play"
              and f.data["menu"]["_site"] == "Visit https://example.com // not a comment"
              and f.data["menu"]["_scala"] == [1.5, 100000.0, True, None]
              and f.data["menu"]["_id"] == "Structure.NuclearFurnace")
    check("rewritten without changes: identical byte for byte", f.serialize(f.data) == original)
    new_items = json.loads(json.dumps(f.data))
    new_items["menu"]["_play"] = "Gioca \"ora\""
    new_items["cards"]["_vulture"] = "GETTONE è così"
    written = f.serialize(new_items)
    expected = original.replace(b'"_play":"Play"', b'"_play":"Gioca \\"ora\\""').replace(
        b'"_vulture":"VULTURE TOKEN"', '"_vulture":"GETTONE è così"'.encode("utf-8"))
    check("rewritten with two texts changed: identical except those two literals (comments, trailing commas, "
              "numbers 1.50 and 1e5, escape \\u002E, CRLF)", written == expected and expected != original)
    check("read back with the game's rules (comments removed, no NaN)",
              adapter_webjson.reread_strict(written, True)["menu"]["_play"] == "Gioca \"ora\"")
    bom = os.path.join(folder, "bom.json")
    write_bytes(bom, b"\xef\xbb\xbf" + original)
    fb = adapter_webjson.JSONFile(bom)
    check("with the BOM: the BOM stays", fb.bom and fb.serialize(fb.data) == b"\xef\xbb\xbf" + original)
    ascii_only = os.path.join(folder, "ascii.json")
    write_bytes(ascii_only, b'// solo ASCII\n{"a": "Caf\\u00e9", "b": "Tea",}\n')
    fa = adapter_webjson.JSONFile(ascii_only)
    check("all-ASCII file with \\u escapes: the new text is written the same way",
              fa.serialize({"a": "Caf\u00e9", "b": "T\u00e8"})
              == b'// solo ASCII\n{"a": "Caf\\u00e9", "b": "T\\u00e8",}\n')
    broken = json.loads(json.dumps(f.data))
    broken["menu"]["_scala"][0] = 2
    try:
        f.serialize(broken)
        refuse = False
    except ValueError:
        refuse = True
    check("a changed value that is not a string: not written (ValueError)", refuse)
    for name, text in (("valid.json", b"{\"a\": [1, 2,], \"b\": \"x\" // end\n}"),
                        ("broken.json", b"{\"a\": \"senza chiusura\""), ("not_json.json", b"<html>no</html>")):
        write_bytes(os.path.join(folder, name), text)
    was_read = adapter_webjson.JSONFile(os.path.join(folder, "valid.json")).data
    errors = 0
    for name in ("broken.json", "not_json.json"):
        try:
            adapter_webjson.JSONFile(os.path.join(folder, name))
        except ValueError:
            errors += 1
    check("trailing comma in a list and end-of-line comment; a damaged file is still an error",
              was_read == {"a": [1, 2], "b": "x"} and errors == 2)
    strict_file = os.path.join(folder, "strict.json")
    write_bytes(strict_file, b'{"a": "x", "b": 1.50}')
    check("a strict JSON is read and written as before (not lenient)",
              not adapter_webjson.JSONFile(strict_file).lenient)


# --- 2. GameMaker: files per language in the style of Another Door -------------------------------------

LATIN = set(chr(c) for c in range(32, 127)) | set("àèéìòùÀÈÉÌÒÙçâêôûœëïüöÁáíóúñ")
JAPANESE = set(chr(c) for c in range(32, 127)) | set("çêñŒœ") | {chr(0x4E00 + i) for i in range(300)}


def door_game(folder, languages=("EN", "FR", "DE")):
    values = {"EN": EN_DOOR, "FR": FR_DOOR, "DE": DE_DOOR, "IT": IT_DOOR}
    names = {"EN": "English", "FR": "Français", "DE": "Deutsch", "IT": "Italiano"}
    for code in languages:
        write_bytes(os.path.join(folder, "localization", "strings%s.json" % code),
                    _door(values[code], names[code]))
    write_bytes(os.path.join(folder, "localization", "availableLanguages.json"),
                b'//note\r\n{"langs": [{"stringsFile": "stringsEN.json",},],}\r\n')
    write_bytes(os.path.join(folder, "data.win"), test_gamemaker.data_win(
        [("ftText", LATIN), ("ftFusionJP", JAPANESE), ("scribble_fallback_font", set(ASCII))]))
    write_bytes(os.path.join(folder, "Door.exe"), b"MZ")


def _skeleton(text):
    """The text with every string literal replaced by S: what must stay identical."""
    return re.sub(rb'"(?:[^"\\]|\\.)*"', b"S", text)


def test_door(base):
    game = os.path.join(base, "Fake Door")
    door_game(game)
    loc = os.path.join(game, "localization")
    check("code attached to the name: stringsEN -> en, stringsBR -> pt-BR, stringsSC -> zh, stringsTC -> zh-TW",
              adapter_gamemaker.path_language("localization/stringsEN.json") == "en"
              and adapter_gamemaker.path_language("localization/stringsBR.json") == "pt-BR"
              and adapter_gamemaker.path_language("localization/stringsSC.json") == "zh"
              and adapter_gamemaker.path_language("localization/stringsTC.json") == "zh-TW"
              and adapter_gamemaker.path_language("data/levelUP.json") is None
              and adapter_gamemaker.path_language("data/strings.json") is None)
    check("same family: localization/strings{L}.json",
              adapter_gamemaker.family("localization/stringsEN.json") == "localization/strings{L}.json"
              == adapter_gamemaker.family("localization/stringsIT.json")
              and adapter_gamemaker.family("localization/stringsEN.json") != adapter_gamemaker.family(
                  "localization/textEN.json"))
    found = adapter_gamemaker.language_json_files(game)
    check("language files with comments, trailing commas and sections recognized (en, fr, de)",
              found == {"localization/stringsEN.json": "en", "localization/stringsFR.json": "fr",
                          "localization/stringsDE.json": "de"})
    check("languages in the files: without Italian there is no official language",
              official_language.languages_in_files(game, "GameMaker", "it")[1]["found"] is False)
    lines = []
    allowed = adapter_gamemaker.font_chars(game, lines.append)
    check("fonts: the Japanese one (with ç ê ñ Œ œ) and scribble_fallback_font do not count: è and ò allowed",
              allowed is not None and "è" in allowed and "ò" in allowed and "ì" in allowed
              and any("scribble_fallback_font" in r for r in lines))
    before = fingerprints(game)
    original = read_bytes(os.path.join(loc, "stringsEN.json"))

    translator = Translator()
    automatic.create_backend = lambda name, log=print: translator
    log_file = []
    path, completed, outcome = automatic.analyze_and_translate(game, "auto", "it", "dictionary", log_file.append)
    profile = json.load(open(path, encoding="utf-8"))
    entry = profile["file"][0] if profile.get("file") else {}
    check("GameMaker profile: only stringsEN.json, language file with the sections' keys",
              profile.get("engine") == "gamemaker" and [v["path"] for v in profile["file"]]
              == ["localization/stringsEN.json"] and entry.get("localization")
              and "menu._play" in entry.get("include", []) and "menu._id" not in entry.get("include", []))
    written = read_bytes(os.path.join(loc, "stringsEN.json"))
    data = adapter_webjson.read_lenient(written.decode("utf-8"))
    check("one-word labels translated too (Play, QUIT, OK, return) and the language name",
              data["menu"]["_play"] == "Gioca" and data["menu"]["_quit"] == "ESCI" and data["menu"]["_ok"] == "Va bene"
              and data["menu"]["_return"] == "indietro" and data["meta"]["_langNameLocal"] == "Italiano")
    check("Scribble tags and placeholders put back; accents è and ò written (the fonts have them)",
              data["cards"]["_vultureDesc"] == "Ogni volta che un giocatore muore, ricevi [yellow1]{0}[/c] PS."
              and "è così" in data["menu"]["_clickToJoin"] and "può" in data["menu"]["_clickToJoin"]
              and "Each time a player dies, receive [[0]][[1]][[2]] HP." in translator.received)
    check("rewritten identical except the translated literals: comments, trailing commas, CRLF, numbers, escapes",
              _skeleton(written) == _skeleton(original) and written != original
              and b"// Menu principale" in written and b"/* sezione delle carte" in written
              and b"[1.50, 1e5, true, null]" in written and b'"_id":"Structure\\u002ENuclearFurnace"' in written
              and _door(dict(_port_values(data)), data["meta"]["_langNameLocal"]) == written)
    changed_files = sorted(k for k in fingerprints(game) if fingerprints(game)[k] != before.get(k))
    check("only stringsEN.json changed (the official translations and the game's data intact)",
              changed_files == [os.path.join("localization", "stringsEN.json")])
    automatic.restore(game, silent)
    check("restore: identical to the original", read_bytes(os.path.join(loc, "stringsEN.json")) == original
              and fingerprints(game) == before)
    automatic.create_backend = lambda name, log=print: Translator()

    with_it = os.path.join(base, "Door with Italian")
    door_game(with_it, ("EN", "FR", "IT"))
    _, engine_data = official_language.languages_in_files(with_it, "GameMaker", "it")
    path, _, outcome = automatic.analyze_and_translate(with_it, "auto", "it", "dictionary", silent)
    check("stringsIT.json (even with comments): official language found, no automatic translation",
              engine_data.get("found") is True and path is None and outcome["outcome"].code == "OFFICIAL")


# --- 3. CSV tables ---------------------------------------------------------------------------------

MEGALOOT = ("id,english,french,german,koreana,schinese,tchinese,italian\n"
            "\"?\"-label,\"?\",,,,,,\n"
            "menu-play,Play,Jouer,Spielen,플레이,开始,開始,\n"
            "menu-quit,QUIT,QUITTER,BEENDEN,종료,退出,退出,\n"
            "shop-greeting,Hello traveler; welcome to the shop,Bonjour voyageur; bienvenue,Hallo Reisender; willkommen,"
            "안녕,你好,你好,\n"
            "bag-full,Your bag is full,Ton sac est plein,Deine Tasche ist voll,가방이 가득,包满了,包滿了,\n"
            "lore-1,The old king|\\n|was never seen again,Le vieux roi|\\n|disparut,Der alte König|\\n|verschwand,"
            "왕,国王,國王,")


def megaloot_game(folder, italian=False):
    text = MEGALOOT
    if italian:  # full Italian column: official translation
        text = "\n".join(r + ("Testo italiano" if i else "") for i, r in enumerate(text.split("\n")))
    write_bytes(os.path.join(folder, "translations.csv"), text.encode("utf-8"))
    write_bytes(os.path.join(folder, "content.csv"), b"Name,Value,Growth\nArmor,1,1.25\nGold,1,1\n")
    write_bytes(os.path.join(folder, "data.win"), test_gamemaker.data_win([("fntMain", LATIN)]))
    write_bytes(os.path.join(folder, "Megaloot.exe"), b"MZ")


RFC = ("\ufeffkey;English;Français;Deutsch\r\n"
       "title;\"Hello; world\";\"Bonjour; monde\";\"Hallo; Welt\"\r\n"
       "quote;\"He said \"\"hi\"\"\";\"Il a dit \"\"salut\"\"\";\"Er sagte \"\"hallo\"\"\"\r\n"
       "multi;\"Line one\r\nLine two\";\"Ligne un\r\nLigne deux\";\"Zeile eins\r\nZeile zwei\"\r\n"
       "plain;Start;Démarrer;Starten\r\n"
       "hero;\"Hero\";\"Héros\";\"Held\"\r\n")


def test_csv(base):
    folder = os.path.join(base, "csv")
    p = os.path.join(folder, "translations.csv")
    write_bytes(p, MEGALOOT.encode("utf-8"))
    f = adapter_csv.read_file(p)
    check("Megaloot-style table: columns recognized (koreana, schinese, tchinese), key 'id', split by hand",
              f.table() and f.key == 0 and f.languages == {1: "en", 2: "fr", 3: "de", 4: "ko", 5: "zh", 6: "zh-TW",
                                                             7: "it"}
              and f.separator == "," and not f.quotes and f.source() == (1, "en"))
    check("full languages: the empty Italian column is not an official translation",
              f.full_languages() == {"en", "fr", "de", "ko", "zh", "zh-TW"})
    check("texts of the English column (not '\"?\"', which has no letters) and identical rewrite without changes",
              [t for _, t in f.texts(1)][:2] == ["Play", "QUIT"] and len(f.texts(1)) == 5
              and f.serialize({}) == MEGALOOT.encode("utf-8"))
    check("table split on commas: ',' and '\"' cannot be written and are adapted as the game does (';')",
              f.unwritable('Ciao, "amico"') == ',"' and f.adapt('Ciao, "amico"') == "Ciao; 'amico'")
    subst = {(2, 1): "Gioca", (4, 1): "Ciao viaggiatore; benvenuto"}
    expected = MEGALOOT.replace("menu-play,Play,", "menu-play,Gioca,").replace(
        "shop-greeting,Hello traveler; welcome to the shop,", "shop-greeting,Ciao viaggiatore; benvenuto,")
    check("cells replaced: the rest identical byte for byte (no final line break, like the original)",
              f.serialize(subst) == expected.encode("utf-8"))
    try:
        f.serialize({(2, 1): "Gioca, ora"})
        refuse = False
    except adapter_csv.CSVError:
        refuse = True
    check("an unadapted comma in a table split by hand: not written", refuse)

    r = os.path.join(folder, "rfc.csv")
    write_bytes(r, RFC.encode("utf-8"))
    g = adapter_csv.read_file(r)
    check("real CSV table (BOM, ';', CRLF, quotes, \"\" and line breaks inside the cells)",
              g.table() and g.bom and g.separator == ";" and g.quotes and g.has_special and g.doubled
              and g.languages == {1: "en", 2: "fr", 3: "de"} and g.serialize({}) == RFC.encode("utf-8")
              and dict(g.texts(1))[(3, 1)] == "Line one\nLine two")
    new = g.serialize({(1, 1): "Ciao; mondo", (2, 1): 'Ha detto "ciao"', (3, 1): "Riga uno\nRiga due",
                          (4, 1): "Avvia", (5, 1): "Eroe"})
    expected = RFC.replace('title;"Hello; world";', 'title;"Ciao; mondo";').replace(
        'quote;"He said ""hi""";', 'quote;"Ha detto ""ciao""";').replace(
        'multi;"Line one\r\nLine two";', 'multi;"Riga uno\r\nRiga due";').replace("plain;Start;", "plain;Avvia;") \
        .replace('hero;"Hero";', 'hero;"Eroe";')
    check("real CSV table rewritten: quotes, \"\" and CRLF line breaks like the original, the rest identical",
              new == expected.encode("utf-8"))
    write_bytes(os.path.join(folder, "no_key.csv"),
                b"English,French\nHello there,Bonjour\nGood bye,Au revoir\nSee you,A plus\nThanks,Merci\n")
    write_bytes(os.path.join(folder, "one_language.csv"), b"id,english\na,Hello there\nb,Good bye\nc,See you\n")
    write_bytes(os.path.join(folder, "latin1.csv"), "id,english,french\na,Caf\u00e9,Caf\u00e9\n".encode("latin-1"))
    check("not tables: without a key column, with only one language, not UTF-8",
              adapter_csv.table(os.path.join(folder, "no_key.csv")) is None
              and adapter_csv.table(os.path.join(folder, "one_language.csv")) is None
              and adapter_csv.table(os.path.join(folder, "latin1.csv")) is None
              and sorted(adapter_csv.tables(folder)) == ["rfc.csv", "translations.csv"])
    # table split by hand where the only cell that is not valid CSV is in the translated column: after the
    # translation the file would look like a CSV with quotes, but it is read back the way the game reads it
    by_hand = adapter_csv.CSVFile(b'id,english,french\nhero,"Hero" rises,Le heros\nbye,Good bye,Au revoir\n'
                                 b'see,"Free",Gratuit\n')
    try:
        written = by_hand.serialize({(1, 1): by_hand.adapt("\"L'eroe\" sorge"), (2, 1): "Arrivederci"})
    except adapter_csv.CSVError:
        written = None
    check("table split by hand with a cell '\"Hero\" rises' translated: written, the rest identical",
              not by_hand.quotes and [t for _, t in by_hand.texts(1)][0] == '"Hero" rises'
              and written == b"id,english,french\nhero,'L'eroe' sorge,Le heros\nbye,Arrivederci,Au revoir\n"
                             b'see,"Free",Gratuit\n')
    # empty lines between groups of texts (and at the end): the key column is recognized anyway
    groups = adapter_csv.CSVFile(b"key,English,German\n\nmenu_play,Play,Spielen\nmenu_quit,Quit,Beenden\n\n\n"
                                 b"shop_hi,Hello there,Hallo\nshop_bye,Good bye,Tschuss\n\n")
    check("empty lines between the groups: key recognized, valid table, identical rewrite",
              groups.key == 0 and groups.table() and len(groups.texts(1)) == 4
              and groups.serialize({(3, 1): "Esci"}) == b"key,English,German\n\nmenu_play,Play,Spielen\n"
                                                          b"menu_quit,Esci,Beenden\n\n\nshop_hi,Hello there,Hallo\n"
                                                          b"shop_bye,Good bye,Tschuss\n\n")

    # GameMaker with translations.csv
    game = os.path.join(base, "Fake Megaloot")
    megaloot_game(game)
    before = fingerprints(game)
    original = read_bytes(os.path.join(game, "translations.csv"))
    path, completed, outcome = automatic.analyze_and_translate(game, "auto", "it", "dictionary", silent)
    profile = json.load(open(path, encoding="utf-8")) if path else {}
    check("GameMaker with a CSV table: profile with the english column (content.csv is not a language table)",
              profile.get("engine") == "gamemaker" and profile.get("file") == [
                  {"path": "translations.csv", "format": "csv", "localization": True, "column": "english"}])
    written = read_bytes(os.path.join(game, "translations.csv")).decode("utf-8")
    lines_o, lines_s = MEGALOOT.split("\n"), written.split("\n")
    other_ones = all(a.split(",")[:1] + a.split(",")[2:] == b.split(",")[:1] + b.split(",")[2:]
                for a, b in zip(lines_o, lines_s))
    check("english column translated (the translation's comma becomes ';'), the other columns identical",
              "menu-play,Gioca," in written and "Ciao viaggiatore; benvenuto nel negozio" in written
              and len(lines_s) == len(lines_o) and other_ones and not written.endswith("\n")
              and "\"?\"-label,\"?\"," in written and "La tua borsa è piena" in written)
    check("only translations.csv changed; identical restore",
              sorted(k for k in fingerprints(game) if fingerprints(game)[k] != before.get(k)) == ["translations.csv"]
              and automatic.restore(game, silent) and read_bytes(os.path.join(game, "translations.csv"))
              == original)
    # a translation with an extra line break is left untranslated (the game reads one line per text), the others
    # are written; the comma becomes ';' here too
    line_break = os.path.join(base, "Line Break Table")
    write_bytes(os.path.join(line_break, "translations.csv"), (
        "id,english,french\nchest,Open the old chest,Ouvrir le vieux coffre\nbag,Your bag is full,Ton sac est plein\n"
        "play,Play,Jouer\nquit,QUIT,QUITTER\nshop,Hello traveler; welcome to the shop,Bonjour voyageur\n").encode())
    write_bytes(os.path.join(line_break, "data.win"), test_gamemaker.data_win([("fntMain", LATIN)]))
    write_bytes(os.path.join(line_break, "Table.exe"), b"MZ")
    log_file = []
    automatic.analyze_and_translate(line_break, "auto", "it", "dictionary", log_file.append)
    written = read_bytes(os.path.join(line_break, "translations.csv")).decode("utf-8")
    check("table: the translation with an extra line break stays untranslated (written to the log), the others "
              "are written", written == "id,english,french\nchest,Open the old chest,Ouvrir le vieux coffre\n"
              "bag,La tua borsa è piena,Ton sac est plein\nplay,Gioca,Jouer\nquit,ESCI,QUITTER\n"
              "shop,Ciao viaggiatore; benvenuto nel negozio,Bonjour voyageur\n"
              and any("left untranslated" in r and "Open the old chest" in r for r in log_file))

    with_it = os.path.join(base, "Megaloot with Italian")
    megaloot_game(with_it, italian=True)
    path, _, outcome = automatic.analyze_and_translate(with_it, "auto", "it", "dictionary", silent)
    check("full italian column: official language (no automatic translation)",
              path is None and outcome["outcome"].code == "OFFICIAL"
              and official_language.languages_in_files(with_it, "GameMaker", "it")[1]["found"] is True)

    # generic search (web game): the table becomes an entry of the game profile
    web = os.path.join(base, "web with csv")
    write_bytes(os.path.join(web, "index.html"), b"<html><body><button>Start</button></body></html>")
    write_bytes(os.path.join(web, "lang", "translations.csv"), MEGALOOT.encode("utf-8"))
    write_bytes(os.path.join(web, "lang", "source.csv"), MEGALOOT.encode("utf-8"))
    write_bytes(os.path.join(web, "lang", "source.csv.import"), b"[remap]\n")  # Godot source: not touched
    candidates, others = scan.scan_folder(web, silent)
    profile = scan.create_profile("web-csv", web, candidates, "auto", "it", "fake")
    check("generic search: CSV table as an entry of the profile (not the Godot source)",
              [v for v in profile["file"] if v.get("format") == "csv"] == [
                  {"path": "lang/translations.csv", "format": "csv", "column": "english", "localization": True}]
              and "lang/source.csv" not in [c["path"] for c in candidates]
              and "lang/source.csv" not in [p for items in others.values() for p in items])


# --- 4. GameMaker and XNA from the generic search -------------------------------------------------------

UI = {"btn_play": "PLAY", "btn_quit": "quit", "item_wood": "wood", "item_stone": "stone", "item_coal": "Coal",
      "msg_bag": "Your bag is full", "msg_saved": "Everything is saved", "icon": "icons/wood.png"}
UI.update({"msg_%02d" % i: "The lantern number %d is now lit" % i for i in range(20)})


def test_generic(base):
    game = os.path.join(base, "GM Island")
    write_bytes(os.path.join(game, "texts", "ui.json"), json.dumps(UI, indent=1).encode("utf-8"))
    without_e = set(chr(c) for c in range(32, 127)) | set("àéìòù")  # game font without è
    write_bytes(os.path.join(game, "data.win"), test_gamemaker.data_win([("fntMain", without_e)]))
    write_bytes(os.path.join(game, "Island.exe"), b"MZ")
    _, outcome = automatic.prepare(game, "auto", "it", "dictionary", silent)
    check("GameMaker without recognized language files: the experimental translation is offered",
              outcome["outcome"].code == "NOT_SUPPORTED" and "experimental" in outcome["outcome"].actions)
    log_file = []
    path, outcome = automatic.prepare(game, "auto", "it", "dictionary", log_file.append, force=True)
    profile = json.load(open(path, encoding="utf-8"))
    entry = profile["file"][0]
    check("generic profile with the engine (gamemaker) and the {key: text} file as a language file",
              profile.get("engine") == "gamemaker" and profile.get("game_engine") == "gamemaker"
              and entry["path"] == "texts/ui.json" and entry.get("localization")
              and "item_wood" in entry["include"] and "btn_play" in entry["include"] and "icon" not in entry["include"])
    p = project.Project(path, silent)
    p.translate(Translator())
    data = json.load(open(os.path.join(game, "texts", "ui.json"), encoding="utf-8"))
    check("one-word labels translated (wood, stone, PLAY, quit) and the identifiers left alone",
              data["item_wood"] == "legno" and data["item_stone"] == "pietra" and data["btn_play"] == "GIOCA"
              and data["btn_quit"] == "esci" and data["icon"] == "icons/wood.png")
    check("characters adapted to the game's fonts (è -> e', È -> E'; à stays)",
              data["msg_bag"] == "La tua borsa e' piena" and data["msg_saved"] == "E' tutto salvato")

    # before point 8 a generic game profile did not have the engine: it gets it at the next analysis
    old = dict(profile)
    old.pop("engine")
    old.pop("game_engine")
    scan.save_json(path, old)
    automatic.prepare(game, "auto", "it", "dictionary", silent, force=True)
    check("old generic profile without the engine: updated", json.load(open(path, encoding="utf-8")).get(
        "engine") == "gamemaker")

    # a data file with a list of objects (like the PluginInfo.json of Wwise sounds: name, type and library of each
    # effect) is not a text table even if many values look like words: 'Effect' or 'Windows' translated would break
    # the audio. A table with sections ({"menu": {"_play": "Play"}}) instead is
    audio_data = os.path.join(base, "Audio Data")
    libraries = [{"LibName": "Sound %s" % n, "LibId": str(1000 + i), "Type": "Effect", "DLL": "Snd%s" % n,
                 "StaticLib": "Snd%sFX" % n} for i, n in enumerate(("Echo", "Delay", "Chorus", "Limiter"))]
    libraries += [{"LibName": n, "LibId": str(2000 + i), "Type": "AudioDevice"}
                 for i, n in enumerate(("System", "Main Speaker", "No Output"))]
    write_bytes(os.path.join(audio_data, "Audio", "PluginInfo.json"), json.dumps(
        {"PluginInfo": {"Platform": "Windows", "BasePlatform": "Windows", "PluginLibs": libraries,
                        "FileHash": "{0000-1111}"}}, indent=1).encode("utf-8"))
    write_bytes(os.path.join(audio_data, "text", "menu.json"), json.dumps(
        {"menu": {"_play": "Play", "_quit": "Quit", "_ok": "OK"}, "shop": {"_k%d" % i: "Buy the item number %d" % i
                                                                           for i in range(20)}}).encode("utf-8"))
    # a family of files per language with a list of objects: the identifiers ('sword') stay out
    for code, name in (("en", "The sharp sword with a golden handle number %d"),
                         ("fr", "L'epee tranchante avec une poignee en or numero %d")):
        write_bytes(os.path.join(audio_data, "items", code + ".json"), json.dumps(
            {"items": [{"id": "sword%d" % i, "kind": "weapon", "name": name % i} for i in range(12)]}).encode("utf-8"))
    write_bytes(os.path.join(audio_data, "Saves", "progress.json"), json.dumps(
        {"slot%02d" % i: ("Forest Camp", "High", "On", "level_%d" % i)[i % 4] for i in range(24)}).encode("utf-8"))
    candidates, _ = scan.scan_folder(audio_data, silent)
    profile = scan.create_profile("audio", audio_data, candidates, "auto", "it", "fake")
    entries = {v["path"]: v for v in profile["file"]}
    check("generic search: a list of objects (PluginInfo.json) and a {key: text} save are not "
              "language files and stay out; the table with sections is in (Play, Quit, OK too)",
              "Audio/PluginInfo.json" not in entries and "Saves/progress.json" not in entries
              and entries.get("text/menu.json", {}).get("localization")
              and {"menu._play", "menu._ok"} <= set(entries["text/menu.json"]["include"]))
    check("family of files per language with a list of objects: not a language file (ids and types are not "
              "translated, names are)", not adapter_gamemaker.language_json_files(audio_data)
              and not entries.get("items/en.json", {}).get("localization")
              and entries.get("items/en.json", {}).get("include") == ["items[].name"])

    # XNA: generic game profile with the detected engine (the game's XNB fonts are simulated: ASCII only)
    xna = os.path.join(base, "XNA Island")
    write_bytes(os.path.join(xna, "Content", "lang.json"), json.dumps(UI).encode("utf-8"))
    candidates, _ = scan.scan_folder(xna, silent)
    profile = scan.create_profile("island-xna", xna, candidates, "auto", "it", "dictionary", engine="XNA")
    check("generic XNA profile: game_engine xna, no engine (it is not the .NET resources path)",
              profile.get("game_engine") == "xna" and "engine" not in profile)
    path = os.path.join(automatic.profiles_folder(), "island-xna.json")
    scan.save_json(path, profile)
    real = adapter_xna.font_chars
    adapter_xna.font_chars = lambda folder, log=None: set(ASCII)
    try:
        p = project.Project(path, silent)
        p.translate(Translator())
    finally:
        adapter_xna.font_chars = real
    data = json.load(open(os.path.join(xna, "Content", "lang.json"), encoding="utf-8"))
    check("XNA: a character the fonts lack (game crash) is adapted: è -> e', à not",
              p._game_fonts() == "xna" and data["msg_bag"] == "La tua borsa e' piena"
              and data["item_wood"] == "legno" and all(c in ASCII for v in data.values() for c in v))


# --- 5. GameMaker fonts -----------------------------------------------------------------------------

def test_font(base):
    game = os.path.join(base, "Font GM")
    cyrillic = set(chr(c) for c in range(32, 127)) | {chr(0x410 + i) for i in range(64)} | set("é")
    write_bytes(os.path.join(game, "data.win"), test_gamemaker.data_win(
        [("fntMain", LATIN), ("ftFusionJP", JAPANESE), ("scribble_fallback_font", set(ASCII)),
         ("fntChat", set(ASCII))]))
    lines = []
    officials = "àâçèéêëîïôùûü"  # letters of the official translations (French)
    allowed = adapter_gamemaker.font_chars(game, lines.append, officials)
    check("fonts excluded: Japanese with ç ê ñ (another script), fallback ones, and the one without any letter "
              "of the official translations (chat)",
              allowed is not None and set("àèéìòù") <= allowed and any("fntChat" in r for r in lines)
              and any("scribble_fallback_font" in r for r in lines) and not any("ftFusionJP" in r for r in lines))
    # like Another Door's ftPixeloidSans: ASCII, Cyrillic and only the accented letters of the English file (Á ç é ô).
    # It may be the font of the English texts, so it counts even with the official translations: è not allowed
    write_bytes(os.path.join(game, "data.win"), test_gamemaker.data_win(
        [("fntMain", LATIN), ("fntPixel", cyrillic | set("Áçô"))]))
    lines = []
    allowed = adapter_gamemaker.font_chars(game, lines.append, officials)
    check("a font with Cyrillic and few accented letters counts even with the official translations (è no, é yes)",
              allowed is not None and "è" not in allowed and "é" in allowed and not lines)
    allowed = adapter_gamemaker.font_chars(game)
    check("without official translations the Cyrillic font still counts (to be safe: è no, é yes)",
              allowed is not None and "è" not in allowed and "é" in allowed)
    write_bytes(os.path.join(game, "data.win"), test_gamemaker.data_win(
        [("fntMain", LATIN), ("fntSmall", set(ASCII) | set("é"))]))
    allowed = adapter_gamemaker.font_chars(game)
    check("a Latin font without accents still counts (to be safe: è not allowed)",
              allowed is not None and "è" not in allowed and "é" in allowed)


# --- 6. web: one-word buttons ----------------------------------------------------------------------

def test_web(base):
    web = os.path.join(base, "web")
    os.makedirs(web)
    shutil.copyfile(os.path.join(HERE, "web", "index-inline.html"), os.path.join(web, "index.html"))
    texts = adapter_webui.extract_texts(web)
    check("test/web/index-inline.html: the PLAY and OK buttons are in the dictionary (with the other texts)",
              "PLAY" in texts and "OK" in texts and "Quit Game" in texts and "Delete" in texts)
    os.makedirs(os.path.join(web, "__MACOSX"))
    write_bytes(os.path.join(web, "__MACOSX", "._index.html"), b"\0\5\x16\7<button>Added by a Mac</button>")
    check("what a Mac adds to its zips is not a page", [os.path.basename(p) for p in adapter_webui.web_files(web)] == [
        "index.html"] and not any("__MACOSX" in p for p in scan._game_files(web)))
    code = ('function m(){var b=document.getElementById("b");b.textContent="QUIT";ctx.fillText("GO",1,2);'
              'var x={label:"Back",id:"left"};var k="left";el.className="NONE";'
              'this.add.text(1,2,"MENU",{fontFamily:"Arial",align:"center"});b.innerText="ok";'
              'if(a.value=="yes")b.title="Options";s.setAttribute("title","x");var t="Continue";var n="retry";}')
    write_bytes(os.path.join(web, "game.js"), code.encode("utf-8"))
    texts = adapter_webui.extract_texts(web)
    check("JavaScript: single words only where they are surely shown (textContent, fillText, label:, add.text, "
              "innerText, title=)", all(t in texts for t in ("QUIT", "GO", "Back", "MENU", "ok", "Options")))
    check("JavaScript: identifiers, classes, fonts, comparisons and attributes stay out",
              not any(t in texts for t in ("left", "NONE", "Arial", "center", "yes", "title", "retry"))
              and "Continue" in texts)
    check("JavaScript reader: without context the strings are the same as before",
              list(adapter_webui.js_literals(code)) == [s for s, _ in adapter_webui.js_literals(code, True)])
    check("single words shown: PLAY, OK, quit, Co-op, Quit? yes; camelCase, snake_case, numbers, keys no",
              all(adapter_webui.is_shown_text(t) for t in ("PLAY", "OK", "quit", "Co-op", "Quit?"))
              and not any(adapter_webui.is_shown_text(t) for t in ("onClick", "btn_ok", "x2", "Esc", "a", "F5")))
    real = adapter_webui.MAX_SIZE
    adapter_webui.MAX_SIZE = 200
    lines = []
    try:
        adapter_webui.extract_texts(web, lines.append)
    finally:
        adapter_webui.MAX_SIZE = real
    check("files too large skipped: written to the log with how many there are",
              any("too large" in r and "index.html" in r for r in lines))


# --- 7. Construct: the project data is not text ---------------------------------------------------

CONSTRUCT_APP = "resources/app/src/app/"
CONSTRUCT_MENUS = [
    ("Pick a companion for the journey", "Choisissez un compagnon pour le voyage"),
    ("Upgrade one of your items", "Améliorez un de vos objets"),
    ("Gain +2 to an element of your choice", "Gagnez +2 dans un élément au choix"),
    ("Heal all your wounds before the next fight", "Soignez vos blessures avant le prochain combat"),
    ("Start a new run from the first level", "Commencez une partie depuis le premier niveau"),
    ("Continue the run you left yesterday", "Continuez la partie laissée hier"),
    ("Options and settings of the game", "Options et réglages du jeu"),
    ("Quit to the desktop and save everything", "Quittez vers le bureau et sauvegardez tout"),
    ("The shop is closed until the next level", "La boutique est fermée jusqu'au prochain niveau"),
    ("You don't have enough coins for this item", "Vous n'avez pas assez de pièces pour cet objet"),
    ("Thanks for playing, see you on the next adventure", "Merci d'avoir joué, à la prochaine aventure"),
]


def construct_game(folder):
    """Fake Construct export inside Electron, modeled on a real one seen read-only: data.json is the project (names of
    layouts, object types, behaviors, animations and sounds that the game looks up, plus the starting texts of the
    layouts) and Database.json the texts in two languages, read by the game with "Menus." & number & "." & language."""
    texts = [e for e, _ in CONSTRUCT_MENUS]
    project_data = [
        "Brick Game", "Main Menu",
        [[[n, False, "", "", 0] for n in ("Sprite", "Text", "Mouse", "Keyboard", "Dictionary", "Browser")],
         [[n, False, "", "", 0] for n in ("Tween", "Timer", "Bullet", "Physics", "Rotate", "Sine")]],
        [[n, 3, ["Animation 1", "Default"], ["Damage", "Place", "Price"]]
         for n in ("Fire", "Water", "Poison", "Ghost", "Rock", "Grass")],
        [],
        [["Main Menu", 854, 480, [["Background", [[0, 0, ["Text", [t, True, "Pixel Font"]]] for t in texts[:6]]]]],
         ["Options Screen", 854, 480, [["Interface", [[0, 0, ["Text", [t, True, "Pixel Font"]]] for t in texts[6:]]]]]],
        [["Main Menu events", [["Mouse", "On object clicked", "Tween", "Sine"]]]],
        [["FREE VIDEO GAME MUSIC PACK - Devil on the Dancefloor", ["audio/webm; codecs=opus"]],
         ["Thunderstruck", ["audio/webm; codecs=opus"]]],
        "media/", False, 854, 480, 4, False, "nearest", True, "1.0.2"]
    database = {"Menus": {str(i + 1): {"eng": e, "fr": f} for i, (e, f) in enumerate(CONSTRUCT_MENUS)},
                "Enemy1": {"HP": 4, "Color": "fff24236"}}
    for name, data in {
            "chrome_100_percent.pak": b"pak", "v8_context_snapshot.bin": b"v8", "brick.exe": b"MZ",
            "resources/app/package.json": b'{"main": "main.js"}',
            "resources/app/main.js": b"require('electron');",
            CONSTRUCT_APP + "index.html": b'<!DOCTYPE html><html><head><meta name="generator" content="Scirra Construct">'
                                          b'</head><body><script src="scripts/main.js" type="module"></script>'
                                          b'</body></html>',
            CONSTRUCT_APP + "scripts/c3runtime.js": b'"use strict";self.C3_ExpressionFuncs=[()=>"Menus."];',
            CONSTRUCT_APP + "data.json": json.dumps({"project": project_data}).encode("utf-8"),
            CONSTRUCT_APP + "Database.json": json.dumps(database, ensure_ascii=False, indent=2).encode("utf-8")}.items():
        write_bytes(os.path.join(folder, *name.split("/")), data)


def test_construct(base):
    game = os.path.join(base, "Brick Game")
    construct_game(game)
    data_path = os.path.join(game, *(CONSTRUCT_APP + "data.json").split("/"))
    database_path = os.path.join(game, *(CONSTRUCT_APP + "Database.json").split("/"))
    original = read_bytes(data_path)
    data = json.loads(original)
    check("Construct: data.json recognized as the project data (by the generic rules it would be a text file), the "
          "texts table not", scan.engine_data(data) == "Construct"
          and scan.above_threshold(scan._json_candidate("data.json", data))
          and scan.engine_data(json.loads(read_bytes(database_path))) is None)

    lines = []
    path, completed, _ = automatic.analyze_and_translate(game, "auto", "it", "dictionary", lines.append)
    paths = [f["path"] for f in json.loads(read_bytes(path))["file"]] if path else []
    menus = json.loads(read_bytes(database_path))["Menus"]
    check("Construct: data.json left out of the profile and untouched (written in the log), Database.json translated",
          completed and read_bytes(data_path) == original and CONSTRUCT_APP + "data.json" not in paths
          and CONSTRUCT_APP + "Database.json" in paths and menus["1"]["eng"].lower() == mock(CONSTRUCT_MENUS[0][0])
          and any("Project data of Construct" in r for r in lines))

    # game profile of an older version, which translated data.json too: the game no longer found its objects
    profile = json.loads(read_bytes(path))
    include, exclude = adapter_webjson.suggest_schemas(scan._json_candidate("data.json", data)["stats"])
    profile["file"].append({"path": CONSTRUCT_APP + "data.json", "format": "json", "include": include,
                            "exclude": exclude})
    scan.save_json(path, profile)
    old = project.Project(path, silent)
    old.translate(Translator())
    old.apply()
    translated = read_bytes(data_path) != original
    lines = []
    path, completed, _ = automatic.analyze_and_translate(game, "auto", "it", "dictionary", lines.append)
    paths = [f["path"] for f in json.loads(read_bytes(path))["file"]]
    check("Construct: data.json translated by an older version -> original put back byte for byte and removed from "
          "the profile", translated and completed and read_bytes(data_path) == original
          and not os.path.exists(data_path + project.BACKUP_SUFFIX) and CONSTRUCT_APP + "data.json" not in paths
          and any("data.json" in r and "original put back" in r for r in lines))
    check("Construct: Restore originals puts back the texts table too",
          automatic.restore(game, silent) and read_bytes(data_path) == original
          and json.loads(read_bytes(database_path))["Menus"]["1"]["eng"] == CONSTRUCT_MENUS[0][0])


# --- 8. Unreal -----------------------------------------------------------------------------------

def test_unreal(base):
    adapter_unreal.game_open = lambda c: False
    unlabeled = os.path.join(base, "Unreal without locres")
    paks = os.path.join(unlabeled, "Proj", "Content", "Paks")
    write_bytes(os.path.join(paks, "Proj-WindowsNoEditor.pak"),
                fake_unreal.pak_v9([("Proj/Content/Maps/Level.umap", b"map" * 50)]))
    os.makedirs(os.path.join(unlabeled, "Engine", "Binaries"))
    profiles_before = sorted(os.listdir(automatic.profiles_folder())) if os.path.isdir(
        automatic.profiles_folder()) else []
    log_file = []
    result = automatic._prepare_unreal(unlabeled, None, "auto", "it", {"results": []}, log_file.append)
    reason = result[1]["outcome"].reason
    check("Unreal without .locres: not supported, with the reason, no profile left behind",
              result[0] is None and result[1]["outcome"].code == "NOT_SUPPORTED" and ".locres" in reason
              and "no texts that Unreal can translate" in reason
              and sorted(os.listdir(automatic.profiles_folder()) if os.path.isdir(
                  automatic.profiles_folder()) else []) == profiles_before)
    mixed = os.path.join(base, "Unreal with broken pak")
    fake_unreal.create_game(mixed)
    write_bytes(os.path.join(mixed, "Proj", "Content", "Paks", "Proj-Broken.pak"), b"non e' un pak" * 20)
    skipped = []
    sources = adapter_unreal.find_locres(mixed, skipped)
    log_file = []
    path, outcome = automatic._prepare_unreal(mixed, None, "auto", "it", {"results": []}, log_file.append)
    check("an unreadable pak is skipped: the .locres of the others is found and the profile is created",
              [s[1] for s in sources] == ["Proj/Content/Localization/Game/en/Game.locres"]
              and len(skipped) == 1 and "Proj-Broken.pak" in skipped[0] and path and os.path.exists(path)
              and any("archives not read" in r and "Proj-Broken.pak" in r for r in log_file))

    # small pak mounted in a deeper folder (Remnant: '../../../Remnant/Content/'), language in the .locmeta of
    # another pak
    mounted = os.path.join(base, "Unreal mounted")
    paks = os.path.join(mounted, "Proj", "Content", "Paks")
    os.makedirs(os.path.join(mounted, "Engine", "Binaries"))
    entries = [("UI", "Start", "Start Game"), ("UI", "Quit", "Quit")]
    write_bytes(os.path.join(paks, "pakchunk0-WindowsNoEditor.pak"), fake_unreal.pak_v9(
        [("Proj/Content/Localization/Game/Game.locmeta", fake_unreal.locmeta("en"))]))
    write_bytes(os.path.join(paks, "pakchunk1-WindowsNoEditor.pak"), mounted_pak("../../../Proj/Content/", [
        ("Localization/Game/en/Game.locres", fake_unreal.locres_v2(entries)),
        ("Localization/Game/de/Game.locres", fake_unreal.locres_v2([("UI", "Start", "Spiel starten")]))]))
    sources = adapter_unreal.find_locres(mounted)
    _, texts, culture = adapter_unreal.texts_to_translate(mounted, silent)
    n = adapter_unreal.install(mounted, "it", "mounted", {"Start Game": "Inizia la partita", "Quit": "Esci"}, silent)
    patch = adapter_unreal.Pak(os.path.join(paks, adapter_unreal.pak_name("it")))
    translated = adapter_unreal.read_locres(patch.read_file("Proj/Content/Localization/Game/en/Game.locres"))
    check("pak mounted in a deeper folder: .locres found with the full name, translated into a patch pak with "
              "the root's mount point",
              [s[1] for s in sources] == ["Proj/Content/Localization/Game/en/Game.locres"] and culture == "en"
              and sorted(texts) == ["Quit", "Start Game"] and n == 2 and patch.mount == "../../../"
              and sorted(patch.entries) == ["Proj/Content/Localization/Game/en/Game.locres"]
              and [s for s, _ in translated["strings"]] == ["Inizia la partita", "Esci"])
    german = os.path.join(base, "Unreal German")
    write_bytes(os.path.join(german, "Proj", "Content", "Paks", "pakchunk0-WindowsNoEditor.pak"), fake_unreal.pak_v9(
        [("Proj/Content/Localization/Game/Game.locmeta", fake_unreal.locmeta("de"))]))
    write_bytes(os.path.join(german, "Proj", "Content", "Paks", "pakchunk1-WindowsNoEditor.pak"),
                mounted_pak("../../../Proj/Content/Localization/Game/", [
                    ("en/Game.locres", fake_unreal.locres_v2(entries)),
                    ("de/Game.locres", fake_unreal.locres_v2([("UI", "Start", "Spiel starten")]))]))
    check("source language from the .locmeta of another pak (de): the German .locres is translated",
              [(s[1], s[3]) for s in adapter_unreal.find_locres(german)]
              == [("Proj/Content/Localization/Game/de/Game.locres", "de")])
    loose = os.path.join(base, "Unreal loose")
    write_bytes(os.path.join(loose, "Proj", "Content", "Paks", "Proj-WindowsNoEditor.pak"),
                fake_unreal.pak_v9([("Proj/Content/Maps/Level.umap", b"map" * 50)]))
    write_bytes(os.path.join(loose, "Proj", "Content", "Localization", "Game", "en", "Game.locres"),
                fake_unreal.locres_v2(entries))
    _, outcome = automatic._prepare_unreal(loose, None, "auto", "it", {"results": []}, silent)
    check("Unreal with the .locres outside the archives: the reason does not say there are no localized texts",
              outcome["outcome"].code == "NOT_SUPPORTED"
              and "doesn't yet know how to translate" in outcome["outcome"].reason)


def mounted_pak(mount, file):
    """Uncompressed pak v9 with a mount point of choice (the names are relative to it), like pak_v9 of
    test/test_unreal.py."""
    body, entries = b"", []
    for name, data in file:
        h = hashlib.sha1(data).digest()
        def entry(off, d=data, h=h):
            return struct.pack("<qqqI", off, len(d), len(d), 0) + h + b"\x00" + struct.pack("<I", 0)
        entries.append((name, len(body), entry))
        body += entry(0) + data
    idx = fake_unreal.fs(mount) + struct.pack("<i", len(entries)) + b"".join(fake_unreal.fs(n) + v(o)
                                                                            for n, o, v in entries)
    tail = (b"\x00" * 16 + b"\x00" + struct.pack("<IIqq", 0x5A6F12E1, 9, len(body), len(idx))
            + hashlib.sha1(idx).digest() + b"\x00" + b"\x00" * 160)
    return body + idx + tail


# --- 8. log of the files skipped by the generic search -----------------------------------------------

def test_log(base):
    folder = os.path.join(base, "skipped")
    write_bytes(os.path.join(folder, "broken.json"), b"{non json")
    write_bytes(os.path.join(folder, "few.json"), json.dumps({"a": "Hello there friend", "b": "x"}).encode())
    write_bytes(os.path.join(folder, "texts.json"), json.dumps(
        {"t%d" % i: "This is the sentence number %d of the game" % i for i in range(30)}).encode())
    real = scan.MAX_JSON_SIZE
    scan.MAX_JSON_SIZE = 1000
    lines = []
    try:
        candidates, _ = scan.scan_folder(folder, lines.append)
    finally:
        scan.MAX_JSON_SIZE = real
    check("generic search: invalid and too large JSON files written to the log with how many there are",
              any("not valid JSON" in r and "broken.json" in r for r in lines)
              and any("too large" in r and "texts.json" in r for r in lines))
    candidates, _ = scan.scan_folder(folder, silent)
    lines = []
    profile = scan.create_profile("skipped", folder, candidates, "auto", "it", "fake", log=lines.append)
    check("files with few texts left out of the profile, written to the log with the numbers",
              [v["path"] for v in profile["file"]] == ["texts.json"]
              and any("few.json (1 texts" in r for r in lines))


# --- 9. files with a key=text for each line ----------------------------------------------------------

LANG = {
    "en_US": ("\ufeff## Menu\r\nmenu.play=Play\r\nmenu.quit = Quit \r\n\r\nmenu.ok=OK\t## the button\r\n"
              "tip.sword=\u00a7eTake the sword\u00a7r from %1$s: %d left.\t\t## a hint\r\n"
              "tip.jump=Press :_input_key.jump: to jump\\nover the wall\r\nid.model=mob.pig.say\r\n"
              "id.url=https://a.b/c\r\n"
              "id.empty=\r\nid.number=%d / %d\r\nsign.old=The door says \"closed\"\r\n"
              + "".join("line.%d=The %s is behind the hill.\r\n" % (i, w) for i, w in enumerate(
                  ("castle", "village", "river", "bridge", "mill", "harbor", "tower")))),
    "fr_FR": ("## Menu\nmenu.play=Jouer\nmenu.quit=Quitter\nmenu.ok=OK\n"
              "tip.sword=Prenez l'\u00e9p\u00e9e de %1$s: %d.\n"
              + "".join("line.%d=Le %s est derri\u00e8re la colline.\n" % (i, w) for i, w in enumerate(
                  ("ch\u00e2teau", "village", "fleuve", "pont", "moulin", "port", "donjon")))),
}


def pairs_game(folder, italian=False):
    texts = os.path.join(folder, "data", "packs", "base", "texts")
    write_bytes(os.path.join(folder, "Game.exe"), b"MZ" + b"\x00" * 100)
    for name, data in dict(LANG, **({"it_IT": LANG["fr_FR"].replace("Jouer", "Gioca")} if italian else {})).items():
        write_bytes(os.path.join(texts, name + ".lang"), data.encode("utf-8"))
    # neither the settings nor the files of a launcher, and nothing for a language that only one file seems to have
    write_bytes(os.path.join(folder, "config", "en.ini"), b"[video]\nmode=Full screen please\nname=The best game\n" * 9)
    keys = b"jump=Space\nup=W\ndown=S\nleft=A\nright=D\nfire=Mouse Left\nfont=Noto-Sans.ttf\ncolor=#FFCC00\nbig=on\n" \
           b"fast=off\nmode=wide\nview=near\nzoom=x\n"
    for code in ("en", "fr"):
        write_bytes(os.path.join(folder, "keyboard", code + ".ini"), keys)
    for code, data in (("it", b"start=Avvia il gioco adesso\nstop=Chiudi la finestra\n"),
                       ("en", b"start=Start the game now\nstop=Close the window\n")):
        write_bytes(os.path.join(folder, "launcher", code + ".ini"), data * 9)
    return os.path.join(texts, "en_US.lang")


def test_pairs(base):
    data = LANG["en_US"].encode("utf-8")
    f = adapter_lines.LinesFile(data)
    found = dict(f.texts())
    check("key=text: the texts without spaces, quotes and comments; no names, addresses and numbers (%d)" % len(found),
          f.mode == "pairs" and f.serialize({}) == data and not f.anomalies
          and [t for t in found.values() if "behind" not in t] == [
              "Play", "Quit", "OK", "\u00a7eTake the sword\u00a7r from %1$s: %d left.",
              "Press :_input_key.jump: to jump\\nover the wall", 'The door says "closed"'])
    quoted = b'[UI]\n; a comment\nplay = "Play now"\n// other\nstop=\'Stop\' it\n'
    f = adapter_lines.LinesFile(quoted)
    check("key=text with sections, comments and texts in quotes",
          [t for _, t in f.texts()] == ["Play now", "'Stop' it"]
          and f.serialize({f.texts()[0][0]: "Gioca ora"}) == quoted.replace(b"Play now", b"Gioca ora"))
    at = f.texts()[0][0]
    bad = ["", "Gioca\nora", "Gioca\tora", " Gioca", 'Gioca "ora"', "Gioca ## ora", "123"]
    check("translations that would break the line are refused",
          not any(adapter_lines.is_valid(at, "Play now", t) for t in bad)
          and adapter_lines.is_valid(at, "Play now", "Gioca = ora # 1")
          and adapter_lines.is_valid(f.texts()[1][0], "'Stop' it", 'Dice "basta"'))
    code = ('play="Play now";\nquit = "Quit",\nstop="Stop" // the button\nsay="He said \\"hi\\" to me"\n'
            'over=Game\\nOver\nchinese=\u5f00\u59cb\\n\u6e38\u620f\ncolor=#FFCC00\nfont=Noto-Sans.ttf\n')
    f = adapter_lines.LinesFile(code.encode())
    whole, refused = f.serialize_robust(dict(zip([p for p, _ in f.texts()], (
        "Gioca ora", "Esci", "Ferma", 'Dice "ciao" a me', "Fine", "Via"))))
    check("texts in quotes with a separator or a comment after them; an escaped quote cannot lose its mark",
          [t for _, t in f.texts()] == ["Play now", "Quit", "Stop", 'He said \\"hi\\" to me', "Game\\nOver",
                                        "\u5f00\u59cb\\n\u6e38\u620f"] and refused == [f.texts()[3][0]]
          and whole.startswith(b'play="Gioca ora";\nquit = "Esci",\nstop="Ferma" // the button\nsay="He'))
    values = ('yes=Yes/No\nfile=ui/button/ok\nmodel=minecraft:pig\nwait=Loading...\nversion=1.2.3\nhalf="Odd\n'
              'end=He said "a"\n')
    f = adapter_lines.LinesFile(values.encode())
    check("values for the game (paths, names, versions) told apart from short texts",
          [t for _, t in f.texts()] == ["Yes/No", "Loading...", '"Odd', 'He said "a"'])
    whole, refused = f.serialize_robust({f.texts()[1][0]: '"Carico"', f.texts()[3][0]: "Dice \u00aba\u00bb"})
    check("a translation that would be read as a text in quotes stays in the original, the others are written",
          refused == [f.texts()[1][0]] and b"wait=Loading...\n" in whole and "end=Dice \u00aba\u00bb".encode() in whole)
    many = adapter_lines.LinesFile(b"".join(b"k%d=Text number %d here\n" % (i, i) for i in range(4000)))
    wrong = {many.texts()[i][0]: '"in quotes"' for i in (7, 1999, 3998)}
    start = time.time()
    whole, refused = many.serialize_robust({p: wrong.get(p, "Testo") for p, _ in many.texts()})
    check("a big file with three wrong translations: only those stay in the original, at once",
          sorted(refused) == sorted(wrong) and whole.count(b"=Testo\n") == 3997 and time.time() - start < 20)
    prose = b"Hello.\nThis is a story = a long one.\nIt goes on.\nAnd on.\n"
    check("a text with an equals sign is not a key=text file", adapter_lines.LinesFile(prose).mode != "pairs")

    game = os.path.join(base, "Pairs")
    path = pairs_game(game)
    before = fingerprints(game)
    automatic.create_backend = lambda name, log=print: Translator()
    _, _, outcome = automatic.analyze_and_translate(game, "auto", "it", "dictionary", silent)
    check("engine not recognized: the texts are found, and translated only if the player wants to try",
          outcome["outcome"].code == "NOT_SUPPORTED" and "experimental" in outcome["outcome"].actions
          and fingerprints(game) == before)
    profile, _, outcome = automatic.analyze_and_translate(game, "auto", "it", "dictionary", silent, force=True)
    entries = json.load(open(profile, encoding="utf-8"))["file"] if profile else []
    check("only the English .lang file is translated (%s)" % [e["path"] for e in entries],
          entries == [{"path": "data/packs/base/texts/en_US.lang", "format": "lines"}])
    written = adapter_lines.LinesFile(read_bytes(path))
    now = dict(written.texts())
    changed = {t for at_, t in found.items() if now.get(at_) != t}
    check("translated in place, with colors, icons and values as they were (%d texts)" % len(changed),
          "Play" in changed and len(changed) >= 8 and written.serialize({}) == read_bytes(path)
          and written.serialize(found) == data
          and all(c in read_bytes(path) for c in (
              "\u00a7e".encode(), "\u00a7r".encode(), b"%1$s", b"%d", b":_input_key.jump:", b"\t\t## a hint\r\n")))
    check("nothing else changed", [k for k in before if fingerprints(game)[k] != before[k]]
          == [os.path.relpath(path, game)])
    automatic.restore(game, silent)
    check("key=text: restored", fingerprints(game) == before)

    official = os.path.join(base, "Pairs with Italian")
    pairs_game(official, italian=True)
    before = fingerprints(official)
    profile, _, outcome = automatic.analyze_and_translate(official, "auto", "it", "dictionary", silent)
    check("it_IT.lang: official language found, no automatic translation",
          profile is None and outcome["outcome"].code == "OFFICIAL" and fingerprints(official) == before)


# --- 9b. .properties, .cfg and .xml files ---------------------------------------------------------------

WORDS = ("castle", "village", "river", "bridge", "mill", "harbor", "tower")
MOTS = ("ch\u00e2teau", "village", "fleuve", "pont", "moulin", "port", "donjon")
ENGLISH = [("menu.play", "Play"), ("menu.quit", "QUIT")] + [
    ("line.%d" % i, "The %s is behind the hill, my friend." % w) for i, w in enumerate(WORDS)] + [
    ("say.%d" % i, "I have never seen the %s at night." % w) for i, w in enumerate(WORDS)]
FRENCH = [("menu.play", "Jouer"), ("menu.quit", "QUITTER")] + [
    ("line.%d" % i, "Le %s est derri\u00e8re la colline, mon ami." % w) for i, w in enumerate(MOTS)] + [
    ("say.%d" % i, "Je n'ai jamais vu le %s pendant la nuit." % w) for i, w in enumerate(MOTS)]


def pairs_text(texts):
    return "".join("%s=%s\n" % t for t in texts).encode("utf-8")


def xml_text(texts, name="English"):
    return ('<?xml version="1.0" encoding="utf-8"?>\r\n<!-- made by hand -->\r\n<infotexts language="%s" '
            'translatedname="%s">\r\n' % (name, name) + "".join("  <%s>%s</%s>\r\n" % (k, t, k) for k, t in texts)
            + "</infotexts>\r\n").encode("utf-8")


def strings_text(texts, _name=None):
    return ("<strings>\n" + "".join('\t<string id="%s" value="%s" icon="%s.png" size="small"/>\n' % (k, t, k)
                                    for k, t in texts) + "</strings>\n").encode("utf-16")


def refused(reader, data):
    try:
        reader(data)
    except adapter_lines.LinesError:
        return True
    return False


def test_properties(_base):
    data = (r"""# a comment = not a text
! another
menu.play=Play
menu.quit : Quit the game
menu.load Load a game
tip.long = A long text that \
           goes on here
tip.next=\
    On its own line
turn={0}''s turn, it''s late
quoted='{'0'}' is a brace
count={0,choice,0#no files|1#one file|1<{0} files}
say=He said\: \u00e8 \u2014 wow\nSecond line
path=C\:\\Games\\x
file=ui/button.png
empty=
end=The end""").replace("\n", "\r\n").encode()
    f = adapter_properties.PropertiesFile(data)
    found = {p[1]: t for p, t in f.texts()}
    check(".properties: '=', ':' and spaces, long lines, escapes, doubled apostrophes; no comments, files and choices",
          f.serialize({}) == data == f.serialize(dict(f.texts())) and found == {
              "menu.play": "Play", "menu.quit": "Quit the game", "menu.load": "Load a game",
              "tip.long": "A long text that goes on here", "tip.next": "On its own line",
              "turn": "{0}'s turn, it's late", "say": "He said: \u00e8 \u2014 wow\nSecond line", "end": "The end"})
    new = {**dict(f.texts()), ("key", "turn"): "Tocca a {0}, \u00e8 l'ora", ("key", "menu.quit"): "L'uscita \U0001f600",
           ("key", "say"): "Disse: s\u00ec\nE basta", ("key", "tip.next"): "Una riga"}
    written, wrong = f.serialize_robust({**new, ("key", "end"): " "})
    check(".properties: an ASCII file stays ASCII, with the apostrophes of MessageFormat; the other lines are the same",
          wrong == [("key", "end")] and written.isascii() and b"turn=Tocca a {0}, \\u00e8 l''ora\r\n" in written
          and b"menu.quit : L'uscita \\ud83d\\ude00\r\n" in written
          and b"say=Disse\\: s\\u00ec\\nE basta\r\n" in written and b"tip.next=\\\r\n    Una riga\r\n" in written
          and dict(adapter_properties.PropertiesFile(written).texts()) == new
          and len(set(written.splitlines()) ^ set(data.splitlines())) == 8)
    first = ("key", "a")

    def after(text, translated):
        return adapter_properties.PropertiesFile(text).serialize({first: translated})
    check(".properties: UTF-8 stays UTF-8, Latin-1 gets escapes, and the apostrophes are as the other texts have them",
          after("a=A caf\u00e9\n".encode("utf-8"), "Un t\u00e8") == "a=Un t\u00e8\n".encode("utf-8")
          and after("a=A caf\u00e9\nb=\u00e9\n".encode("latin-1"), "Un t\u00e8") == b"a=Un t\\u00e8\nb=\xe9\n"
          and after(b"a=Take {0}\nb=Don't take {0}\n", "L'arma {0}").startswith(b"a=L'arma {0}\n")
          and after(b"a=Take {0}\nb=It''s late\n", "L'arma {0}").startswith(b"a=L''arma {0}\n")
          and after(b"a=Take {0}\nb=It's late\n", "L'arma {0}").startswith(b"a=L\\u2019arma {0}\n"))
    check(".properties: a letter in UTF-8 that is only in a comment says nothing about the texts",
          after("# \u00a9 M\u00fcller\na=A tea\n".encode("utf-8"), "Un t\u00e8")
          == "# \u00a9 M\u00fcller\na=Un t\\u00e8\n".encode("utf-8"))


def test_xml(_base):
    data = """<?xml version='1.0' encoding='utf-8'?>
<!-- a <b> comment -->
<infotexts language='English' name='The English of the game'>
 <menu.play>Play &amp; win</menu.play>
 <s id='a' text='It&apos;s "here"' image='a b c d.png' color='#ffffff' align='left'/>
 <s id='b'>
   Press <b>A</b> or <i>B</i> now&#10;</s>
 <s id='c'><![CDATA[One & <b>two</b>]]></s>
 <s id='d'>x &lt;color=red&gt;y&lt;/color&gt; z</s>
 <s id='e' note='For who translates it'>Two
lines</s><font>Arial Bold</font><s id='f'>12</s><s id='g'>ui.png</s>
 <entry><key>play the game</key><value>Let's play</value></entry><s id='h' english='Old name'/>
</infotexts>
""".replace("\n", "\r\n")
    f = adapter_xml.XMLFile(data.encode())
    places = ["menu.play", "s#a@text", "s#b", "s#c", "s#d", "s#e", "entry/value"]
    check("XML: the texts of tags and attributes, without ids, files, colors, notes and the first tag",
          f.texts() == list(zip(places, ["Play & win", "It's \"here\"", "Press <b>A</b> or <i>B</i> now",
                                         "One & <b>two</b>", "x <color=red>y</color> z", "Two\nlines", "Let's play"]))
          and f.references == 1 and f.serialize({}) == data.encode() == f.serialize(dict(f.texts())))
    labels = """<t><options.music>Music</options.music><Sound>Sound</Sound><PressAnyKey>Press any key</PressAnyKey>
<HintKey>Press it now</HintKey><itemType>weapon</itemType><font>Arial Bold</font><type>Magic sword</type>
<event id='1'>You have found a key</event><source>The old text of it</source><Polish>Zagraj w to</Polish></t>"""
    check("XML: a label whose tag has a technical name is a text, a font, a type and another language are not",
          [t for _, t in adapter_xml.XMLFile(labels.encode()).texts()] == [
              "Music", "Sound", "Press any key", "Press it now", "You have found a key"])
    names = """<d><item><key><string>Play</string></key><value><string>Play now</string></value></item>
<e><Name>Quit</Name><Value>Quit the game</Value></e><u><name>Old tank</name><model>units/tank_1.mdl</model>
<portrait>Portraits/Old man.png</portrait><boss>True</boss><next>SceneTwo</next><answer_true>True</answer_true>
<AutoSave>AutoSave</AutoSave><power>10</power><l text='Hello' voice='The old man says hello.wav'/></u>
<key><name>Guard</name><text>Stop there</text></key><s id='x'>PlayStation</s></d>"""
    check("XML: the keys of a dictionary, the files, the true and false and the names of the code are not texts",
          [t for _, t in adapter_xml.XMLFile(names.encode()).texts()] == [
              "Play now", "Quit the game", "Old tank", "True", "AutoSave", "Hello", "Guard", "Stop there",
              "PlayStation"])
    new = ["Vai <ora> & vinci", "\u00c8 \"l'ora\"", "Ora <i>B</i> o <b>A</b>", "Uno & <b>due</b>",
           "x <color=red>\u00e8</color>", "Due\nrighe", "Giochiamo"]
    want = data
    for old, text in (("Play &amp; win", "Vai &lt;ora&gt; &amp; vinci"),
                      ("It&apos;s \"here\"", "\u00c8 \"l&apos;ora\""),
                      ("Press <b>A</b> or <i>B</i> now", "Ora <i>B</i> o <b>A</b>"), ("One & <b>two", "Uno & <b>due"),
                      ("red&gt;y&lt;/color&gt; z", "red&gt;\u00e8&lt;/color&gt;"), ("Two\r\nlines", "Due\r\nrighe"),
                      ("Let's play", "Giochiamo")):
        want = want.replace(old, text)
    check("XML: only the texts change, and every other byte stays",
          f.serialize(dict(zip(places, new))) == want.encode())
    written, wrong = f.serialize_robust({
        "s#b": "Ora </b>A<b> o <i>B</i>", "s#a@text": "", "s#c": "a]]>b", "s#d": "x \x01 y", "s#e": "Due\nrighe",
        "menu.play": "Gioca"})
    check("XML: a translation that would break the file stays in the original, without the others",
          sorted(wrong) == ["s#a@text", "s#b", "s#d"] and b"<s id='c'>a]]&gt;b</s>" in written)
    f = adapter_xml.XMLFile(b"<t><s>Press <b>A</b> now</s><s><b>Wait here</b></s><p>Take <b>it</b></p></t>")
    written, wrong = f.serialize_robust({"s": "Premi A <b></b> ora", "p": "<b>Prendilo</b>"})
    check("XML: a translation that empties a tag, or puts all its words in one, does not stop the whole file",
          wrong == ["p"] and b"<s>Premi A <b></b> ora</s><s><b>Wait here</b></s><p>Take <b>it</b></p>" in written)
    twice = b"<t><s id='x'>One of them</s><s id='x'>The other one</s><s id='x (2)'>The third one</s></t>"
    f = adapter_xml.XMLFile(twice)
    mixed = adapter_xml.XMLFile(twice.replace(b"<t>", b"<t><p>Here").replace(b"</t>", b"</p></t>"))
    check("XML: keys written twice, next to one that looks like the second of them", len(mixed.texts()) == 1 and
          f.serialize({p: str(i) + " a" for i, (p, _) in enumerate(f.texts())}) ==
          b"<t><s id='x'>0 a</s><s id='x'>1 a</s><s id='x (2)'>2 a</s></t>")
    f = adapter_xml.XMLFile(("<?xml version='1.0' encoding='windows-1252'?><t><a><![CDATA[One & \u00e8]]></a>"
                             "<b><![CDATA[Two]]></b></t>").encode("cp1252"))
    check("XML: a CDATA section does without its marks for the letters that its encoding does not have",
          f.serialize({"a": "\u0416 & \u00e8", "b": "Du\u00e8"}).endswith(
              "<a>&#1046; &amp; \u00e8</a><b><![CDATA[Du\u00e8]]></b></t>".encode("cp1252")))
    stray = "<t><c>;<s id='1'><![CDATA[One of them]]></s><s id='2'><![CDATA[%s]]></s></c></t>" % ("Long text " * 600)
    most, data = adapter_xml.MAX_SIZE, b"<t><s>The old house</s></t>"
    adapter_xml.MAX_SIZE = len(data)
    longer = adapter_xml.XMLFile(data).serialize({"s": "La vecchia casa sulla collina"})
    adapter_xml.MAX_SIZE = most
    check("XML: a stray sign in a part of the file does not hide its texts; a translation can be larger than the limit",
          len(adapter_xml.XMLFile(stray.encode()).texts()) == 2 and len(longer) > len(data))
    same = []
    for codec, head in (("utf-16", "utf-16"), ("utf-8-sig", "utf-8"), ("utf-8", "utf-16"), ("latin-1", "iso-8859-1")):
        text = '<?xml version="1.0" encoding="%s"?><a><b>Caf\u00e9 and tea</b><c>The end</c></a>' % head
        new = adapter_xml.XMLFile(text.encode(codec)).serialize({"c": "\u201cFine\u201d \u00e8"})
        end = "&#8220;Fine&#8221; \u00e8" if codec == "latin-1" else "\u201cFine\u201d \u00e8"
        same.append(new == text.replace("The end", end).encode(codec))
    check("XML: UTF-16, UTF-8 with its mark, a wrong declaration of .NET, Latin-1", all(same))
    bomb = "<!DOCTYPE a [<!ENTITY b0 'lol'>%s]><a><b>&b9;</b></a>" % "".join(
        "<!ENTITY b%d '%s'>" % (i, "&b%d;" % (i - 1) * 10) for i in range(1, 10))
    start = time.time()
    check("XML: entities without end, tags without end, damaged files and the help of a library are refused at once",
          all(refused(adapter_xml.XMLFile, x.encode()) for x in (
              bomb, "<a>" * 100000, "<a><b></a>", "", "text", "<?xml version='1.0' encoding='cp-252'?><a/>",
              "<doc><members><m>The text of it</m></members></doc>"))
          and time.time() - start < 5)
    names = {"en.xml": "{L}.xml", "lang_en.xml": "lang_{L}.xml", "Text/English/Dialogue.xml": "Text/{L}/Dialogue.xml",
             "English/EnglishVanilla.xml": "{L}/{L}Vanilla.xml", "T/SimplifiedChineseVanilla.xml": "T/{L}Vanilla.xml",
             "Loc/German/quests/one.xml": "Loc/{L}/quests/one.xml", "stringsFR.xml": "strings{L}.xml",
             "text_pt-BR.xml": "text_{L}.xml", "NoEnemies.xml": None, "ItemList.xml": None, "data/level1.xml": None}
    check("XML: the language in the name of a file or folder",
          all((adapter_xml.family(rel) or (None,))[0] == family for rel, family in names.items()))


def test_language_files(base):
    """The same game with its texts in each format, through all that can happen to it."""
    german = [(k, v.replace("Je n'ai", "Ich habe").replace("Le ", "Das ")) for k, v in FRENCH]
    layouts = {
        "properties": ("text/ui.properties", {"text/ui.properties": pairs_text(ENGLISH), "text/ui_de.properties":
                       pairs_text(german), "text/ui_%s.properties": pairs_text(FRENCH),
                       "server.properties": b"motd=Welcome to the server\nmode=easy\n" * 9}),
        "cfg": ("data/locale/en/base.cfg", {"data/locale/en/base.cfg": b"[ui]\n" + pairs_text(ENGLISH),
                "data/locale/%s/base.cfg": b"[ui]\n" + pairs_text(FRENCH), "cfg/autoexec.cfg": pairs_text(ENGLISH),
                "cfg/config_en.cfg": pairs_text(ENGLISH), "cfg/config_fr.cfg": pairs_text(FRENCH)}),
        "xml by folder": ("Texts/English/EnglishVanilla.xml", {
            "Texts/English/EnglishVanilla.xml": xml_text(ENGLISH), "Texts/%s/%sVanilla.xml": xml_text(FRENCH, "French"),
            "Data/items.xml": xml_text(ENGLISH, "none"), "Data/settings_en.xml": xml_text(ENGLISH),
            "Data/settings_fr.xml": xml_text(FRENCH)}),
        "xml by name": ("lang/en.xml", {"lang/en.xml": strings_text(ENGLISH), "lang/%s.xml": strings_text(FRENCH)}),
        "xml by its first tag": ("Texts/one.xml", {"Texts/one.xml": xml_text(ENGLISH),
                                                   "Texts/two.xml": xml_text(FRENCH, "%s")}),
    }
    for name, (source, files) in layouts.items():
        for other in ("fr", "it"):
            long = {"fr": "French", "it": "Italian"}[other] if name.startswith("xml by f") else other
            game = os.path.join(base, "Language files", name, other)
            write_bytes(os.path.join(game, "Game.exe"), b"MZ" + b"\x00" * 100)
            for rel, data in files.items():
                write_bytes(os.path.join(game, rel.replace("%s", long)), data.replace(b"%s", long.encode()))
            before, path = fingerprints(game), os.path.join(game, *source.split("/"))
            asked = Translator()
            automatic.create_backend = lambda name, log=print, asked=asked: asked

            def go(dest="it", force=True):
                asked.received.clear()
                return automatic.analyze_and_translate(game, "auto", dest, "dictionary", silent, force=force)
            _, _, outcome = go(force=False)
            if other == "it":
                check("%s: the game's own Italian is found" % name,
                      outcome["outcome"].code == "OFFICIAL" and fingerprints(game) == before)
                continue
            check("%s: translated only if the player wants to try, as the other files with a key=text" % name,
                  "experimental" in outcome["outcome"].actions and fingerprints(game) == before)
            profile, done, _ = go()
            entries = automatic._read_profile(profile)["file"] if profile else []
            texts = [t for _, t in adapter_lines.read_file(path).texts()]
            check("%s: only the original file is translated, whole" % name,
                  done and entries == [{"path": source, "format": "lines"}] and texts[:2] == ["Gioca", "ESCI"]
                  and len(texts) == len(ENGLISH) and not set(texts) & {t for _, t in ENGLISH}
                  and [k for k in before if fingerprints(game)[k] != before[k]] == [os.path.normpath(source)])
            first = read_bytes(path)
            go()
            check("%s: a second time nothing is asked and nothing changes" % name,
                  not asked.received and read_bytes(path) == first)
            go("es")
            original = adapter_lines.read_file(path + project.BACKUP_SUFFIX)
            check("%s: another language starts from the original" % name, [t for _, t in original.texts()] == [
                t for _, t in ENGLISH] and {t for t in asked.received if " " in t} == {t for _, t in ENGLISH[2:]})
            write_bytes(path, read_bytes(path + project.BACKUP_SUFFIX).replace(
                "my friend".encode("utf-16-le"), "my dear friend".encode("utf-16-le")).replace(
                    b"my friend", b"my dear friend"))  # (an update of the game)
            updated = fingerprints(game)
            go()
            check("%s: after an update only the new texts are asked" % name,
                  len(asked.received) == len(WORDS) and all("my dear" in t for t in asked.received)
                  and adapter_lines.read_file(path).texts()[0][1] == "Gioca")
            project.Project(automatic.find_profile(game), silent).apply()
            automatic.restore(game, silent)
            check("%s: restored" % name, fingerprints(game) == updated)
    # the same XML in a game that says it is made with MonoGame, and XML files that are not for languages
    data = {"Data/items.xml": xml_text(ENGLISH), "Data/enemy_id.xml": xml_text(ENGLISH[:5]), "lang/fr.xml": b"<a/>",
            "de/Library.xml": b"<doc><members><m>The text of the library</m></members></doc>",
            "options.xml": b"<o><volume value='The high one'/></o>", "options_en.cfg": pairs_text(ENGLISH)}
    game = os.path.join(base, "Language files", "none")
    for rel, content in data.items():
        write_bytes(os.path.join(game, rel), content)
    candidates, others = scan.scan_folder(game, silent)
    check("XML and .cfg files without languages are not read, and the log counts them",
          candidates == [] and len(others["XML"]) == 5)
    # a game that draws its texts: for each language, the English text and its picture
    game = os.path.join(base, "Language files", "pictures")
    write_bytes(os.path.join(game, "Game.exe"), b"MZ" + b"\x00" * 100)
    for code in ("french", "italian", "brazilianportuguese"):
        write_bytes(os.path.join(game, "languages", code, "texts.xml"), ("<strings>%s</strings>" % "".join(
            '<string id="%s" english="%s" image="%s.png"/>' % (k, t, k) for k, t in ENGLISH)).encode())
    before, codes = fingerprints(game), []
    for dest in ("it", "pt-BR", "pl"):
        _, _, outcome = automatic.analyze_and_translate(game, "auto", dest, "dictionary", silent, force=True)
        codes.append(outcome["outcome"].code)
    check("XML: a language whose texts are pictures is there; for the others nothing is translated (%s)" % codes,
          codes == ["OFFICIAL", "OFFICIAL", "NOT_SUPPORTED"] and fingerprints(game) == before)


def test_files_beside_the_texts(base):
    """Files named after a language that say nothing about the languages of the game, and the files of few texts."""
    def nation(of):
        return ("<n>%s</n>" % "".join("<unit id='%d' description='The %s soldier number %d is strong and it is in the "
                                      "field'/>" % (i, of, i) for i in range(12))).encode()

    def go(name, files, dest="it", force=True):
        game = os.path.join(base, "Beside", name)
        for rel, data in files.items():
            write_bytes(os.path.join(game, *rel.split("/")), data)
        automatic.create_backend = lambda name, log=print: Translator()
        before = fingerprints(game)
        profile, _, outcome = automatic.analyze_and_translate(game, "auto", dest, "dictionary", silent, force=force)
        paths = sorted(f["path"] for f in automatic._read_profile(profile)["file"]) if profile else []
        automatic.restore(game, silent)
        return outcome["outcome"].code, paths, fingerprints(game) == before
    page = {"index.html": (PAGE % "").encode(), "lang/en.json": json.dumps(dict(ENGLISH)).encode()}
    java = {"jre/lib/deploy/messages%s.properties" % code: pairs_text(texts) for code, texts in (
        ("", ENGLISH), ("_fr", FRENCH), ("_it", FRENCH))}
    check("the messages of the Java that comes with a game are not its texts",
          go("java", {"Game.exe": b"MZ", "data/text.json": page["lang/en.json"], **java}) == (
              "OK", ["data/text.json"], True))
    code, paths, same = go("nations", {**page, **{"data/nations/%s.xml" % n: nation(n) for n in (
        "english", "french", "italian")}})
    check("files named after the nations of a game, all in English, are not its translations",
          code == "OK" and same and {"lang/en.json", "data/nations/italian.xml"} <= set(paths))
    few = {"credits/%s.xml" % code: strings_text([("a", text)]) for code, text in (
        ("en", "Thanks to all the players"), ("fr", "Merci \u00e0 tous les joueurs"),
        ("it", "Grazie a tutti i giocatori"))}
    check("a file of a few words in Italian does not mean that a game with many other texts is in Italian",
          go("credits", {**page, **few}) == ("OK", ["index.html", "lang/en.json"], True)
          and go("only credits", {"Game.exe": b"MZ", **few})[0] == "OFFICIAL")
    talks = {"Game.exe": b"MZ", "Text/English/menu.xml": xml_text(ENGLISH), "Text/French/menu.xml": xml_text(FRENCH)}
    for i in range(0, len(ENGLISH), 4):
        talks["Text/English/npc%d.xml" % i] = xml_text(ENGLISH[i:i + 4])
        talks["Text/French/npc%d.xml" % i] = xml_text(FRENCH[i:i + 4], "French")
    tanks = {"units/%s/%s.xml" % (n, kind): nation(n)[:330].rsplit(b"<unit", 1)[0] + b"</n>"
             for n in ("german", "russian", "english") for kind in ("tank", "plane", "truck", "ship", "gun", "car")}
    wide = {k: xml_text([(a.replace("menu", "set"), b) for a, b in t], "x") for k, t in (
        ("en", ENGLISH), ("fr", FRENCH), ("it", FRENCH))}
    for name, paths in (("folder", ("text/%s/ui.xml", "text/ui.xml")), ("end", ("text/ui%s.xml", "text/ui.xml")),
                        ("start", ("text/%s_ui.xml", "text/ui.xml")), ("default", ("text/%s.xml", "text/default.xml")),
                        ("settings", ("text/%s/settings.xml", "text/settings.xml"))):
        files = {"Game.exe": b"MZ", paths[1]: wide["en"]}
        files.update((paths[0] % code, wide["fr"].replace(b"Le ", b"Le %s " % code.encode()))
                     for code in ("French", "German"))
        check("XML: the original without a language in its path is translated, not its translations (%s)" % name,
              go("original, " + name, files) == ("OK", [paths[1]], True))
    check("a file with the same texts in the same language as those of its folder is not the original",
          go("two originals", {"Game.exe": b"MZ", "units/a.xml": wide["en"], "units/en/a.xml": wide["en"],
                               "units/fr/a.xml": wide["fr"]}) == ("OK", ["units/en/a.xml"], True))
    menus = {"Text/%s/%s.xml" % (a, b): xml_text(t) for a, t in (("English", ENGLISH), ("French", FRENCH))
             for b in ("Menu", "Settings")}
    menus.update(("i18n/settings_%s.properties" % a, pairs_text(t)) for a, t in (("en", ENGLISH), ("fr", FRENCH)))
    check("the words of the settings menu, in the files of a language, are translated too",
          go("settings", {"Game.exe": b"MZ", **menus}) == (
              "OK", ["Text/English/Menu.xml", "Text/English/Settings.xml", "i18n/settings_en.properties"], True))
    large = {"lang/%s.json" % code: json.dumps({"k%d_%d" % (i, j): "%s %d" % (t, j) for j in range(20) for i, (_, t) in
                                               enumerate(texts)}).encode() for code, texts in (
                                                   ("en", ENGLISH), ("fr", FRENCH))}
    helps = {"help/%s.xml" % code: wide[code] for code in wide}
    check("the help in Italian does not mean that a game with twenty times its texts is in Italian",
          go("help", {**page, **large, **helps}) == ("OK", ["help/en.xml", "index.html", "lang/en.json"], True)
          and go("help, few texts", {**page, **helps})[0] == "OFFICIAL")
    code, paths, same = go("talks", {**talks, **tanks}, "es")
    check("XML: the short files of a language (one for each dialogue) are translated too, not those of data",
          code == "OK" and same and paths == sorted(p for p in talks if "English" in p))


# --- 10. one JSON file with all the languages ------------------------------------------------------------

SPOKEN = {
    "en": ["New game", "Settings", "Exit to desktop", "Are you sure you want to delete this save?",
           "The door is locked. You need a key.", "You have found a rusty key!", "Press any button to continue.",
           "My father used to fish here when I was a child.", "Don't go into the forest at night.",
           "The bridge collapsed after the storm.", "Thank you for your help, stranger.",
           "I have nothing else to tell you.", "Your bag is full.", "QUIT"],
    "fr": ["Nouvelle partie", "Param\u00e8tres", "Quitter vers le bureau",
           "Voulez-vous vraiment supprimer cette sauvegarde ?",
           "La porte est verrouill\u00e9e. Il vous faut une cl\u00e9.",
           "Vous avez trouv\u00e9 une cl\u00e9 rouill\u00e9e !", "Appuyez sur un bouton pour continuer.",
           "Mon p\u00e8re p\u00eachait ici quand j'\u00e9tais enfant.", "N'allez pas dans la for\u00eat la nuit.",
           "Le pont s'est effondr\u00e9 apr\u00e8s la temp\u00eate.", "Merci pour votre aide, \u00e9tranger.",
           "Je n'ai rien d'autre \u00e0 vous dire.", "Votre sac est plein.", "QUITTER"],
    "de": ["Neues Spiel", "Einstellungen", "Zum Desktop beenden",
           "M\u00f6chtest du diesen Spielstand wirklich l\u00f6schen?",
           "Die T\u00fcr ist verschlossen. Du brauchst einen Schl\u00fcssel.", "Du hast einen Schl\u00fcssel gefunden!",
           "Dr\u00fccke eine Taste, um fortzufahren.", "Mein Vater hat hier geangelt, als ich ein Kind war.",
           "Geh nachts nicht in den Wald.", "Die Br\u00fccke ist nach dem Sturm eingest\u00fcrzt.",
           "Danke f\u00fcr deine Hilfe, Fremder.", "Ich habe dir nichts weiter zu sagen.", "Deine Tasche ist voll.",
           "BEENDEN"],
    "it": ["Nuova partita", "Impostazioni", "Esci al desktop", "Vuoi davvero cancellare questo salvataggio?",
           "La porta \u00e8 chiusa a chiave. Ti serve una chiave.", "Hai trovato una chiave arrugginita!",
           "Premi un pulsante per continuare.", "Mio padre pescava qui quando ero bambino.",
           "Non andare nella foresta di notte.", "Il ponte \u00e8 crollato dopo la tempesta.",
           "Grazie per il tuo aiuto, straniero.", "Non ho altro da dirti.", "La tua borsa \u00e8 piena.", "ESCI"]}
TITLES = range(len(SPOKEN["en"]))


PAGE = "<html><head><title>Mill</title></head><body>%s<script src='game.js'></script></body></html>"


def web_game(folder, files, page=PAGE % ""):
    for name, data in dict({"index.html": page, "game.js": "start();", "package.json": {
            "name": "mill", "main": "index.html"}}, **files).items():
        data = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=1)
        write_bytes(os.path.join(folder, *name.split("/")), data.encode("utf-8"))
    return folder


def translate(folder, dest="it", **options):
    """(outcome, the entries of the game profile, log)"""
    lines = []
    path, _, result = automatic.analyze_and_translate(folder, options.pop("origin", "auto"), dest, "dictionary",
                                                      lines.append, **options)
    return result["outcome"], json.loads(read_bytes(path))["file"] if path else None, lines


def read_json(folder, name):
    return json.loads(read_bytes(os.path.join(folder, *name.split("/"))).decode("utf-8"))


SHAPES = {  # {name: (the file with these languages, the texts of a language in it)}
    "sections": (lambda codes: {c: {"t%d" % i: SPOKEN[c[:2].lower()][i] for i in TITLES} for c in codes},
                 lambda data, c: list(data[c].values())),
    "container": (lambda codes: {"version": "1.2", "translations": {
        c: {"menu": {"t%d" % i: SPOKEN[c[:2].lower()][i] for i in TITLES}} for c in codes}},
        lambda data, c: list(data["translations"][c]["menu"].values())),
    "i18next": (lambda codes: {c: {"translation": {
        "t%d" % i: SPOKEN[c[:2].lower()][i] for i in TITLES}} for c in codes},
                lambda data, c: list(data[c]["translation"].values())),
    "entries": (lambda codes: {"menu": {"t%d" % i: {c: SPOKEN[c[:2].lower()][i] for c in codes} for i in TITLES}},
                lambda data, c: [data["menu"]["t%d" % i][c] for i in TITLES]),
    "rows": (lambda codes: [dict({"id": "text_%d" % i, "note": "Shown in the main menu"},
                                 **{c: SPOKEN[c[:2].lower()][i] for c in codes}) for i in TITLES],
             lambda data, c: [row[c] for row in data]),
    "names": (lambda codes: [dict({"id": i}, **{"text_" + c: SPOKEN[c[:2].lower()][i] for c in codes}) for i in TITLES],
              lambda data, c: [row["text_" + c] for row in data]),
    "objects": (lambda codes: {c: {"lines": [{"type": "line", "text": SPOKEN[c[:2].lower()][i]} for i in TITLES]}
                               for c in codes}, lambda data, c: [x["text"] for x in data[c]["lines"]]),
}


def test_languages_in_a_file(base):
    automatic.create_backend = lambda name, log=print: Translator()
    for shape, (build, of_language) in SHAPES.items():
        game = web_game(os.path.join(base, "all " + shape), {"data/lang.json": build(("en", "fr", "it"))})
        before = fingerprints(game)
        result, entries, lines = translate(game)
        check("all the languages in a file (%s), Italian too: OFFICIAL, nothing touched" % shape,
              result.code == "OFFICIAL" and entries is None and fingerprints(game) == before
              and "translate_anyway" in result.actions and any("data/lang.json" in r for r in lines))
        result, entries, _ = translate(game, translate_anyway=True)
        data = read_json(game, "data/lang.json")
        check("all the languages in a file (%s), translate anyway: only the English texts" % shape,
              result.code == "OK" and all(of_language(data, c) == SPOKEN[c] for c in ("it", "fr"))
              and not set(of_language(data, "en")[:13]) & set(SPOKEN["en"]))
        automatic.restore(game, silent)
        check("all the languages in a file (%s): restored byte for byte" % shape, fingerprints(game) == before)
        game = web_game(os.path.join(base, "no Italian " + shape), {"data/lang.json": build(("fr", "en", "de"))})
        result, entries, _ = translate(game)
        data = read_json(game, "data/lang.json")
        now = of_language(data, "en")
        check("without Italian (%s): the English texts translated, French, German and the rest as they were" % shape,
              result.code == "OK" and not set(now[:13]) & set(SPOKEN["en"]) and of_language(data, "de") == SPOKEN["de"]
              and of_language(data, "fr") == SPOKEN["fr"] and (shape != "rows" or data[0]["id"] == "text_0"
                                                               and data[0]["note"] == "Shown in the main menu"))

    build, of_language = SHAPES["sections"]
    game = web_game(os.path.join(base, "regions"), {"data/a.json": build(("en-US", "fr_FR", "it-IT"))})
    check("codes with a region: recognized", translate(game)[0].code == "OFFICIAL")
    names = {"english": "en", "italiano": "it", "Deutsch": "de"}
    game = web_game(os.path.join(base, "named"), {"data/a.json": {
        n: {"t%d" % i: SPOKEN[c][i] for i in TITLES} for n, c in names.items()}})
    check("names of the languages: recognized", translate(game)[0].code == "OFFICIAL")
    few = build(("en", "fr"))
    few["it"] = {"t0": "Nuova partita", "t1": "Impostazioni"}
    game = web_game(os.path.join(base, "just begun"), {"data/a.json": few})
    result, _, _ = translate(game)
    data = read_json(game, "data/a.json")
    check("an Italian just begun is as if it were not there, and it is not touched",
          result.code == "OK" and data["it"] == few["it"] and data["fr"] == few["fr"] and data["en"] != few["en"])
    copy = dict(build(("en", "fr")), it=build(("en",))["en"])
    check("an Italian that is still a copy of the English is not an official translation",
          translate(web_game(os.path.join(base, "copy"), {"data/a.json": copy}))[0].code == "OK")
    small = build(("fr", "de"))
    small["en"] = {"t0": "New game"}
    game = web_game(os.path.join(base, "small English"), {"data/a.json": small})
    translate(game)
    data = read_json(game, "data/a.json")
    check("an English much smaller than the others is not the original language",
          data["en"] == small["en"] and data["de"] == small["de"] and data["fr"] != small["fr"])
    game = web_game(os.path.join(base, "chosen"), {"data/a.json": build(("en", "fr", "de"))})
    translate(game, origin="de")
    data = read_json(game, "data/a.json")
    check("the language chosen in 'From' is the one translated", data["de"] != build(("de",))["de"]
          and {k: data[k] for k in ("en", "fr")} == build(("en", "fr")))

    # not languages: words, countries, the language menu itself
    for name, data in {
            "words": [{"id": "door_%d" % i, "no": "You can't open the door %d" % i, "en": "The door %d opens" % i}
                      for i in range(20)],
            "countries": {"items": {c: {"name": n, "text": "The people of %s love the sea and the sun" % n,
                                        "food": "They eat %s with a lot of cheese" % f, "more": "It is far from here"}
                                    for c, n, f in (("it", "Italy", "pasta"), ("fr", "France", "bread"),
                                                    ("de", "Germany", "potatoes"), ("es", "Spain", "rice"))}},
            "answers": [{"question": "Do you want to open the door %d?" % i,
                         "question_no": "You leave the key on table %d" % i} for i in range(20)],
            "menu": {"languages": {"en": "English", "it": "Italiano", "fr": "Fran\u00e7ais"}, "texts": {
                "t%d" % i: t for i, t in enumerate(SPOKEN["en"] * 2)}}}.items():
        candidates, _ = scan.scan_folder(web_game(os.path.join(base, "not " + name), {"data/a.json": data}), silent)
        check("not languages (%s): translated as before" % name, candidates and not any(
            c.get("fields") for c in candidates) and any(c["path"] == "data/a.json" for c in candidates))

    # a file for each room, with few texts in each language; and the countries of the game next to its languages
    rooms = {"data/rooms/%d.json" % i: {"id": i, "text": {c: SPOKEN[c][i] for c in ("en", "fr", "it")}} for i in TITLES}
    game = web_game(os.path.join(base, "rooms with Italian"), rooms)
    check("a file for each room with a few texts in every language: OFFICIAL", translate(game)[0].code == "OFFICIAL")
    for data in rooms.values():
        del data["text"]["it"]
    game = web_game(os.path.join(base, "rooms without"), rooms)
    result, _, _ = translate(game)
    now = [read_json(game, name)["text"] for name in rooms]
    check("without Italian: the English texts of every room, and only those",
          result.code == "OK" and [t["fr"] for t in now] == SPOKEN["fr"]
          and not [t for i, t in enumerate(now) if t["en"] == SPOKEN["en"][i]])
    countries = {c: {"name": n, "capital": t} for c, n, t in (
        ("it", "Italy", "Rome"), ("fr", "France", "Paris"), ("de", "Germany", "Berlin"))}
    candidates, _ = scan.scan_folder(web_game(os.path.join(base, "countries too"), {
        "data/lang.json": build(("en", "fr", "de")), "data/countries.json": countries}), silent)
    check("countries next to the languages: not taken for languages",
          [c["path"] for c in candidates if c.get("fields")] == ["data/lang.json"])

    # a game translated by 0.16.0: every language had become Italian
    for name, codes in (("with Italian", ("en", "fr", "it")), ("without", ("en", "fr", "de"))):
        game = web_game(os.path.join(base, "old " + name), {"data/a.json": build(codes), "data/story.json": {
            "s%d" % i: "The old story number %d of the mill" % i for i in range(30)}})
        original = read_json(game, "data/a.json")
        path, _ = automatic.prepare(game, "auto", "it", "dictionary", silent, translate_anyway=True)
        profile = json.loads(read_bytes(path))
        for entry in profile["file"]:
            if entry["path"] == "data/a.json":
                entry.pop("language", None)
                entry["include"] = adapter_gamemaker.json_patterns(original)
        scan.save_json(path, profile)
        old = project.Project(path, silent)
        old.translate(Translator())
        old.apply()
        wrong = read_json(game, "data/a.json")
        result, _, _ = translate(game)
        data = read_json(game, "data/a.json")
        if name == "without":
            check("translated by an older version: the other languages go back, the English stays translated",
                  wrong["fr"] != original["fr"] and {k: data[k] for k in ("fr", "de")} == {
                      k: original[k] for k in ("fr", "de")} and data["en"] != original["en"] and result.code == "OK")
        else:
            check("translated by an older version: the official Italian goes back, the profile no longer has the file",
                  wrong["it"] != original["it"] and data == original and result.code == "OFFICIAL"
                  and "data/a.json" not in [e["path"] for e in json.loads(read_bytes(path))["file"]])


# --- 11. many small files, lists of texts -------------------------------------------------------------

ROOMS = {"airlock": ("The Airlock", "Frost covers the inner door. Somebody left in a hurry.", [
            "Look at the empty suit", "Force the door open", "Read the note on the wall"]),
         "bridge": ("The Bridge", "All the screens are dark except one, which shows your own face.", [
             "Touch the screen", "Sit in the captain's chair"]),
         "galley": ("The Galley", "The soup on the stove is still warm, and nobody is here.", [
             "Taste the soup", "Search the cupboards"]),
         "medbay": ("The Medical Bay", "Two of the three beds were used last night.", [
             "Open the medicine cabinet", "Check the third bed"]),
         "engine": ("The Engine Room", "The engine hums a song you remember from your childhood.", [
             "Listen to the song", "Turn the engine off"]),
         "cabin": ("Your Cabin", "Your bed is made. You never make your bed.", ["Look under the bed", "Go to sleep"])}


def room(key):
    name, text, choices = ROOMS[key]
    return {"id": key, "name": name, "description": text, "choices": [{"text": t, "goto": "bridge"} for t in choices]}


def test_small_files(base):
    game = web_game(os.path.join(base, "rooms"), dict({"data/rooms/%s.json" % k: room(k) for k in ROOMS}, **{
        "package.json": {"name": "station", "main": "index.html", "description": "A very small game about a station"},
        "manifest.json": {"name": "Station", "description": "A very small game about a station"},
        "data/rooms/settings.json": {"name": "Some settings", "description": "These are the settings of the game"}}))
    result, entries, lines = translate(game)
    texts = [read_json(game, "data/rooms/%s.json" % k) for k in ROOMS]
    check("a small file for each room: all translated, ids and the files of the program as they were",
          result.code == "OK" and len([e for e in entries if "rooms/" in e["path"]]) == 6
          and all(r["description"] != ROOMS[r["id"]][1] and r["choices"][0]["goto"] == "bridge" for r in texts)
          and not any("settings" in e["path"] or "package" in e["path"] or "manifest" in e["path"] for e in entries))
    levels = {"levels/map%d.json" % i: {"orientation": "Orthogonal", "layers": [
        {"name": n, "type": "tilelayer"} for n in ("Ground", "Tile Layer 1", "Walls", "Object Layer")]}
        for i in range(60)}
    candidates, _ = scan.scan_folder(web_game(os.path.join(base, "maps"), levels), silent)
    check("many maps with the names of their layers: still left out", not any(map(scan.above_threshold, candidates)))
    # fields with the game's formulas, alone or next to the texts; also in a game translated by 0.16.0
    armor = {"armor/boots%d.json" % i: {"item": "query.owner_%d == 'hero one'" % i, "scripts": {
        "setup": "variable.boots_%d_visible = 0.0;" % i, "start": "showBoots('left', 'right', %d)" % i}}
        for i in range(60)}
    candidates, _ = scan.scan_folder(web_game(os.path.join(base, "armor"), armor), silent)
    check("many files with the formulas of the game: left out", not any(map(scan.above_threshold, candidates)))
    doors = {"data/doors/%s.json" % k: dict(room(k), when="player.keys >= 2 && door_open") for k in ROOMS}
    game = web_game(os.path.join(base, "doors"), dict(doors, **{"data/quests.json": [
        {"text": "This is the long sentence number %d of the game" % i, "when": "quest.step == %d && is_night" % i}
        for i in range(20)]}))
    path, _ = automatic.prepare(game, "auto", "it", "dictionary", silent)
    profile = json.loads(read_bytes(path))
    for f in profile["file"]:
        if f["path"].startswith("data/"):
            f["include"] += [p for p in f["exclude"] if p.endswith("when")]
            f["exclude"] = []
    scan.save_json(path, profile)
    translate(game)
    check("the formulas next to the texts stay as they are, also if an older version translated them",
          all(q["when"] == "quest.step == %d && is_night" % i and "long sentence" not in q["text"]
              for i, q in enumerate(read_json(game, "data/quests.json")))
          and all(read_json(game, k)["when"] == d["when"] and read_json(game, k)["description"] != d["description"]
                  for k, d in doors.items()))
    check("sentences that are not formulas", all(map(adapter_webjson.is_sentence, (
        "You need HP >= 50 to enter", "press A (or B) to go on", "gold (coins) found here", "Score = time + coins",
        "Wait... what was that?", "if you want, take the key; then go"))))
    apart = {"data/%s/one.json" % k: dict(room(k), **{"own_" + k: "x"}) for k in ROOMS}
    apart.update({"more/%s/two.json" % k: {"text": ROOMS[k][1], "other": "The %s is a room of the station" % k}
                  for k in ROOMS})
    game = web_game(os.path.join(base, "apart"), dict(apart, **{"data/big.json": {
        "t%d" % i: "This is the long sentence number %d of the game" % i for i in range(20)}}))
    result, entries, lines = translate(game)
    check("small files that go with no other: left out, said in the log and in the outcome (%s)" % result.code,
          result.code == "PARTIAL" and result.reason == automatic.LEFT_IN["small"] and len(entries) == 2
          and any("files with little text not included" in r and not r.startswith("\x1f") for r in lines))

    parts = {"menu": {"play": "Play", "quit": "quit", "sound": "Sound", "on": "ON"},
             "pause": {"resume": "Resume", "save": "Save and quit"},
             "settings": {"music": "Music", "full": "Full screen"},
             "story": {"s%d" % i: t for i, (_, t, _) in enumerate(ROOMS.values())}}
    french = {"menu": dict(zip(parts["menu"], ("Jouer", "quitter", "Son", "OUI"))),
              "pause": {"resume": "Reprendre", "save": "Sauvegarder et quitter"},
              "settings": {"music": "Musique", "full": "Plein \u00e9cran"},
              "story": {"s%d" % i: t for i, t in enumerate(SPOKEN["fr"][3:9])}}
    for codes in (("en", "fr"), ("en",)):
        names = dict(parts, **({} if len(codes) > 1 else {"more": {"m%d" % i: t for i, t in enumerate(SPOKEN["en"])}}))
        game = web_game(os.path.join(base, "parts " + " ".join(codes)), {
            "locales/%s/%s.json" % (c, n): french[n] if c == "fr" else texts
            for c in codes for n, texts in names.items()})
        before = fingerprints(game)
        result, entries, _ = translate(game)
        left = [v for n, texts in parts.items() for k, v in texts.items() if read_json(
            game, "locales/en/%s.json" % n)[k] == v]
        now = fingerprints(game)
        check("a small file for each part of a language (%s): whole, single words too (left: %s)" % (codes, left),
              not left and result.code == "OK" and len(entries) == 1 + len(names)
              and not any(before[k] != now[k] for k in before if os.sep + "fr" + os.sep in k))
    short = {"locales/%s/menu.json" % c: dict(zip(("new", "set", "exit"), SPOKEN[c])) for c in ("en", "fr", "it")}
    check("a very short file there in Italian too: official", translate(web_game(os.path.join(base, "short"), short))[
        0].code == "OFFICIAL")
    begun = {"locales/%s/%s.json" % (c, n): {"t%d" % i: SPOKEN[c][i] for i in TITLES if n == "story" or i < 2}
             for c in ("en", "fr", "it") for n in ("menu", "story") if c != "it" or n == "menu"}
    game = web_game(os.path.join(base, "begun"), begun)
    check("only the menu in Italian: the game is translated, the Italian file is not touched",
          translate(game)[0].code == "OK" and read_json(game, "locales/it/menu.json") == begun["locales/it/menu.json"])
    check("language files of few texts found in the other engines too", adapter_gamemaker.language_json_files(
        web_game(os.path.join(base, "other engines"), dict(short, **{"data/en/a.json": {"play": "Play"},
                                                                     "data/fr/a.json": {"font": "Arial"}}))) == {
        "locales/%s/menu.json" % c: c for c in ("en", "fr", "it")})

    table = {"menu": {"play": "PLAY", "quit": "quit", "sound": "Sound", "music": "Music", "event": "An event happened"},
             "texts": {"t%d" % i: t for i, t in enumerate(SPOKEN["en"])}, "tips": [t for _, t, _ in ROOMS.values()]}
    game = web_game(os.path.join(base, "tips"), {"lang/en.json": table})
    result, entries, _ = translate(game)
    now = read_json(game, "lang/en.json")
    check("a language file with a list of texts inside: single words too",
          entries[-1].get("localization") and not [k for k, v in table["menu"].items() if now["menu"][k] == v]
          and not set(now["tips"]) & set(table["tips"]))
    for name, items in {"files": ["img/door.png", "img/key.png"], "colors": ["#ff0000", "#00ff00"],
                        "ids": ["sword", "old_shield", "helmet"], "objects": [{"role": "Music"}]}.items():
        c = scan._json_candidate("lang/en.json", dict(table, tips=items))
        check("a list of %s: not a language file" % name, not c.get("table"))

    # a game translated by 0.16.0, which took the file as any other data
    profile_path = automatic.find_profile(game)
    profile = json.loads(read_bytes(profile_path))
    include, exclude = adapter_webjson.suggest_schemas(scan._json_candidate("lang/en.json", table)["stats"])
    profile["file"][-1] = {"path": "lang/en.json", "format": "json", "include": include, "exclude": exclude}
    scan.save_json(profile_path, profile)
    project.Project(profile_path, silent).apply()
    before = read_json(game, "lang/en.json")["menu"]["quit"]
    translate(game)
    check("translated by an older version: the single words are added", before == "quit"
          and read_json(game, "lang/en.json")["menu"]["quit"] == "esci")


# --- 12. the language menu written in the code ----------------------------------------------------------

MENUS = {
    "object": '{en:"English",it:"Italiano",de:"Deutsch",fr:"Fran\\xe7ais"}',
    "rows": '[{code:"en",flag:"gb",name:"English"},{code:"it",flag:"it",name:"Italiano"},{code:"de",name:"Deutsch"}]',
    "names first": '[{name:"English",code:"en"},{name:"Italiano",code:"it"},{name:"Deutsch",code:"de"}]',
    "pairs": '[["en","English"],["it","Italiano"],["fr","Fran\u00e7ais"]]',
    "page": '<select><option value="en">English</option><option value="it" selected>Italiano</option>'
            '<option value="fr-FR">Fran\u00e7ais</option></select>',
}


def code_texts(codes):
    return "var texts={%s};" % ",".join("%s:%s" % (c, json.dumps(SPOKEN[c], ensure_ascii=False)) for c in codes)


PLACES = ("Dark Forest", "Old Mill", "Cellar", "Village", "Lighthouse")
UNITS = {"german": ("Tiger Tank", "Stuka Bomber", "Grenadier Squad"),
         "russian": ("Heavy Tank", "Night Bomber", "Nurse"),
         "english": ("Small Tank", "Torpedo Bomber", "Marksman Team")}


def test_names_in_small_files(base):
    """What the game looks up, in the files that are translated only because they are judged together."""
    def place(i):
        return {"name": PLACES[i], "description": SPOKEN["en"][i + 3] + " " + SPOKEN["en"][i + 4],
                "look": "You look around for a while: %s" % SPOKEN["en"][i + 5],
                "exits": {"north": PLACES[(i + 1) % len(PLACES)], "south": PLACES[i - 1]}}
    places = {"data/rooms/%s.json" % n: place(i) for i, n in enumerate(PLACES)}
    game = web_game(os.path.join(base, "rooms by name"), places)
    result, entries, _ = translate(game)
    now = {n: read_json(game, n) for n in places}
    names = {t for e in entries if e.get("format") == "web-ui" for t in e.get("names", ())}
    check("the exits are the names of the files of the rooms: the same in the files, translated on the screen",
          result.code == "OK" and all(now[n]["exits"] == r["exits"] and now[n]["name"] == r["name"]
                                      and now[n]["description"] != r["description"] for n, r in places.items())
          and names == set(PLACES))

    def talk(i):
        return {"start": {"text": SPOKEN["en"][i + 3], "next": "Ask About Mill", "trigger": "Open Door"},
                "Ask About Mill": {"text": "Will you help me to look for it in the cellar of the old mill?",
                                   "choices": [{"text": "Yes, I do.", "goto": "End Talk"}]},
                "End Talk": {"text": "Then come back here before the sun goes down, and be careful."}}
    talks = {"talks/talk%d.json" % i: talk(i) for i in range(4)}
    game = os.path.join(base, "gamemaker talks")
    for name, data in dict(talks, **places).items():
        write_bytes(os.path.join(game, *name.split("/")), json.dumps(data).encode("utf-8"))
    write_bytes(os.path.join(game, "data.win"), test_gamemaker.data_win([("fntMain", LATIN)]))
    before = fingerprints(game)
    result, entries, _ = translate(game, force=True)
    now = {n: read_json(game, n) for n in dict(talks, **places)}
    check("a game without pages: the names of the lines and of the files, and where to go, stay as they are",
          result.code == "OK" and all(
              (r["start"]["next"], r["start"]["trigger"], r["Ask About Mill"]["choices"][0]["goto"]) ==
              ("Ask About Mill", "Open Door", "End Talk") and r["start"]["text"] != talks[n]["start"]["text"]
              and r["Ask About Mill"]["choices"][0]["text"] != "Yes, I do." for n, r in now.items() if n in talks)
          and all(now[n]["exits"] == r["exits"] and now[n]["look"] != r["look"] for n, r in places.items()))
    translate(game, force=True)
    check("the same when it is analyzed again", {n: read_json(game, n) for n in now} == now)
    automatic.restore(game, silent)
    check("the small files are restored byte for byte", fingerprints(game) == before)

    def unit(nation, i):
        return {"name": UNITS[nation][i], "description": SPOKEN["en"][i + 3], "sprite": "tiger", "kind": "heavy"}
    units = {"data/units/%s/unit%d.json" % (n, i): unit(n, i) for n in UNITS for i in range(3)}
    units["data/story.json"] = {"scenes": [{"text": t} for t in SPOKEN["en"]]}
    game = web_game(os.path.join(base, "units"), units)
    translate(game)
    check("the folders of some armies (german, russian) are not language folders: their sprites stay as they are", all(
        (read_json(game, n)["sprite"], read_json(game, n)["kind"]) == ("tiger", "heavy") for n in units if "unit" in
        os.path.basename(n)))
    for n in units:
        write_bytes(os.path.join(base, "gamemaker units", *n.split("/")), json.dumps(units[n]).encode("utf-8"))
    check("the same in a GameMaker game", not adapter_gamemaker.language_json_files(
        os.path.join(base, "gamemaker units")))

    cities = {"IT": "Italy Rome Milan Naples Turin Palermo Genoa Bologna Florence Bari Catania Venice",
              "FR": "France Paris Lyon Marseille Nice Nantes Lille Rennes Reims Toulon Dijon Brest",
              "DE": "Germany Berlin Hamburg Munich Cologne Frankfurt Essen Bremen Dresden Leipzig Bonn Kiel"}
    game = web_game(os.path.join(base, "cities"), {"data/a.json": {
        c: {"city%d" % i: t for i, t in enumerate(names.split())} for c, names in cities.items()}})
    result, _, _ = translate(game)
    check("the cities of some countries are not the translations of the game", result.code == "OK"
          and all("Turin" != t for t in read_json(game, "data/a.json")["IT"].values()))

    _, excluded = adapter_webjson.suggest_schemas(adapter_webjson.schema_stats({
        "a": "wait...<br>I hear something", "b": "a.k.a. <b>the boss</b>", "c": "variable.door_open = 0.0;",
        "d": "player.items[0].count > 3", "e": "variable.hp < 5"}))
    check("a sentence with a tag is not a formula", excluded == ["c", "d", "e"])
    entry = {"path": "a.json", "format": "json", "localization": True}
    profile = {"game_folder": os.path.join(base, "by hand"), "source_language": "auto", "target_language": "it",
               "backend": "fake"}
    write_bytes(os.path.join(base, "by hand", "a.json"), b"{}")
    merged, _ = automatic._merge(
        dict(profile, file=[dict(entry, include=["en.a", "de.a"], exclude=["en.key"])]),
        dict(profile, file=[dict(entry, include=["en.a", "en.key"], exclude=[], language="en")]), silent)
    check("a text taken out by hand stays out, whatever its key", merged["file"][0]["include"] == ["en.a"]
          and merged["file"][0]["exclude"] == ["en.key"])


def test_language_menu(base):
    for name, menu in MENUS.items():
        page = PAGE % (menu if name == "page" else "")
        code = code_texts(("en", "it", "fr", "de")) + ("" if name == "page" else "var names=%s;" % menu)
        game = web_game(os.path.join(base, "menu " + name), {"game.js": code}, page)
        before = fingerprints(game)
        result, _, _ = translate(game)
        check("the language menu in the code (%s): OFFICIAL" % name,
              result.code == "OFFICIAL" and fingerprints(game) == before and "translate_anyway" in result.actions)
        if name == "object":
            check("a language that the menu does not have: translated", translate(game, "es")[0].code == "OK")
            check("translate anyway", translate(game, translate_anyway=True)[0].code == "OK")
    code = "var names=%s;" % MENUS["object"]
    game = web_game(os.path.join(base, "menu alone"), {"game.js": code + code_texts(("en",))})
    result, _, lines = translate(game)
    check("the menu without the texts: translated, and said in the log",
          result.code == "OK" and any("The game's language menu has Italian" in r for r in lines))
    two = '{en:"English",it:"Italiano"}'
    world = "{%s}" % ",".join('%s%s:"%s"' % (a, b, {"en": "English", "it": "Italiano", "de": "Deutsch"}.get(
        a + b, "Language")) for a in "abcdefi" for b in "abeklmntuv")
    check("two names are not a menu, and the table of all the languages of the world is not the game's",
          web_languages.menus(two) == [] and web_languages.menus(world) == [None]
          and web_languages.menus(MENUS["object"]) == [{"en", "it", "de", "fr"}])
    words = 'say("Italiano");say("English");say("Deutsch");'
    check("names without their code are not a menu", web_languages.menus(words) == [])


BIRDS = ["Heron", "Magpie", "Kestrel", "Wagtail", "Nightjar", "Curlew", "Lapwing", "Dunlin", "Goshawk", "Redstart"]


def birds(**more):
    """A data file of a game: its records, and the fields that an update adds to them."""
    return {"birds": [dict({"id": "bird_%d" % i, "sprite": "img/%s.png" % n.lower(), "name": "Grey %s of the lake" % n,
                            "text": "The %s comes back to the lake every spring." % n.lower()},
                           **{k: v % n.lower() for k, v in more.items()}) for i, n in enumerate(BIRDS)]}


def test_after_an_update(base):
    """New fields and new lists in a data file that is already translated."""
    game = web_game(os.path.join(base, "update", "mill"), {"data/birds.json": birds()})
    first, entries, _ = translate(game)
    fields = set(entries[-1]["include"])
    second = dict(birds(song="You can hear the %s sing at night."), ending={"title": "The last day of the season",
                                                                            "body": "The lake is quiet again."})
    write_bytes(os.path.join(game, "data", "birds.json"), json.dumps(second).encode("utf-8"))
    result, entries, lines = translate(game)
    now = read_json(game, "data/birds.json")
    check("an update with new fields in a file already translated: their texts are translated too (%s)" % result.code,
          first.code == result.code == "OK" and all(
              n["song"] != b["song"] and n["text"] != b["text"] and n["sprite"] == b["sprite"]
              for n, b in zip(now["birds"], second["birds"])) and now["ending"]["body"] != second["ending"]["body"])
    check("...and the log says so", any("New texts in the files already translated" in r for r in lines)
          and fields < set(entries[-1]["include"]))
    path = automatic.find_profile(game)
    profile = json.loads(read_bytes(path))
    entry = profile["file"][-1]
    song = next(k for k in entry["include"] if k.endswith("song"))
    entry["include"].remove(song)
    entry["exclude"] = entry.get("exclude", []) + [song]
    write_bytes(path, json.dumps(profile).encode("utf-8"))
    translate(game)
    now = read_json(game, "data/birds.json")
    check("a field taken out by hand stays out at the next translation",
          all(n["song"] == b["song"] and n["text"] != b["text"] for n, b in zip(now["birds"], second["birds"])))

    # a language file where the update adds data: as a language file, its single words would be translated too
    words = {"text_%d" % i: t for i, t in enumerate(SPOKEN["en"] * 2)}
    game = web_game(os.path.join(base, "update", "things"), {"data/words.json": words})
    _, entries, _ = translate(game)
    things = [{"id": "thing_%d" % i, "kind": k, "text": "An old thing of the mill, number %d." % i}
              for i, k in enumerate(["iron", "Old wood", "gold", "stone", "silver", "clay"] * 8)]
    write_bytes(os.path.join(game, "data", "words.json"), json.dumps(dict(words, things=things)).encode("utf-8"))
    translate(game)
    now = read_json(game, "data/words.json")
    check("a language file where an update adds data: the names in the data stay as they are",
          entries[-1].get("localization") and [t["kind"] for t in now["things"]] == [t["kind"] for t in things]
          and now["text_0"] != words["text_0"])


def test_without_originals(base):
    """The files of a translated game in another folder, without the originals that PatchSmith keeps next to them."""
    def restored(folder):
        outcome = {}
        return automatic.restore(folder, silent, outcome), outcome["outcome"].code

    old, new = (os.path.join(base, "moved", n, "mill") for n in ("one", "two"))
    web_game(old, {"data/birds.json": birds()})
    names = list(fingerprints(old))
    check("the game is translated in its first folder", translate(old)[0].code == "OK")
    for n in names:
        write_bytes(os.path.join(new, n), read_bytes(os.path.join(old, n)))
    before = fingerprints(new)
    check("Restore originals: it says that the originals are missing, not that the game is original",
          restored(new) == (False, "NO_ORIGINALS"))
    result, entries, _ = translate(new)
    check("Analyze and translate: it says so too, and touches nothing",
          result.code == "NO_ORIGINALS" and entries is None and fingerprints(new) == before)
    web_game(new, {"data/birds.json": birds()})
    check("with the original files back (the store's check) the game is translated",
          restored(new) == (False, "ALREADY_ORIGINAL") and translate(new)[0].code == "OK"
          and restored(new) == (True, "OK"))
    for n in names:
        os.remove(os.path.join(old, n))
    kept = sorted(n for _, _, fs in os.walk(old) for n in fs)
    check("the game's files are gone and only the originals are left: they are not deleted",
          kept and restored(old) == (False, "NO_ORIGINALS")
          and sorted(n for _, _, fs in os.walk(old) for n in fs) == kept)

    # a page much larger than the texts does not hide them
    old, new = (os.path.join(base, "moved", n, "large page") for n in ("one", "two"))
    web_game(old, {"data/birds.json": birds()}, PAGE % "" + "<!--%s-->" % ("-" * 60000))
    names = list(fingerprints(old))
    translate(old)
    for n in names:
        write_bytes(os.path.join(new, n), read_bytes(os.path.join(old, n)))
    check("the originals are missing, with a page larger than the texts", translate(new)[0].code == "NO_ORIGINALS")

    # a game translated from English into Russian, then in the same folder its edition in Japanese: all its texts have
    # no Latin letters, like the translations
    game = web_game(os.path.join(base, "moved", "russian"), {"data/birds.json": birds()})
    translate(game, "ru")
    path = automatic.find_profile(game)
    with open(project.memory_path(automatic._read_profile(path)), "w", encoding="utf-8") as f:
        json.dump({b[k]: "Серая птица озера" for b in birds()["birds"] for k in ("name", "text")}, f)
    automatic.restore(game, silent)
    japanese = "その鳥は毎年春になると湖に戻ってきます"
    write_bytes(os.path.join(game, "data", "birds.json"), json.dumps({"birds": [
        dict(b, name=japanese[:6] + japanese[i], text=japanese + japanese[i]) for i, b in enumerate(birds()["birds"])]})
        .encode("utf-8"))
    check("another edition of a game translated into Russian is not taken for its translation",
          not automatic.without_originals(game) and restored(game) == (False, "ALREADY_ORIGINAL"))

    # translated into English, and now the official English edition: some names are the same as in the translation
    def room_of(i, n):
        return {"items": [{"name": t} for t in ("Old lamp", "Rusty key", "Silver sword")] if i == n else [], "lines": [
            {"text": "The room number %d is dark and nobody has been here, they say: %d." % (i, k)} for k in range(4)]}
    game = web_game(os.path.join(base, "moved", "official"), {
        "data/room%d.json" % i: room_of(i, 5) for i in range(6)})
    translate(game)
    path = automatic.find_profile(game)
    with open(project.memory_path(dict(automatic._read_profile(path), target_language="en")), "w",
              encoding="utf-8") as f:
        json.dump({"ランプ": "Old lamp", "鍵": "Rusty key", "剣": "Silver sword"}, f, ensure_ascii=False)
    automatic.restore(game, silent)
    check("a few names as in the translation, in one file of many: these are the game's own files",
          len(automatic._read_profile(path)["file"]) == 7 and not automatic.without_originals(game)
          and translate(game)[0].code == "OK")


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    prepare_data(base)
    test_lenient_json(base)
    test_door(base)
    test_csv(base)
    test_generic(base)
    test_font(base)
    test_web(base)
    test_construct(base)
    test_unreal(base)
    test_log(base)
    test_pairs(base)
    test_properties(base)
    test_xml(base)
    test_language_files(base)
    test_files_beside_the_texts(base)
    test_languages_in_a_file(base)
    test_small_files(base)
    test_names_in_small_files(base)
    test_language_menu(base)
    test_after_an_update(base)
    test_without_originals(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
