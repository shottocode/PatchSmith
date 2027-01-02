"""The words that RPG Maker puts in every game (rpgmaker_terms, data/rpgmaker_menus.tsv), and those of the menus of
every game (menu_words, data/menu_words.tsv).

Usage: python -I test/test_rpgmaker_terms.py <test_folder_that_does_not_exist>
- the table: every language, the same values (%1, \\G) as the original, nothing that the checks would refuse;
- the texts of XP, VX and VX Ace, which write the values as %s and always in the order of the original;
- in a game: only the words of System.json, also those that stay in the file because a plugin looks them up, never what
  the user fixed or has in the glossary; a translation saved by an earlier version is corrected; not in the memory of
  all the games, nor in a game in another language;
- what the user chose stays: a fix made by hand, also in another game, the glossary, a received translation, a line
  translated again or put back;
- translating everything again with another model leaves them as they are;
- the words of the menus: the table, the capitals, the words with a second sense; in a game they are not asked, the
  wrong ones saved before are corrected, and what the user chose stays.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_rpgmaker as games  # noqa: E402
import test_same_names as plain  # noqa: E402  (a game with a JSON file)
from patchsmith import (auto as automatic, backend, corrections, glossary, language, menu_words, project,  # noqa: E402
                        rpgmaker_terms, shared_translation)

OUTCOMES = []
LANGUAGES = ("it", "de", "es", "fr", "pt", "ru")
SYSTEM = "www/data/System.json"


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_message):
    pass


class Translator(backend.Backend):
    """Writes the language in front of the text. Not the one called "fake", which leaves no memory."""
    name = "test"
    limited = False

    def __init__(self, mark="[%s] "):
        self.mark, self.asked = mark, []

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        self.asked += lines
        return [(self.mark % dest_lang) + x for x in lines]


def test_table():
    with open(rpgmaker_terms.TABLE, encoding="utf-8", newline="") as f:
        raw = f.read()
    rows = [line.split("\t") for line in raw.splitlines()]
    texts = [row[0] for row in rows[1:]]
    full = {c: rpgmaker_terms.table(c) for c in LANGUAGES}
    check("the table: %d texts, each once, in all the %d languages" % (len(texts), len(full)),
          rows[0] == ["en", *LANGUAGES, "pt-BR"] and len(texts) > 120 and len(set(texts)) == len(texts)
          and all(list(t) == texts for t in full.values()) and raw.endswith("\n") and "\r" not in raw)

    def codes(text):
        return sorted(re.findall(r"%\d|\\[A-Z]", text))
    wrong = [(c, t, v) for c in (*LANGUAGES, "pt-BR") for t, v in rpgmaker_terms.table(c).items()
             if codes(t) != codes(v) or v != v.strip() or project.entry_problems(t, v, c)]
    check("the same values as the original, and nothing that PatchSmith's checks refuse (%s)" % wrong[:3], not wrong)
    check("a language with a region: its own words, and the others of the language; none for a language not there",
          rpgmaker_terms.table("pt-BR")["Save"] == "Salvar" != rpgmaker_terms.table("pt")["Save"]
          and rpgmaker_terms.table("pt-BR")["Buy"] == rpgmaker_terms.table("pt")["Buy"]
          and rpgmaker_terms.table("es-419") == rpgmaker_terms.table("es") and not rpgmaker_terms.table("ja"))

    def one(text, orig="en", dest="it"):
        return rpgmaker_terms.translation(text, orig, dest)
    check("found also with a curly apostrophe, in capitals, with spaces around; not in a longer text",
          one("%1\u2019s Party") == "Gruppo di %1" and one("NEW GAME") == "NUOVA PARTITA"
          and one(" Gun ") == " Pistola " and one("Clear the table") is None
          and one("") is None and one("clear") is None)
    check("only from English, and only into a language of the table",
          one("Clear", "ja") is None and one("Clear", "en", "ja") is None and one("Clear", "en-US") == "Togli tutto")
    lost = [(c, t) for c in LANGUAGES for t in texts if one(re.sub(r"%\d", "%s", t), dest=c) is None]
    rpgmaker_terms._tables["xx"] = {"%1 hits %2!": "%2 is hit by %1!"}
    check("VX Ace writes %%s, in the order of the original: values swapped where they can be, otherwise nothing (%s)"
          % lost[:3], one("%s recovered %s %s!") == "%s recupera %s %s!"
          and one("%s's %s went up!") == "%s: %s aumenta!"
          and one("%1 recovered %2 %3!") == "%1 recupera %3 %2!" and not lost
          and one("%s hits %s!", dest="xx") is None and one("%1 hits %2!", dest="xx") == "%2 is hit by %1!")


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def game(folder, commands, **other):
    games.mv_game(folder)
    data = games.system(weaponTypes=["", "Long Sword", "Bow", "Gun", "Spear"], **other)
    data["terms"]["commands"] = commands
    data["terms"]["messages"]["partyName"] = "%1's Party"
    games.write(folder, {SYSTEM: games.compact(data), "www/data/Armors.json": games.records([
        None, games.item(1, "Bow", "A present."), games.item(2, "Glove", "It protects the hand.")]),
        "www/js/plugins/Quest.js": games.QUEST + "\nvar special = \"Spear\";\nif (name === \"Spear\") use(special);\n"})


def test_game(base):
    folder = os.path.join(base, "Harbor")
    game(folder, ["Fight", "Escape", "Attack", None, "New Game", "Clear"])

    def run():
        log = []
        path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "google", log.append)
        return path, completed and outcome["outcome"].code == "OK", games.data_of(folder, SYSTEM), log
    path, done, data, log = run()
    armors = [a["name"] for a in games.data_of(folder, "www/data/Armors.json")[1:]]
    check("a game: the words of RPG Maker have their translation, the others the translator's (%s, %s)"
          % (data["terms"]["commands"], data["weaponTypes"]), done
          and data["terms"]["commands"] == ["Combatti", "Fuggi", "Attacco", None, "Nuova partita", "Togli tutto"]
          and data["weaponTypes"] == ["", "[it] Long Sword", "Arco", "Pistola", "Spear"]
          and data["terms"]["messages"]["actorDamage"] == "%1 subisce %2 danni!"
          and data["terms"]["messages"]["partyName"] == "Gruppo di %1")
    page = games.read(folder, "www/patchsmith-traduzione.js").decode("utf-8").replace('":"', '": "')
    check("the one that a plugin looks up stays in the file, and is translated on the screen",
          '"Spear": "Lancia"' in page)
    check("a word of the table that is only the name of an object goes to the translator (%s)" % armors,
          armors == ["Arco", "[it] Glove"])
    profile = read(path)
    memory = project.memory_path(profile)
    machine, fast = (memory[:-len(".json")] + tail for tail in (".automatiche.json", project.FAST_SUFFIX))
    shared = read(project.shared_path("en", "it"))
    check("they are of this game: not in the memory of all the games", "[it] Glove" == shared.get("Glove")
          and not {"Clear", "Fight", "Bow", "New Game"} & set(shared))

    # translations saved by an earlier version, one of them fixed by hand; and a word of the user's glossary
    saved, auto = read(memory), read(machine)
    saved.update({"Clear": "Chiari", "Fight": "Alle armi", "Gun": "Arma", "%1's Party": "Festa di %1"})
    auto.update({"Clear": "Chiari", "Fight": "Lotta", "Gun": "Arma", "%1's Party": "Festa di %1"})
    save(memory, saved)
    save(machine, auto)
    save(fast, {"Clear": "1.8b", "Gun": "1.8b", "Glove": "1.8b"})
    glossary.save(glossary.path(profile), {"Gun": "Schioppo"}, {})
    found = []
    for _ in range(2):
        _path, done, data, log = run()
        found.append((done, data["terms"]["commands"][0], data["terms"]["commands"][5], data["weaponTypes"][3],
                      data["terms"]["messages"]["partyName"]))
    check("saved by an earlier version: corrected; what is fixed by hand and the user's glossary stay, also the next "
          "time (%s)" % (found[0][1:],), found == [(True, "Alle armi", "Togli tutto", "Schioppo", "Gruppo di %1")] * 2)
    check("... and they are no longer translations of the Fast model (%s)" % read(fast), read(fast) == {
        "Glove": "1.8b"})

    other = Translator("(%s) ")
    corrections.retranslate(path, None, other, silent)
    after = read(memory)
    check("everything translated again with another model: not these (%d texts asked)" % len(other.asked),
          after["Clear"] == "Togli tutto" and after["Gun"] == "Schioppo" and after["Glove"] == "(it) Glove"
          and after["Fight"] == "Alle armi" and not {"Clear", "Attack", "Bow"} & set(other.asked))
    corrections.retranslate(path, ["Clear"], other, silent)
    check("chosen in the list, instead, they are asked", read(memory)["Clear"] == "(it) Clear")
    automatic.restore(folder, silent, outcome={})
    original = os.path.join(base, "original")
    game(original, ["Fight", "Escape", "Attack", None, "New Game", "Clear"])
    check("Restore originals: every file identical", games.fingerprints(folder) == games.fingerprints(original))


def test_shorter(base):
    """A translator that can be asked for a shorter label: "Hit" has three letters, "Precisione" ten."""
    folder, translator = os.path.join(base, "Short"), Translator()
    translator.uses_context = True
    automatic.create_backend = lambda name, log=print: translator
    game(folder, ["Fight", "Escape", "Attack", None, "New Game", "Hit"])
    automatic.analyze_and_translate(folder, "auto", "it", "google", silent)
    automatic.create_backend = lambda name, log=print: Translator()
    commands = games.data_of(folder, SYSTEM)["terms"]["commands"]
    check("longer than the original: not asked shorter (%s)" % commands[-1],
          commands[-1] == "Precisione" and "Hit" not in translator.asked)


def test_received(base):
    """A translation of the game made by someone else, who may have chosen other words."""
    folder = os.path.join(base, "Received")
    game(folder, ["Fight", "Escape", "Attack", None, "New Game", "Clear"])
    path, _done, _outcome = automatic.analyze_and_translate(folder, "auto", "it", "google", silent)
    words = {"Clear": "Spoglia", "Gun": "Fucile"}
    store = shared_translation.Store(
        shared_translation._path(read(path), False, shared_translation.RECEIVED), {"salt": "01"},
        {shared_translation.fingerprint(t, b"\x01"): v for t, v in words.items()})
    store.save()
    memory = project.memory_path(read(path))
    for name in (memory, memory[:-len(".json")] + ".automatiche.json"):
        save(name, dict(read(name), **words))
    for _ in range(2):
        automatic.analyze_and_translate(folder, "auto", "it", "google", silent)
    data = games.data_of(folder, SYSTEM)
    check("the words of a shared translation stay (%s, %s)" % (data["terms"]["commands"][-1], data["weaponTypes"][3]),
          data["terms"]["commands"][1:] == ["Fuggi", "Attacco", None, "Nuova partita", "Spoglia"]
          and data["weaponTypes"][3] == "Fucile")


def test_choices(base):
    """What the user chose in any way comes before the table, also at the next translations."""
    commands = ["Fight", "Escape", "Attack", None, "New Game", "Clear"]

    def run(name, times=1):
        folder = os.path.join(base, name)
        if not os.path.exists(folder):
            game(folder, commands)
        for _ in range(times):
            path, _done, _outcome = automatic.analyze_and_translate(folder, "auto", "it", "google", silent)
        terms = games.data_of(folder, SYSTEM)["terms"]
        return path, terms["commands"], terms["messages"]["partyName"]

    def machine_says(path, **words):
        memory = project.memory_path(read(path))
        for file in (memory, memory[:-len(".json")] + ".automatiche.json"):
            save(file, dict(read(file), **words))
    first, old, chosen = run("Choice A")[0], run("Choice B")[0], run("Choice C")[0]
    project.Project(first, silent).fix({"Escape": "Scappa"})
    machine_says(old, Escape="Evadi")
    values = [run(name, 2)[1][1] for name in ("Choice A", "Choice B", "Choice D")]
    check("fixed by hand in a game: also in the others, new or already translated (%s)" % values,
          values == ["Scappa"] * 3)

    glossary.save(glossary.path(read(old)), {"Party": "Compagnia"}, {})
    machine_says(old, **{"%1's Party": "Compagnia di %1"})
    values = [run("Choice B")[2] for _ in range(2)]
    check("a text with a term of the glossary inside is not the table's (%s)" % values,
          values == ["Compagnia di %1"] * 2)

    corrections.retranslate(chosen, ["Clear"], Translator("(%s) "), silent)
    project.Project(chosen, silent).put_back({"Attack": {"value": "Assalto", "machine": True}})
    values = [run("Choice C")[1] for _ in range(2)]
    origin = read(project.shared_origin_path("en", "it"))
    check("translated again, or put back, from \"Fix translations\": it stays (%s)" % values[0], values == [
        ["Alle armi", "Scappa", "Assalto", None, "Nuova partita", "(it) Clear"]] * 2)
    check("... in this game: for the others it is not a fix made by hand", run("Choice E")[1][2] == "Attacco"
          and not [t for t in ("Clear", "Attack") if origin.get(t, {}).get("by_hand")])

    machine_says(first, Clear="Chiari")
    other = Translator("(%s) ")
    done = corrections.retranslate(first, None, other, silent)
    values = run("Choice A")[1]
    origin = read(project.shared_origin_path("en", "it"))
    check("everything translated again right after an update: the table's, without asking (%s)" % values,
          values[5] == "Togli tutto" and not set(commands) & set(other.asked) and done["retranslated"] > 1
          and not origin.get("Clear", {}).get("by_hand"))


def test_other_languages(base):
    folder = os.path.join(base, "Port")
    game(folder, ["Fight", "Escape", "Attack", None, "New Game", "Clear"])
    automatic.analyze_and_translate(folder, "ja", "it", "google", silent)
    data = games.data_of(folder, SYSTEM)
    check("a game that is not in English: the translator's (%s)" % data["terms"]["commands"][:2],
          data["terms"]["commands"][0] == "[it] Fight")
    folder = os.path.join(base, "Porto")
    game(folder, ["Fight", "Escape", "Attack", None, "New Game", "Clear"])
    automatic.analyze_and_translate(folder, "auto", "ja", "google", silent)
    data = games.data_of(folder, SYSTEM)
    check("into a language without a table: the translator's (%s)" % data["terms"]["commands"][:2],
          data["terms"]["commands"][0] == "[ja] Fight")


MENU = ["Back", "QUIT GAME", "volume", "Loading...", "Defeat", "Victory", "Yes", "No", "New Game",
        "The old mill is far."]


def test_menu_table():
    with open(menu_words.TABLE, encoding="utf-8", newline="") as f:
        raw = f.read()
    rows = [line.split("\t") for line in raw.splitlines()]
    codes, texts = rows[0][1:], [row[0] for row in rows[1:]]
    full = {c: rpgmaker_terms.read(menu_words.TABLE, c) for c in codes}
    check("the words of the menus: %d, each once, in %d languages that PatchSmith offers" % (len(texts), len(codes)),
          len(texts) >= 80 and len({t.casefold() for t in texts}) == len(texts) and set(codes) <= set(language.NAMES)
          and all(len(row) == len(rows[0]) for row in rows) and raw.endswith("\n") and "\r" not in raw
          and min(map(len, full.values())) >= 80)
    wrong = [(c, t, v) for c in codes for t, v in full[c].items() if v != v.strip() or project.entry_problems(t, v, c)
             or project._weight(v) > project.label_space(t)]
    check("... nothing that the checks refuse, and no longer than a label can be (%s)" % wrong[:3], not wrong)

    def one(text, dest="it"):
        return menu_words.translation(text, dest)
    check("capitals, spaces and final signs as in the original", [one(t) for t in (
        "BACK", "back", " Back ", "New game", "Volume:", "LOADING...", "Loading\u2026")] == [
            "INDIETRO", "indietro", " Indietro ", "Nuova partita", "Volume:", "CARICAMENTO...", "Caricamento\u2026"])
    check("... also in Turkish, German and French", (one("CANCEL", "tr"), one("cancel", "tr"), one("volume", "de"),
                                                     one("Volume:", "fr")) == (
        "\u0130PTAL", "iptal", "Lautst\u00e4rke", "Volume\u00a0:"))
    check("only the whole text; not what someone says; the regions",
          [one(t) for t in ("Go back", "No...", "Back...", "Play", "", ":")] == [None] * 6
          and one("Back", "es-419") == "Volver" and one("Save", "pt-BR") == "Salvar" and one("Save", "pt") == "Guardar"
          and one("Back", "hi") is None)

    def used(word, *others, orig="en"):
        return word in menu_words.ready([word], orig, "it", [word, *others])
    menu = ("New Game", "Settings", "Main Menu")
    check("a word with a second sense: only next to a menu", not used("Back") and not used("Back", "Settings")
          and used("Back", *menu) and used("Quit") and not used("Quit", orig="ja"))
    senses = {"Back": "Shoulders", "Credits": "It costs {0} credits.", "Load": "Max load: 50", "Volume": "Volume II",
              "Save": "Spare"}
    check("... and if no text says the other sense (%s)" % ", ".join(senses), all(
        used(word, *menu) and not used(word, *menu, other) for word, other in senses.items())
        and used("Credits", *menu, "Show the end credits") and used("Load", *menu, "Get a load of this!"))
    check("... also next to a number, and with a colon", not any(used(word, *menu, other) for word, other in (
        ("Credits", "Credits: {0}"), ("Credits", "Buy credits"), ("Load", "Load: 50/100")))
        and not used("Credits:", *menu))
    check("... the words that go together", not used("No", "Name") and used("No", "Yes") and not used("Hard", *menu)
          and used("Hard", "Easy") and not used("Defeat") and used("Defeat", "Victory"))


def test_menus(base):
    """The same words in a game of another engine."""
    def run(path, translator=None):
        translator = translator or Translator()
        p = project.Project(path, silent)
        p.translate(translator)
        p.apply()
        with open(p.profile["game_folder"] + "/en.json", encoding="utf-8") as f:
            return list(json.load(f)["menu"].values()), translator.asked
    path, _file = plain.game_of(base, "menu", MENU)
    texts, asked = run(path)
    ready = ["Indietro", "ESCI DAL GIOCO", "volume", "Caricamento...", "Sconfitta", "Vittoria", "S\u00ec", "No",
             "Nuova partita"]
    check("another engine: ready, and only the sentence is asked (%s)" % asked,
          texts == [*ready, "[it] The old mill is far."] and asked == MENU[-1:])
    check("... not in the memory of all the games", not set(MENU[:-1]) & set(
        read(project.shared_path("en", "it")) if os.path.exists(project.shared_path("en", "it")) else ()))

    path, _file = plain.game_of(base, "before", MENU)
    plain.already(path, {"Back": "Schiena", "QUIT GAME": "SMETTILA", "volume": "volume", "Defeat": "Sconfiggi",
                         "Loading...": "Carico...", "Victory": "Vittoria", "Yes": "S\u00ec", "No": "No",
                         "New Game": "Nuovo gioco", MENU[-1]: "Il vecchio mulino \u00e8 lontano."})
    found = [run(path) for _ in range(2)]
    check("wrong ones saved before: corrected, asking nothing; the second time nothing changes (%s)" % found[0][0][:2],
          found == [([*ready, "Il vecchio mulino \u00e8 lontano."], [])] * 2)

    project.Project(path, silent).fix({"Back": "Torna"})
    glossary.save(glossary.path(read(path)), {"Victory": "Trionfo"}, {})
    found = [run(path) for _ in range(2)]
    check("a fix made by hand and the glossary stay (%s)" % found[1][0][:6], [
        (texts[0], texts[5], texts[1]) for texts, _ in found] == [("Torna", "Trionfo", "ESCI DAL GIOCO")] * 2)
    shared = {name: read(name) for name in (project.shared_path("en", "it"), project.shared_origin_path("en", "it"))}
    other, _file = plain.game_of(base, "another", MENU)
    for name, data in shared.items():  # (game_of starts from an empty one)
        save(name, data)
    texts, _asked = run(other)
    check("... the fix also in the other games (%s)" % texts[:2], texts[:2] == ["Torna", "ESCI DAL GIOCO"])
    corrections.retranslate(path, ["New Game"], Translator("(%s) "), silent)
    check("chosen in \"Fix translations\" and translated again: it stays (%s)" % run(path)[0][8],
          run(path)[0][8] == "(it) New Game")

    # a word that is a name: of the game ("do_not_translate"), or of who speaks
    texts = ["Victory:", "Skip", "New Game", "Settings", "Have you seen my red ball?"]
    path, _file = plain.game_of(base, "names", texts)
    save(path, dict(read(path), do_not_translate=["Victory"]))
    p, translator = project.Project(path, silent), Translator()
    p.note_speakers([(texts[-1], "Skip")])
    p.translate_texts(texts, translator, "en", "it")
    check("the name of something or someone is not a word of the menus (%s)" % translator.asked,
          translator.asked == ["Skip", texts[-1]] and p.memory["Victory:"] == "Victory:"
          and p.memory["New Game"] == "Nuova partita")

    # translated again: it is not a name fixed by hand, whose sentences are asked again (they may cost money)
    sentences = {"The long road to Victory begins here.": "La lunga strada verso la vittoria comincia qui.",
                 "They will bring Victory to our people.": "Porteranno la vittoria al nostro popolo."}
    path, _file = plain.game_of(base, "sentences", ["Victory", "New Game", *sentences])
    plain.already(path, {"Victory": "Vittoria", "New Game": "Nuova partita", **sentences}, fast=())
    chosen = Translator("(%s) ")
    chosen.uses_context = True
    corrections.retranslate(path, ["Victory"], chosen, silent)
    found = []
    for _ in range(2):
        again = Translator()
        again.uses_context = True
        found.append((run(path, again)[0][0], again.asked))
        if len(found) == 1:
            project.Project(path, silent).fix({"Victory": "Trionfo"})
    check("a word translated again: its sentences are not asked; fixed by hand afterwards, they are (%s)" % found,
          found == [("(it) Victory", []), ("Trionfo", list(sentences))]
          and read(project.shared_path("en", "it")).get("Victory") == "Trionfo")

    # translated again, fixed and put back: it is the translator's, not a fix for all the games
    path, _file = plain.game_of(base, "put back", MENU)
    run(path)
    corrections.retranslate(path, ["Back"], Translator("(%s) "), silent)
    corrections.save(path, {"Back": "Torna"}, log=silent)
    fixed = read(project.shared_path("en", "it")).get("Back")
    note = corrections.previous(read(path))["Back"]
    corrections.save(path, {"Back": note["value"]}, log=silent)
    found = [run(path)[0][0] for _ in range(2)]
    check("translated again, fixed by hand and put back: it stays, and is not a fix for the other games (%s)" % found,
          fixed == "Torna" and note["machine"] is True and found == ["(it) Back"] * 2
          and "Back" not in read(project.shared_path("en", "it")))

    # left without a translation and fixed by hand: its sentences follow, as with any other word
    sentences = {"You earned 5 credits in the Credits room.": "Hai preso 5 monete nella stanza dei soldi.",
                 "The Credits are hidden in the old mill.": "I soldi sono nascosti nel vecchio mulino."}
    path, _file = plain.game_of(base, "left out", ["Credits", *sentences])
    plain.already(path, sentences, fast=())
    corrections.save(path, {"Credits": "Crediti"}, log=silent)
    again = Translator()
    again.uses_context = True
    run(path, again)
    check("a word without a translation, fixed by hand: its sentences are asked again (%s)" % again.asked,
          again.asked == list(sentences))

    # the live translator does this at every sentence
    path, _file = plain.game_of(base, "live", ["New Game"])
    plain.already(path, {"Sentence number %d" % i: "Frase numero %d" % i for i in range(50)}, fast=())
    p, looked, ready = project.Project(path, silent), [], menu_words.ready
    p.recovery = False
    menu_words.ready = lambda texts, *other: looked.append(len(texts)) or ready(texts, *other)
    try:
        p.translate_texts(["The old mill is far."], Translator(), "en", "it")
    finally:
        menu_words.ready = ready
    check("while playing only the new sentence is looked at, not all the saved ones (%s)" % looked, looked == [1])

    # a game whose texts are found while playing: they are only in the memory
    path, _file = plain.game_of(base, "playing", ["The old mill is far."])
    plain.already(path, {"Back": "Schiena", "New Game": "Nuova partita", "Settings": "Impostazioni",
                         "Quit": "Smettila"})
    p = project.Project(path, silent)
    check("a game translated while playing: also those that are not in its files",
          p.renew_ready_words("en") == {"Back", "Quit"} and not p.renew_ready_words("en")
          and project.Project(path, silent).memory["Back"] == "Indietro")
    path, _file = plain.game_of(base, "space", ["Quit", "New Game"], dest="nl")
    p = project.Project(path, silent)
    translator = Translator()
    p.translate_texts(["Quit", "New Game"], translator, "en", "nl", {
        "Quit": {"key": None, "references": {"fr": "Fin"}}})
    check("longer than the space that the game has: asked as before (%s)" % translator.asked,
          translator.asked == ["Quit"] and p.memory["New Game"] == "Nieuw spel")


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    automatic.create_backend = lambda name, log=print: Translator()  # (never the network)
    test_table()
    test_game(base)
    test_shorter(base)
    test_received(base)
    test_choices(base)
    test_other_languages(base)
    test_menu_table()
    test_menus(os.path.join(base, "menus"))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
