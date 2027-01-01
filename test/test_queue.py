"""More games one after the other (gui_queue.py): chosen in "Installed games...", or dropped together.

Usage: python -I test/test_queue.py <empty_temp_folder>
- the work: the games are translated one by one; an open game, one that can't be translated and one that fails do not
  stop the others; with the translator stopped, or after "Stop", the other games don't start;
- the windows: more than one game selected, the confirmation, the list with how each one went, the chosen one in the
  main window's field;
- what is dropped: the folders of more games, not those of one game.
Small fake games made with RPG Maker, the fake translator, no network. PatchSmith's window opens for a few seconds.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["PATCHSMITH_UPDATES"] = "0"  # no network: the window does not ask for a newer version

import tkinter as tk  # noqa: E402

from patchsmith import (ai_service, auto as automatic, backend, checks, drop, gui, gui_queue,  # noqa: E402
                        interruption, outcome, project, steam, stores, system, theme)
from test_rpgmaker import fingerprints, mz_game, read  # noqa: E402

OUTCOMES = []
WINDOWS = []  # (title, text) of the dialogs


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def _choose(_g, _c, title_text, text, buttons, _kind="info"):
    WINDOWS.append((title_text, text))
    return buttons[0][1]


def made(base, *names):
    games = []
    for name in names:
        folder = os.path.join(base, name)
        if "Empty" in name:
            os.makedirs(folder)
        else:
            mz_game(folder)
        games.append({"name": name, "folder": folder, "store": "Steam"})
    return games


def is_translated(game):
    return b"[it] Our village" in read(game["folder"], "data/Map001.json")


def test_work(base):
    games = made(base, "First", "Empty One", "Open One", "Broken One", "Last")
    before = {g["name"]: fingerprints(g["folder"]) for g in games}
    real_open, real_work = system.game_open, automatic.analyze_and_translate

    def work(folder, *values, **options):
        if folder.endswith("Broken One"):
            raise RuntimeError("something unexpected")
        return real_work(folder, *values, **options)

    system.game_open = lambda d: d.endswith("Open One")
    automatic.analyze_and_translate = work
    states, log = [], []
    try:
        results = gui_queue.translate(games, "auto", "it", "fake", log.append, states.append)
    finally:
        system.game_open, automatic.analyze_and_translate = real_open, real_work
    codes = [e.code for _, e in results]
    check("one game after the other: the problems of one don't stop the others (%s)" % codes,
          codes[1:] == ["NOT_SUPPORTED", "GAME_OPEN", "ERROR", "OK"] and results[0][1].written
          and is_translated(games[0]) and is_translated(games[4]))
    check("those that were not translated stay as they were", all(
        fingerprints(g["folder"]) == before[g["name"]] for g in games[1:4]))
    check("the line at the bottom says which game it is at (%s)" % states[1], states[1] == "Game 2 of 5: Empty One"
          and len(states) == 5 and any("something unexpected" in x for x in log))
    texts = [gui_queue.result(e) for _, e in results]
    check("how each one went, in a few words (%s)" % texts, texts[0] == texts[4] == "Translated"
          and texts[2] == "The game is open." and texts[3] == "something unexpected" and texts[1])
    asks = [outcome.Outcome("NOT_SUPPORTED", "x", extra={"change_program": True}), outcome.Outcome(
        "NOT_SUPPORTED", "x", actions=["experimental"]), outcome.Outcome("OFFICIAL", "x", extra={
            "official_language": True, "is_supported": True, "needs_consent": True, "is_set": None})]
    check("a game with a question: it needs an answer", all(
        gui_queue.result(e) == "It needs an answer from you" for e in asks) and gui_queue.result(None) == "Not started."
        and gui_queue.result(outcome.Outcome("PARTIAL", written=True, remaining=3)) == "Translated, 3 texts left")


    official = [outcome.Outcome("OFFICIAL", "x", extra={"is_supported": True, "needs_consent": False, "is_set": s})
                for s in (True, False)] + [outcome.Outcome("OFFICIAL", "x", actions=["translate_anyway"])]
    texts = [gui_queue.result(e) for e in official]
    check("a game with its official language, turned on now or not: no answer is needed (%s)" % texts, texts == [
        "Official language activated."] + 2 * ["The game already has its official language."])


def test_stops(base):
    games = made(base, "One", "Two", "Three")
    real = automatic.analyze_and_translate
    for name, error, code in (("the translator stops", backend.BackendError("too many requests"),
                               "TRANSLATOR_BLOCKED"), ("'Stop'", interruption.Interrupted("stop"), "PARTIAL")):
        def work(folder, *values, **options):
            if folder.endswith("Two"):
                raise error
            return real(folder, *values, **options)
        automatic.analyze_and_translate = work
        try:
            results = gui_queue.translate(games, "auto", "it", "fake", lambda _m: None)
        finally:
            automatic.analyze_and_translate = real
        check("%s: the games after it don't start" % name, results[0][1].written and results[2][1] is None
              and results[1][1].code == code and not is_translated(games[2]))
    check("... and the one stopped halfway is not 'not started' (%s)" % gui_queue.result(results[1][1]),
          gui_queue.result(results[1][1]) == gui_queue.STOPPED)

    def refused(folder, *values, **options):
        if folder.endswith("Two"):
            raise ai_service.Declined("The AI service was not started: nothing was sent.")
        return real(folder, *values, **options)
    automatic.analyze_and_translate = refused
    try:
        results = gui_queue.translate(games, "auto", "it", "fake", lambda _m: None)
    finally:
        automatic.analyze_and_translate = real
    check("'Cancel' to the cost of one game: only that one is skipped", is_translated(games[2])
          and gui_queue.result(results[1][1]) == "The AI service was not started: nothing was sent.")


def wait(root, until, seconds=60):
    limit = time.monotonic() + seconds
    while not until() and time.monotonic() < limit:
        root.update()
        time.sleep(0.01)
    return until()


def test_windows(base):
    games = made(base, "Azure Harbor", "Empty Shelf", "Lantern Keeper")
    stores.installed_games = lambda: games
    checks.translated_games = lambda: []
    root = tk.Tk()
    try:
        app = gui.App(root)
        app.forced_backend = "fake"
        app._change_ui("en")
        window = app._installed_games()
        wait(root, lambda: window.games is not None and len(window._read) == 2)
        one = str(window.btn_choose.cget("text"))
        window.tree.selection_set("0", "1", "2")
        root.update()
        check("Installed games: with more games selected the button translates them (%s)" % window.btn_choose.cget(
            "text"), one == "Choose" and str(window.btn_choose.cget("text")) == "Translate 3 games")
        opened = []
        real = gui_queue.Window
        gui_queue.Window = lambda *values: opened.append(real(*values)) or opened[-1]
        window.confirm()
        asked = WINDOWS[-1]
        wait(root, lambda: opened)
        gui_queue.Window = real
        check("the confirmation has the names of the games", asked[0] == "Translate more games"
              and all("- " + g["name"] in asked[1] for g in games))
        end = opened[0]
        lines = [end.tree.item(i, "values") for i in end.tree.get_children()]
        check("the list at the end, with the first one to look at selected (%s)" % (lines,),
              [v[0] for v in lines] == [g["name"] for g in games] and lines[0][1] == lines[2][1] == "Translated"
              and end.tree.selection() == ("1",) and end.reason.get() and is_translated(games[2])
              and app.state.get() == "Games translated: 2 of 3.")
        end.choose()
        check("the chosen game goes in the main window", app.folder.get() == games[1]["folder"]
              and not end.top.winfo_exists() and not app._busy())
        real, theme.choose = theme.choose, lambda *values: _choose(*values) and None
        backend_of, app._backend = app._backend, lambda: "ai"
        charged = []
        for service in ("openai", "lmstudio"):
            app.ai.service = service
            gui_queue.start(app, games)
            charged.append("charges your account" in WINDOWS[-1][1])
        theme.choose, app._backend = real, backend_of
        check("an AI service that costs money: the confirmation says that it asks before each game (%s)" % charged,
              charged == [True, False] and not app._busy())
        started = []
        real, gui_queue.start = gui_queue.start, lambda _app, chosen: started.append([g["name"] for g in chosen])
        app._choose_dropped([g["folder"] for g in games])
        app._choose_dropped([games[0]["folder"]])
        gui_queue.start = real
        check("more folders dropped: all those games; one folder: that game as before",
              started == [[g["name"] for g in games]] and app.folder.get() == games[0]["folder"])
    finally:
        root.destroy()
    content = [os.path.join(games[0]["folder"], n) for n in ("data", "js", "fonts")]
    check("the folders inside one game are not more games; neither are files", drop.game_folders(content) == []
          and drop.game_folders([os.path.join(games[0]["folder"], "Game.exe"), games[1]["folder"]]) == []
          and drop.game_folders([games[0]["folder"], games[0]["folder"]]) == [games[0]["folder"]])
    with open(os.path.join(base, "setup.exe"), "wb") as f:
        f.write(b"MZ")
    two = [games[0]["folder"], games[2]["folder"]]
    check("more games next to an installer are still more games", drop.game_folders(two) == two)


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base, exist_ok=True)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    os.environ["LOCALAPPDATA"] = os.path.join(base, "appdata")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    automatic.GAME_SPACE = automatic.DATA_SPACE = 0
    steam.steam_folder = lambda: None
    theme.choose = _choose
    theme.warn = theme.inform = theme.error = lambda _g, _c, title_text, text: WINDOWS.append((title_text, text))
    gui.SETTINGS = None
    gui.App._initial_check = lambda self: None
    test_work(os.path.join(base, "work"))
    test_stops(os.path.join(base, "stops"))
    test_windows(os.path.join(base, "windows"))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
