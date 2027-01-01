"""Vulgar words made up by the translator (vulgar.py).

Usage: python -I test/test_vulgar.py <test_folder_that_does_not_exist>
- found in the languages of the list, as whole words; not the harmless words that look like them;
- an original with a reason for them (an insult, a curse, dung; in any language) is left alone;
- the local translator asks again and, if the word is always there, the text stays in the original;
- a saved translation is redone, one fixed by hand stays; the memory of all the games does not pass it on;
- "Fix translations" says what is wrong, and while playing the line stays in the original.
No network, no Ollama, no real game.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_local import local, profile_of  # noqa: E402
from patchsmith import auto as automatic, backend, corrections, project, vulgar, xunity_service  # noqa: E402
from patchsmith.project import Project  # noqa: E402

OUTCOMES = []
DUCK, RUDE, KIND = "I'm a lucky duck today", "Sono una troietta fortunata oggi", "Oggi sono proprio fortunata"


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_message):
    pass


def test_words():
    plain = "A nice day at the harbor"
    rude = {"it": "Che cazzo di giornata", "es": "Un día de mierda", "fr": "Une journée de merde",
            "de": "Ein Scheißtag am Hafen", "pt": "Um dia do caralho", "pt-BR": "Um dia de merda",
            "ru": "Хуёвый день в гавани", "pl": "Kurwa, ładny dzień", "en": "A fucking nice day"}
    found = {c: vulgar.invented(plain, v, c) for c, v in rude.items()}
    check("found in %d languages (%s)" % (len(rude), found), all(found.values()))
    check("... also in capitals, and next to the signs", vulgar.invented(plain, "«MERDA!»", "it") == "MERDA"
          and vulgar.invented(plain, "\\C[2]Stronzo\\C[0]", "it") == "Stronzo")
    fine = {"it": "Il cazzotto, la cazzuola, lo scopino, le fiche, il merlo, gli zoccoli, Montenegro, le culottes, "
                  "gli ha inculcato la disciplina, spaghetti alla puttanesca, stronzio",
            "es": "La zorra, el computador, la disputa, un follaje, la polla, el pinche, la verga",
            "fr": "Il conte, le concombre, la bitte, le putois, un cul-de-sac, réputé, la connexion, "
                  "un pique-nique au parc, le branle-bas de combat, un pont branlant, chili con carne",
            "de": "Der Schwanz, das Geschick, der Marschall, der Zwick, die Nuten, die Hürden",
            "pt": "O computador, a disputa, o veado, o cacete, o pau, os putos, a reputação, "
                  "a boceta de Pandora",
            "ru": "Художник, хлеб, похудеть, небо, хуже, требовать, сук дерева, оскорблять, употреблять, учеба",
            "pl": "Pedały roweru, chustka, szukać, sukces, jedzenie, cipher, kurtka",
            "en": "Dick Whittington, a cockpit, a classic, the peacock, Scunthorpe, Sussex, shitake"}
    wrong = {c: vulgar.invented(plain, v, c) for c, v in fine.items() if vulgar.invented(plain, v, c)}
    check("not the harmless words that look like them (%s)" % wrong, not wrong)
    check("a language that is not in the list: nothing", vulgar.invented(plain, "merda", "ja") == "")
    reasons = ["You damn fool", "What the hell?", "Cow dung", "Get lost, jerk!", "The brothel is closed",
               "The Trojan Horse", "BULLSHIT!", "He is a pr**k, a f*** idiot", "この野郎", "くそっ!", "他妈的", "젠장!",
               "Черт возьми", "Verdammt!",
               "WTF?!", "What the f***?!", "F***", "You little sh*t", "B!tch!", "@#$%!", "Goddamnit", "Crappy weather",
               "Sodding weather", "That motherf***er", "Blow job", "You a-hole", "売春婦", "くたばれ",
               "Ублюдок!", "¡Carajo!", "Mistkerl!", "Quel con !", "Saloperie !",
               "¡Mierda!", "Putain !", "C'est des conneries", "Cazzo!", "Vittu!", "Kurva!", "Siktir!"]
    wrong = [o for o in reasons if vulgar.invented(o, "Che cazzo, puttana troia!", "it")]
    check("an original with its reason (%d, in many languages) is left alone (%s)" % (len(reasons), wrong), not wrong)
    innocent = ["Press the button", "A glass of water", "The class is over", "Mister Brown", "The future is bright",
                "Hello!", "A poor farmer", "Dangerous road", "The shell", "Passing by", "My mistake", "A good rate",
                "Curved blade", "Grass", "Ven con nosotros a la ciudad", "A chave fica na mesa", "*sigh*", "2*3 = 6",
                "ようやくそこに着いた", "そればかり", "忘れてしまった", "サーカス", "バケツ", "操作方法", "犯人", "滚动", "被逼无奈",
                "Страх и загадка", "Чертёж", "Онлайн", "Отвар", "A job for you",
                "おはようございます", "今天天气很好", "좋은 아침입니다", "Доброе утро", "Guten Morgen"]
    wrong = [o for o in innocent if not vulgar.invented(o, "Che cazzo!", "it")]
    check("ordinary words are not a reason (%s)" % wrong, not wrong)
    troy = ["The Trojan Horse", "The fall of Ilium", "Das Trojanische Pferd", "La guerra de Troya", "Троянский конь",
            "トロイの木馬", "特洛伊木马"]
    wrong = [o for o in troy if vulgar.invented(o, "La guerra di Troia", "it")]
    check("the city of Troy, in many languages (%s)" % wrong, not wrong)
    vulgar.allow(["Coglione"])
    allowed = vulgar.invented("The clowns are here", "I coglioni sono qui", "it")
    vulgar.allow([])
    check("a word of the user's glossary is not made up", allowed == ""
          and vulgar.invented("The clowns are here", "I coglioni sono qui", "it") == "coglioni")
    check("a name that is the same in the original",
          vulgar.invented("Welcome to Rio Negro", "Benvenuti a Rio Negro", "it") == ""
          and vulgar.invented("The black river", "Il fiume negro", "it") == "negro")


def memory_files(name):
    memory = project.memory_path({"name": name, "target_language": "it"})
    return memory, memory[:-len(".json")] + ".automatiche.json"


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def test_translator(base):
    asked = []

    def second_time(text, options):
        asked.append(options["seed"])
        return RUDE if len(asked) < 3 else KIND
    p = Project(profile_of(base, "again"), silent)
    left = p.translate_texts([DUCK], local(second_time)[0], "en", "it")
    check("the local translator: asked again until the word is gone (%d requests)" % len(asked),
          left == 0 and p.memory[DUCK] == KIND and len(asked) == 3)
    p = Project(profile_of(base, "always"), silent)
    left = p.translate_texts([DUCK], local(lambda t, o: RUDE)[0], "en", "it")
    check("always there: the original stays, with the reason (%s)" % p.problems().get(DUCK), left == 1
          and DUCK not in p.memory and "vulgar word" in p.problems()[DUCK]["reason"])
    p = Project(profile_of(base, "insult"), silent)
    left = p.translate_texts(["He is a bastard"], local(lambda t, o: "È uno stronzo")[0], "en", "it")
    check("a rude character stays rude", left == 0 and p.memory["He is a bastard"] == "È uno stronzo")

    # saved by an earlier version: by the translator, and by the user
    for name, machine in (("saved", RUDE), ("by-hand", "Sono fortunata")):
        memory, auto = memory_files(name)
        save(memory, {DUCK: RUDE})
        save(auto, {DUCK: machine})
    redone, by_hand = (Project(profile_of(base, name), silent) for name in ("saved", "by-hand"))
    items = corrections.load(os.path.join(base, "saved.json"))
    row = next(x for x in items.entries if x.text == DUCK)
    check("\"Fix translations\" says it (%s)" % row.problems, "vulgar word" in row.problems.get("suspicious", ""))
    b, server = local(lambda t, o: KIND)
    redone.translate_texts([DUCK], b, "en", "it")
    by_hand.translate_texts([DUCK], b, "en", "it")
    check("a saved translation is redone, one fixed by hand stays", redone.memory[DUCK] == KIND
          and by_hand.memory[DUCK] == RUDE and len(server.requests) == 1)
    memory, auto = memory_files("stubborn")
    save(memory, {DUCK: RUDE})
    save(auto, {DUCK: RUDE})
    p = Project(profile_of(base, "stubborn"), silent)
    p.translate_texts([DUCK], local(lambda t, o: RUDE)[0], "en", "it")
    check("if it cannot be redone it is among the lines to look at", p.problems()[DUCK]["where"] == "memory")

    # the memory of all the games: what an earlier version put there
    save(project.shared_path("en", "it"), {"Duck": "Troia", "Goose": "Cazzona"})
    save(project.shared_origin_path("en", "it"), {"Duck": {"game": "x", "backend": "local", "version": "0.13.0"},
                                                  "Goose": {"game": "x", "by_hand": True}})
    p = Project(profile_of(base, "other"), silent)
    p.translate_texts(["Duck", "Goose"], local(lambda t, o: {"Duck": "Anatra"}.get(t, "Oca"))[0], "en", "it")
    with open(project.shared_path("en", "it"), encoding="utf-8") as f:
        shared = json.load(f)
    check("the memory of all the games does not pass it on, and gets the new one; the user's choice does (%s)"
          % p.memory, p.memory == {"Duck": "Anatra", "Goose": "Cazzona"} and shared["Duck"] == "Anatra")


def test_while_playing():
    check("while playing: the line stays in the original", xunity_service.other_language(DUCK, RUDE, "en", "it")
          and not xunity_service.other_language(DUCK, KIND, "en", "it")
          and not xunity_service.other_language("You bastard!", "Stronzo!", "en", "it"))
    check("the checks of the other translators too", backend.translation_problems(DUCK, RUDE, "it") == ["vulgar word"])


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.PROJECT_FOLDER = project.DATA_ROOT = os.path.join(base, "patchsmith")  # never the user's data
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    test_words()
    test_translator(base)
    test_while_playing()
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
