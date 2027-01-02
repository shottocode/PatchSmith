"""Test of the window's parts for the AI services (gui_ai.py) and for the user's glossary (gui_glossary.py).

Usage: python -I test/test_gui_translators.py <empty_temp_folder>
- the fields: visible only with "AI service (with your key)", one key and one model for each service, the address only
  for "Other"; saved in the settings, never written in clear; everything fits in the window at its minimum size, in
  English and in Italian;
- "List models" and "Check" in the background; the question before spending: "Cancel" stops, "Start" translates;
- the translation while playing: the AI service only with a choice of its own;
- "Glossary…": add, change, leave as it is, remove, close with the question; used by the next "Analyze and
  translate";
- its "To check" tab: a term translated in two ways, the word chosen with a click, and only its sentences redone at once.
PatchSmith's window opens for a few seconds; no network (fake services), no real game.
"""
import json
import os
import sys
import time
import types

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["PATCHSMITH_UPDATES"] = "0"  # no network: the window does not ask for a newer version
os.environ["PATCHSMITH_INTERFACE"] = "en"  # (also when it is run by itself on a PC in another language)

import tkinter as tk  # noqa: E402

import fake_web_game  # noqa: E402
from test_ai_service import KEY, Network, Response  # noqa: E402
from test_terms import sentences  # noqa: E402
from patchsmith import (ai_service, auto as automatic, glossary, gui, interruption, main_character,  # noqa: E402
                        ollama, outcome, project, speakers, theme, ui_language as ui, xunity_service)

OUTCOMES = []
WINDOWS = []  # (title, text, buttons)
ANSWERS = []  # to the next questions (None: closed)


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def _choose(_g, _c, title, text, buttons, kind="info"):
    WINDOWS.append((title, text, list(buttons)))
    print("WINDOW:", title, "|", " ".join(text.split())[:140], "|", [b for b, _ in buttons])
    return ANSWERS.pop(0) if ANSWERS else None


def _inform(_g, _c, title, text):
    WINDOWS.append((title, text, []))
    print("NOTICE:", title, "|", " ".join(text.split())[:140])


def until(root, condition, seconds=30):
    start = time.time()
    while not condition() and time.time() - start < seconds:
        root.update()
        time.sleep(0.02)
    for _ in range(5):
        root.update()
        time.sleep(0.02)
    return condition()


def fits(root):
    """Every visible widget is inside the window, at its minimum size."""
    root.geometry("%dx%d" % root.minsize())
    for _ in range(5):
        root.update()
        time.sleep(0.02)
    outside, right = [], root.winfo_rootx() + root.winfo_width()

    def visit(w):
        if w.winfo_viewable() and w.winfo_class() in ("TButton", "TCombobox", "TEntry", "TLabel"):
            # (a widget without the room it asks for is cut)
            if w.winfo_rootx() + w.winfo_width() > right or w.winfo_width() < min(w.winfo_reqwidth(), 700) - 1 \
                    and w.winfo_class() in ("TButton", "TCombobox"):
                outside.append("%s %s" % (w, w.cget("text") if "text" in w.keys() else ""))
        for child in w.winfo_children():
            if child.winfo_toplevel() == root:
                visit(child)
    visit(root)
    return outside


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    project.PROJECT_FOLDER = project.DATA_ROOT = os.path.join(base, "patchsmith")  # never the user's data
    os.makedirs(project.DATA_ROOT)
    ollama.folder = lambda: os.path.join(base, "ollama")  # no local translator
    theme.choose, theme.ask = _choose, lambda *_a: False
    theme.inform = theme.warn = theme.error = _inform
    gui.SETTINGS = None
    gui.App._initial_check = lambda self: None
    network = Network()

    def opener(req, timeout):
        if req.data is None:
            network.requests.append((req, None))
            return Response(json.dumps({"data": [{"id": "small-1"}, {"id": "big-2"}]}).encode())
        return network(req, timeout)
    ai_service._opener = opener
    game = os.path.join(base, "Fake Game")
    fake_web_game.create(game)

    root = tk.Tk()
    app = gui.App(root)
    try:
        # --- 1. the fields
        app.ui_lang = ui.set_("en")
        app._change_ui("en")
        check("fields of the AI services hidden with the other translators", not app.ai.frame.winfo_ismapped())
        app.translator.set(gui.TRANSLATORS["ai"])
        app._change_translator(just_chosen=True)
        root.update()
        check("shown with the AI service, with the explanation once", app.ai.frame.winfo_ismapped()
              and "charge" in WINDOWS[-1][1])
        check("the key is not readable on the screen", app.ai.key_entry.cget("show") == "•")

        def service(code):
            app.ai.service_name.set(ui.translate(ai_service.SERVICES[code]["label"]))
            app.ai._change_service()
            root.update()
        app.ai.key.set(" %s " % KEY)
        app.ai.model.set("small-1")
        service("mistral")
        check("another service: its own key and model", app.ai.key.get() == "" and app.ai.model.get() == "")
        check("no address for the services of the list", not app.ai.address_entry.winfo_ismapped())
        service("other")
        check("'Other': the address can be written", app.ai.address_entry.winfo_ismapped())
        for language in ("en", "it"):
            app._change_ui(language)
            check("everything fits at the minimum size (%s): %r" % (language, fits(root)), not fits(root))
        app._change_ui("en")
        service("openai")
        app.ai.model.set("typed")
        app._change_ui("it")
        app._change_ui("en")
        check("what is typed stays when the language of the window changes", app.ai.model.get() == "typed")
        app.ai.model.set("small-1")
        check("back to the first one: key and model still there", (app.ai.key.get(), app.ai.model.get()) == (
            KEY, "small-1"))
        app._save_settings()
        with open(project.data_folder("settings.json"), encoding="utf-8") as f:
            saved = json.load(f)
        check("saved in the settings, and read by the translator", saved["backend"] == "ai"
              and saved["ai_keys"] == {"openai": KEY} and ai_service.create(None).model == "small-1")

        # --- 2. models and check
        app.ai.list_models()
        check("the button waits", app.ai.btn_models.instate(["disabled"]))
        until(root, lambda: app.ai.btn_models.instate(["!disabled"]))
        check("models from the service in the menu", list(app.ai.model_choice.cget("values")) == ["big-2", "small-1"]
              and "2 models" in WINDOWS[-1][1])
        app.ai.check()
        until(root, lambda: app.ai.btn_check.instate(["!disabled"]))
        check("Check: %s" % WINDOWS[-1][1], "Inizia gioco" in WINDOWS[-1][1])

        # --- 3. Analyze and translate: the question before spending
        app.folder.set(game)
        app.src_lang.set(next(k for k, v in app._labels.items() if v.endswith("(en)")))
        app.a.set(next(k for k, v in app._labels.items() if v.endswith("(it)")))

        def translate(answer):
            ANSWERS[:] = [answer]
            before = len(network.requests)
            del WINDOWS[:]
            app._translate()
            until(root, lambda: not app._busy(), 60)
            return len(network.requests) - before
        spent = translate(None)
        question = next((w for w in WINDOWS if "AI service" in w[0]), ("", "", []))
        check("the question, with the amount: %s" % " ".join(question[1].split())[:90],
              "characters" in question[1] and "charges" in question[1])
        check("'Cancel': nothing sent (%d requests)" % spent, not spent)
        spent = translate(True)
        path = automatic.find_profile(game)
        profile = automatic._read_profile(path)
        memory = project.Project(path, print).memory
        check("'Start': translated (%d requests, %d texts)" % (spent, len(memory)), spent and len(memory) > 10
              and profile["backend"] == "ai")

        # --- 4. the translation while playing (as at the end of a Unity game)
        calls = []
        real_live, real_set = automatic.live_translation, automatic.set_live
        automatic.live_translation = lambda _f: (dict(profile, engine="unity"), True)
        automatic.set_live = lambda folder, enable, log=print, ai=None: calls.append((enable, ai))
        try:
            results = []
            for answer in ("ai", "service", "none", None):
                ANSWERS[:] = [answer]
                e = types.SimpleNamespace(live="online", extra={})
                app._ask_live(e)
                results.append(e.live)
        finally:
            automatic.live_translation, automatic.set_live = real_live, real_set
        check("while playing: AI service, without it, no one, closed (%r, %r)" % (results, calls),
              results == ["ai", "online", "none", "online"] and calls == [(True, True), (False, False)]
              and ai_service.grouped(xunity_service.MAX_AI_CHARS) in WINDOWS[-1][1])
        check("the outcome says who translates the new phrases", outcome.LIVE["ai"])

        # --- 5. the glossary
        os.makedirs(os.path.join(base, "Empty"))
        app.folder.set(os.path.join(base, "Empty"))
        check("glossary without a translated game: explained", app._glossary() is None
              and "Analyze and translate" in WINDOWS[-1][1])
        app.folder.set(game)
        window = app._glossary()
        root.update()
        check("nothing filled in by itself", window and not window.terms and not window.tree.get_children())
        window.term.set("lantern")
        check("without a translation: not added", not window.add() and window.note.get())
        window.translation.set("  lampada  a olio ")
        window.add()
        window.term.set("Lantern Keeper")
        window.leave()
        window.term.set("mill")
        window.translation.set("mulino")
        window.add()
        window.tree.selection_set([i for i, t in window._lines.items() if t == "mill"])
        window._select()
        check("a chosen term can be changed", window.translation.get() == "mulino")
        window.remove()
        check("added, left as it is, removed (%r)" % window.terms, window.terms == {
            "lantern": "lampada a olio", "Lantern Keeper": "Lantern Keeper"})
        window.term.set("x" * 200)
        window.translation.set("y")
        check("not a whole sentence", not window.add())
        window.term.set("")
        window.translation.set("")
        ANSWERS[:] = [None]
        check("close with changes: it asks, 'Cancel' goes back", not window.close() and not window.is_closed)
        window.save()
        check("saved next to the translations", window.is_closed
              and glossary.read(glossary.path(profile)) == window.terms)
        spent = translate(True)
        sent = [t for c in network.contents()[-spent:] for t in c["texts"].values()] if spent else []
        check("next translation: only the sentences with that term (%r)" % sent,
              sent and all("antern" in t for t in sent))
        window = app._glossary()
        check("opened again: the terms are there", len(window.tree.get_children()) == 2)
        check("closed without changes: no question", window.close())

        # --- 6. the terms translated in different ways
        until(root, lambda: window._waiting is None or window.is_closed)
        window = app._glossary()
        until(root, lambda: window.found is not None)
        check("nothing to check in this game: said", not window.checks.get_children()
              and window.tabs.tab(1, "text") == "To check" and "No term" in window.examples.get("1.0", "end"))
        window.close()
        extra = sentences("relic", ["reliquia", "artefatto"])
        p = project.Project(path, print)
        p.memory.update(extra)
        p._save_memory()
        p._update_machine(list(extra))
        fixed = next(t for t, v in extra.items() if "artefatto" in v)
        p.fix({fixed: "Tradotta a mano con artefatto"})
        window = app._glossary()
        until(root, lambda: window.found is not None)
        rows = [window.checks.item(i, "values") for i in window.checks.get_children()]
        check("a term with two translations: in the tab, not in the glossary (%r)" % rows,
              [r[0] for r in rows] == ["relic"] and "reliquia (5)" in rows[0][1] and "artefatto (5)" in rows[0][1]
              and window.tabs.tab(1, "text") == "To check (1)" and "relic" not in window.terms)
        window.tabs.select(1)
        window.checks.selection_set("0")
        root.update()
        buttons = window.words.winfo_children()
        examples = window.examples.get("1.0", "end")
        check("the words used, with a sentence for each (%r)" % examples, sorted(b.cget("text") for b in buttons) == [
            "artefatto", "reliquia"] and "reliquia" in examples and "artefatto" in examples)
        next(b for b in buttons if b.cget("text") == "reliquia").invoke()
        check("a click writes the word, nothing is added yet", window.term.get() == "relic"
              and window.translation.get() == "reliquia" and "relic" not in window.terms)
        window.add()
        check("added: it leaves the tab", window.terms.get("relic") == "reliquia"
              and not window.checks.get_children() and window.tabs.tab(1, "text") == "To check")
        window.tree.selection_set([i for i, t in window._lines.items() if t == "relic"])
        window.remove()
        check("removed: it is to be checked again", len(window.checks.get_children()) == 1)
        window.term.set("relic")
        window.translation.set("reliquia")
        del WINDOWS[:]
        ANSWERS[:] = ["now", True]
        before = len(network.requests)
        window.save()
        until(root, lambda: not app._busy(), 60)
        sent = [t for c in network.contents()[before - len(network.requests):] for t in c["texts"].values()]
        check("saved: it asks, with how many (%r)" % WINDOWS[0][1][:60], WINDOWS[0][0] == "Re-translate now?"
              and WINDOWS[0][1].startswith("Translations that don't respect your choices: 4."))
        check("only its sentences are redone, not the one fixed by hand (%r)" % sent, sent and set(sent) == {
            t for t, v in extra.items() if "artefatto" in v and t != fixed})
        ANSWERS[:] = [None]
        check("'Later': nothing starts", not app._glossary_saved(1, path) and not app._busy())

        # --- 7. the main character
        p = project.Project(path, print)
        p.memory.update({"You are tired": "Sei stanco", "The king is tired": "Il re è stanco"})
        p._save_memory()
        p._update_machine(["You are tired", "The king is tired"])
        window = app._glossary()
        check("the main character is not specified by itself", window.character.get() == "Not specified"
              and list(window.names.values()) == [None, "woman", "man"])
        window.character.set("A woman")
        ANSWERS[:] = [None]
        check("close with this change: it asks", not window.close() and not window.is_closed)
        del WINDOWS[:]
        ANSWERS[:] = ["now", True]
        before = len(network.requests)
        window.save()
        until(root, lambda: not app._busy(), 60)
        asked = network.contents()[before - len(network.requests):]
        sent = [t for c in asked for t in c["texts"].values()]
        notes = [n for c in asked for n in (c.get("notes") or {}).values()]
        check("saved, and only the sentences said to them are redone (%r, %r)" % (sent, notes),
              main_character.chosen(profile) == "woman" and "You are tired" in sent and "The king is tired" not in sent
              and len(notes) == len(sent) and all("who is a woman" in n for n in notes))
        interruption.request_stop()  # (of the work done before)
        window = app._glossary()
        check("opened after a stop: it can read the game", not interruption.request())
        check("opened again: the choice is there", window.character.get() == "A woman" and window.close())

        # --- 8. the other characters, in the engines that write who speaks
        check("a game that does not write who speaks: no tab", len(window.lines_of) == 0 and not os.path.exists(
            speakers.path(profile)))
        p = project.Project(path, print)
        said = {"I am tired": "Sono stanco", "I am ready": "Sono pronto", "I am here": "Sono qui"}
        p.memory.update(said)
        p._save_memory()
        p._update_machine(list(said))
        p.note_speakers([("I am tired", "Robin"), ("I am ready", "Robin"), ("I am here", "Alex")])
        window = app._glossary()
        root.update()
        rows = [window.people.item(i, "values") for i in window.people.get_children()]
        check("the characters, who speaks most first, not chosen by the program (%r)" % rows, [
            (r[0], int(r[1]), r[2]) for r in rows] == [("Robin", 2, ""), ("Alex", 1, "")]
            and window.tabs.tab(2, "text") == "Characters")
        check("nobody selected: the buttons are off", all("disabled" in b.state() for b in window.who_buttons.values()))
        window.tabs.select(2)
        root.update()
        check("with the characters, what is about the terms is not shown", not any(
            part.winfo_ismapped() for part in (window.explanation, window.editor, window.actions)))
        window.people.selection_set("0")
        root.update()
        window.who_buttons["woman"].invoke()
        check("a click says who they are", window.who == {"Robin": "woman"}
              and window.people.item("0", "values")[2] == "A woman" and window.people.selection() == ("0",))
        window.who_buttons[None].invoke()
        check("'Not specified' takes it back", window.who == {} and window.close())
        window = app._glossary()
        window.people.selection_set("0")
        root.update()
        window.who_buttons["woman"].invoke()
        window.tabs.select(0)
        root.update()
        check("back to the terms: the fields are there", window.editor.winfo_ismapped())
        ANSWERS[:] = ["now", True]
        before = len(network.requests)
        window.save()
        until(root, lambda: not app._busy(), 60)
        asked = network.contents()[before - len(network.requests):]
        sent = sorted(t for c in asked for t in c["texts"].values())
        notes = [n for c in asked for n in (c.get("notes") or {}).values()]
        check("saved, and only her sentences are redone (%r, %r)" % (sent, notes), speakers.read(
            speakers.path(profile))[0] == {"Robin": "woman"} and sent == ["I am ready", "I am tired"]
            and all("said by a woman" in n for n in notes))
        # ...and those that the game's texts say: they are there already
        p = project.Project(path, print)
        p.note_speakers([("I am tired", "Robin"), ("I am ready", "Mother"), ("I am here", "Mark")])
        window = app._glossary()
        root.update()
        rows = {window.people.item(i, "values")[0]: (i, window.people.item(i, "values")[2])
                for i in window.people.get_children()}
        check("recognized from the texts: shown as chosen, without a question (%r)" % rows, {
            name: who for name, (_, who) in rows.items()} == {"Robin": "A woman", "Mother": "A woman", "Mark": "A man"}
            and window.close())
        window = app._glossary()
        window.people.selection_set(rows["Mother"][0])
        root.update()
        window.who_buttons[None].invoke()
        check("'Not specified' for one of them stays", window.people.item(rows["Mother"][0], "values")[2] == "")
        ANSWERS[:] = ["later", True]
        window.save()
        until(root, lambda: not app._busy(), 60)
        p.note_speakers([("I am tired", "Robin"), ("I am ready", "Mother"), ("I am here", "Mark")])
        check("...also at the next translation", speakers.read(speakers.path(profile))[0] == {
            "Robin": "woman", "Mother": speakers.UNKNOWN} and speakers.in_use(speakers.path(profile))[0] == {
            "Robin": "woman"})
        leaks = []
        for folder, _dirs, files in os.walk(base):
            for name in files:
                with open(os.path.join(folder, name), "rb") as f:
                    if name != "settings.json" and KEY.encode() in f.read():
                        leaks.append(name)
        check("the key is only in the settings (%r)" % leaks, not leaks)
    finally:
        ui.set_("en")
        root.destroy()

    passed = sum(e for _, e in OUTCOMES)
    print("\nRESULT: %d/%d checks passed" % (passed, len(OUTCOMES)))
    return 0 if passed == len(OUTCOMES) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
