"""Test of the search for the terms translated in different ways (terms.py, the "To check" tab of the glossary).

Usage: python -I test/test_terms.py <empty_temp_folder>
- a term with two translations is found, with the texts of each one; one always translated the same way is not, nor one
  with a single exception;
- plurals and endings are the same word; verbs, articles and the names of Unity's materials are not terms;
- a name with a capital letter left in the original only at times; names of more words, with the whole translation;
- the terms already in the glossary are left out; copies of an object with a number are one text;
- other languages: French and German originals, Russian translations; none for the languages without spaces;
- damaged or empty memories, and the time it takes with many texts.
No network, no translator, no real game.
"""
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from patchsmith import terms  # noqa: E402

OUTCOMES = []


def check(name, condition):
    name = ascii(name)[1:-1] if not name.isascii() else name
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


# {original: translation} with {0} in place of the term
FRAMES = {
    "You found the {0}.": "Hai trovato {0}.",
    "The {0} is broken": "{0} non funziona",
    "Sell this {0} at the market": "Vendi {0} al mercato",
    "Every {0} has a price": "Ogni {0} ha un prezzo",
    "Give the {0} to the old king": "Consegna {0} al vecchio re",
    "Look for another {0} in the cave": "Cerca un'altra {0} nella grotta",
    "The merchant wants a {0}": "Il mercante vuole {0}",
    "No {0} in your bag": "Nessuna {0} nella borsa",
    "A {0} can save your life": "{0} ti salva la vita",
    "This {0} belongs to the queen": "{0} appartiene alla regina",
}


def sentences(term, words):
    """The ten sentences with a term, translated with each of the words in turn."""
    return {a.format(term): b.format(words[i % len(words)]) for i, (a, b) in enumerate(FRAMES.items())}


def by_name(found):
    return {t.name: t for t in found}


def main(base):
    memory = {}
    memory.update(sentences("relic", ["reliquia", "artefatto"]))
    memory.update(sentences("sword", ["spada"]))
    memory.update(sentences("shield", ["scudo"] * 9 + ["egida"]))
    memory.update(sentences("potion", ["pozione", "pozioni"]))
    memory.update({"Two relics": "Due reliquie", "Swords": "Spade", "You must rest now": "Ora devi riposare",
                   "You can rest here": "Qui puoi dormire", "They rest at night": "Di notte riposano",
                   "I will rest later": "Dormo dopo", "To rest, press X": "Per dormire premi X"})
    found = by_name(terms.find(memory, "en", "it"))
    relic = found.get("relic")
    check("a term with two translations (%s)" % sorted(found), relic is not None)
    used = {w: len(texts) for w, texts in relic.used} if relic else {}
    check("the words used and how many times, plural included (%r)" % used, used == {"reliquia": 6, "artefatto": 5}
          and len(relic.texts) == 11 and "Two relics" in dict(relic.used)["reliquia"])
    check("always the same translation: not listed", "sword" not in found)
    check("one exception only: not listed", "shield" not in found)
    check("singular and plural are one word", "potion" not in found)
    check("a verb is not a term", "rest" not in found)
    check("already in the glossary: left out, also written in another way",
          "relic" not in by_name(terms.find(memory, "en", "it", known=["Relics"])))

    # --- names: capital letters, more words
    names = dict(memory)
    for i, (a, b) in enumerate(FRAMES.items()):
        names[a.replace("{0}", "Frenzy")] = b.format("Frenzy" if i % 2 else "Frenesia")
        names[a.replace("{0}", "Tornado Valley")] = b.format("Tornado Valley" if i % 2 else "Valle del Tornado")
    found = by_name(terms.find(names, "en", "it"))
    check("a name left in the original only at times (%s)" % sorted(found), "Frenzy" in found
          and {w for w, _ in found["Frenzy"].used} == {"Frenzy", "Frenesia"})
    valley = found.get("Tornado Valley")
    check("a name of more words, with the whole translation (%r)" % (valley and [w for w, _ in valley.used]),
          valley is not None and {w for w, _ in valley.used} == {"Tornado Valley", "Valle del Tornado"})
    check("its single words are not listed too", "Tornado" not in found and "Valley" not in found)

    # --- not for the player
    objects = dict(memory)
    objects.update({"Stone Rubble %d" % i: "%s %d" % ("Macerie" if i % 2 else "Detriti", i) for i in range(30)})
    objects.update(sentences("shader", ["ombra", "tonalizzatore"]))
    found = by_name(terms.find(objects, "en", "it"))
    check("numbered copies of an object and names of materials: left out (%s)" % sorted(found),
          set(found) == {"relic"})

    # --- other languages
    french = {}
    for i, (a, b) in enumerate((
            ("Tu as trouvé la Relique", "You found the %s"), ("Donne la Relique au marchand", "Give the merchant the %s"),
            ("Voici la Relique du vieux roi", "Here is the old king's %s"), ("La porte cache la Relique",
                                                                             "The door hides the %s"),
            ("Il faut vendre la Relique", "You must sell the %s"), ("Où est la Relique perdue ?",
                                                                    "Where is the lost %s?"))):
        french[a] = b % ("relic" if i % 2 else "artifact")
    french.update({"Tu as trouvé la clé": "You found the key",
                   "Donne la clé au marchand": "Give the merchant the key",
                   "La porte cache la clé": "The door hides the key",
                   "Il faut vendre la clé": "You must sell the key"})
    found = by_name(terms.find(french, "fr", "en"))
    check("from French (%s)" % sorted(found), "Relique" in found)
    russian = {a: b % w for (a, b), w in zip((
        ("You found the relic", "Вы нашли %s"), ("Sell the relic", "Продайте %s"), ("Take the relic", "Возьмите %s"),
        ("Hide the relic", "Спрячьте %s"), ("Where is the relic", "Где %s"), ("This relic is old", "Это старая %s")),
        ("реликвию", "артефакт", "реликвию", "артефакт", "реликвия", "реликвия"))}
    russian.update({"You found the key": "Вы нашли ключ", "Sell the key": "Продайте ключ",
                    "Take the key": "Возьмите ключ", "Hide the key": "Спрячьте ключ"})
    found = by_name(terms.find(russian, "en", "ru"))
    check("into Russian: the cases are one word (%r)" % (found.get("relic") and [w for w, _ in found["relic"].used]),
          "relic" in found and len(found["relic"].used) == 2)
    check("languages without spaces: nothing", not terms.find({k: "遺物を見つけた" for k in memory}, "en", "ja")
          and not terms.find({"遺物を見つけた%d" % i: "You found it" for i in range(9)}, "ja", "en"))

    # --- damaged, empty, large
    check("empty memory, values that are not texts", terms.find({}, "en", "it") == []
          and terms.find({"a": None, "b": 3, "c": "", " ": " ", "...": "..."}, "en", "it") == [])
    chance = random.Random(7)
    words = ["".join(chance.choice("bcdfglmnprst") + chance.choice("aeiou") for _ in range(3)) for _ in range(900)]
    large = dict(memory)
    while len(large) < 20_000:
        line = [chance.choice(words) for _ in range(chance.randint(4, 14))]
        large["the " + " ".join(line)] = "il " + " ".join(w + "to" for w in line)
    start = time.time()
    found = by_name(terms.find(large, "en", "it"))
    seconds = time.time() - start
    check("twenty thousand texts: %.1f s" % seconds, seconds < 60 and "relic" in found)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -I test/test_terms.py <empty_temp_folder>")
    main(os.path.abspath(sys.argv[1]))
    errors = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d checks passed out of %d%s" % (len(OUTCOMES) - len(errors), len(OUTCOMES),
                                                      "; FAILED: " + "; ".join(errors) if errors else ""))
    sys.exit(1 if errors else 0)
