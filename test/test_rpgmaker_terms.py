"""The words that RPG Maker puts in every game (rpgmaker_terms, data/rpgmaker_menus.tsv).

Usage: python -I test/test_rpgmaker_terms.py <test_folder_that_does_not_exist>
- the table: every language, the same values (%1, \\G) as the original, nothing that the checks would refuse;
- the texts of XP, VX and VX Ace, which write the values as %s and always in the order of the original;
- in a game: only the words of System.json, also those that stay in the file because a plugin looks them up, never what
  the user fixed or has in the glossary; a translation saved by an earlier version is corrected; not in the memory of
  all the games, nor in a game in another language;
- what the user chose stays: a fix made by hand, also in another game, the glossary, a received translation, a line
  translated again or put back;
- translating everything again with another model leaves them as they are.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_rpgmaker as games  # noqa: E402
from patchsmith import (auto as automatic, backend, corrections, glossary, project, rpgmaker_terms,  # noqa: E402
                        shared_translation)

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
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
