"""Test of the choice "the main character is a woman / a man" (main_character.py, and its use by the translators).

Usage: python -I test/test_main_character.py <empty_temp_folder>
- which texts are said to someone, in the languages of the games;
- the words that change for who is spoken to, put in the normal translation, which for the rest stays as it was;
- the local translator: the sentence asked again in the two ways, with the glossary; in doubt the normal translation;
- in a game: only the sentences said to someone, with the translators that accept instructions; when the choice changes
  only their machine translations are redone, once; those fixed by hand never; without a choice nothing changes;
- these translations stay out of the memory shared by the games; the choice follows the game copied elsewhere.
No network, no Ollama, no real game.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_local import FakeServer  # noqa: E402
from patchsmith import (auto as automatic, backend, corrections, glossary, main_character, project,  # noqa: E402
                        shared_file)
from patchsmith.main_character import MAN, WOMAN, addressed, swap  # noqa: E402
from patchsmith.project import Project  # noqa: E402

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
    "Options": ("Opzioni", "Opzioni", "Opzioni"),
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
            self.asked.append((line, who))
            output.append(SENTENCES[line][{None: 0, WOMAN: 1, MAN: 2}[who]])
        return output


def test_words():
    said = {"en": ("You look tired", "Welcome back!", "Be careful!", "Please, stay calm.", "Don't be scared",
                   "You're here"),
            "es": ("¿Estás cansado?", "Bienvenido"), "fr": ("Tu es prêt ?", "Je t'attendais"), "de": ("Bist du müde?",),
            "ru": ("Ты готов?",), "ja": ("お前は疲れている",), "zh-CN": ("你累了",), "ko": ("너는 피곤해 보여",)}
    others = {"en": ("The king is tired", "I'll be back", "youth", "Your backpack is full", "Options"),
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
        # other words too: the whole sentence, never "la tasto giusta"
        ("Hai il tasto giusto.", "Hai la chiave giusta.", "Hai il tasto giusto.", "Hai la chiave giusta."),
        ("Il tasto è giusto.", "La chiave è giusta.", "Il tasto è giusto.", "La chiave è giusta."),
        ("Zostałeś zaproszony?", "Byłaś zaproszona?", "Zostałeś zaproszony?", "Byłaś zaproszona?"),
        ("T'as l'air inquiet.", "T\u2019as l\u2019air inquiète.", "T'as l'air inquiet.", "T'as l'air inquiète."),
    ]
    wrong = [(p, swap(p, w, m, WOMAN)) for p, w, m, expected in cases if swap(p, w, m, WOMAN) != expected]
    check("the words for a woman in the normal translation, the rest as it was (wrong: %s)" % wrong, not wrong)
    check("and those for a man", swap("Sembri stanca, ragazza.", "Sembri stanco, ragazzo.", "Sembri stanca, ragazza.",
                                      MAN) == "Sembri stanco, ragazzo.")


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
    other = [("addressing a woman", "Oggi mi sembri stanca"), ("addressing a man", "Adesso mi sembri stanco"),
             ("", "Sembri stanco")]
    check("said with other words: whole, unless it is longer than its space",
          ask(other, {"listener": WOMAN})[0] == "Oggi mi sembri stanca"
          and ask(other, {"listener": WOMAN, "width": 20})[0] == "Sembri stanco"
          and ask(answers, {"listener": WOMAN, "width": 10})[0] == "Sembri stanca")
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
    check("the memory of all the games keeps the normal one (%r)" % shared, shared.get("Options") == "Opzioni"
          and shared.get("Welcome back!") != "Bentornata!")
    other, other_data = profile_of(base, "other")
    main_character.choose(other_data, WOMAN)
    asked = Translator()
    check("and is not used for a text said to a woman", translate(asked, other).memory["Welcome back!"] ==
          "Bentornata!" and ("Options", None) not in asked.asked)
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
    with open(main_character.path(data), "w", encoding="utf-8") as f:
        f.write("{damaged")
    check("damaged file: as without a choice", main_character.chosen(data) is None
          and Project(path, silent).to_adapt() == [])


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    project.PROJECT_FOLDER = project.DATA_ROOT = os.path.join(base, "patchsmith")  # never the user's data
    os.makedirs(os.path.join(project.PROJECT_FOLDER, "memory"))
    test_words()
    test_local()
    test_game(base)
    passed = sum(e for _, e in OUTCOMES)
    print("\nRESULT: %d/%d checks passed" % (passed, len(OUTCOMES)))
    return 0 if passed == len(OUTCOMES) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
