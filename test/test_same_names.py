"""Test of the names of the game said in the same way everywhere (same_names.py and its use in Project).

Usage: python -I test/test_same_names.py <empty_temp_folder>
- what is a name and where it is inside a text (plural, longer names, beginning of a sentence, actions like "Level Up");
- after a translation: only the sentences that say a name differently are asked again; those that would get worse stay;
- two sentences that agree decide the name; a name that the sentences leave in English stays as it is there;
- the user's glossary comes first; nothing changes with the translators that don't accept instructions or cost money;
- a name fixed by hand, also of one word: the sentences with it are redone, those fixed by hand never;
- a game already translated: the sentences of the Fast model are redone once, the others never; what the user put back
  stays;
- what the user chose, or was asked in vain, stays so after the translations are written into the game;
- "Stop" or an error halfway: what was translated stays; the live translator gives the names from the start;
- the memory of all the games: what comes from it is checked too, what is redone for this game does not go there;
- numbered series ("Preset 1", "Act II": series.py): one translation for all of them, those saved follow it, and a fix
  made by hand too; where the number changes the words around it, each text keeps its own;
- words alone ("Bucket": single_words.py): they take the word of the game's sentences, if enough of them agree.
No network, no Ollama, no real game.
"""
import json
import os
import sys
import time
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import (adapter_webjson, auto as automatic, backend, corrections, glossary, gui,  # noqa: E402
                        interruption, project, same_names, series, shared_translation)
from patchsmith.project import Project  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def profile_of(base, name):
    """The profile of a new game; the memory of all the games starts from nothing."""
    for file in (project.shared_path("en", "it"), project.shared_origin_path("en", "it")):
        if os.path.exists(file):
            os.remove(file)
    path = os.path.join(base, "%s.json" % name)
    game = os.path.join(base, "games", name)
    os.makedirs(game, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"name": name, "game_folder": game, "source_language": "en", "target_language": "it", "file": []}, f)
    return path


# {text: translation}; a list: without the name as a term, and with it
TEXTS = {
    "Master Key": "Chiave maestra",
    "You got the Master Key!": ["Hai la chiave principale!", "Hai la Chiave maestra!"],
    "The Master Key opens every door.": "La Chiave maestra apre ogni porta.",
    "Heavy Strike": "Colpo potente",
    "The hammer hits like a Heavy Strike.": ["Il martello colpisce come un attacco pesante.",
                                             "Il Colpo potente colpisce come un Colpo potente."],
    "Dark Knight": "Guerriero oscuro",
    "The Dark Knight is here!": ["Il Cavaliere oscuro è qui!", "Il Guerriero oscuro è qui!"],
    "Only the Dark Knight can win.": ["Solo il Cavaliere oscuro può vincere.", "Solo il Guerriero oscuro può vincere."],
    "We all fear the Dark Knight.": ["Temiamo tutti il Cavaliere oscuro.", "Temiamo tutti il Guerriero oscuro."],
    "Iron Gate": ["Cancello di ferro", '"Iron Gate"'],
    "Now open the Iron Gate!": ['Ora apri "Iron Gate"!', "Ora apri il Cancello di ferro!"],
    "It is behind the Iron Gate.": ['È dietro "Iron Gate".', "È dietro il Cancello di ferro."],
    "They closed the Iron Gate.": ['Hanno chiuso "Iron Gate".', "Hanno chiuso il Cancello di ferro."],
    "He likes the Iron Gate.": "Gli piace il Cancello di ferro.",
    "Silver Moon": "Luna d'argento",
    "I saw Silver Moon in 1995.": "Ho visto Silver Moon nel 1995.",
    "Silver Moon is a great film.": "Silver Moon è un gran film.",
    "Do you like Silver Moon?": "Ti piace Silver Moon?",
    "Rest Point\nYou can sleep here.": "Zona di sosta\nPuoi dormire qui.",
    "Rest Point": "Punto di riposo",
    "Slime": "Blob",
    "A Slime is asleep": ["Un blob dorme", "Una melma dorme"],
    "Two Slimes block the road": ["Due blob bloccano la strada", "Due melme bloccano la strada"],
    "Slime on the floor": "Blob sul pavimento",
}
TEXTS.update({
    "Dog Bowl": ["Ciotola per cani", "Bocca del cane"],
    "Dog Bowl - Title": ["Bocca del cane - Titolo", "Ciotola per cani - Titolo"],
    "Dog Bowl - new": ["Bocca del cane - nuova", "Ciotola per cani - nuova"],
    "Dog Bowl 2": ["Bocca del cane 2", "Ciotola per cani 2"],
})
LINES = {"You can sleep here.": "Puoi dormire qui."}


class Translator(backend.Backend):
    """Translates from the table; the names asked with a sentence as a reference get the word of that sentence."""
    name, limited = "test", False

    def __init__(self, uses_context=True, asks_shorter=True):
        self.uses_context, self.asks_shorter = uses_context, asks_shorter
        self.asked, self.stop_at, self.fail_at, self.closed = [], None, None, False

    def close(self):
        self.closed = True

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        output = []
        for i, line in enumerate(lines):
            terms = ((contexts or [None] * len(lines))[i] or {}).get("glossary") or {}
            self.asked.append((line, dict(terms)))
            if self.stop_at == (line, bool(terms)):
                raise interruption.Interrupted("stop")
            if self.fail_at == (line, bool(terms)):
                raise ValueError("broken")
            if line == "Dark Knight" and terms:
                output.append("Il cavaliere oscuro.")
            else:
                v = LINES.get(line) or TEXTS[line]
                output.append(v if isinstance(v, str) else v[1 if terms else 0])
        return output

    def again(self):
        """The lines asked with a name as a term."""
        return [line for line, terms in self.asked if terms]


class Table(backend.Backend):
    """A local translator with the given answers: {line: translation, or a function of the context}."""
    name, limited, key, model, uses_context, asks_shorter = "local", False, "1.8b", "1.8b", True, True

    def __init__(self, answers, before=None):
        self.answers, self.before, self.asked, self.closed = answers, before, [], 0

    def close(self):
        self.closed += 1

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        output = []
        for i, line in enumerate(lines):
            context = (contexts or [None] * len(lines))[i] or {}
            self.asked.append((line, dict(context.get("glossary") or {})))
            if self.before:
                self.before(line, context)
            answer = self.answers[line]
            output.append(answer(context) if callable(answer) else answer)
        return output


def named(without, with_name):
    """The answer of a sentence asked without a name as a term, and with it."""
    return lambda context: with_name if context.get("glossary") else without


def game_of(base, name, texts, source="en", dest="it"):
    """A game with a file, which PatchSmith can write; (its profile, its file)."""
    path = profile_of(base, name)
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    file = os.path.join(profile["game_folder"], "en.json")
    with open(file, "w", encoding="utf-8") as f:
        json.dump({"menu": {"k%d" % i: t for i, t in enumerate(texts)}}, f)
    with open(file, encoding="utf-8") as f:
        include = sorted({place for _, place, _ in adapter_webjson.leaves(json.load(f))})
    profile.update(engine="web", source_language=source, target_language=dest, file=[
        {"path": "en.json", "format": "json", "include": include, "exclude": []}])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(profile, f)
    return path, file


def already(path, memory, fast=True):
    """These machine translations were saved before. fast: True, or the texts translated by the Fast model."""
    p = Project(path, silent)
    p.memory.update(memory)
    p._read_machine().update(memory)
    p._update_machine(())
    p._save_memory()
    p._read_fast().update(dict.fromkeys(memory if fast is True else fast, "1.8b"))
    p._fast_file.save(p._fast)


def analyze(path, answers, **kw):
    """"Analyze and translate": also into the game. (the translations, the translator)."""
    t = Table(answers, **kw)
    p = Project(path, silent)
    p.translate(t)
    p.apply()
    return Project(path, silent).memory, t


def translated(path, texts, translator=None, **kw):
    translator = translator or Translator()
    p = Project(path, silent)
    p.translate_texts(texts, translator, "en", "it", **kw)
    return p, translator


KNIGHT = {"Dark Knight": "Guerriero oscuro", "The Dark Knight is here!": "Il Guerriero oscuro è qui!",
          "Only the Dark Knight can win.": "Solo il Guerriero oscuro può vincere.",
          "We all fear the Dark Knight.": "Temiamo tutti il Guerriero oscuro."}


MOON = "When the moon is full you must come back to the old tower, door %d"
LONG = {MOON % 1: "Con la luna piena devi tornare alla torre, porta 1",
        MOON % 2: "Con la luna piena devi tornare alla torre, porta 2",
        MOON % 3: "Quando la luna è piena torna alla torre, porta 3"}


class Echo(Table):
    """A local translator that says a numbered text in another way every time, as the small models do."""

    def __init__(self, words, **kw):
        super().__init__({}, **kw)
        self.words = words

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        output = []
        for line in lines:
            self.asked.append(line)
            key, number, _ = series.split(line) or (line, "", "")
            ways = self.words[key.replace("\0", "#")]
            output.append(ways[min(sum(1 for a in self.asked if (series.split(a) or (a,))[0] == key),
                                   len(ways)) - 1].replace("#", number))
        return output


def numbered_rules():
    """Which texts are a series, and when a translation holds for another number."""
    yes = {"Preset 1": "Preset \0", "Level 5!": "Level \0!", "Act II": "Act \0", "Slot B": "Slot \0",
           "Speed +5%": "Speed +\0%", "Save (3)": "Save (\0)", "{0} of 7": "{0} of \0"}
    no = ["F1", "MP3 player", "H2O", "1st place", "Version 1.2", "12/05/2026", "10:30 train", "Wave 1 of 10", "Level",
          "5-star hotel", "{0} days", "Vitamin", "42", "x5 arrows", "Slot_5"]
    check("what a numbered series is", {t: (series.split(t) or ("",))[0] for t in yes} == yes)
    check("codes, ordinals, versions, dates and two numbers are not: %s" % [t for t in no if series.split(t)],
          not any(series.split(t) for t in no))
    cases = [("Level 5", "Livello 5", "Level 12", "it", "Livello 12"),
             ("Act II", "Atto II", "Act III", "it", "Atto III"),
             ("Act I", "Primo atto", "Act II", "it", None),  # the number is not there
             ("Level 5", "Livello 5 (o 6)", "Level 7", "it", None),
             ("May 5", "5 maggio", "May 1", "it", None),  # a word after the number, which the original has before it
             ("Deal 5 damage", "Infliggi 5 danni", "Deal 9 damage", "it", "Infliggi 9 danni"),
             ("Deal 5 damage", "Infliggi 5 danni", "Deal 1 damage", "it", None),
             ("Up by 5%", "Aumenta del 5%", "Up by 8%", "it", None),  # dell'8%
             ("Up by 5%", "Aumenta del 5%", "Up by 7%", "it", "Aumenta del 7%"),
             ("Kill the 5 bandits", "Uccidi i 5 banditi", "Kill the 8 bandits", "it", None),  # gli 8
             ("Kill the 5 bandits", "Uccidi i 5 banditi", "Kill the 7 bandits", "it", "Uccidi i 7 banditi"),
             ("Need 5 more", "Ne servono altri 5", "Need 1 more", "it", None),
             ("Deal 2 hits", "Наносит 2 удара", "Deal 5 hits", "ru", None),  # 5 ударов
             ("Wait 2", "Подождите 2", "Wait 5", "ru", "Подождите 5"),
             ("Level 5", "5-й уровень", "Level 3", "ru", None),
             ("Level 5", "5级", "Level 12", "zh", "12级"),
             ("Use 2 keys", "열쇠 2를 사용", "Use 3 keys", "ko", None),  # 3을
             ("Deal {0} at level 5", "Infliggi {0} al livello 5", "Deal {0} at level 9", "it",
              "Infliggi {0} al livello 9")]
    wrong = [(a, c, d, series.renumbered(b, a, c, d)) for a, b, c, d, v in cases if series.renumbered(b, a, c, d) != v]
    check("a translation holds for another number only if nothing else changes: %s" % wrong, not wrong)


def numbered(base):
    numbered_rules()
    presets = ["Preset %d" % i for i in range(1, 7)]
    ways = {"Preset #": ["Profilo #", "Preset #", "Impostazione #"], "Deal # damage": ["Infliggi # danni"] * 2 + ["-"],
            "Slot # Field": ["Campo # aperto", "Campo # chiuso"], "Act #": ["Atto #", "Parte #"],
            "Open": ["Apri"], "You are in Act #": ["Sei nella parte #", "Sei nell'Atto #"]}
    path, _ = game_of(base, "series", presets + ["Deal 1 damage", "Deal 5 damage", "Deal 7 damage", "Open"])
    t = Echo(ways)
    p = Project(path, silent)
    p.translate(t)
    check("one request for a series, and one for the 1 before a noun (%s)" % t.asked, sorted(t.asked) ==
          ["Deal 1 damage", "Deal 5 damage", "Open", "Preset 2"])
    check("the same words for all of them, which are machine translations", [p.memory[x] for x in presets] ==
          ["Profilo %d" % i for i in range(1, 7)] and p.memory["Deal 7 damage"] == "Infliggi 7 danni" and
          all(Project(path, silent).is_machine(x) for x in presets))
    p, t = Project(path, silent), Echo(ways)
    p.translate_texts([*presets, "Preset 7", "Deal 1 damage"], t, "en", "it")
    check("a new text of a series already translated is not asked", p.memory["Preset 7"] == "Profilo 7" and not t.asked)

    t = Echo({"Gate #": ["Cancello", "Cancello #"]})  # the number lost: that translation is not good for the others
    p = Project(profile_of(base, "series-alone"), silent)
    p.translate_texts(["Gate 1", "Gate 2", "Gate 3"], t, "en", "it")
    check("without a translation good for all of them, each one is asked (%s)" % p.memory,
          t.asked == ["Gate 2", "Gate 1", "Gate 3"] and p.memory["Gate 3"] == "Cancello 3")

    # translations saved before
    saved = {"Preset 1": "Preimpostazione 1", "Preset 2": "Preset 2", "Preset 3": "Preset 3", "Preset 4": "Preset: 4",
             "Act I": "Atto I", "Act II": "Parte II", "Act III": "Atto III", "You are in Act II": "Sei nell'Atto II",
             "Room 1": "Camera 1", "Room 2": "Stanza 2", "Room 3": "Stanza 3"}
    path, file = game_of(base, "series-saved", saved)
    already(path, saved)
    p = Project(path, silent)
    p.fix({"Room 1": "Sala 1"})
    memory, t = analyze(path, {})
    check("those saved before follow the words that most of them use, without any request (%s)" % t.asked,
          [memory[x] for x in presets[:4]] == ["Preset %d" % i for i in range(1, 5)] and memory["Act II"] == "Atto II"
          and not t.asked)
    check("a fix made by hand stays, and the others follow it", [memory["Room %d" % i] for i in (1, 2, 3)] ==
          ["Sala 1", "Sala 2", "Sala 3"] and not Project(path, silent).is_machine("Room 1"))
    with open(file, encoding="utf-8") as f:
        check("they are in the game too", "Sala 3" in f.read())
    again, t = analyze(path, {})
    check("the second time nothing changes", again == memory and not t.asked)
    corrections.save(path, {"Preset 3": "Assetto 3"}, log=silent)
    p = Project(path, silent)
    check("a fix in the window holds at once for the whole series", [p.memory[x] for x in presets[:4]] ==
          ["Assetto %d" % i for i in range(1, 5)] and p.is_machine("Preset 1") and not p.is_machine("Preset 3"))
    check("and the previous translations can be put back", corrections.previous(p.profile)["Preset 1"]["value"] ==
          "Preset 1")
    corrections.save(path, {"Preset 2": "Schema 2"}, log=silent)
    p = Project(path, silent)
    check("with two fixes, the others follow the last one", [p.memory[x] for x in presets[:4]] ==
          ["Schema 1", "Schema 2", "Assetto 3", "Schema 4"])
    corrections.save(path, {"Preset 2": "Assetto 2"}, log=silent)
    path_, _ = game_of(base, "series-words", LONG)
    already(path_, LONG)
    log, door = [], next(iter(LONG))
    corrections.save(path_, {door: "Con la luna piena torna alla torre, prima porta"}, log=log.append)
    check("a fix without the number: the others stay as they are (%s)" % log, len(log) == 1 and
          {**Project(path_, silent).memory, door: LONG[door]} == LONG)
    # some of them came from the translation of someone else, who may have fixed them
    real, received = shared_translation.still_there, {"Preset 1", "Preset 4"}
    shared_translation.still_there = lambda profile, memory, test=False: {x: {} for x in received}
    try:
        corrections.save(path, {"Preset 2": "Profilo 2"}, log=silent)
        memory = Project(path, silent).memory
        check("they follow a fix when they all had the same words (%s)" % [memory[x] for x in presets[:4]],
              [memory[x] for x in presets[:4]] == ["Profilo 1", "Profilo 2", "Assetto 3", "Profilo 4"])
        p = Project(path, silent)
        p.memory["Preset 4"] = "Schema 4"
        p._save_memory()
        corrections.save(path, {"Preset 2": "Assetto 2"}, log=silent)
        memory = Project(path, silent).memory
        check("and stay as they are when one of them has others (%s)" % [memory[x] for x in presets[:4]],
              [memory[x] for x in presets[:4]] == ["Profilo 1", "Assetto 2", "Assetto 3", "Schema 4"])
    finally:
        shared_translation.still_there = real
    Project(path, silent).put_back({"Preset 1": {"value": "Preset 1", "machine": True, "model": None}})
    memory, _ = analyze(path, {})
    check("what the user put back stays, alone", [memory[x] for x in presets[:3]] ==
          ["Preset 1", "Assetto 2", "Assetto 3"])

    # re-translated by choice: a new answer for that text only
    path, _ = game_of(base, "series-again", presets)
    already(path, {x: x.replace("Preset", "Profilo") for x in presets})
    t = Echo({"Preset #": ["Modello #"]})
    corrections.retranslate(path, ["Preset 2"], t, silent)
    memory, _ = analyze(path, {})
    check("a text re-translated by choice is asked, and keeps its new translation", t.asked == ["Preset 2"] and
          memory["Preset 2"] == "Modello 2" and memory["Preset 3"] == "Profilo 3")
    t = Echo({"Preset #": ["Modello #", "Assetto #"]})
    corrections.retranslate(path, None, t, silent)
    memory = Project(path, silent).memory
    check("everything re-translated: one request, and not from the saved ones", t.asked == ["Preset 2"] and
          all(memory[x] == x.replace("Preset", "Modello") for x in presets))

    # labels too long for a button: the shorter one is asked once
    def shorter(context):
        return "Config. 2" if context.get("width") else "Configurazione predefinita 2"
    t = Table({"Preset 2": shorter, "Preset 1": lambda context: shorter(context).replace("2", "1")})
    p = Project(profile_of(base, "series-long"), silent)
    p.translate_texts(presets, t, "en", "it")
    check("a label too long is asked shorter once for the series (%d)" % len(t.asked), len(t.asked) == 2 and
          [p.memory[x] for x in presets] == ["Config. %d" % i for i in range(1, 7)] and not p.problems())

    # the longer translation fits only where the number has two digits
    def level(context, n):
        return ("Liv. %d" if context.get("width") else "Livello pien %d") % n
    levels = ["Level %d" % i for i in range(1, 30)]
    path = profile_of(base, "series-room")
    asked, saved = [], []
    for _ in range(2):
        t = Table({x: lambda context, n=i: level(context, n) for i, x in enumerate(levels, 1)})
        p = Project(path, silent)
        p.translate_texts(levels, t, "en", "it")
        asked.append([x for x, _ in t.asked])
        saved.append([p.memory[x] for x in levels])
    check("the shorter one is not lost again, and is not asked at every translation (%s)" % asked, asked == [
        ["Level 2", "Level 1"], []] and saved == [["Liv. %d" % i for i in range(1, 30)]] * 2)

    # many texts of one series: the best translation is not looked for from the beginning at every group
    real, looked_at = series._best, []
    series._best = lambda project_, members, *rest: looked_at.append(len(members)) or real(project_, members, *rest)
    try:
        t, many = Echo({"Gate #": ["Cancello #"]}), ["Gate %d" % i for i in range(1, 4001)]
        p = Project(profile_of(base, "series-many"), silent)
        p.translate_texts(many, t, "en", "it")
    finally:
        series._best = real
    check("4000 texts of one series: %d looked at" % sum(looked_at), t.asked == ["Gate 2"] and
          p.memory["Gate 4000"] == "Cancello 4000" and sum(looked_at) < 20000)

    t = Echo({"Слот #": ["Slot #"], "Осталось # хода": ["Restano # mosse"]})
    p = Project(profile_of(base, "series-online"), silent)
    t.name, t.uses_context, t.asks_shorter = "online", False, False
    p.translate_texts(["Слот 1", "Слот 2", "Слот 3"], t, "ru", "it")
    check("also with a translator that takes no instructions", t.asked == ["Слот 2"] and p.memory["Слот 3"] == "Slot 3")


def words_alone(base):
    texts = {"Bucket": "Cesto", "Fill the bucket with water.": "Riempi il secchio d'acqua.",
             "You need a bucket for this.": "Ti serve un secchio per farlo.",
             "He is carrying two buckets to the well.": "Porta due secchi al pozzo.",
             "Oak": "Quercia", "An oak grows here now.": "Ora qui cresce una quercia.",
             "Exit": "Esci", "You can see the exit from here.": "Da qui vedi l'uscita.",
             "Look for the exit of the cave.": "Cerca l'uscita della grotta.",
             "I think the exit is closed.": "Credo che l'uscita sia chiusa.",
             "Guard": "Proteggi", "Ask the guard about it.": "Chiedilo alla sentinella.",
             "You must guard the door.": "Devi proteggere la porta.",
             "Will you guard it for me?": "Lo proteggi per me?",
             "The guard is asleep at last.": "La sentinella finalmente dorme.",
             "I have seen a guard there.": "Ho visto una sentinella lì.",
             "Lantern": "Lampada", "Take the lantern with you.": "Porta con te la lanterna.",
             "I lost my lantern in the cave.": "Ho perso la lanterna nella grotta.",
             "Gem": "Gioiello", "This gem is very old.": "Questa gemma è molto antica.",
             "I want a gem of this color.": "Voglio una gemma di questo colore.",
             "Where is the gem that you found?": "Dov'è la pietra che hai trovato?",
             "Nobody wants that gem.": "Nessuno vuole quella pietra."}
    path, _ = game_of(base, "words", texts)
    already(path, texts)
    answers = {"the bucket": "Il secchio.", "the gem": "la gemma"}
    memory, t = analyze(path, answers)
    check("a word alone takes the word of the sentences", memory["Bucket"] == "Secchio" and
          Project(path, silent).is_machine("Bucket") and "Bucket" in Project(path, silent).fast_texts())
    check("only the words that three sentences or more say differently are asked, not menus and verbs (%s)" % t.asked,
          [line for line, _ in t.asked] == ["the bucket", "the gem"])
    check("the sentences do not agree: the word stays", {**texts, "Bucket": "Secchio"} == dict(memory))
    again, t = analyze(path, {})
    check("the second time nothing is asked and nothing changes", again == memory and not t.asked)
    path, _ = game_of(base, "words-people", texts)
    already(path, texts)
    Project(path, silent).note_speakers([("Nobody wants that gem.", "Bucket")])
    memory, t = analyze(path, answers)
    check("not the name of who speaks", memory["Bucket"] == "Cesto" and [line for line, _ in t.asked] == ["the gem"])
    path, _ = game_of(base, "words-chosen", texts)
    already(path, texts)
    Project(path, silent).fix({"Bucket": "Catino"})
    Project(path, silent).put_back({"Gem": {"value": "Gioia", "machine": True, "model": "1.8b"}})
    memory, t = analyze(path, {})
    check("nor what the user fixed or put back", memory["Bucket"] == "Catino" and memory["Gem"] == "Gioia" and
          not t.asked)


def choices_kept(base):
    """What the user chose, or was asked in vain, stays so also after the translations are written into the game."""
    here = "The Dark Knight is here!"
    path, _ = game_of(base, "chosen", KNIGHT)
    already(path, KNIGHT)
    answers = dict(KNIGHT)
    Project(path, silent).put_back({here: {"value": "Il paladino è qui!", "machine": True, "model": "1.8b"}})
    Project(path, silent).apply()
    kept = [analyze(path, answers)[0][here] for _ in range(2)]
    check("a sentence put back stays, also after it is written into the game", kept == ["Il paladino è qui!"] * 2)
    path, _ = game_of(base, "in-vain", ["Heavy Strike", "It hits like a Heavy Strike."])
    already(path, {"Heavy Strike": "Colpo potente",
                   "It hits like a Heavy Strike.": "Colpisce come un attacco pesante."})
    answers = {"It hits like a Heavy Strike.": "Il Colpo potente colpisce come un Colpo potente."}
    asked = [len(analyze(path, answers)[1].asked) for _ in range(3)]
    check("a sentence asked in vain is not asked again after it is written (%s)" % asked, asked == [1, 0, 0])

    # two names, one that the game does not translate
    moon = {"Silver Moon": "Luna d'argento", "I saw Silver Moon.": "Ho visto Silver Moon.",
            "Silver Moon is a great film.": "Silver Moon è un gran film.", **KNIGHT,
            "The Dark Knight loves Silver Moon.": "Il Guerriero oscuro ama Silver Moon."}
    both = "The Dark Knight loves Silver Moon."
    path, _ = game_of(base, "two-names", moon)
    already(path, moon)
    Project(path, silent).put_back({both: {"value": "Il paladino ama Silver Moon.", "machine": True, "model": "1.8b"}})
    memory, t = analyze(path, moon)
    check("also with a name that is not translated in the same sentence", memory[both] ==
          "Il paladino ama Silver Moon." and not t.asked)
    t = Table({"I saw Silver Moon.": named("Vidi Silver Moon.", "Vidi Luna d'argento.")})
    corrections.retranslate(path, ["I saw Silver Moon."], t, silent)
    check("a name that the game does not translate stays so when one sentence is re-translated",
          Project(path, silent).memory["I saw Silver Moon."] == "Vidi Silver Moon.")
    p = Project(path, silent)
    p.recovery = False
    t = Table({"Here they filmed Silver Moon.": named("Qui girarono Silver Moon.", "Qui girarono Luna d'argento.")})
    p.translate_texts(["Here they filmed Silver Moon."], t, "en", "it")
    check("and while playing", p.memory["Here they filmed Silver Moon."] == "Qui girarono Silver Moon.")

    # a name re-translated by the user: the sentences said another one
    old = dict(KNIGHT, **{"Dark Knight": "Cavaliere oscuro"})
    path, _ = game_of(base, "name-chosen", KNIGHT)
    already(path, old)
    corrections.retranslate(path, ["Dark Knight"], Table({"Dark Knight": "Paladino nero"}), silent)
    first = Project(path, silent).memory["Dark Knight"]
    memory, t = analyze(path, {k: named(v, v.replace("Guerriero oscuro", "Paladino nero")) for k, v in KNIGHT.items()})
    check("a name re-translated by the user is not changed back, and the sentences follow it", first ==
          memory["Dark Knight"] == "Paladino nero" and memory[here] == "Il Paladino nero è qui!")

    # the game refused the translation that was there before the one put back
    path, _ = game_of(base, "refused", ["Open the door"])
    already(path, {"Open the door": "Apri * la porta"})
    p = Project(path, silent)
    p._mark_problem("Open the door", reason="refused", where="game", value="Apri * la porta")
    p._save_problems()
    Project(path, silent).put_back({"Open the door": {"value": "Apri la porta", "machine": True}})
    check("a translation put back does not take the note of the one the game refused",
          analyze(path, {"Open the door": "Spalanca la porta"})[0]["Open the door"] == "Apri la porta")

    # PatchSmith closed halfway: on the disk nothing looks like a fix made by hand
    path, _ = game_of(base, "closed", KNIGHT)
    already(path, dict(KNIGHT, **{k: v.replace("Guerriero oscuro", "paladino") for k, v in KNIGHT.items() if " " in
                                  k.replace("Dark Knight", "")}))
    by_hand = []

    def look(*_):
        with open(project.memory_path({"name": "closed", "target_language": "it"}), encoding="utf-8") as f:
            saved = json.load(f)
        with open(Project(path, silent)._machine_path(), encoding="utf-8") as f:
            by_hand.extend(t for t, v in json.load(f).items() if saved.get(t) != v)
    real, project.TEXTS_PER_GROUP = project.TEXTS_PER_GROUP, 1
    try:
        memory, t = analyze(path, KNIGHT, before=look)
    finally:
        project.TEXTS_PER_GROUP = real
    check("closed halfway: no translation looks fixed by hand (%s)" % by_hand, not by_hand and len(
        [x for x, _ in t.asked if x != "Dark Knight"]) == 3 and memory == KNIGHT and all(
        map(Project(path, silent).is_machine, KNIGHT)))


def little_to_do(base):
    """The translator is asked only for what can change, once, and is always closed."""
    others = dict(KNIGHT, **{"The Dark Knight is here!": "Il paladino nero è qui!",
                             "Only the Dark Knight can win.": "Solo il cavaliere delle tenebre può vincere.",
                             "We all fear the Dark Knight.": "Temiamo tutti il signore del buio."})
    path, _ = game_of(base, "other-model", others)
    already(path, others, fast=["Dark Knight"])
    runs = [analyze(path, {"Dark Knight": "Paladino nero"})[1] for _ in range(3)]
    check("a name heard in vain is asked once, and the translator is closed (%s)" % [
        (len(t.asked), t.closed) for t in runs], [(len(t.asked), t.closed) for t in runs] == [(3, 1), (0, 0), (0, 0)])

    label = "Get Flame Sword"
    path, _ = game_of(base, "label", ["Flame Sword", label])
    long = "Raccogli la Spada delle fiamme"
    already(path, {"Flame Sword": "Spada delle fiamme", label: long})

    def shorter(context):
        return "Prendi la lama" if context.get("width") else long
    runs = [analyze(path, {label: shorter}) for _ in range(3)]
    check("a label just made shorter does not get longer again", [m[label] for m, _ in runs] == ["Prendi la lama"] * 3
          and not runs[2][1].asked)

    # names in the codes of the game
    drop = {"Luna Drop": "Goccia lunare", 'Hold <sprite="Luna Drop"> now': 'Tieni <sprite="Luna Drop"> ora',
            'Need <sprite="Luna Drop"> here!': 'Serve <sprite="Luna Drop"> qui!'}
    path, _ = game_of(base, "codes", drop)
    already(path, drop)
    check("a name inside a code is not said", not analyze(path, {})[1].asked)
    Project(path, silent).fix({"Luna Drop": "Lacrima di luna"})
    check("also if it is fixed by hand", not Project(path, silent).linked_to(["Luna Drop"]))

    # a translator that takes no instructions: the sentence can still be asked to another one
    sword = {"Golden Sword": "Spada dorata", "You found the Golden Sword!": "Hai trovato la Spada dorata!"}
    path, _ = game_of(base, "no-instructions", sword)
    already(path, {"Golden Sword": "Spada dorata"})
    Project(path, silent).fix({"Golden Sword": "Lama aurea"})
    t = Table(sword)
    t.uses_context = t.asks_shorter = False
    Project(path, silent).translate(t)
    found = "You found the Golden Sword!"
    check("a name fixed by hand: not noted as asked with Google", not Project(path, silent).problems().get(found)
          and Project(path, silent).linked_to(["Golden Sword"]) == [found])
    check("and the local translator uses it", analyze(path, {found: named("no", "Hai trovato la Lama aurea!")})[0][
        found] == "Hai trovato la Lama aurea!")

    # "Re-translate now" that stops: the fix goes into the game all the same
    path, file = game_of(base, "stopped-fix", sword)
    already(path, sword)
    Project(path, silent).apply()
    Project(path, silent).fix({"Golden Sword": "Lama aurea"})
    real = automatic.find_profile, corrections.create_translator
    for stop in (interruption.Interrupted("stop"), backend.BackendError("not installed")):
        def refuse(*_, stop=stop):
            interruption.request_stop()
            raise stop
        automatic.find_profile, corrections.create_translator = lambda _: path, refuse
        try:
            automatic.retranslate(os.path.dirname(file), [found], "local", silent, for_glossary=True, fixes=True)
            stopped = False
        except (interruption.Interrupted, backend.BackendError) as e:
            stopped = e is stop and interruption.request()
        finally:
            automatic.find_profile, corrections.create_translator = real
            interruption.reset()
        with open(file, encoding="utf-8") as f:
            check("a fix is written into the game also if the re-translation stops (%s)" % type(stop).__name__,
                  stopped and "Lama aurea" in f.read())
        Project(path, silent).fix({"Golden Sword": "Spada dorata"})
        Project(path, silent).apply()
        Project(path, silent).fix({"Golden Sword": "Lama aurea"})

    # only the sentences of the fix
    path, _ = game_of(base, "only-these", {**sword, **KNIGHT})
    already(path, {**sword, **KNIGHT})
    Project(path, silent).fix({"Golden Sword": "Lama aurea", "Dark Knight": "Paladino nero"})
    t = Table({found: "Hai trovato la Lama aurea!"})
    corrections.retranslate(path, [found], t, silent, for_glossary=True)
    check("'Re-translate now' redoes only the sentences it has told", [x for x, _ in t.asked] == [found])


def what_is_a_name(base):
    """Names fixed by hand, and the other languages."""
    texts = {"Light": "Luce", "Sword of Light": "Spada della Luce", "You found the Sword of Light!":
             "Hai trovato la Spada della Luce!", "It deals Light damage": "Fa danni da Luce", "Run": "Corri",
             "Hit and Run": "Mordi e fuggi", "Wood": "Bosco", "Woods": "Foresta",
             "Go to the Woods.": "Vai nella Foresta.", "You need Wood here": "Qui serve Bosco"}
    path, _ = game_of(base, "fixed-words", texts)
    already(path, texts)
    words = {"Light": "Leggera", "Run": "Avvia", "Wood": "Legno"}
    Project(path, silent).fix(words)
    linked = Project(path, silent).linked_to(words)
    check("a word fixed by hand is not inside the other names (%s)" % linked,
          sorted(linked) == ["It deals Light damage", "You need Wood here"])
    memory, _ = analyze(path, {"It deals Light damage": "Leggera Leggera Leggera", "You need Wood here":
                               "Qui serve Legno"})
    check("and a sentence that gets worse with it goes back", memory["It deals Light damage"] == "Fa danni da Luce"
          and memory["You need Wood here"] == "Qui serve Legno")
    german = {"Mein Freund": "Il mio ragazzo", "Mein Freund, setz dich!": "Amico mio, siediti!", "Zug": "Treno",
              "Der Zug fährt um acht.": "Il Treno parte alle otto."}
    path, _ = game_of(base, "german", german, source="de")
    already(path, german)
    Project(path, silent).fix({"Zug": "Turno"})
    check("not in German, where every noun has a capital letter", not analyze(path, {})[1].asked)
    check("declined names count as said", same_names.respected("Волшебный камень", "Сила Волшебного камня", "ru")
          and not same_names.respected("Волшебный камень", "Сила Волшебного ключа", "ru")
          and not same_names.respected("Spada magica", "La spina magica", "it"))
    lines = "\n".join("Mario Rossi%d" % i for i in range(20000))
    start = time.perf_counter()
    same_names.inside(lines, {"Mario Rossi"}.__contains__)
    check("a text with many lines takes little", time.perf_counter() - start < 3)


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    project.PROJECT_FOLDER = project.DATA_ROOT = os.path.join(base, "patchsmith")  # never the user's data
    os.makedirs(os.path.join(project.PROJECT_FOLDER, "memory"))

    # --- 1. what is a name, and where
    names = ["Master Key", "Shroud of Bones", "The Summit", "Everent's Hollow", "Will-o'-the-Wisp Style"]
    others = ["Slime", "Level Up", "Cash Out", "New Game", "MASTER KEY", "Master key", "Press any key", "Act 2", "",
              "Master Key!", "One Two Three Four Five Six", "Options"]
    check("names: two to five words with capital letters", all(map(same_names.is_name, names)))
    check("not names: one word, actions, sentences, capitals", not any(map(same_names.is_name, others)))
    check("one word: only if asked, and never an ordinary one", same_names.is_name("Slime", words=1)
          and not same_names.is_name("Out", words=1))
    known = {"Master Key", "Orbital Arrow", "Attack Damage", "Slime", "Magic Berry", "The Summit"}.__contains__
    found = {
        "You got the Master Key! Master Key": {"Master Key": 2},
        "Orbital Arrows are strong": {"Orbital Arrow": 1},
        "Two Magic Berries": {"Magic Berry": 1},
        "Increases Attack Damage by 5": {"Attack Damage": 1},
        "with Basic Attack Damage": {},
        "Basic Attack Damage": {},
        "Bring the Attack Damage": {"Attack Damage": 1},
        "Attack Damage Bonus": {},
        "Master Key": {},
        "the master key": {},
        "Slime on the floor. Slime!": {},
        "You met a Slime": {"Slime": 1},
        "Complete The Summit on Hard": {"The Summit": 1},
        "Get <b>Master Key</b> now": {"Master Key": 1},
    }
    wrong = {t: same_names.inside(t, known) for t, v in found.items() if same_names.inside(t, known) != v}
    check("names inside a text %s" % (wrong or ""), not wrong)

    # --- 2. after a translation
    path = profile_of(base, "first")
    keys = ["Master Key", "You got the Master Key!", "The Master Key opens every door."]
    p, t = translated(path, keys)
    check("the sentence that says the name differently is redone, the other is not asked again",
          p.memory[keys[1]] == "Hai la Chiave maestra!" and t.again() == [keys[1]])
    machine = Project(path, silent)
    check("it is a machine translation as the others, and it is saved",
          machine.memory[keys[1]] == "Hai la Chiave maestra!" and machine.is_machine(keys[1]))
    _, t = translated(path, keys)
    check("the next time nothing is asked", not t.asked)
    path = profile_of(base, "worse")
    p, t = translated(path, ["Heavy Strike", "The hammer hits like a Heavy Strike."])
    check("a name in the wrong place too: the sentence stays as it was",
          len(t.again()) == 1 and "attacco pesante" in p.memory["The hammer hits like a Heavy Strike."])
    path = profile_of(base, "voted")
    knight = [k for k in TEXTS if "Dark Knight" in k]
    p, t = translated(path, knight)
    check("three sentences that agree decide the name (without the article), not asked again",
          p.memory["Dark Knight"] == "Cavaliere oscuro" and p.is_machine("Dark Knight") and set(
              t.again()) == {"Dark Knight"} and "Cavaliere" in p.memory["The Dark Knight is here!"])
    again = Project(path, silent)
    check("the name changed is saved as a machine translation", again.memory["Dark Knight"] == "Cavaliere oscuro"
          and again.is_machine("Dark Knight"))
    gate = [k for k in TEXTS if "Iron Gate" in k]
    p, t = translated(profile_of(base, "kept"), gate)
    check("sentences that leave it in English do not decide: they get the translation of the name", [
        p.memory[k] for k in gate] == ["Cancello di ferro", "Ora apri il Cancello di ferro!",
                                       "È dietro il Cancello di ferro.", "Hanno chiuso il Cancello di ferro.",
                                       "Gli piace il Cancello di ferro."])
    bowl = [k for k in TEXTS if "Dog Bowl" in k]
    p, t = translated(profile_of(base, "labels"), bowl)
    check("labels do not decide either", [p.memory[k] for k in bowl] == [
        "Ciotola per cani", "Ciotola per cani - Titolo", "Ciotola per cani - nuova", "Ciotola per cani 2"])
    path = profile_of(base, "one")
    p, t = translated(path, knight[:3])
    check("two sentences do not: they take the word of the name", p.memory["Dark Knight"] == "Guerriero oscuro"
          and p.memory[knight[1]] == "Il Guerriero oscuro è qui!")
    path = profile_of(base, "kept")
    p, t = translated(path, [k for k in TEXTS if "Silver Moon" in k])
    check("a name that every sentence leaves as it is: nothing is redone", not [
        x for x in t.again() if x != "Silver Moon"] and p.memory["Silver Moon"] == "Luna d'argento")
    path = profile_of(base, "lines")
    p, t = translated(path, ["Rest Point", "Rest Point\nYou can sleep here."])
    check("the name alone in a line of a longer text", p.memory["Rest Point\nYou can sleep here."] ==
          "Punto di riposo\nPuoi dormire qui.")

    # --- 3. what comes first, and who does not do it
    path = profile_of(base, "glossary")
    data = Project(path, silent).profile
    glossary.save(glossary.path(data), {"key": "chiave"}, {})
    p, t = translated(path, keys)
    check("a name with a term of the glossary inside: left to the glossary",
          all("Master Key" not in terms for _, terms in t.asked))
    for name, translator in (("online", Translator(False, False)), ("paid", Translator(True, False))):
        path = profile_of(base, name)
        p, t = translated(path, keys, translator)
        check("%s translator: each text is asked once" % name, len(t.asked) == 3 and not t.again())

    # --- 4. a name fixed by hand
    path = profile_of(base, "fixed")
    slimes = [k for k in TEXTS if "Slime" in k]
    p, t = translated(path, slimes + keys)
    check("a word alone is not a name by itself", not any("Slime" in terms for _, terms in t.asked))
    p = Project(path, silent)
    p.fix({"A Slime is asleep": "Un blob ronfa"})
    p.fix({"Slime": "Melma"})
    linked = Project(path, silent).linked_to(["Slime"])
    check("fixed by hand: the sentences that say it differently (%r)" % linked, linked == ["Two Slimes block the road"])
    check("another fix has no sentence of its own", Project(path, silent).linked_to(["Master Key"]) == [])

    def after_fixes(translator, answer):
        """What the window does once the fix is saved: (the sentences it offers to redo, True if it only reapplies)."""
        offered, reapplied = [], []
        app = types.SimpleNamespace(
            _log=silent, state=types.SimpleNamespace(set=silent), _backend=lambda: translator,
            _offer_to_redo=lambda texts, fixes: offered.extend(texts) or bool(texts) and answer,
            _reapply=lambda: reapplied.append(True))
        gui.App._after_fixes(app, 1, ["Slime"], path)
        return offered, bool(reapplied)
    check("the window offers to redo them", after_fixes("local", True) == (["Two Slimes block the road"], False))
    check("'Later' only writes the fix into the game", after_fixes("local", False)[1])
    check("no question with a translator that takes no instructions", after_fixes("google", True) == ([], True))
    t = Translator()
    corrections.retranslate(path, None, t, silent, for_glossary=True)
    p = Project(path, silent)
    check("redone at once, those fixed by hand stay", p.memory["Two Slimes block the road"] ==
          "Due melme bloccano la strada" and p.memory["A Slime is asleep"] == "Un blob ronfa"
          and [x for x, _ in t.asked] == ["Two Slimes block the road"])
    path = profile_of(base, "fixed-later")
    translated(path, slimes)
    Project(path, silent).fix({"Slime": "Melma"})
    p, t = translated(path, slimes)
    check("or at the next translation", p.memory["A Slime is asleep"] == "Una melma dorme" and len(t.asked) == 2)
    Project(path, silent).fix({"Slime": "Gelatina"})
    p, t = translated(path, slimes)
    first = len(t.asked)
    p, t = translated(path, slimes)
    check("a word that the translator doesn't use: asked, then left alone", first == 2 and not t.asked and
          "Gelatina" in (p._problems.get("A Slime is asleep") or {}).get("reason", ""))

    # --- 5. a game already translated
    def saved_before(name, texts, fast=True):
        """A game translated by a version without this step: the names as they came."""
        file = profile_of(base, name)
        p = Project(file, silent)
        p.memory.update({k: v if isinstance(v, str) else v[0] for k, v in TEXTS.items() if k in texts})
        p._read_machine().update(p.memory)
        p._update_machine(())
        p._save_memory()
        if fast:
            p._read_fast().update(dict.fromkeys(p.memory, "1.8b"))
            p._fast_file.save(p._fast)
        return file

    path = saved_before("before", keys)
    p, t = translated(path, keys)
    check("already translated: the sentence of the Fast model is redone", p.memory[keys[1]] == "Hai la Chiave maestra!"
          and p.is_machine(keys[1]) and [x for x, _ in t.asked] == [keys[1]] and t.closed)
    _, t = translated(path, keys)
    check("and nothing more the next time", not t.asked and not t.closed)
    path = saved_before("before-unknown", keys, fast=False)
    check("not if it is not known who translated it", not translated(path, keys)[1].asked)
    path = saved_before("before-fixed", keys)
    Project(path, silent).fix({keys[1]: "La chiave principale è tua!"})
    check("not if it was fixed by hand", not translated(path, keys)[1].asked)
    hammer = ["Heavy Strike", "The hammer hits like a Heavy Strike."]
    path = saved_before("before-worse", hammer)
    first, then = translated(path, hammer)[1], translated(path, hammer)[1]
    check("one that would get worse is asked once", len(first.asked) == 1 and not then.asked)
    path = saved_before("before-chosen", hammer)
    corrections.retranslate(path, hammer[1:], Translator(), silent)
    check("also if it was re-translated by the user", not translated(path, hammer)[1].asked)
    path = saved_before("before-voted", knight)
    p, t = translated(path, knight)
    check("a saved name takes the word of its sentences", p.memory["Dark Knight"] == "Cavaliere oscuro"
          and not translated(path, knight)[1].asked)
    p = Project(path, silent)
    p.put_back({"Dark Knight": {"value": "Guerriero oscuro", "machine": True, "model": "1.8b"}})
    p, t = translated(path, knight)
    check("put back by the user, it stays and the sentences follow it", p.memory["Dark Knight"] == "Guerriero oscuro"
          and p.memory[knight[1]] == "Il Guerriero oscuro è qui!")
    p.put_back({knight[1]: {"value": "Il Cavaliere oscuro è qui!", "machine": True, "model": "1.8b"}})
    p, t = translated(path, knight)
    check("a sentence put back stays too", p.memory[knight[1]] == "Il Cavaliere oscuro è qui!" and not t.asked)
    path = saved_before("everything", keys, fast=False)
    corrections.retranslate(path, None, Translator(), silent)
    check("'Re-translate everything' says them in the same way", Project(path, silent).memory[keys[1]] ==
          "Hai la Chiave maestra!")

    choices_kept(base)
    numbered(base)
    words_alone(base)
    little_to_do(base)
    what_is_a_name(base)

    # --- 6. "Stop" and errors
    for name, attribute, kind in (("stop", "stop_at", interruption.Interrupted), ("error", "fail_at", ())):
        path = profile_of(base, name)
        t = Translator()
        setattr(t, attribute, (keys[1], True))
        try:
            translated(path, keys, t)
            stopped = False
        except kind:
            stopped = True
        p = Project(path, silent)
        check("%s while a sentence is asked again: the first translation stays" % name, stopped == (name == "stop")
              and p.memory[keys[1]] == "Hai la chiave principale!" and p.is_machine(keys[1]))

    # --- 7. while playing
    path = profile_of(base, "live")
    translated(path, keys[:1])
    p, t = Project(path, silent), Translator()
    p.recovery = False
    p.translate_texts([keys[1]], t, "en", "it")
    check("the live translator gives the saved names from the start", p.memory[keys[1]] == "Hai la Chiave maestra!"
          and t.asked == [(keys[1], {"Master Key": "Chiave maestra"})])

    # --- 8. the memory of all the games
    TEXTS["Take the Master Key"] = ["Prendi la chiave principale", "Prendi la Chiave maestra"]
    shared = project.shared_path("en", "it")
    translated(profile_of(base, "gives"), ["Master Key", "Take the Master Key"])
    with open(shared, encoding="utf-8") as f:
        check("what is redone for this game is not for the others", list(json.load(f)) == ["Master Key"])
    path = profile_of(base, "shared")
    with open(shared, "w", encoding="utf-8") as f:
        json.dump({"Take the Master Key": "Prendi la chiave principale"}, f)
    p, t = translated(path, ["Master Key", "Take the Master Key"])
    check("what comes from another game says the names of this one", p.memory["Take the Master Key"] ==
          "Prendi la Chiave maestra" and Project(path, silent).is_machine("Take the Master Key"))
    first, path = profile_of(base, "gives-fix"), os.path.join(base, "takes-fix.json")
    translated(first, ["Take the Master Key"])
    Project(first, silent).fix({"Take the Master Key": "Piglia la chiave"})
    with open(first, encoding="utf-8") as f, open(path, "w", encoding="utf-8") as g:
        json.dump(dict(json.load(f), name="takes-fix"), g)
    p, t = translated(path, ["Master Key", "Take the Master Key"])
    check("but not if it was fixed by hand there", p.memory["Take the Master Key"] == "Piglia la chiave")

    bad = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(bad), len(OUTCOMES)))
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
