"""Test of the glossary the user writes for a game (glossary.py, and its use in Project and in the local translator).

Usage: python -I test/test_glossary.py <empty_temp_folder>
- the terms found in a text (plural, capitals, whole words, the longest first; Chinese and Japanese) and the tolerant
  check of a translation (plural, articles, accents);
- a text equal to a term: its translation, without asking for it, with any translator; terms left as they are protected;
- inside the sentences: in the request of the translators that accept instructions, not in that of the others;
- when a term changes: only the machine translations that don't respect it are redone, once; those fixed by hand never;
- the saved translations that don't respect it can be redone at once (corrections.retranslate): those and no others;
- the shared translation memory stays without the user's choices; the glossary follows the game copied elsewhere;
- the local translator: the terms in its prompt, one more attempt, then the first translation stays.
No network, no Ollama, no real game.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_local import FakeServer  # noqa: E402
from patchsmith import auto as automatic, backend, corrections, glossary, project  # noqa: E402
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


SENTENCES = {
    "The slime is asleep near the gate": ("Il blob dorme vicino al cancello", "La melma dorme vicino al cancello"),
    "Two slimes block the road": ("Due blob bloccano la strada", "Due melme bloccano la strada"),
    "The road is closed today": ("La strada è chiusa oggi", "La strada è chiusa oggi"),
    "Slime": ("Blob", "Blob"),
    "Ask Hope about the key": ("Chiedi a Speranza della chiave", "Chiedi a Speranza della chiave"),
    "Ask [[0]] about the key": ("Chiedi a [[0]] della chiave", "Chiedi a [[0]] della chiave"),
}


class Translator(backend.Backend):
    """Translates from the table; the one with instructions respects the glossary it receives (if 'obedient')."""

    name = "test"
    limited = False

    def __init__(self, uses_context, obedient=True):
        self.uses_context, self.obedient = uses_context, obedient
        self.asked, self.contexts = [], []

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        self.asked += lines
        self.contexts += list(contexts or [None] * len(lines))
        output = []
        for i, line in enumerate(lines):
            terms = (contexts[i] or {}).get("glossary") if contexts else None
            output.append(SENTENCES[line][1 if terms and self.obedient else 0])
        return output


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    project.PROJECT_FOLDER = project.DATA_ROOT = os.path.join(base, "patchsmith")  # never the user's data
    os.makedirs(os.path.join(project.PROJECT_FOLDER, "memory"))

    # --- 1. terms in a text
    g = glossary.Glossary({"Fire Sword": "Spada di fuoco", "sword": "spada", "Hope": "Speme", "berry": "bacca",
                           "Lantern": "Lantern", "史莱姆": "Melma"})
    check("terms found: the longest first, plural, whole words", [g.found(t) for t in (
        "Take the Fire Sword", "Three Swords and two berries", "The swordfish", "史莱姆很慢")] == [
        {"Fire Sword": "Spada di fuoco"}, {"sword": "spada", "berry": "bacca"}, {}, {"史莱姆": "Melma"}])
    check("a term with a capital letter only with the capital letter (or all in capitals)",
          [bool(g.found(t)) for t in ("Ask Hope", "ASK HOPE", "I hope so")] == [True, True, False])
    check("a text that is a term, with its capitals and spaces", [g.exact(t) for t in (
        "SWORD", "Sword", " sword ", "Fire Sword", "Lantern", "Swords")] == [
        "SPADA", "Spada", " spada ", "Spada di fuoco", "Lantern", None])
    check("terms left as they are: names, not hints", g.kept == ("Lantern",) and not g.found("The Lantern is lit"))
    fine = {"Tre spade": "spada", "Le pozioni di cura": "Pozione di cura", "LA CITTÀ": "città", "Il re": "re"}
    check("tolerant check of a translation", all(not glossary.missing({"x": v}, t) for t, v in fine.items())
          and glossary.missing({"x": "Melma"}, "Il blob dorme") == ["x"]
          and glossary.missing({"x": "re"}, "Il regno") == ["x"])
    check("nothing without a glossary", not glossary.Glossary({}) and not glossary.Glossary({" ": "a", "b": ""}))

    # --- 2. saved next to the game's memory
    path, data = profile_of(base, "first")
    file = glossary.path(data)
    check("next to the translation memory, one per language (%s)" % os.path.basename(file),
          os.path.dirname(file) == os.path.dirname(project.memory_path(data))
          and file != glossary.path(dict(data, target_language="fr")))
    glossary.save(file, {"Slime": "Melma"}, {})
    base_terms = glossary.read(file)
    glossary.save(file, {"Slime": "Melma", "Key": "Chiave"}, base_terms)
    glossary.save(file, {"Slime": "Melma", "Door": "Porta"}, base_terms)  # (another window, opened before)
    check("two windows: the terms of both stay", set(glossary.read(file)) == {"Slime", "Key", "Door"})
    os.remove(file)

    # --- 3. first translation without a glossary, then a term is written
    texts = ["The slime is asleep near the gate", "Two slimes block the road", "The road is closed today", "Slime"]
    first = Translator(True)
    Project(path, silent).translate_texts(texts, first, "en", "it")
    check("without a glossary: as before, no hints", first.asked and not any(
        (c or {}).get("glossary") for c in first.contexts))
    p = Project(path, silent)
    by_hand = "Una melmina dorme... anzi, un blob"
    p.fix({texts[0]: by_hand})
    glossary.save(file, {"slime": "melma"}, {})
    second = Translator(True)
    p = Project(path, silent)
    p.translate_texts(texts, second, "en", "it")
    check("a term added: only the machine translations that don't respect it are redone (%r)" % second.asked,
          second.asked == [texts[1]] and p.memory[texts[1]] == SENTENCES[texts[1]][1])
    check("the text equal to the term gets it without asking", p.memory["Slime"] == "Melma")
    check("the translation fixed by hand is not touched", p.memory[texts[0]] == by_hand)
    check("the others stay", p.memory[texts[2]] == SENTENCES[texts[2]][0])
    third = Translator(True)
    Project(path, silent).translate_texts(texts, third, "en", "it")
    check("the time after: nothing to redo", not third.asked)

    # --- 4. a translator that does not follow it: once for each version of the terms
    path, data = profile_of(base, "stubborn")
    glossary.save(glossary.path(data), {"slime": "melma"}, {})
    stubborn = Translator(True, obedient=False)
    texts = ["Two slimes block the road"]
    p = Project(path, silent)
    p.translate_texts(texts, stubborn, "en", "it")
    noted = p.problems().get(texts[0]) or {}
    check("not respected: the translation stays, and it is noted (%s)" % noted.get("reason"),
          p.memory[texts[0]] == SENTENCES[texts[0]][0] and "glossary" in (noted.get("reason") or ""))
    entry = next(x for x in corrections.load(path).entries if x.text == texts[0])
    check("'Fix translations' shows it, with the reason", "glossary (slime = melma)" in entry.reasons())
    asked = len(stubborn.asked)
    Project(path, silent).translate_texts(texts, stubborn, "en", "it")
    check("not asked for ever", len(stubborn.asked) == asked)
    glossary.save(glossary.path(data), {"slime": "gelatina"}, {"slime": "melma"})
    Project(path, silent).translate_texts(texts, stubborn, "en", "it")
    check("a new version of the term: asked again", len(stubborn.asked) > asked)
    glossary.save(glossary.path(data), {}, {"slime": "gelatina"})
    p = Project(path, silent)
    p.translate_texts(texts, stubborn, "en", "it")
    check("term removed: the note goes away", not p.problems())

    # --- 5. a translator without instructions (Google, DeepL, MyMemory): only exact texts and names
    path, data = profile_of(base, "plain")
    glossary.save(glossary.path(data), {"slime": "melma", "Hope": "Hope"}, {})
    plain = Translator(False)
    p = Project(path, silent)
    p.translate_texts(["Slime", "The slime is asleep near the gate", "Ask Hope about the key"], plain, "en", "it")
    check("without instructions: the exact text yes, no hints for the sentences", p.memory["Slime"] == "Melma"
          and not any(plain.contexts) and "Slime" not in plain.asked)
    check("the term left as it is, is protected with any translator (%r)" % p.memory["Ask Hope about the key"],
          p.memory["Ask Hope about the key"] == "Chiedi a Hope della chiave"
          and "Ask [[0]] about the key" in plain.asked)
    asked = len(plain.asked)
    Project(path, silent).translate_texts(["The slime is asleep near the gate"], plain, "en", "it")
    check("its sentences are not redone: it can't follow the glossary", len(plain.asked) == asked)

    # --- 5b. "Re-translate now", after saving the glossary
    path, data = profile_of(base, "now")
    texts = ["The slime is asleep near the gate", "Two slimes block the road", "The road is closed today", "Slime",
             "Ask Hope about the key"]
    Project(path, silent).translate_texts(texts, Translator(True), "en", "it")
    Project(path, silent).fix({texts[0]: by_hand})
    glossary.save(glossary.path(data), {"slime": "melma", "Hope": "Hope"}, {})
    plain, now = Translator(False), Translator(True)
    check("what would change, with each kind of translator",
          sorted(Project(path, silent).glossary_texts(False)) == sorted(texts[3:])
          and sorted(Project(path, silent).glossary_texts()) == sorted([texts[1]] + texts[3:]))
    result = corrections.retranslate(path, None, plain, silent, for_glossary=True)
    p = Project(path, silent)
    check("without instructions: the exact text and the names (%r)" % plain.asked, result["texts"] == 2
          and plain.asked == ["Ask [[0]] about the key"] and p.memory["Slime"] == "Melma"
          and p.memory[texts[1]] == SENTENCES[texts[1]][0])
    result = corrections.retranslate(path, None, now, silent, for_glossary=True)
    p = Project(path, silent)
    check("with instructions: the sentences too, and only those (%r)" % now.asked, result["retranslated"] == 1
          and now.asked == [texts[1]] and p.memory[texts[1]] == SENTENCES[texts[1]][1])
    check("the translation fixed by hand and the others stay", p.memory[texts[0]] == by_hand
          and p.memory[texts[2]] == SENTENCES[texts[2]][0] and not p.glossary_texts())

    # --- 6. the choices of a game stay in that game
    path, data = profile_of(base, "other")
    other = Translator(True)
    p = Project(path, silent)
    p.translate_texts(["Slime"], other, "en", "it")
    check("another game does not get the term (%r)" % p.memory["Slime"], p.memory["Slime"] == "Blob")
    path, data = profile_of(base, "stubborn")
    glossary.save(glossary.path(data), {"slime": "melma"}, {})
    copy, copied = profile_of(base, "copy")
    automatic._copy_translations(path, copy, silent)
    check("the glossary follows a game copied to another folder", glossary.read(glossary.path(copied)) == {
        "slime": "melma"})
    with open(glossary.path(copied), "w", encoding="utf-8") as f:
        f.write("{damaged")
    lines = []
    Project(copy, lines.append).translate_texts(["Slime"], other, "en", "it")
    check("damaged file: said, and translated without it", any("glossary" in x for x in lines))
    with open(glossary.path(copied), encoding="utf-8") as f:
        check("damaged file: not overwritten", f.read() == "{damaged")

    # --- 7. the local translator
    def answers(*texts):
        rest = list(texts)
        return FakeServer(lambda _t, _o: rest.pop(0) if len(rest) > 1 else rest[0])
    context = [{"glossary": {"slime": "melma"}}]
    server = answers("Il blob dorme", "La melma dorme")
    done = backend.Local("4b", log=silent, server=server).translate_lines(["The slime sleeps"], "en", "it",
                                                                          contexts=context)
    check("local translator: the term in the prompt, one more attempt", done == ["La melma dorme"]
          and "slime = melma" in server.requests[0][1]["messages"][0]["content"] and len(server.requests) == 2)
    server = answers("Il blob dorme", "Un blob dorme", "Quel blob dorme")
    done = backend.Local("4b", log=silent, server=server).translate_lines(["The slime sleeps"], "en", "it",
                                                                          contexts=context)
    check("local translator: twice without the term, the first good translation stays (%d requests)"
          % len(server.requests), done == ["Il blob dorme"] and len(server.requests) == 2)

    passed = sum(e for _, e in OUTCOMES)
    print("\nRESULT: %d/%d checks passed" % (passed, len(OUTCOMES)))
    return 0 if passed == len(OUTCOMES) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
