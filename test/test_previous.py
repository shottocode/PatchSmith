"""Tests of "Previous translation…" (corrections.previous): what comes back, and as what.

Usage: python -I test/test_previous.py <empty_temp_folder>
- Unity: the saved translation counts, not its line in XUnity's cache without the letters that the font lacks, or not
  written yet; a line changed by hand in the file comes back as a fix, one that was only in the cache as it was;
- the glossary does not redo at once what was put back, also where it leaves no choice;
- a fix taken back leaves the memory of all the games;
- the window: what was written and not saved stays, the texts of the game are shown as they are.
Small fake games and a fake translator: no network. The window opens for a moment.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ["PATCHSMITH_UPDATES"] = "0"  # no network: the window does not ask for a newer version

import tkinter as tk  # noqa: E402

from patchsmith import (adapter_unity, auto as automatic, backend, corrections, glossary, gui,  # noqa: E402
                        gui_corrections, project, theme, ui_language, xunity_service)

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_message):
    pass


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


class Translator(backend.Backend):
    """Translates from the table; it follows the instructions, as the local translator does."""
    name = "test"
    limited = False
    uses_context = True

    def __init__(self, table):
        self.table = table

    def translate_lines(self, lines, origin, dest_lang, contexts=None):
        return [self.table.get(x, x) for x in lines]


class Game:
    """A game with its saved translations. cache: the lines of XUnity (a Unity game)."""

    def __init__(self, base, name, memory, machine, cache=None, **extra):
        folder = os.path.join(base, "games", name)
        os.makedirs(folder)
        self.profile = dict({"name": name, "game_folder": folder, "source_language": "en", "target_language": "it",
                             "file": [], "engine": "renpy" if cache is None else "unity"}, **extra)
        self.path = project.data_folder("profiles", name + ".json")
        self.memory = project.memory_path(self.profile)
        for path, data in ((self.path, self.profile), (self.memory, memory),
                           (self.memory[:-len(".json")] + ".automatiche.json", machine)):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        if cache:
            adapter_unity.write_xunity_cache(folder, "it", cache, silent, excluded=extra.get("missing_chars"))

    def retranslate(self, table, written=True, **options):
        corrections.retranslate(self.path, None if options else list(table), Translator(table), silent, **options)
        if written and self.profile["engine"] == "unity":
            automatic.write_unity_fixes(self.profile, silent)

    def fix(self, text, translated, written=True):
        corrections.save(self.path, {text: translated}, {text: self.entry(text).cache}, log=silent)
        if written and self.profile["engine"] == "unity":
            automatic.write_unity_fixes(self.profile, silent)

    def put_back(self, text):
        self.fix(text, corrections.load(self.path).previous[text]["value"])

    def entry(self, text):
        return next(x for x in corrections.load(self.path).entries if x.text == text)

    def now(self, text):
        """(saved translation, fixed by hand, in the memory of all the games)"""
        x = self.entry(text)
        return x.memory, x.by_hand, read(project.shared_path("en", "it")).get(text)


def test_unity(base):
    text, letters = "City gate", "\u00e0\u00e8\u00e9\u00ec\u00f2\u00f9"
    good = "Porta della citt\u00e0"
    g = Game(base, "accents", {text: good}, {text: good}, {text: good}, missing_chars=letters)
    first = g.entry(text).cache
    g.retranslate({text: "Cancello cittadino"})
    g.put_back(text)
    now, line = g.now(text), g.entry(text).cache
    check("Unity, without the accents that the font lacks: the whole translation comes back, as a machine one (%s, %s)"
          % (now, line), first == line != good and now[:2] == (good, False) and now[2] in (None, "Cancello cittadino")
          and text not in {t for t, n in corrections.load(g.path).previous.items() if n["value"] == good})
    text = "Old city"
    g = Game(base, "accents-by-hand", {text: "Citt\u00e0 antica"}, {text: "Vecchia urbe"}, {text: "Citt\u00e0 antica"},
             missing_chars=letters)
    g.retranslate({text: "Urbe vecchia"})
    between = g.now(text)[:2]
    g.put_back(text)
    check("... and a fix made by hand comes back whole, as a fix (%s)" % (g.now(text),),
          between == ("Urbe vecchia", False) and g.now(text)[:2] == ("Citt\u00e0 antica", True))

    text = "Old mill"
    g = Game(base, "pending", {text: "Vecchio mulino"}, {text: "Vecchio mulino"}, {text: "Vecchio mulino"})
    g.retranslate({text: "Mulino vecchio"}, written=False)
    offered = text in corrections.load(g.path).previous  # (the game still shows that one)
    g.retranslate({text: "Gioco nuovo"})
    g.put_back(text)
    check("Unity, re-translated again before the line was written: a machine translation comes back (%s)"
          % (g.now(text),), not offered and g.now(text)[:2] == ("Mulino vecchio", False)
          and g.entry(text).cache == "Mulino vecchio")
    text = "Load game"
    g = Game(base, "pending-fix", {text: "Carica gioco"}, {text: "Carica gioco"}, {text: "Carica gioco"})
    g.fix(text, "Riprendi partita", written=False)
    g.retranslate({text: "Caricare gioco"})
    g.put_back(text)
    check("Unity, a fix saved with the game open and then re-translated: it is not lost (%s)" % (g.now(text),),
          g.now(text)[:2] == ("Riprendi partita", True) and g.entry(text).cache == "Riprendi partita")

    text = "Big sword"
    g = Game(base, "only-cache", {}, {}, {text: "Spada grande"})
    g.retranslate({text: "Spadone"})
    g.put_back(text)
    check("Unity, a line that was only in the cache: not taken for a fix, nor given to the other games (%s)"
          % (g.now(text),), g.now(text)[:2] == ("Spada grande", False) and g.now(text)[2] != "Spada grande")
    text = "Small sword"
    g = Game(base, "file-by-hand", {text: "Spada piccola"}, {text: "Spada piccola"}, {text: "Spadina"})
    g.retranslate({text: "Spada corta"})
    g.put_back(text)
    check("Unity, a line changed by hand in the file comes back as a fix (%s)" % (g.now(text),),
          g.now(text)[:2] == ("Spadina", True) and g.entry(text).cache == "Spadina")


    # the font of the game has the letters since yesterday (automatic.note_font): the lines stay as they were written
    text, french = "Town gate", "Porte de la cit\u00e9 d'\u00e0 c\u00f4t\u00e9"
    g = Game(base, "font-changed", {text: french}, {text: french}, {text: french}, missing_chars="\u00e9\u00e0",
             target_language="it")
    g.profile.pop("missing_chars")
    with open(g.path, "w", encoding="utf-8") as f:
        json.dump(g.profile, f)
    line = g.entry(text).cache
    g.retranslate({text: "Portail"})
    g.put_back(text)
    check("Unity, a font that now has the letters: still a machine translation (%s, %s)" % (line, g.now(text)),
          line != french and "\u00f4" in line and g.now(text)[:2] == (french, False))
    text = "Long sword"
    g = Game(base, "journal", {text: "Spadone"}, {text: "Spadone"}, {text: "Spada lunga"})
    path = xunity_service.journal_path("journal")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"text": text, "response": "Spada lunga", "outcome": "relaxed"}) + "\n")
    g.retranslate({text: "Spada enorme"})
    g.put_back(text)
    check("Unity, an answer given while playing: not taken for a fix (%s)" % (g.now(text),),
          g.now(text)[:2] == ("Spada lunga", False) and g.now(text)[2] != "Spada lunga")
    text = "Castle gate"
    g = Game(base, "fast", {text: good}, {text: good}, {text: good}, missing_chars=letters)
    with open(g.memory[:-len(".json")] + project.FAST_SUFFIX, "w", encoding="utf-8") as f:
        json.dump({text: "1.8b"}, f)
    g.retranslate({text: "Cancello del castello"}, for_fast=True)
    check("Unity, 'Redo with Quality': also the lines without the accents change in the game (%s)"
          % g.entry(text).cache, g.entry(text).cache == g.now(text)[0] == "Cancello del castello")


def test_memories(base):
    text = "Overdrive"
    g = Game(base, "original", {text: "Sovraccarico"}, {text: "Sovraccarico"})
    g.fix(text, text)
    g.fix(text, "Turbo")
    given = g.now(text)[2]
    g.put_back(text)
    check("a fix taken back to the original leaves the memory of all the games (%s, %s)" % (given, g.now(text)),
          given == "Turbo" and g.now(text) == (text, True, None))
    text = "Jump"
    g = Game(base, "unknown", {text: "Salta"}, {})
    g.retranslate({text: "Salto"})
    g.put_back(text)
    check("a translation of an old version, of which it is not known who made it, stays one of those",
          g.now(text)[:2] == ("Salta", False) and read(g.memory[:-len(".json")] + ".automatiche.json") == {})

    for name, text, before, after, terms in (
            ("whole", "Inventory", "Inventario", "Zaino", {"Inventory": "Zaino"}),
            ("kept", "The Slime King is angry with you today", "Il Re Melma oggi \u00e8 arrabbiato con te",
             "Lo Slime King oggi \u00e8 arrabbiato con te", {"Slime King": "Slime King"}),
            ("inside", "Open the inventory of the old man", "Apri l'inventario del vecchio",
             "Apri lo zaino del vecchio", {"inventory": "zaino"})):
        g = Game(base, "glossary-" + name, {text: before}, {text: before})
        glossary.save(glossary.path(g.profile), terms, {})
        # (the name that stays as it is reaches the translator as a code)
        table = {text: after, text.replace("Slime King", "[[0]]"): after.replace("Slime King", "[[0]]")}
        g.retranslate(table, for_glossary=True)
        redone = g.now(text)[0]
        g.put_back(text)
        listed = project.Project(g.path, silent).to_adapt()
        project.Project(g.path, silent).translate_texts([text], Translator(table), "en", "it")
        corrections.save(g.path, {"Another text": "Altro"}, log=silent)  # (it updates the memory of all the games)
        x = g.entry(text)
        check("... it stays in this game, and it is not a problem to look at (%s)" % x.problems,
              read(project.shared_path("en", "it")).get(text) != before and
              (name != "whole" or x.by_hand and "suspicious" not in x.problems))
        check("glossary (%s): what was put back stays also at the next 'Analyze and translate' (%s)" % (
            name, g.now(text)[0]), redone == after and listed == [] and g.now(text)[0] == before)


def test_window(base):
    texts = ["Start game", "Load the saved game", "Save"]
    first = {"Start game": "Inizia", "Load the saved game": "Carica la partita", "Save": "Save"}
    g = Game(base, "window", first, first)
    g.retranslate({"Start game": "Avvia", "Load the saved game": "Carica il salvataggio", "Save": "Salva"})
    asked = []

    def choose(_g, _c, _title, text, buttons, kind="info", column=False):
        asked.append((ui_language.translate(text), [b for b, _ in buttons]))
        return buttons[0][1]
    warned = []
    real, theme.choose = theme.choose, choose
    real_warn, theme.warn = theme.warn, lambda *values: warned.append(values[-1])
    root = tk.Tk()
    try:
        app = gui.App(root)
        app._change_ui("it")
        w = gui_corrections.Window(app, corrections.load(g.path))
        w._go_to("Start game")
        w.translation_text.delete("1.0", "end")
        w.translation_text.insert("1.0", "La mia correzione")
        root.update()
        w.tree.selection_set(())
        root.update()
        w.put_back()
        check("the lines of an operation: what was written and not saved stays (%s)" % w.changes,
              w.changes == dict(first, **{"Start game": "La mia correzione"}) and asked[-1][1][0].endswith(": 2 lines"))
        w.changes = {"Start game": "La mia correzione"}
        w.update_list()
        w._all_lines()
        root.update()
        w.put_back()
        check("more lines chosen: the same", w.changes["Start game"] == "La mia correzione" and len(w.changes) == 3)
        w.tree.selection_set(())
        root.update()
        before = len(asked)
        w.put_back()
        check("nothing left to put back: it is said", len(asked) == before and len(warned) == 1)
        w.changes = {}
        w._go_to("Save")
        w.put_back()
        check("the translation of before is shown as it is, also if it is a word of the interface (%r)"
              % asked[-1][0].split("\n")[0], asked[-1][0].startswith('Prima la riga scelta era: "Save"\n\nQuali righe'))
        w._close_window()
    finally:
        theme.choose, theme.warn = real, real_warn
        root.destroy()


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    if not os.environ.get("PATCHSMITH_DATA"):
        project.DATA_ROOT = os.path.join(base, "data_folder")
    os.environ["LOCALAPPDATA"] = os.path.join(base, "appdata")
    automatic.PROFILES_FOLDER = None
    gui.SETTINGS = None
    gui.App._initial_check = lambda self: None  # no after-play check at startup
    test_unity(base)
    test_memories(base)
    test_window(base)
    good = sum(1 for _, x in OUTCOMES if x)
    print("\nRESULT: %d/%d checks passed" % (good, len(OUTCOMES)))
    return 0 if good == len(OUTCOMES) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
