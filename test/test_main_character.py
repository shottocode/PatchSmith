"""Test of the choice "the main character is a woman / a man" (main_character.py, and its use by the translators).

Usage: python -I test/test_main_character.py <empty_temp_folder>
- which texts are said to someone, in the languages of the games;
- the words that change for who is spoken to, put in the normal translation, which for the rest stays as it was;
- the local translator: the sentence asked again in the two ways, with the glossary; in doubt the normal translation;
- in a game: only the sentences said to someone, with the translators that accept instructions; when the choice changes
  only their machine translations are redone, once; those fixed by hand never; without a choice nothing changes;
- the same for who speaks, in the games that write their name (speakers.py): who they are is chosen for each name;
- the women and the men recognized from the game's texts (people.py), which the user's choices always beat;
- these translations stay out of the memory shared by the games; the choice follows the game copied elsewhere;
- the characters who say "tu" and not "vous" (familiar.py): which sentences are asked again, once, and which stay.
No network, no Ollama, no real game.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_local import FakeServer  # noqa: E402
from patchsmith import (auto as automatic, backend, corrections, familiar, glossary, interruption,  # noqa: E402
                        language, main_character, people, project, shared_file, speakers)
from patchsmith.main_character import MAN, WOMAN, addressed, can_be_called, swap, swap_called  # noqa: E402
from patchsmith.project import Project  # noqa: E402
from patchsmith.text import protect  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def profile_of(base, name):
    path = os.path.join(base, "%s.json" % name)
    game = os.path.join(base, "games", name)
    os.makedirs(game, exist_ok=True)
    data = {"name": name, "game_folder": game, "source_language": "en", "target_language": "it", "file": []}
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    return path, data


# {text: (translation without knowing, for a woman, for a man)}
SENTENCES = {
    "You look tired": ("Sembri stanco", "Sembri stanca", "Sembri stanco"),
    "Welcome back!": ("Bentornato!", "Bentornata!", "Bentornato!"),
    "The king is tired": ("Il re è stanco", "La regina è stanca", "Il re è stanco"),
    "You have a key": ("Hai una chiave", "Hai una chiave", "Hai una chiave"),
    "Shelves": ("Scaffali", "Scaffali", "Scaffali"),
}
SAID = {  # said by someone of the game
    "I'm tired": ("Sono stanco", "Sono stanca", "Sono stanco"),
    "I saw you, you look tired": ("Ti ho visto, sembri stanco", "Ti ho vista, sembri stanca",
                                  "Ti ho visto, sembri stanco"),
    "I am ready": ("Sono pronto", "Sono pronta", "Sono pronto"),
    "The king is asleep, let him rest": ("Il re dorme, lascialo riposare",) * 3,
}


class Translator(backend.Backend):
    name = "test"
    limited = False

    def __init__(self, uses_context=True):
        self.uses_context, self.asked = uses_context, []

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        output = []
        for i, line in enumerate(lines):
            who = (contexts[i] or {}).get("listener") if contexts else None
            speaker = (contexts[i] or {}).get("speaker") if contexts else None
            self.asked.append((line, (who, speaker) if speaker else who))
            output.append(SENTENCES[line][{None: 0, WOMAN: 1, MAN: 2}[speaker or who]])
        return output


class Fixed(Translator):
    """Whole texts, with their lines and codes."""

    def __init__(self, said):
        super().__init__()
        self.said = {protect(a)[0]: b for t, v in said.items() for a, b in zip(t.split("\n"), v.split("\n"))}

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        return [self.said[x].replace("{1}", "[[1]]").replace("{0}", "[[0]]") for x in lines]


def test_words():
    said = {"en": ("You look tired", "Welcome back!", "Be careful!", "Please, stay calm.", "Don't be scared",
                   "You're here"),
            "es": ("¿Estás cansado?", "Bienvenido"), "fr": ("Tu es prêt ?", "Je t'attendais"), "de": ("Bist du müde?",),
            "ru": ("Ты готов?",), "ja": ("お前は疲れている",), "zh-CN": ("你累了",), "ko": ("너는 피곤해 보여",)}
    others = {"en": ("The king is tired", "I'll be back", "youth", "Your backpack is full", "Shelves"),
              "es": ("El rey duerme",), "fr": ("Le roi dort",), "de": ("Der König schläft",), "ru": ("Король спит",),
              "ja": ("王は疲れている",), "zh-CN": ("国王累了",), "ko": ("왕은 피곤하다",)}
    wrong = [t for c, texts in said.items() for t in texts if not addressed(t, c)] + \
            [t for c, texts in others.items() for t in texts if addressed(t, c)]
    check("said to someone, or not, in the languages of the games (wrong: %s)" % wrong, not wrong)
    check("a language without a list of words: every sentence, not the menu", addressed("Du ser trött ut", "sv")
          and not addressed("Spela", "sv"))
    check("the languages where the words change", main_character.has_effect("it") and main_character.has_effect("pt-BR")
          and not any(map(main_character.has_effect, ("de", "en", "ja", None))))
    cases = [  # normal, for a woman, for a man -> with the words for a woman
        ("Il cielo è scuro e sei stanco.", "Il cielo appare buio e sei stanca.", "Il cielo appare buio e sei stanco.",
         "Il cielo è scuro e sei stanca."),
        ("Il re è stanco e tu sei stanco.", "Il re è stanco e tu sei stanca.", "Il re è stanco e tu sei stanco.",
         "Il re è stanco e tu sei stanca."),
        ("Sei un amico.", "Sei un'amica.", "Sei un amico.", "Sei un'amica."),
        ("SEI STATO SCELTO", "Sei stata scelta", "Sei stato scelto", "SEI STATA SCELTA"),
        ("[[0]]Stanco[[1]]? Riposa.", "[[0]]Sei stanca[[1]]? Riposa.", "[[0]]Sei stanco[[1]]? Riposa.",
         "[[0]]Stanca[[1]]? Riposa."),
        ("Quei mostri fanno paura!", "Questi mostri fanno paura!", "Quei mostri fanno paura!",
         "Quei mostri fanno paura!"),
        ("Hai una chiave.", "Possiedi una chiave.", "Possiedi una chiave.", "Hai una chiave."),
        ("Tu es prêt ?", "Tu es prête ?", "Tu es prêt ?", "Tu es prête ?"),
        ("¿Estás cansado, amigo?", "¿Estás cansada, amiga?", "¿Estás cansado, amigo?", "¿Estás cansada, amiga?"),
        ("Ты готов?", "Ты готова?", "Ты готов?", "Ты готова?"),
        ("Jesteś gotowy?", "Jesteś gotowa?", "Jesteś gotowy?", "Jesteś gotowa?"),
        ("Bentornato, eroe!", "Ben ritrovata!", "Ben ritrovato!", "Ben ritrovata!"),  # (said in another way)
        ("Sei stanco", "", "Sei stanco", "Sei stanco"),
        # other words too: they go with the one that changes, never "la tasto giusta"
        ("Hai il tasto giusto.", "Hai la chiave giusta.", "Hai il tasto giusto.", "Hai la chiave giusta."),
        ("Il tasto è giusto.", "La chiave è giusta.", "Il tasto è giusto.", "La chiave è giusta."),
        ("Zostałeś zaproszony?", "Byłaś zaproszona?", "Zostałeś zaproszony?", "Byłaś zaproszona?"),
        ("T'as l'air inquiet.", "T\u2019as l\u2019air inquiète.", "T'as l'air inquiet.", "T'as l'air inquiète."),
        # the rest of the text stays as it was, also when the two answers say it in another way
        ("Sei proprio il tipo giusto! Penso sia ora di cacciare quei Xer.",
         "Sei proprio la donna giusta! Penso che sia ora di cacciare quei bastardi.",
         "Sei proprio il tipo giusto! Penso che sia ora di cacciare quei Xer.",
         "Sei proprio la donna giusta! Penso sia ora di cacciare quei Xer."),
        ("Sei stanco e quei Xer lo sanno.", "Sei stanca e quei bastardi lo sanno.", "Sei stanco e quei Xer lo sanno.",
         "Sei stanca e quei Xer lo sanno."),
        ("Eccoti! Bentornato, eroe! Quei Xer sono qui.", "Eccoti! Ben ritrovata! Quei bastardi sono qui.",
         "Eccoti! Ben ritrovato! Quei Xer sono qui.", "Eccoti! Ben ritrovata! Quei Xer sono qui."),
        ("La ragazza con cui hai cresciuto.", "La ragazza con cui sei cresciuta.", "La ragazza con cui sei cresciuto.",
         "La ragazza con cui sei cresciuta."),
        ("Hai cresciuto qui.", "Sei cresciuta qui.", "Sei cresciuto qui.", "Sei cresciuta qui."),
        ("Conta che sei arrivato qui.", "Conta che sei arrivata fin qui.", "Conta che sei arrivato qui.",
         "Conta che sei arrivata qui."),
        ("Sono sposato, sai.", "Sono sposata, lo sai.", "Sono sposato, sai.", "Sono sposata, sai."),
        # the words for a person, not next to the others that change
        ("L'uomo che sei diventato.", "La donna che sei diventata.", "L'uomo che sei diventato.",
         "La donna che sei diventata."),
        ("Widzę, że Pan jest zmęczony.", "Widzę, że Pani jest zmęczona.", "Widzę, że Pan jest zmęczony.",
         "Widzę, że Pani jest zmęczona."),
        ("Monsieur, vous êtes prêt ?", "Madame, vous êtes prête ?", "Monsieur, vous êtes prêt ?",
         "Madame, vous êtes prête ?"),
        ("אתה באמת טוב בזה", "את באמת טובה בזה", "אתה באמת טוב בזה", "את באמת טובה בזה"),
        # the same word, said of someone else
        ("Bonjour, monsieur Dupont vous attend.", "Bonjour madame, monsieur Dupont vous attend.",
         "Bonjour monsieur, monsieur Dupont vous attend.", "Bonjour madame, monsieur Dupont vous attend."),
        ("Il gatto è stanco, lo vedi?", "Il gatto è stanco e sei stanca, lo vedi?",
         "Il gatto è stanco e sei stanco, lo vedi?", "Il gatto è stanco e sei stanca, lo vedi?"),
        ("Sono sposato, sai.", "Sono sposata, sai.", "Sono sposato, lo sai.", "Sono sposata, sai."),
    ]
    wrong = [(p, swap(p, w, m, WOMAN)) for p, w, m, expected in cases if swap(p, w, m, WOMAN) != expected]
    check("the words for a woman in the normal translation, the rest as it was (wrong: %s)" % wrong, not wrong)
    cases = [  # with a name in front: normal, for a woman, for a man -> only the words that change
        ("Ti va di scoprirlo da solo?", "Maria, ti va di scoprirlo da sola?", "Marco, ti va di scoprirlo da solo?",
         "Ti va di scoprirlo da sola?"),
        ("Se sei pigro sarai schiavo.", "Maria, se sei pigra sarai schiava.", "Marco, se sei pigro sarai schiavo.",
         "Se sei pigra sarai schiava."),
        ("Pronto?", "Maria, pronta?", "Marco, pronto?", "Pronta?"),
        ("Sei il re.", "Maria, sei la re.", "Marco, sei il re.", "Sei il re."),
        ("Questo D-Tech ti serve.", "Maria, questa D-Tech ti serve.", "Marco, questo D-Tech ti serve.",
         "Questo D-Tech ti serve."),
        ("Eccoti, eroe!", "Maria, ben ritrovata!", "Marco, ben ritrovato!", "Eccoti, eroe!"),  # (never whole)
        ("Hai il tasto giusto.", "Maria, hai la chiave giusta.", "Marco, hai il tasto giusto.", "Hai il tasto giusto."),
        ("Sei solo.", "Sei sola, Maria.", "Sei solo, Marco.", "Sei solo."),  # (the name is not where it was)
        ("Sei solo.", "", "Marco, sei solo.", "Sei solo."),
        ("Ты готов?", "Мария, ты готова?", "Марко, ты готов?", "Ты готова?"),
    ]
    wrong = [(p, swap_called(p, w, m, WOMAN)) for p, w, m, expected in cases if swap_called(p, w, m, WOMAN) != expected]
    check("asked with a name in front (wrong: %s)" % wrong, not wrong)
    check("which sentences: in English, only about who is spoken to", can_be_called("Are you alone?", "en")
          and not any((can_be_called("I'm glad you came", "en"), can_be_called("You know me", "en"),
                       can_be_called("¿Estás solo?", "es"))))
    check("and those for a man", swap("Sembri stanca, ragazza.", "Sembri stanco, ragazzo.", "Sembri stanca, ragazza.",
                                      MAN) == "Sembri stanco, ragazzo.")
    # in Hebrew the "you" for a woman is written like the sign of the object
    wrong = [(p, swap(p, m, w, MAN)) for p, m, w in (
        ("ראית את הבית?", "אתה ראית את הבית?", "את ראית את הבית?"),
        ("אתה כבר רואה את הבית?", "כבר אתה רואה את הבית?", "כבר את רואה את הבית?"),
        ("Znasz męża pani Kowalskiej?", "Czy pan zna męża pani Kowalskiej?", "Czy pani zna męża pani Kowalskiej?"))
        if swap(p, m, w, MAN) not in (p, m)]
    check("the same word with another use stays (wrong: %s)" % wrong, not wrong)


def test_who_speaks():
    names = {"{color=#f00}Eileen{/color}": "Eileen", "\\C[3]Old  man\\C[0]:": "Old man", "\\N[2]": "Reid", "???": "",
             "\\N[7]": "\\N[7]", " ": "", "<b>Tom</b>": "Tom", "x" * 80: "", "[name]": "[name]", "あかね": "あかね", None: ""}
    wrong = {n: speakers.clean_name(n, {2: "Reid"}) for n, expected in names.items()
             if speakers.clean_name(n, {2: "Reid"}) != expected}
    check("the names as the player reads them (wrong: %r)" % wrong, not wrong)
    found = speakers.collect([("Hi", "Tom"), ("Hi", "Eileen"), ("Hi", "Tom"), ("Bye", "Tom"), ("...", "???")])
    check("the sentences of each, who speaks most first", found == {"Hi": ["Tom", "Eileen"], "Bye": ["Tom"]}
          and speakers.names(found) == [("Tom", 2), ("Eileen", 1)])
    yes = ("I'm tired", "That's for me, not for you, dear friend", "Thanks for coming here so late tonight",
           "We are ready to leave this old town", "Tired already.")
    no = ("The king is asleep in his room", "Are you ready?", "You look tired", "You are tired of all this, admit it")
    check("which sentences can say something of who speaks", all(main_character.about_speaker(t, "en") for t in yes)
          and not any(main_character.about_speaker(t, "en") for t in no) and main_character.about_speaker(no[0], "ja"))
    codes = [main_character.persons(a, b) for a in (None, WOMAN) for b in (None, MAN)]
    check("how it is noted (%r)" % codes, codes == [None, "/man", "woman", "woman/man"] and [
        main_character.context(c) for c in codes] == [{}, {"speaker": MAN}, {"listener": WOMAN},
                                                      {"listener": WOMAN, "speaker": MAN}])

    def asked(*a):
        return [(who, [[x[0] or x[1] for x in q[:2]] for q in all_of])
                for who, all_of in main_character.questions(*a)]
    got = asked("I'm tired", "en", None, WOMAN)
    check("asked: who speaks of themself (%r)" % got, got == [(WOMAN, [
        ["a woman speaking about herself", "a man speaking about himself"], ["Maria: %s", "Marco: %s"]])])
    got = asked("I think you are alone", "en", MAN, WOMAN)
    check("...and speaks to someone, one at a time (%r)" % got, got == [
        (WOMAN, [["a woman addressing a man", "a man addressing a man"]]),
        (MAN, [["a woman addressing a man", "a woman addressing a woman"]])])
    got = asked("I'm tired", "ja", None, MAN)
    check("...and for a man once, not with a name in the other languages (%r)" % got, got == [
        (MAN, [["a man speaking about himself", "a woman speaking about herself"]])])


def test_local():
    def server_for(answers):
        """answers: {part of the request: answer}, the first found."""
        server = FakeServer(None)

        def call(path, data=None, timeout=180, real=server.call):
            prompt = (data or {}).get("prompt") or ""
            server.translate = lambda _t, _o: next(a for part, a in answers if part in prompt)
            return real(path, data, timeout)
        server.call = call
        return server

    def ask(answers, context, key="1.8b", text="You look tired", dest_lang="it"):
        server = server_for(answers)
        done = backend.Local(key, log=silent, server=server).translate_lines([text], "en", dest_lang,
                                                                             contexts=[context])
        return done[0], [d.get("prompt") or d["messages"][0]["content"] for _, d in server.requests]
    answers = [("addressing a woman", "Mi sembri stanca"), ("addressing a man", "Mi sembri stanco"),
               ("", "Sembri stanco")]
    done, prompts = ask(answers, {"listener": WOMAN})
    check("local translator: asked in the two ways, only the word changes (%r, %d requests)" % (done, len(prompts)),
          done == "Sembri stanca" and len(prompts) == 3)
    check("for a man it stays, and without a choice it is asked once",
          ask(answers, {"listener": MAN})[0] == "Sembri stanco" and len(ask(answers, None)[1]) == 1)
    done, prompts = ask(answers, {"listener": WOMAN, "glossary": {"tired": "stanco"}})
    check("the glossary is in all the requests", all("tired translates to stanco" in p for p in prompts))
    other = [("addressing a woman", "Oggi mi sembri stremata"), ("addressing a man", "Oggi mi sembri stremato"),
             ("", "Sembri stanco")]
    check("said with other words: whole, unless it is longer than its space",
          ask(other, {"listener": WOMAN})[0] == "Oggi mi sembri stremata"
          and ask(other, {"listener": WOMAN, "width": 20})[0] == "Sembri stanco"
          and ask(answers, {"listener": WOMAN, "width": 10})[0] == "Sembri stanca")
    named = [("addressing", "Sembri stanco"), ("Maria, ", "Maria, sembri stanca"), ("Marco, ", "Marco, sembri stanco"),
             ("", "Sembri stanco")]
    done, prompts = ask(named, {"listener": WOMAN})
    check("nothing changed: asked again with a name in front (%r, %d requests)" % (done, len(prompts)),
          done == "Sembri stanca" and len(prompts) == 5)
    check("not for a man, nor if who speaks says something of themself", len(ask(named, {"listener": MAN})[1]) == 3
          and len(ask(named, {"listener": WOMAN}, text="I think you look tired")[1]) == 3)
    done, prompts = ask(answers, {"listener": WOMAN, "plain": "Hai l'aria di chi è stanco"})
    check("the saved translation: only its words change (%r, %d requests)" % (done, len(prompts)),
          done == "Hai l'aria di chi è stanca" and len(prompts) == 2)
    called = [("addressing", "Tutto qui"), ("Maria, ", "Maria, sei sola"), ("Marco, ", "Marco, sei solo")]
    check("for a man too, if the saved translation could be for a woman",
          ask(called, {"listener": MAN, "plain": "Sei sola"}, text="You are alone")[0] == "Sei solo")
    check("unless it is wrong, or without a term of the glossary",
          ask(answers, {"listener": WOMAN, "plain": "Sembri stanco 200"})[0] == "Sembri stanca"
          and len(ask(answers, {"listener": WOMAN, "plain": "Sembri esausto", "glossary": {"tired": "stanco"}})[1]) > 2)
    both = [("a woman addressing a man", "Sono stanca, amico"), ("a man addressing a man", "Sono stanco, amico"),
            ("a woman addressing a woman", "Sono stanca, amica"), ("", "Sono stanco, amico")]
    done, prompts = ask(both, {"listener": WOMAN, "speaker": WOMAN}, text="I'm tired, my friend, and you know it")
    check("who speaks and who listens (%r, %d requests)" % (done, len(prompts)), done == "Sono stanca, amica"
          and len(prompts) == 5)
    alone = [("about herself", "Ora sono sveglia"), ("about himself", "Ora sono sveglio"), ("", "Sono sveglio")]
    done, prompts = ask(alone, {"speaker": WOMAN}, text="I'm awake")
    check("who speaks of themself (%r, %d requests)" % (done, len(prompts)), done == "Sono sveglia"
          and len(prompts) == 3)
    broken = [("addressing a woman", "Sembri stanca 200"), ("addressing a man", "Sembrava 100"), ("", "Sembri stanco")]
    check("a wrong answer: the normal translation stays", ask(broken, {"listener": WOMAN})[0] == "Sembri stanco")
    slow = [("addressing", ("Sembri stan", "length")), ("", "Sembri stanco")]
    check("an answer cut short: the normal translation stays", ask(slow, {"listener": WOMAN})[0] == "Sembri stanco")
    server = FakeServer(lambda _t, _o: "Sembri stanca")
    done = backend.Local("4b", log=silent, server=server).translate_lines(["You look tired"], "en", "it",
                                                                          contexts=[{"listener": WOMAN}])
    check("the models of the versions before 0.8.0: said in the request", done == ["Sembri stanca"]
          and len(server.requests) == 1 and "who is a woman" in server.requests[0][1]["messages"][0]["content"])


def test_game(base):
    texts = list(SENTENCES)
    path, data = profile_of(base, "game")

    def translate(translator, where=path):
        p = Project(where, silent)
        p.translate_texts(texts, translator, "en", "it")
        return Project(where, silent)
    first = Translator()
    p = translate(first)
    check("without a choice: as before", first.asked and not any(who for _, who in first.asked)
          and not os.path.exists(main_character.path(data)))
    by_hand = "Che faccia stanca!"
    main_character.choose(data, WOMAN)
    check("saved for this game and language", main_character.chosen(data) == WOMAN
          and os.path.basename(main_character.path(data)) == "game.it.character.json")
    now = Translator()
    p = translate(now)
    check("a woman: only the sentences said to someone are redone (%r)" % now.asked, sorted(now.asked) == [
        ("Welcome back!", WOMAN), ("You have a key", WOMAN), ("You look tired", WOMAN)])
    check("the translations", p.memory["You look tired"] == "Sembri stanca" and p.memory["Welcome back!"] ==
          "Bentornata!" and p.memory["The king is tired"] == "Il re è stanco" and p.is_machine("You look tired"))
    check("one that stays the same is not a problem to check", not p.problems())
    again = Translator()
    translate(again)
    check("the time after: nothing to redo (%r)" % again.asked, not again.asked)

    p.fix({"You look tired": by_hand})
    check("what is fixed by hand for a woman stays in this game", not os.path.exists(project.shared_path("en", "it"))
          or by_hand not in shared_file.read_json(project.shared_path("en", "it")).values())
    main_character.choose(data, MAN)
    plain = Translator(uses_context=False)
    translate(plain)
    check("a translator without instructions redoes nothing", not plain.asked)
    check("what would be redone now", sorted(Project(path, silent).to_adapt()) == ["Welcome back!", "You have a key"]
          and not Project(path, silent).to_adapt(False))
    result = corrections.retranslate(path, None, now, silent, for_glossary=True)
    p = Project(path, silent)
    check("redone at once, not the one fixed by hand", result["texts"] == 2 and p.memory["Welcome back!"] ==
          "Bentornato!" and p.memory["You look tired"] == by_hand and not p.to_adapt())
    main_character.choose(data, None)
    now = Translator()
    p = translate(now)
    check("the choice removed: they go back to the normal translation (%r)" % now.asked, sorted(now.asked) == [
        ("Welcome back!", None), ("You have a key", None)] and not p.to_adapt())
    check("what was fixed by hand for a woman is still only of this game", p.memory["You look tired"] == by_hand
          and by_hand not in shared_file.read_json(project.shared_path("en", "it")).values())
    p.fix({"You look tired": "Che faccia!"})
    check("fixed again without a choice: for every game", "Che faccia!" in shared_file.read_json(
        project.shared_path("en", "it")).values())

    main_character.choose(data, WOMAN)
    translate(Translator())
    shared = {}
    if os.path.exists(project.shared_path("en", "it")):
        shared = shared_file.read_json(project.shared_path("en", "it"))
    check("the memory of all the games keeps the normal one (%r)" % shared, shared.get("Shelves") == "Scaffali"
          and shared.get("Welcome back!") != "Bentornata!")
    other, other_data = profile_of(base, "other")
    main_character.choose(other_data, WOMAN)
    asked = Translator()
    check("and is not used for a text said to a woman", translate(asked, other).memory["Welcome back!"] ==
          "Bentornata!" and ("Shelves", None) not in asked.asked)
    copy, copied = profile_of(base, "copy")
    automatic._copy_translations(path, copy, silent)
    asked = Translator()
    translate(asked, copy)
    check("the choice follows a game copied to another folder", main_character.chosen(copied) == WOMAN
          and not asked.asked)

    # the choice removed, with a translation in the memory of all the games: taken from there, once
    with open(project.shared_path("en", "it"), "w", encoding="utf-8") as f:
        json.dump(dict(shared, **{"Welcome back!": "Bentornato!"}), f)
    main_character.choose(other_data, None)
    asked = Translator()
    p = translate(asked, other)
    check("the choice removed: from the memory of all the games, and not redone again (%r)" % asked.asked,
          p.memory["Welcome back!"] == "Bentornato!" and "Welcome back!" not in [t for t, _ in asked.asked]
          and not p.to_adapt())

    path, data = profile_of(base, "codes")
    glossary.save(glossary.path(data), {"tired": "stanco morto"}, {})
    main_character.choose(data, WOMAN)
    seen = []

    class Codes(Translator):
        def translate_lines(self, lines, origin, dest_lang, contexts=None):
            seen.extend(zip(lines, contexts))
            return ["Sembri stanca morta" if "tired" in t else "Il re dorme" for t in lines]
    Project(path, silent).translate_texts(["You look\nvery tired", "The king sleeps"], Codes(), "en", "it")
    check("on more lines: all of them, with the glossary (%r)" % seen, dict(seen) == {
        "You look": {"listener": WOMAN}, "very tired": {"listener": WOMAN, "glossary": {"tired": "stanco morto"}},
        "The king sleeps": None})
    seen.clear()

    class Kept(Codes):
        def translate_lines(self, lines, origin, dest_lang, contexts=None):
            seen.extend(zip(lines, contexts))
            return [(c or {}).get("plain") or x.replace("You are", "Tu sei") for x, c in zip(lines, contexts)]
    path, data = profile_of(base, "kept")
    said = {"You look tired,\n{0}": "Sembri stanco,\n{0}", "You are {0}, {1}": "{1}, sei {0}"}
    Project(path, silent).translate_texts(list(said), Fixed(said), "en", "it")
    main_character.choose(data, WOMAN)
    Project(path, silent).translate_texts(list(said), Kept(), "en", "it")
    ready = {t: (c or {}).get("plain") for t, c in seen}
    check("the saved translation is given line by line, with the same lines and codes (%r)" % ready, ready == {
        "You look tired,": "Sembri stanco,", "You are [[0]], [[1]]": None})
    with open(main_character.path(data), "w", encoding="utf-8") as f:
        f.write("{damaged")
    check("damaged file: as without a choice", main_character.chosen(data) is None
          and Project(path, silent).to_adapt() == [])


def test_speakers(base):
    """The characters of a game, chosen one by one."""
    SENTENCES.update(SAID)
    texts = list(SAID) + ["You look tired"]
    path, data = profile_of(base, "speakers")
    said = [(t, "Robin") for t in SAID] + [("You look tired", "Alex"), ("I am ready", "Alex")]

    def translate():
        t = Translator()
        p = Project(path, silent)
        p.translate_texts(texts, t, "en", "it")
        return dict(t.asked), Project(path, silent)
    Project(path, silent).note_speakers(said)
    file = speakers.path(data)
    first, p = translate()
    check("noted who speaks; without a choice nothing changes (%r)" % first, os.path.basename(file) ==
          "speakers.it.speakers.json" and len(speakers.read(file)[1]) == 5 and not any(first.values())
          and not p.to_adapt() and not os.path.exists(main_character.path(data)))
    speakers.save(file, who={"Robin": WOMAN, "Nobody": "?"})
    asked, p = translate()
    check("only her sentences that speak of her, not the one said by two (%r)" % asked, asked == {
        "I'm tired": (None, WOMAN), "I saw you, you look tired": (None, WOMAN)}
        and p.memory["I'm tired"] == "Sono stanca" and speakers.read(file)[0] == {"Robin": WOMAN})
    check("the time after: nothing to redo", not translate()[0])
    speakers.save(file, who={"Robin": WOMAN, "Alex": WOMAN})
    check("said by two who are both women", translate()[0] == {"I am ready": (None, WOMAN)})
    main_character.choose(data, MAN)
    asked = translate()[0]
    check("with the main character too: who is spoken to, and who speaks (%r)" % asked, asked == {
        "I saw you, you look tired": (MAN, WOMAN), "You look tired": MAN})
    speakers.save(file, who={"Robin": speakers.MAIN})
    asked, p = translate()
    check("'The main character' speaks of themself, not to themself (%r)" % asked, asked == {
        "I'm tired": (None, MAN), "I saw you, you look tired": (None, MAN)} and p.memory["I'm tired"] == "Sono stanco")
    noted = main_character.read(main_character.path(data))
    check("the file of the translations made for someone (%r)" % noted, noted["I'm tired"] == "/man"
          and noted["You look tired"] == MAN)
    p = Project(path, silent)
    p.note_speakers(said + [("I am new here", "Robin")])
    SENTENCES["I am new here"] = ("Sono nuovo qui", "Sono nuova qui", "Sono nuovo qui")
    new = Translator()
    p.translate_texts(["I am new here"], new, "en", "it")
    check("a sentence added by an update of the game: at once for who says it (%r)" % new.asked, new.asked == [
        ("I am new here", (None, MAN))])
    Project(path, silent).note_speakers(said[:1])
    check("the sentences follow the game, the choices stay", speakers.read(file) == (
        {"Robin": speakers.MAIN}, {"I'm tired": ["Robin"]}))
    speakers.save(file, who={})
    main_character.choose(data, None)
    texts = texts + ["I am new here"]
    translate()
    check("choices removed: back to the usual translation", not Project(path, silent).to_adapt()
          and not main_character.read(main_character.path(data)))
    with open(file, "w", encoding="utf-8") as f:
        f.write('{"who": [1], "lines": {"I am ready": "Alex"}}')
    check("damaged file: as without it", speakers.read(file) == ({}, {}) and not translate()[0])
    data["target_language"] = "de"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    Project(path, silent).note_speakers(said)
    noted = os.path.exists(speakers.path(data))
    speakers.save(speakers.path(data), who={"Robin": WOMAN}, lines={"I'm tired": ["Robin"]})
    check("not in the languages where the words do not change", not noted and not Project(
        path, silent)._someone_known())


class Model(Translator):
    """The local translator, as far as the project can see: a model, few texts at a time, an answer that can be rejected
    the first time. With a saved translation it changes only the words, as Local does."""
    name = "local"
    max_texts = 1

    def __init__(self, key="1.8b", rejected=()):
        super().__init__()
        self.key, self.rejected = key, list(rejected)

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        output = super().translate_lines(lines, origin, dest_lang, contexts)
        for i, line in enumerate(lines):
            if line in self.rejected:
                self.rejected.remove(line)
                output[i] = None
            elif not (contexts and (contexts[i] or {}).get("plain")):
                output[i] = output[i].replace("Sono", "Io sono" if self.key == "1.8b" else "Sono")
            elif output[i] != contexts[i]["plain"]:
                output[i] = contexts[i]["plain"].replace("stanco", "stanca")
        return output


def test_same_sentence(base):
    """A sentence for more than one person, or for one who changes."""
    SENTENCES.update(SAID, **{"The night is long": ("La notte è lunga",) * 3})
    wrong = []
    for n, who in enumerate((("Kim", "Lee"), ("Lee", "Kim"), ("Kim", None), (None, "Kim"))):
        path, data = profile_of(base, "shared%d" % n)
        texts = ["I'm tired\nI am ready", "I'm tired\nThe night is long", "I'm tired"]
        said = list(zip(texts, who + who[:1]))
        Project(path, silent).note_speakers([(t, name) for t, name in said if name])
        speakers.save(speakers.path(data), who={"Kim": WOMAN, "Lee": MAN})
        p = Project(path, silent)
        p.translate_texts(texts, Translator(), "en", "it")
        wrong += [(name, t, p.memory[t]) for t, name in said
                  if ("stanca" in p.memory[t]) != (name == "Kim")] + p.to_adapt()
    check("a line said by two characters: for each of them (wrong: %r)" % wrong, not wrong)

    path, data = profile_of(base, "rejected")
    Project(path, silent).note_speakers([("I'm tired", "Kim")])
    speakers.save(speakers.path(data), who={"Kim": WOMAN})
    main_character.choose(data, WOMAN)
    p, model = Project(path, silent), Model(rejected=["I'm tired", "You look tired"])
    p.translate_texts(["I'm tired", "You look tired", "The night is long", "Shelves"], model, "en", "it")
    check("an answer that is rejected: asked again for the same person (%r)" % model.asked, [
        w for t, w in model.asked if t == "I'm tired"] == [(None, WOMAN)] * 2 and [
        w for t, w in model.asked if t == "You look tired"] == [WOMAN] * 2 and p.memory["You look tired"] ==
        "Sembri stanca" and len(p.memory) == 4)

    # made for a woman who listens, then for who says it only
    path, data = profile_of(base, "no longer")
    text = "I saw you, you look tired"
    Project(path, silent).note_speakers([(text, "Robin")])
    main_character.choose(data, WOMAN)
    Project(path, silent).translate_texts([text], Model(), "en", "it")
    before = Project(path, silent).memory[text]
    speakers.save(speakers.path(data), who={"Robin": speakers.MAIN})
    main_character.choose(data, MAN)
    p = Project(path, silent)
    p.translate_texts([text], Model(), "en", "it")
    check("made for someone who does not listen any more: from scratch (%r, %r)" % (before, p.memory[text]),
          "vista" in before and p.memory[text] == "Ti ho visto, sembri stanco" and not p.to_adapt())


TIRED = "I'm tired, let me sleep now"  # (long enough not to be shared among the games)


def test_other_model(base):
    """The Fast model's translations, and what the user asks to redo with the other one."""
    SENTENCES[TIRED] = SENTENCES["I'm tired"]
    def ready(name):
        path, data = profile_of(base, name)
        Project(path, silent).translate_texts([TIRED], Model(), "en", "it")
        Project(path, silent).note_speakers([(TIRED, "Kim")])
        speakers.save(speakers.path(data), who={"Kim": WOMAN})
        return path
    path = ready("words")
    p = Project(path, silent)
    p.translate_texts([TIRED], Model("7b"), "en", "it")
    check("only the words: the rest is still the Fast model's, and it is still in its list (%r)" % p.memory,
          p.memory[TIRED] == "Io sono stanca" and Project(path, silent).fast_texts() == [TIRED])
    for name, texts, options in (("fast", None, {"for_fast": True}), ("all", None, {}), ("one", [TIRED], {})):
        path = ready(name)
        corrections.retranslate(path, texts, Model("7b"), silent, **options)
        p = Project(path, silent)
        check("asked to redo (%s): really translated by the other model (%r)" % (name, p.memory), p.memory[
            TIRED] == "Sono stanca" and not p.fast_texts() and not p.to_adapt())
    # a term that the saved translation does not use: the whole sentence is made again
    path = ready("term")
    glossary.save(glossary.path(automatic._read_profile(path)), {"sleep": "dormire"}, {})
    corrections.retranslate(path, None, Model("7b"), silent, for_glossary=True)
    p = Project(path, silent)
    check("redone for a term too: by the other model, and noted (%r)" % p.memory, p.memory[TIRED] == "Sono stanca"
          and not p.fast_texts())
    path = ready("glossary")
    corrections.retranslate(path, None, Model("7b"), silent, for_glossary=True)
    check("redone for the choice: only the words", Project(path, silent).memory[TIRED] == "Io sono stanca")


SAID_OF = {  # {sentence: who it says that Anna, Mark and Reese are; None if nobody can be sure}
    WOMAN: ("Where is Anna? She should be here.", "I like Anna. She's funny.", "Anna hurt herself.",
            "When I saw Anna, she was crying.", "Anna opened the door and she screamed.",
            "Anna lives in her own world.", "This is my sister Anna.", "His wife Anna is ill.",
            "Long live Queen Anna!", "Aunt Anna baked a cake.",
            "Anna is a nice girl.", "Anna was the daughter of a smith.", "Tell Anna to behave herself."),
    MAN: ("Where is Mark? He should be here.", "Her brother Mark is late.", "Mark cut himself.",
          "If Mark comes, he will be angry.", "Uncle Mark is rich.", "Mark is the king of this land."),
    None: ("Anna told him that he was wrong.", "Tell Mark she is here.", "Mary's husband said he knew Anna's.",
           "Anna's brother said he was late.", "Anna thinks he is cute.", "Anna says that he lied.",
           "I know what Anna said he did.", "Anna, he is here!", "Hey Anna, he is looking for you.",
           "Thanks, Anna. He will be happy.", "Anna? He is not here.", "Anna! He is behind you!",
           "Anna has his hair.", "Anna loves his smile.", "Anna saw him.", "Anna gave her the key.",
           "My brother saw Anna. He was angry.", "The king called Anna and he laughed.", "Anna met Peter. He smiled.",
           "Peter called Anna when he woke up.", "He said that Anna was there.", "Is Anna your brother?",
           "If Anna were a boy, I would know.", "Anna is not a man.", "I wish Anna was a boy.",
           "Anna is like a brother to me.", "Anna and Mark were late. He was tired.",
           "The Anna sank. She was a good ship.",
           "We sailed on the Anna until she sank.", "I told my brother Anna was ill.", "Mrs. Reese is here.",
           "Anna asked Mark if he was ready.", "For Anna he would do anything.", "She and Anna saw his car.",
           "Anna is my brother's friend.", "Anna is a man-eater.")}
NAMES = {WOMAN: ("Mother", "Old Woman", "Queen Zara", "Anna", "Maid Madelyn", "Nurse Nora", "Captain Anna",
                 "Anna's Mother", "Mrs. Oliver", "Miss Martin", "Mother of John", "Girl 2", "Woman A", "Anne-Marie",
                 "Catwoman", "ANNA", "Elizabeth Thomas", "Anna (thinking)", "Mark's Sister"),
         MAN: ("Father", "Old Man", "King Harold", "Mark", "Butler Ben", "Uncle Zed", "Mr. Brown", "Thomas",
               "Man in Black", "Young Man", "Anna's Brother"),
         None: ("Alex", "Sam", "Robin", "Andrea", "Jean", "Guard", "Doctor", "Professor Oliver", "Captain Martin",
                "???", "Anna & Mark", "Anna and Mary", "Girls", "King's Guard", "Queen Anna's Servant", "Voice of Anna",
                "Human", "Nurse", "Me", "[name]", "Everyone", "Witch Hunter", "Reese", "\\N[1]")}
NAMES_IN = {"ja": {"母": WOMAN, "少女A": WOMAN, "お姉さん": WOMAN, "国王": MAN, "少年１": MAN, "姉妹": None, "兄妹": None,
                   "ゆきちゃん": None, "兵士": None, "魔王": None},
            "zh": {"女王": WOMAN, "哥哥": MAN, "士兵": None},
            "ko": {"엄마": WOMAN, "소년": MAN, "인형": None},
            "es": {"Madre": WOMAN, "Rey Felipe": MAN, "Mujer misteriosa": WOMAN, "Guardia de la reina": None},
            "it": {"Vecchia signora": WOMAN, "Andrea": None, "Simone": None}}


def test_people(base):
    """The women and the men recognized from the game's texts."""
    wrong = []
    for expected, sentences in SAID_OF.items():
        for sentence in sentences:
            found = people.by_texts([sentence], {"": ["Anna", "Mark", "Reese"]})
            kinds = {kind for said in found.values() for kind, _points, _sentence in said}
            wrong += [] if kinds == {expected} - {None} else [(sentence, found)]
    check("%d sentences: of whom they say something (wrong: %r)" % (
        sum(map(len, SAID_OF.values())), wrong), not wrong)
    wrong = [(name, people.by_name(name)) for kind, names in NAMES.items() for name in names
             if people.by_name(name) != kind]
    wrong += [(name, people.by_name(name, code)) for code, names in NAMES_IN.items() for name, kind in names.items()
              if people.by_name(name, code) != kind]
    check("the names that say it, and those that do not (wrong: %r)" % wrong, not wrong)

    def of(texts, *names, origin="en"):
        return people.recognize(texts, {"": list(names)}, origin)
    she = ["Where is Reese? She is late.", "When Reese came, she smiled.", "My sister Reese is ill."]
    check("without a telling name: at least two sentences that agree", of(she[:1], "Reese") == {} and of(
        she, "Reese") == {"Reese": WOMAN} and of(she + ["Reese hurt himself."], "Reese") == {}
        and of(she, "Reese", origin="de") == {})
    check("the texts say the opposite of the name: nobody", of([x.replace("Reese", "Mark") for x in she], "Mark") == {}
          and of(["If Anna comes, he will be angry."], "Anna") == {"Anna": WOMAN})
    lines = {t: ["Reese"] for t in she}
    check("what they say themselves does not count", people.recognize(she, lines, "en") == {})
    coded = [r"Where is \C[2]\N[1]\C[0]? She is late.", "Where is {b}Reese{/b}?{w=.3} She went\nhome.", she[1]]
    check("the codes of the engines are not words", people.recognize(coded, {"": ["Reese"]}, "en", {1: "Reese"}) == {
        "Reese": WOMAN})
    check("a name that is also a word of the game: nothing", of(she + ["a reese for you"], "Reese") == {})

    # in a game
    SENTENCES.update(SAID)
    path, data = profile_of(base, "people")
    said = [("I'm tired", "Mother"), ("I saw you, you look tired", "Tom"), ("I am ready", "Reese")]
    texts, file = [t for t, _ in said], speakers.path(data)

    def translate(free=True):
        log, t = [], Translator()
        t.free = free
        p = Project(path, log.append)
        p.note_speakers(said, texts=texts + she)
        p.translate_texts(texts, t, "en", "it")
        return dict(t.asked), Project(path, silent).memory, "\n".join(log)
    Project(path, silent).translate_texts(texts, Translator(), "en", "it")
    p = Project(path, silent)
    p.memory["I am ready"] = "Eccomi, sono pronto"  # fixed by hand
    p._save_memory()
    asked = translate(free=False)[0]
    check("already translated, and a service with charges: nothing is asked again, nor proposed (%r)" % asked,
          not asked and Project(path, silent).character_texts() == [])
    asked, memory, log = translate()
    check("already translated: only the sentences of the women found are redone (%r)" % asked, asked == {
        "I'm tired": (None, WOMAN)} and memory["I'm tired"] == "Sono stanca" and memory["I am ready"] ==
        "Eccomi, sono pronto")
    check("the log says who they are (%s)" % log, "women Mother, Reese; men Tom." in log)
    check("the user's choices are kept apart (%r)" % speakers.read(file)[0], speakers.read(file)[0] == {}
          and speakers.recognized(file) == {"Mother": WOMAN, "Tom": MAN, "Reese": WOMAN})
    check("the time after: nothing to redo", not translate()[0])
    speakers.save(file, who={"Mother": speakers.UNKNOWN, "Tom": WOMAN})
    proposed = Project(path, silent).character_texts()
    asked, memory, log = translate(free=False)
    check("the user's choice wins, also 'not specified' (%r)" % asked, asked == {
        "I saw you, you look tired": (None, WOMAN)} and memory["I'm tired"] == "Sono stanco"
        and sorted(proposed) == ["I saw you, you look tired", "I'm tired"]
        and speakers.read(file)[0] == {"Mother": speakers.UNKNOWN, "Tom": WOMAN} and "women Reese; men -." in log)
    check("...and the time after: nothing to redo", not translate()[0])

    # the main character was already chosen: a service with charges does not redo it for who was recognized later
    path, data = profile_of(base, "people-main")
    main_character.choose(data, WOMAN)
    Project(path, silent).translate_texts(texts, Translator(), "en", "it")
    file = speakers.path(data)
    asked = translate(free=False)[0]
    check("with the main character chosen before: a service with charges asks nothing (%r)" % asked,
          not asked and Project(path, silent).character_texts() == [])
    check("...the local translator does", "I'm tired" in translate()[0] and not translate()[0])


def test_series(base):
    """Sentences that differ only by a number, said by different people: each one with its own words."""
    ages = ["I was born %d years ago" % n for n in (200, 30, 45, 60)]
    for n, t in zip((200, 30, 45, 60), ages):
        SENTENCES[t] = tuple("Sono nat%s %d anni fa" % (x, n) for x in "oao")
    wrong = []
    for i, who in enumerate((("Kim", "Lee", "Lee", "Kim"), ("Lee", "Kim", "Lee", "Lee"), ("Lee", "Kim", "Kim", "Kim"))):
        path, data = profile_of(base, "series%d" % i)
        speakers.save(speakers.path(data), who={"Kim": WOMAN})
        for turn in range(2):
            p, t = Project(path, silent), Translator()
            p.note_speakers(list(zip(ages, who)))
            p.translate_texts(ages, t, "en", "it")
            wrong += [(name, p.memory[x]) for x, name in zip(ages, who) if ("nata" in p.memory[x]) != (name == "Kim")]
            wrong += t.asked if turn else []
    check("a numbered series said by different people (wrong: %r)" % wrong, not wrong)


def test_stop(base):
    """Stopped halfway: the first part of the game is ready, also for the characters asked apart."""
    lines = [("I am in the room with %s." % ("x" * (n + 1)), ("", "Mother", "Tom")[n % 3]) for n in range(900)]
    SENTENCES.update({t: ("a", "b", "c") for t, _ in lines})
    path, _ = profile_of(base, "stop")
    p, t = Project(path, silent), Translator()
    p.note_speakers(lines, texts=[x for x, _ in lines])
    real, asked = t.translate_lines, []

    def translate_lines(texts, *args, **kw):
        if len(asked) >= 400:
            raise interruption.Interrupted("stop")
        asked.extend(texts)
        return real(texts, *args, **kw)
    t.translate_lines = translate_lines
    try:
        p.translate_texts([x for x, _ in lines], t, "en", "it")
    except interruption.Interrupted:
        pass
    ready = [x in p.memory for x, _ in lines]
    check("Stop: the first part of the game is ready for everyone (%d of %d, the first one missing is the %dth)" % (
        sum(ready), len(ready), ready.index(False)), 300 <= ready.index(False) and sum(ready) < 600)


# {text: (who says it, the usual translation, the one asked with "you" = "tu")}
FAMILIAR = {
    "Did you see my brother today?": ("Kim", "Avez-vous vu mon frère ?", "Tu as vu mon frère ?"),
    "Wait for me here, please!": ("Kim", "Attendez-moi ici !", "Attends-moi ici !"),
    "You are late.\nWe ate without you.": ("Kim", "Tu es en retard.|Nous avons dîné sans vous.",
                                           "?|Nous avons dîné sans toi."),
    "You forgot {coins} coins on the table": ("Kim", "Vous avez oublié [[0]] pièces", "Tu as oublié des pièces"),
    "Do you remember the old castle?": ("Kim", "Vous vous souvenez du château ?", "Vous souvenez-vous du château ?"),
    "I like you, I really do like you": ("Kim", "Je t'aime bien", "?"),
    "Are you two ready to go now?": ("Kim", "Êtes-vous prêts ?", "?"),
    "Do you need anything else, sir?": ("Kim", "Avez-vous besoin d'autre chose ?", "?"),
    "Have you read all of these books?": ("Kim", "Avez-vous lu tous ces livres ?", "?"),
    "Good evening, my lady, come in": ("Butler", "Bonsoir, entrez", "?"),
    "The dinner is ready, sir, as always": ("Butler", "Le dîner est prêt", "?"),
    "Did you sleep well in this room?": ("Butler", "Avez-vous bien dormi ?", "?"),
    "You can open this door with a key": (None, "Vous pouvez ouvrir cette porte", "?"),
}
MINE = "Have you read all of these books?"  # fixed by hand


class Friend(FakeServer):
    """The local translator's server: with "you" among the terms, the other translation."""

    def __init__(self):
        super().__init__(None)
        self.lines = {}
        for text, (_, usual, friend) in FAMILIAR.items():
            for line, *both in zip(text.split("\n"), usual.split("|"), friend.split("|")):
                self.lines[protect(line)[0]] = both

    def call(self, path, data=None, timeout=180):
        self.again = "you translates to tu" in ((data or {}).get("prompt") or "")
        self.translate = lambda text, _options: self.lines[text][self.again]
        return super().call(path, data, timeout)


def test_familiar(base):
    """The characters who say "tu" and not "vous"."""
    yes = [("fr", "Vous êtes là"), ("fr", "Attendez !"), ("fr", "C'est le vôtre"), ("ru", "Это ваша вина"),
           ("ru", "Подождите!"), ("tr", "Siz kimsiniz?"), ("tr", "Eviniz güzel"), ("tr", "Görmediyseniz")]
    no = [("fr", "Tu as assez mangé chez toi"), ("fr", "J'ai un rendez-vous"), ("fr", "Allez, viens !"),
          ("ru", "Ты в кабинете, под защитой"), ("ru", "Ты был в защите"), ("tr", "Deniz yalnız sen"),
          ("it", "Voi siete qui"), ("de", "Haben Sie Zeit?")]
    wrong = [x for x in yes if not familiar.formal(x[1], x[0])] + [x for x in no if familiar.formal(x[1], x[0])]
    check("what says 'vous' (wrong: %r)" % wrong, not wrong and not familiar.formal("Salut Gomez", "fr", "Hi, Gomez"))
    french = ["Je te dis que tu es là", "Tu y es, mais on y va", "Nous avons dîné sans toi, tu as vu"]
    check("a sentence with 'tu' is in French", not any(language.obvious_language(t, "fr") for t in french)
          and language.obvious_language("No puedes ir por ese lugar, pero más tarde sí", "fr") == "es")
    stay = ["You two are late", "All of you, run!", "Hello, everyone!", "{i}Ladies{/i}, this way", "Your Majesty?",
            "How may I help you?", "I saw it, Captain.", "Thank you, sir", "Listen, Lord Ares, you are wrong"]
    go = ["Everyone knows you", "You saw the captain?", "Lord Ares is mad at you", "You are all right", "Help yourself"]
    wrong = [t for t in stay if not familiar._stays(t)] + [t for t in go if familiar._stays(t)]
    check("who speaks to more than one, or politely (wrong: %r)" % wrong, not wrong)

    def game(name, dest="fr"):
        path, data = profile_of(base, name)
        data["target_language"] = dest
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path, data

    def translate(path, translator=None, old=False):
        """(what was asked, the log, the translations) of an "Analyze and translate". old: as before 0.20.0."""
        server, log, real = Friend(), [], familiar.settle
        p = Project(path, log.append)
        p.note_speakers([(t, who) for t, (who, _, _) in FAMILIAR.items() if who])
        familiar.settle = (lambda *_: False) if old else real
        try:
            p.translate_texts(list(FAMILIAR), translator or backend.Local("1.8b", log=silent, server=server), "en",
                              p.profile["target_language"])
        finally:
            familiar.settle = real
        return [t for t, _ in server.requests], "\n".join(log), Project(path, silent).memory
    path, _ = game("friends")
    asked, log, memory = translate(path)
    lines = sum(t.count("\n") + 1 for t in FAMILIAR)
    again = asked[lines:]
    check("only the sentences of who speaks, one request each (%r)" % again, again == [
        "Did you see my brother today?", "Wait for me here, please!", "We ate without you.",
        "You forgot [[0]] coins on the table", "Do you remember the old castle?", MINE])
    now = {t: memory[t] for t in list(FAMILIAR)[:5]}
    check("the new translation, if it says 'tu' and is good (%r)" % now, list(now.values()) == [
        "Tu as vu mon frère ?", "Attends-moi ici !", "Tu es en retard.\nNous avons dîné sans toi.",
        "Vous avez oublié {coins} pièces", "Vous vous souvenez du château ?"])
    check("said in the log", '6 phrases of the characters say "vous" instead of "tu"' in log
          and '3 phrases now say "tu"' in log)
    asked, _, after = translate(path)
    check("the time after: nothing is asked and nothing changes (%r)" % asked, not asked and after == memory)
    shared = project.shared_path("en", "fr")
    check("not for the other games", not os.path.exists(shared) or "tu" not in str(shared_file.read_json(shared)))

    path, data = game("before")
    first = translate(path, old=True)[2]
    Project(path, silent).fix({MINE: "Avez-vous lu ces livres ?"})
    p = Project(path, silent)
    p._forget_fast(["Wait for me here, please!"])  # (made by another translator)
    asked, _, memory = translate(path)
    check("a game already translated: once, only the Fast model's sentences and never a correction (%r)" % asked,
          asked == ["Did you see my brother today?", "We ate without you.", "You forgot [[0]] coins on the table",
                    "Do you remember the old castle?"] and first[MINE] != memory[MINE] == "Avez-vous lu ces livres ?"
          and not translate(path)[0] and memory == translate(path)[2])
    text = "Did you see my brother today?"
    Project(path, silent).put_back({text: {"value": first[text], "machine": True, "model": "1.8b"}})
    asked, _, memory = translate(path)
    check("put back by the user: it stays (%r)" % asked, not asked and memory[text] == first[text])

    class Service(Translator):
        name, free = "openai", False

        def translate_lines(self, lines, origin, dest_lang, contexts=None):
            self.asked += lines
            return ["Vous êtes là, mon ami !"] * len(lines)
    path, _ = game("service")
    service = Service()
    translate(path, service)
    check("an AI service: nothing is asked again", "Are you two ready to go now?" in service.asked
          and len(service.asked) == len(set(service.asked)))
    path, data = game("glossary")
    glossary.save(glossary.path(data), {"You": "Vous"}, {})
    asked, log, _ = translate(path)
    check("with 'you' in the user's glossary nothing is asked again", asked and "of the characters" not in log)

    path, data = game("turkish", "tr")
    p = Project(path, silent)
    p.note_speakers([("I saw Anna, she is tired", "Kim"), ("I am late", "Anna")])
    p._prepare_names()
    check("Turkish: who speaks is known, nobody is a woman or a man", p._lines_of == {
        "I saw Anna, she is tired": ["Kim"], "I am late": ["Anna"]} and not p._someone_known()
        and not speakers.recognized(speakers.path(data)))

    def answered(name, table):
        """The requests of two "Analyze and translate" and the translations. table: {line: (usual, as a friend)}."""
        path, server, found = game(name)[0], FakeServer(None), []

        def call(path_, data_=None, timeout=180, real=server.call):
            friend = "you translates to tu" in ((data_ or {}).get("prompt") or "")
            server.translate = lambda text, _o: table[text][friend]
            return real(path_, data_, timeout)
        server.call = call
        text = "\n".join(table) if name == "lines" else list(table)[-1]
        for _ in range(2):
            p = Project(path, silent)
            p.note_speakers([(text, "Kim")])
            server.requests.clear()
            p.translate_texts([text] if name == "lines" else list(table), backend.Local(
                "1.8b", log=silent, server=server), "en", "fr")
            found.append(len(server.requests))
        return found, Project(path, silent).memory[text]
    found = answered("lines", {"You are late again.": ("Vous êtes en retard.", "Tu es en retard."),
                               "You never listen.": ("Vous n'écoutez jamais.", "Vous n'écoutez jamais.")})
    check("a message of two lines does not say 'tu' in one and 'vous' in the other (%r)" % (found,),
          found == ([4, 0], "Vous êtes en retard.\nVous n'écoutez jamais."))
    found = answered("asked", {"Dark Knight": ("Chevalier noir",) * 2, "Did you see the Dark Knight?": (
        "Avez-vous vu le Cavalier sombre ?", "Tu as vu le Cavalier sombre ?")})
    check("the names asked in vain before are not asked again the time after (%r)" % (found,),
          found[0][1] == 0 and found[1] == "Tu as vu le Cavalier sombre ?")

    # "Stop" in the middle: what was changed stays, the rest is asked the time after
    lines = ["Did you see the %s%s here?" % (a, b) for a in ("old", "red", "big", "wet", "raw", "new", "odd", "shy",
                                                             "sad", "hot") for b in (
        "ring", "door", "lamp", "boat", "tree", "rope", "book", "coin", "fish", "wolf")]
    path, server, friend = game("stopped")[0], FakeServer(None), []

    def stopping(path_, data_=None, timeout=180, real=server.call):
        again = "you translates to tu" in ((data_ or {}).get("prompt") or "")
        friend.extend([1] * again)
        if again and len(friend) == 50:
            interruption.request_stop()
        server.translate = lambda text, _o: ("Tu as vu le %s ?" if again else "Avez-vous vu le %s ?") % text.split()[4]
        return real(path_, data_, timeout)
    server.call, now = stopping, []
    for _ in range(3):
        p = Project(path, silent)
        p.note_speakers([(t, "Kim") for t in lines])
        server.requests.clear()
        try:
            p.translate_texts(lines, backend.Local("1.8b", log=silent, server=server), "en", "fr")
        except interruption.Interrupted:
            now.append("stopped")
        interruption.reset()
        memory = Project(path, silent).memory
        now.append((len(server.requests), sum(memory.get(t, "").startswith("Tu ") for t in lines), len(memory)))
    check("Stop in the middle: the rest the time after, then nothing (%r)" % now, now[0] == "stopped" and 0 < now[1][1]
          < 100 and now[1][2] == 100 and now[2][0] <= 100 - now[1][1] + 4 and now[2][1:] == (100, 100)
          and now[3] == (0, 100, 100))

    answers = {(False, ""): "Êtes-vous fatigué ? Je suis fatigué", (True, ""): "Tu es fatigué ? Je suis fatigué",
               (True, "woman"): "Tu es fatigué ? Je suis fatiguée", (True, "man"): "Tu es fatigué ? Je suis fatigué"}
    server = FakeServer(None)

    def call(path_, data_=None, timeout=180, real=server.call):
        prompt = (data_ or {}).get("prompt") or ""
        who = "woman" if "[a woman" in prompt else "man" if "[a man" in prompt else ""
        server.translate = lambda _t, _o: answers["you translates to tu" in prompt, who]
        return real(path_, data_, timeout)
    server.call = call
    done = backend.Local("1.8b", log=silent, server=server).translate_lines(
        ["Are you tired? I'm tired"], "en", "fr", contexts=[{
            "plain": "Êtes-vous fatigué ? Je suis fatiguée", "you": familiar.terms("fr"), "speaker": WOMAN}])
    check("said by a woman: the words for her stay (%r)" % done, done == ["Tu es fatigué ? Je suis fatiguée"])


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    project.PROJECT_FOLDER = project.DATA_ROOT = os.path.join(base, "patchsmith")  # never the user's data
    os.makedirs(os.path.join(project.PROJECT_FOLDER, "memory"))
    test_words()
    test_who_speaks()
    test_local()
    test_game(base)
    test_speakers(base)
    test_same_sentence(base)
    test_other_model(base)
    test_people(base)
    test_series(base)
    test_stop(base)
    test_familiar(base)
    passed = sum(e for _, e in OUTCOMES)
    print("\nRESULT: %d/%d checks passed" % (passed, len(OUTCOMES)))
    return 0 if passed == len(OUTCOMES) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
