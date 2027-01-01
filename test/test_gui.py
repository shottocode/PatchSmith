"""Automatic test of the graphical interface.

Usage: python -I test/test_gui.py <test_game_folder>
Opens the window, sets the folder, presses "Analyze and translate" with the test backend (no network),
waits for the end, checks the log, restores the originals and closes. Do not use on a real game.
It also checks the end-of-operation dialogs (one for each outcome, outcome.py), the log saved to disk in
logs/ (also with an unexpected error and its traceback) and "Create report" (the zip goes to a test folder,
never to the real Desktop). From step 5: at the first start with no saved translator, the local translator "to
install" with "Install…" and the model suited to the (simulated) graphics card; the preliminary checks (game open and
"Try again", protected folder, language, Google paused, local translator to install: the operation does not start); a
copy of the game in another folder that reuses its translations; the "Re-translate" button after the check at
startup. From step 6: "Fix translations…" (a line fixed in the window and saved: valid translation memory, Reapply on
its own) and the "Fix translations" button in the end dialog (the rest in test/test_corrections.py).
Also the notice of a newer version (once a day, turned off and on again) and the "Update" button, and "Installed games…"
(a fake list of installed games: search, keyboard, choice, no games) with the main window at its minimum size.
Game profile, translation memory and settings go to the PATCHSMITH_DATA folder (test/run_all.py creates a temporary
one); without it, to "data-gui-test" next to the test game: never among PatchSmith's real data. The settings that
were already in that folder are put back as they were at the end (even if PATCHSMITH_DATA points to the real data).
"""
import glob
import datetime
import json
import os
import shutil
import sys
import threading
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["PATCHSMITH_UPDATES"] = "0"  # no network: the window does not ask for a newer version

import tkinter as tk  # noqa: E402
from tkinter import ttk  # noqa: E402

import fake_web_game  # noqa: E402
from patchsmith import (auto as automatic, checks, github, interruption, outcome, gui, gui_games, ollama, progress,
                        project, report, steam, stores, theme, ui_language, updater)  # noqa: E402

# the expected title of the "Analyze and translate" end dialog for each outcome
TITLES = {"OK": "Translation installed", "PARTIAL": "Translation partially installed",
          "NOTHING_TO_DO": "Nothing to do", "OFFICIAL": "The game already has your language",
          "NOT_SUPPORTED": "Game not yet supported", "ANTICHEAT": "Game with anti-cheat",
          "GAME_OPEN": "The game is open", "TRANSLATOR_BLOCKED": "Translation interrupted",
          "TRANSLATOR_MISSING": "Translator not ready", "ALREADY_ORIGINAL": "Game already original",
          "PERMISSIONS": "Locked files", "WRONG_FOLDER": "Wrong folder",
          "ERROR": "Operation failed"}
WINDOWS = []  # (title, text, buttons) of the choice dialogs shown by the interface
CHECKS = []


def check(name, condition):
    CHECKS.append(bool(condition))
    print("%s: %s" % (name, "OK" if condition else "NO"))


def _choose(_g, _c, title_text, text, buttons, kind="info"):
    WINDOWS.append((title_text, text, list(buttons)))
    print("WINDOW:", title_text, "|", " ".join(text.split())[:160], "|", [p for p, _ in buttons])
    return None  # like closing with OK: no action


WARNINGS = []  # titles of the warning dialogs


def _inform(_g, _c, title_text, text):
    WARNINGS.append(title_text)
    print("WARNING:", title_text, "|", " ".join(text.split())[:200])


def main(folder):
    # the warning dialogs and the questions would wait for a click: they are printed, and questions are answered "no"
    theme.inform = _inform
    theme.warn = theme.error = theme.inform
    theme.ask = lambda _g, _c, title_text, text: print("QUESTION (answer: no):", title_text) or False
    theme.choose = _choose
    gui.show_file = lambda _p: None
    reports = os.path.join(os.path.dirname(os.path.abspath(folder)), "reports-gui-test")
    report.desktop_folder = lambda: reports  # never the real Desktop
    # the report must not copy the real logs of the live translator (components/ollama)
    ollama.folder = lambda: os.path.join(os.path.dirname(os.path.abspath(folder)), "ollama-gui-test")
    automatic.GAME_SPACE = automatic.DATA_SPACE = 0  # the free space of the test disk does not count here
    # the graphics card (for the proposed model) is simulated: 8 GB -> Quality (7B)
    ollama.recommended_model = lambda gb=None: ("7b", "Your graphics card has 8 GB of memory: I recommend the "
                                                  "Quality model (7B).")
    if not os.environ.get("PATCHSMITH_DATA"):
        project.DATA_ROOT = os.path.join(os.path.dirname(os.path.abspath(folder)), "data-gui-test")
    gui.SETTINGS = None  # those of the test data folder
    settings_before = _read_bytes(gui._settings())  # the window rewrites them: they are put back at the end
    # the options of GameMaker games are in %LOCALAPPDATA%\<game name>: a test copy shares them with the real game,
    # so the test uses a folder of its own
    os.environ["LOCALAPPDATA"] = os.path.join(os.path.dirname(os.path.abspath(folder)), "appdata-gui-test")
    try:
        path, outcome_ok = _trial(folder, reports)
        _trial_saved_languages()
        _trial_live_journal()
        _trial_installed_games(os.path.dirname(os.path.abspath(folder)))
        _trial_progress()
        _trial_updates()
        _trial_update_button()
    finally:  # even if the test stops halfway
        if settings_before is None:
            if os.path.exists(gui._settings()):
                os.remove(gui._settings())
        else:
            with open(gui._settings(), "wb") as f:
                f.write(settings_before)
    settings_back = _read_bytes(gui._settings()) == settings_before
    print("settings as they were before:", "OK" if settings_back else "NO")
    outcome_ok = outcome_ok and settings_back and all(CHECKS)
    print("GUI TEST:", "OK" if outcome_ok else "FAILED")
    return path, outcome_ok


def _wait_for(app, root, seconds=120):
    """Waits for the end of the running job and lets the last messages (and the end dialog) arrive."""
    start = time.time()
    while (app.work is None or app.work.is_alive()) and time.time() - start < seconds:
        root.update()
        time.sleep(0.05)
    for _ in range(20):
        root.update()
        time.sleep(0.05)


def _logs():
    return sorted(glob.glob(os.path.join(glob.escape(gui.logs_folder()), "*.log")), key=os.path.getmtime)


def _read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _trial_saved_languages():
    """Folder, From and To can only be chosen (no hand-typed text); invalid saved languages (old settings) go back
    to the defaults."""
    with open(gui._settings(), "w", encoding="utf-8") as f:
        json.dump({"from": "Klingon", "to": "xx-zz", "folder": ""}, f)
    root = tk.Tk()
    try:
        app = gui.App(root)
        free_entries = [w for w in root.winfo_children()[0].winfo_children() if isinstance(w, ttk.Entry)]
        check("folder, From and To can only be chosen; invalid saved languages -> the default ones",
                  app.src_lang.get() == gui.language.label(gui.language.AUTO)
                  and app.a.get() == gui.language.label(gui.language.windows_language())
                  and free_entries and all(str(w.cget("state")) == "readonly" for w in free_entries))
    finally:
        root.destroy()
    # translator and key chosen and the window closed without doing anything else: on reopening they are still there
    root = tk.Tk()
    app = gui.App(root)
    app.translator.set(gui.TRANSLATORS["deepl"])
    app._change_translator(just_chosen=True)
    app.credential.set(" test-key:fx ")
    app._close()
    root = tk.Tk()
    try:
        app = gui.App(root)
        check("DeepL translator and key chosen, window closed: still chosen when it is reopened",
                  app._chosen == "deepl" and app.credential.get() == "test-key:fx")
    finally:
        root.destroy()


def _trial_live_journal():
    """During play: the new lines of the translator's journal summarized in the log (only those from now on)."""
    from patchsmith import xunity_service
    name = "live-game-test"
    journal = xunity_service.journal_path(name)
    os.makedirs(os.path.dirname(journal), exist_ok=True)
    lines = [{"text": "Old line", "outcome": "ok", "backend": "local", "response": "Riga vecchia"}]
    with open(journal, "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(r) + "\n" for r in lines))
    root = tk.Tk()
    try:
        app = gui.App(root)
        app._journal_read[name] = os.path.getsize(journal)  # as at the first look: the earlier history does not count
        new_lines = [{"text": "Upgrades", "outcome": "ok", "backend": "local", "response": "Potenziamenti"},
                 {"text": "Settings", "outcome": "ok", "backend": "memory", "response": "Impostazioni"},
                 {"text": "Hire {{A}} warriors", "outcome": "ok", "backend": "local",
                  "response": "Assumi {{A}} guerrieri"},
                 {"text": "Strange text", "outcome": "rejected", "backend": "local", "response": "Strange text"}]
        with open(journal, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(r) + "\n" for r in new_lines))
        app._summarize_journal(name)
        app._summarize_journal(name)  # nothing new: no extra line
        root.update()
        app._drain_queue()
        text = app.text.get("1.0", "end")
        check("while playing: new translated phrases summarized in the log (not those from the memory nor the "
                  "earlier history), only once",
                  text.count("While playing: 2 new phrases translated") == 1 and "1 left untranslated" in text
                  and "Riga vecchia" not in text)
    finally:
        root.destroy()
        os.remove(journal)


def _pump(root, until, seconds=5):
    """Lets the window work until the condition is true (or the time is up); then a little more."""
    start = time.time()
    while not until() and time.time() - start < seconds:
        root.update()
        time.sleep(0.02)
    for _ in range(10):
        root.update()
        time.sleep(0.02)


def _outside(window):
    """The texts of the buttons, fields and menus that do not fit in the window, or that are narrower than their
    text."""
    window.update()
    x, y, wrong = window.winfo_rootx(), window.winfo_rooty(), []

    def visit(w):
        for child in w.winfo_children():
            if isinstance(child, tk.Toplevel) or not child.winfo_viewable():
                continue
            if isinstance(child, (ttk.Button, ttk.Combobox, ttk.Entry)) and (
                    child.winfo_rootx() < x or child.winfo_rooty() < y
                    or child.winfo_rootx() + child.winfo_width() > x + window.winfo_width()
                    or child.winfo_rooty() + child.winfo_height() > y + window.winfo_height()
                    or isinstance(child, ttk.Button) and child.winfo_width() < child.winfo_reqwidth()):
                wrong.append(str(child.cget("text")) if isinstance(child, ttk.Button) else str(child))
            visit(child)
    visit(window)
    return wrong


def _trial_installed_games(base):
    """"Installed games…": the window with the (fake) installed games, the search, the keyboard, the folder in the field
    as with "Browse…"; and the main window that still fits at its minimum size, in every language."""
    names = ["Azure Harbor", "Lantern Keeper", "Moonlit Caf\u00e9", "Stop", "Zeppelin Days"]
    shops = ["Steam", "Epic Games", "GOG", "Steam", "Ubisoft Connect"]
    games = [{"store": s, "name": n, "folder": os.path.join(base, "games", n)} for s, n in zip(shops, names)]
    answer = {"games": games}
    disk = threading.Event()  # (cleared: a disk that has to wake up)
    disk.set()

    def installed_games():
        disk.wait(20)
        if isinstance(answer["games"], Exception):
            raise answer["games"]
        return answer["games"]
    real, stores.installed_games = stores.installed_games, installed_games
    real_choice = gui.filedialog.askdirectory
    with open(gui._settings(), "w", encoding="utf-8") as f:
        json.dump({"version": 2, "backend": "local", "interface": "en"}, f)
    root = tk.Tk()
    try:
        app = gui.App(root)
        app.forced_backend = "fake"

        def window():
            w = app._installed_games()
            _pump(root, lambda: w.is_closed or w._waiting is None)
            return w

        def shown(w):
            return [w.tree.item(i, "values")[0] for i in w.tree.get_children()]
        misplaced = {}
        for language in ui_language.languages():
            app._change_ui(language)
            root.geometry("%dx%d" % root.minsize())
            wrong = _outside(root)
            edges = {w.winfo_rootx() + w.winfo_width() for w in (app.btn_games, app.btn_report, app.btn_restore)}
            aligned = len({(w.winfo_rooty(), w.winfo_height()) for w in (
                app.folder_entry, app.btn_browse, app.btn_games)}) == 1 and len(edges) == 1
            w = window()
            wrong += _outside(w.top)
            w.close()
            if wrong or not aligned or app.folder_entry.winfo_width() < 250:
                misplaced[language] = (wrong, aligned, app.folder_entry.winfo_width())
        app._change_ui("en")
        check("main window at its minimum size, in every language: everything inside, 'Installed games…' level with "
              "'Browse…' and with the right edge (%s)" % (misplaced or "all right"), not misplaced)

        gui.filedialog.askdirectory = lambda **_k: games[4]["folder"].replace(os.sep, "/")
        app._browse()
        browsed = app.folder.get()
        w = window()
        check("Installed games: the names as they are, each with its store, the game already in the field selected, "
              "'Choose' ready",
              shown(w) == names and w.tree.selection() == ("4",) and browsed == games[4]["folder"]
              and w.btn_choose.instate(["!disabled"]) and w.top.title() == "Installed games"
              and [w.tree.item(i, "values")[1] for i in w.tree.get_children()] == shops)
        w.search.set("caf  MOON")
        found = shown(w)
        w.search.set("steam az")
        by_store = shown(w)
        w.search.set("nothing like this")
        nothing = (shown(w), str(w.message.cget("text")), w.message.winfo_manager(), w.btn_choose.instate(["disabled"]))
        w.confirm()  # Enter with nothing found: nothing happens
        still_open = not w.is_closed
        w._esc()
        check("Installed games: search without accents, capitals or order, also by store; nothing found is said; Esc "
              "empties the search", found == ["Moonlit Caf\u00e9"] and by_store == ["Azure Harbor"]
              and nothing == ([], "No game with this name.", "grid", True) and still_open
              and shown(w) == names and not w.is_closed and not w.message.winfo_manager())
        w.close()
        real_states = checks.translated_games
        extra = os.path.join(base, "games", "Chosen by hand")
        late = threading.Event()
        checks.translated_games = lambda: late.wait(20) and [
            (os.path.join(games[1]["folder"], "app"), "translated", "it"), (games[3]["folder"], "updated", "it"),
            (games[3]["folder"], "translated", "it"), (games[2]["folder"], "removed", "it"),
            (extra, "translated", "it")]
        real_target, app._target_lang = app._target_lang, lambda: "it"
        try:
            w = window()
            w._select(3)
            before = [w.tree.item(i, "values")[2] for i in w.tree.get_children()]
            late.set()
            _pump(root, lambda: w._waiting_states is None)
            rows = [w.tree.item(i, "values") for i in w.tree.get_children()]
            chosen_name = w.tree.item(w.tree.selection()[0], "values")[0]
            w.search.set("translated")
            by_state = shown(w)
            w.close()
            app._change_ui("it")
            w = window()
            _pump(root, lambda: w._waiting_states is None)
            in_italian = [w.tree.item(i, "values")[2] for i in w.tree.get_children()]
            app._change_ui("en")
        finally:
            checks.translated_games, app._target_lang = real_states, real_target
            late.set()
        check("Installed games: the list first, then which ones are translated, updated or lost the translation, also "
              "those chosen with 'Browse…'; the selection stays (%s)" % rows, before == [""] * 5 and [
                  (r[0], r[2]) for r in rows] == [
                  ("Azure Harbor", ""), ("Chosen by hand", "Translated"), ("Lantern Keeper", "Translated"),
                  (names[2], "Translation lost"), ("Stop", "Game updated"), ("Zeppelin Days", "")]
              and rows[1][1] == "Other folder" and chosen_name == "Stop"
              and by_state == ["Chosen by hand", "Lantern Keeper"]
              and in_italian == ["", "Tradotto", "Tradotto", "Traduzione persa", "Gioco aggiornato", ""])
        official = {"1": "italian", "2": "english", "4": "italian"}

        def data_of(appid):
            if appid == "5":
                raise steam.SteamError("damaged")
            return {"common": {"supported_languages": {official[appid]: {"supported": "true"}}}} \
                if appid in official else None
        real_data, steam._find_info = steam._find_info, data_of
        real_target, app._target_lang = app._target_lang, lambda: "it"
        late.clear()
        checks.translated_games = lambda: late.wait(20) and [
            (games[1]["folder"], "translated", "it"), (games[3]["folder"], "updated", "it"),
            (games[4]["folder"], "translated", "fr")]
        answer["games"] = [dict(g, appid=str(i + 1)) for i, g in enumerate(games)]
        w.close()
        try:
            w = window()
            w.check_to_translate.invoke()  # before the states
            w._select(shown(w).index("Lantern Keeper"))
            late.set()
            _pump(root, lambda: w._waiting_states is None)
            gone = shown(w), w.tree.selection(), w.btn_choose.instate(["disabled"])
            w.check_to_translate.invoke()
            rows = {v[0]: v[2] for v in (w.tree.item(i, "values") for i in w.tree.get_children())}
            there = w.check_to_translate.winfo_manager(), str(w.check_to_translate.cget("text"))
            w.check_to_translate.invoke()
            left = shown(w)
            w.tree.focus_force()
            w.tree.event_generate("<Control-a>")
            root.update()
            all_of_them = str(w.btn_choose.cget("text"))
            w.search.set("harbor")
            hidden = shown(w), str(w.message.cget("text"))
            w.close()
            answer["games"] = answer["games"][:1]
            checks.translated_games = lambda: []
            w = window()
            w.check_to_translate.invoke()
            only_that = shown(w), str(w.message.cget("text"))
            w.close()
            answer["games"] = games
            w = window()
            others = w.check_to_translate.winfo_manager(), {w.tree.item(i, "values")[2] for i in w.tree.get_children()}
        finally:
            late.set()
            steam._find_info, app._target_lang = real_data, real_target
            checks.translated_games, answer["games"] = real_states, games
        check("Installed games: whether the Steam games are already in the chosen language, if Steam's data say it (%s)"
              % rows, rows == {"Azure Harbor": "Already in Italian", "Lantern Keeper": "Translated", names[2]: "",
                               "Stop": "Game updated", "Zeppelin Days": "Translated (French)"})
        check("Installed games: the selected one translated meanwhile and hidden: no other one in its place (%s)"
              % (gone,), gone == (names[2:], (), True))
        check("Installed games: without those already in that language, and Ctrl+A for all the others (%s)" % left,
              there == ("pack", "Hide those already in Italian") and left == names[2:]
              and all_of_them == "Translate 3 games" and hidden == ([], "No game with this name.")
              and only_that == ([], "All these games are already in Italian."))
        check("Installed games: games of which nothing is known: no language, nothing to hide", others == ("", {""}))
        w._esc()
        check("Installed games: Esc with an empty search closes, and the folder stays as it was", w.is_closed
              and not w.top.winfo_exists() and app.folder.get() == browsed)

        chosen = []
        for way in ("enter in the search", "enter in the list", "double click", "button"):
            app.folder.set("")
            w = window()
            w.top.focus_force()
            if way == "enter in the search":
                w.search.set("azure")
                w.search_entry.focus_force()
                w.search_entry.event_generate("<Return>")
            elif way == "enter in the list":
                w.search_entry.focus_force()
                w.search_entry.event_generate("<Down>")
                root.update()
                w.tree.event_generate("<Down>")
                w.tree.event_generate("<Return>")
            elif way == "double click":
                x, y, width, height = w.tree.bbox("3")
                for event in ("<ButtonPress-1>", "<ButtonRelease-1>", "<ButtonPress-1>"):  # (then it is closed)
                    w.tree.event_generate(event, x=x + 5, y=y + height // 2)
            else:
                w._select(2)
                root.update()
                w.btn_choose.invoke()
            root.update()
            chosen.append(app.folder.get() if w.is_closed else None)
        check("Installed games: Enter in the search and in the list, double click and 'Choose' put the folder in the "
              "field and close (%s)" % [os.path.basename(c or "") for c in chosen],
              chosen == [games[i]["folder"] for i in (0, 1, 3, 2)])
        disk.clear()
        app._installed_games().close()  # before the list is there
        w = app._installed_games()
        w.search.set("lantern")
        _pump(root, lambda: False, seconds=0.3)
        waiting = str(w.message.cget("text")), w.btn_choose.instate(["disabled"]), w.is_closed
        disk.set()
        _pump(root, lambda: w._waiting is None)
        check("Installed games: while the list is being read the window answers; what was typed meanwhile counts (%s)"
              % (waiting,), waiting == ("Looking for the installed games\u2026", True, False)
              and shown(w) == ["Lantern Keeper"])
        w.close()
        first, second = window(), app._installed_games()
        first.close()
        check("Installed games: only one window at a time", first is second)

        answer["games"] = []
        w = window()
        said = str(w.message.cget("text")), w.message.winfo_manager(), w.btn_choose.instate(["disabled"])
        w.search.set("azure")
        w.confirm()
        check("Installed games: without games the window says so", said == (gui_games.NO_GAMES, "grid", True)
              and str(w.message.cget("text")) == said[0] and not w.is_closed)
        w.close()

        answer["games"] = ValueError("test")
        windows = len(WINDOWS)
        app.btn_games.invoke()
        _pump(root, lambda: len(WINDOWS) > windows)
        check("Installed games: an unexpected error is said, and the window closes", app._games_window.is_closed
              and len(WINDOWS) == windows + 1 and WINDOWS[-1][0] == "Unexpected error")
        answer["games"] = games
        app._change_theme()  # (the window takes the colors of the moment)
        w = window()
        colors = (str(w.top.cget("background")), app.colors["background"])
        w.close()
        app._change_theme()
        check("Installed games: light and dark like the main window", colors[0] == colors[1])
    finally:
        disk.set()
        stores.installed_games, gui.filedialog.askdirectory = real, real_choice
        root.destroy()


def _trial_progress():
    """The bar while translating: it bounces in the phases without a count, fills up with the percentage and the time
    left while the texts are translated, bounces again after "Stop"; the next operation starts from scratch."""
    steps, go, now = [], [threading.Event() for _ in range(4)], [1000.0]
    texts = ["Text number %03d" % i for i in range(200)]

    def work(_folder):
        steps.append("detection")
        go[0].wait(10)
        p = progress.start(texts)
        p.clock = lambda: now[0]
        try:
            for start in range(0, 200, 50):
                p.group(texts[start:start + 50])
                now[0] += 60  # a minute for each group of 50
                if start == 50:
                    steps.append("half")
                    go[1].wait(10)
                    interruption.check()
            steps.append("counted")
        finally:
            progress.finish()
        steps.append("writing")
        go[2].wait(10)
    root = tk.Tk()
    try:
        app = gui.App(root)
        app._check_code = lambda: None

        def state():
            return str(app.bar.cget("mode")), app.progress_text.get(), bool(app.progress_label.winfo_manager())
        seen = {}
        app._start("Analyze and translate", work, stoppable=True, needs_folder=False, keep_log=False)
        _pump(root, lambda: steps == ["detection"])
        seen["before"] = state()
        go[0].set()
        _pump(root, lambda: app.progress_text.get().endswith("left"))
        seen["translating"], seen["value"] = state(), float(app.bar.cget("value"))
        go[1].set()
        _pump(root, lambda: steps[-1] == "writing")
        seen["after"] = state()
        go[2].set()
        _pump(root, lambda: not app._busy())
        seen["end"] = bool(app.bar_row.winfo_manager())
        check("window: the bar bounces, then shows how much is done and how much is left, then bounces again (%s)"
              % seen, seen["before"] == ("indeterminate", "", False)
              and seen["translating"] == ("determinate", "25% translated, about 2 minutes left", True)
              and seen["value"] == 25 and seen["after"] == ("indeterminate", "", False) and seen["end"] is False)
        del steps[:]
        for g in go:
            g.clear()
        go[0].set()
        app._start("Analyze and translate", work, stoppable=True, needs_folder=False, keep_log=False)
        _pump(root, lambda: steps[-1:] == ["half"] and app.progress_label.winfo_manager())
        shown = state()[0]
        app._stop()
        _pump(root, lambda: not app.progress_label.winfo_manager())
        stopping = state()
        go[1].set()
        _pump(root, lambda: not app._busy())
        check("window: after 'Stop' no count, and nothing is left for the next operation",
              shown == "determinate" and stopping == ("indeterminate", "", False) and progress.current() is None
              and not app.bar_row.winfo_manager())
    finally:
        interruption.reset()
        root.destroy()


def _trial_updates():
    """The notice of a newer version: asked once a day, shown only if newer, turned off and on again."""
    answers, asked, opened = ["99.0"], [], []
    real_latest, real_open = github.latest_version, gui.open_page
    github.latest_version = lambda timeout=10: asked.append(1) or answers[0]
    gui.open_page = lambda address: opened.append(address) or True
    today = datetime.date.today().isoformat()

    def settings():
        return json.loads(_read_text(gui._settings()))

    def window(saved, ready):
        """A new window with these settings; the notice's text (empty if it is not there)."""
        with open(gui._settings(), "w", encoding="utf-8") as f:
            json.dump(dict({"version": 2, "backend": "deepl"}, **saved), f)
        asked.clear()
        root = tk.Tk()
        app = gui.App(root)
        _pump(root, lambda: ready(app), seconds=2)  # (the check starts a second after opening)
        return root, app, app.news_text.get() if app.news.winfo_manager() else ""

    try:
        root, app, text = window({}, lambda a: a.news.winfo_manager())
        root.destroy()
        check("newer version: with PATCHSMITH_UPDATES=0 the window asks nothing", not asked and not text)
        kept = []
        for saved in ({}, {"ask_steam": False}):
            root, app, text = window(saved, lambda a: a.news.winfo_manager())
            app._save_settings()
            root.destroy()
            kept.append(settings()["ask_steam"])
        check("settings: the question to Steam's store stays off, if the file says so", kept == [True, False])
        os.environ["PATCHSMITH_UPDATES"] = "1"
        root, app, text = window({}, lambda a: a.news.winfo_manager())
        check("newer version: line with both numbers, and the answer remembered (%s)" % text,
              text == "PatchSmith 99.0 is out (you have %s)." % gui.__version__ and len(asked) == 1
              and settings()["updates_checked"] == today and settings()["latest_version"] == "99.0")
        app.btn_update.invoke()
        check("newer version: 'Open the download page' opens the latest release", opened == [github.DOWNLOAD_PAGE])
        app.btn_updates_off.invoke()
        off = (settings()["updates"], app.news_text.get(), app.btn_update.winfo_manager())
        app.btn_updates_off.invoke()
        _pump(root, lambda: app.btn_update.winfo_manager())
        check("newer version: 'Don't check again' turns it off, the same button turns it back on",
              off == (False, "PatchSmith will no longer check for new versions.", "") and settings()["updates"] is True
              and app.btn_update.winfo_manager() == "pack" and "99.0" in app.news_text.get())
        root.destroy()
        seen = {"updates_checked": today, "latest_version": "99.0"}
        root, app, text = window(seen, lambda a: a.news.winfo_manager())
        root.destroy()
        check("newer version: already asked today, the line is there without asking again", "99.0" in text and not asked)
        root, app, text = window(dict(seen, updates=False), lambda a: a.news.winfo_manager())
        root.destroy()
        check("newer version: turned off, nothing is asked nor shown", not text and not asked)
        answers[0] = gui.__version__
        root, app, text = window({"updates_checked": "2020-01-01"}, lambda a: a._updates_checked == today)
        root.destroy()
        check("newer version: with the latest one no line", not text and len(asked) == 1)
        answers[0] = None
        root, app, text = window({}, lambda a: False)
        root.destroy()
        check("newer version: no answer, no line and it will be asked again", not text and len(asked) == 1
              and not settings().get("updates_checked"))
    finally:
        github.latest_version, gui.open_page = real_latest, real_open
        os.environ["PATCHSMITH_UPDATES"] = "0"


def _trial_update_button():
    """"Update": downloads (here for pretend) without asking, closes the window; stopped or failed, it stays open. On
    opening, how the last update went. (The real update is in test/test_updater.py and test/test_package.py.)"""
    names = ("possible", "prepare", "launch", "take_result", "clean")
    real, real_ask = {n: getattr(updater, n) for n in names}, theme.ask
    calls, asked, answers = [], [], {"prepare": lambda: "99.0", "result": None}

    def prepare(log):
        calls.append("prepare")
        return answers["prepare"]()

    def window(result=None):
        answers["result"] = result
        with open(gui._settings(), "w", encoding="utf-8") as f:
            json.dump({"version": 2, "backend": "deepl", "updates_checked": datetime.date.today().isoformat(),
                       "latest_version": "99.0"}, f)
        calls.clear()
        root = tk.Tk()
        app = gui.App(root)
        _pump(root, lambda: app.news.winfo_manager() and "clean" in calls, seconds=3)
        return root, app

    def alive(root):
        try:
            return bool(root.winfo_exists())
        except tk.TclError:
            return False

    def press(root, app):
        calls.clear()
        app.btn_update.invoke()
        start = time.time()
        while alive(root) and time.time() - start < 3 and (
                app.work is None or app.work.is_alive() or app._operation != "update" or time.time() - start < 1):
            root.update()
            time.sleep(0.02)

    updater.possible, updater.prepare = lambda: True, prepare
    updater.launch = lambda: calls.append("launch")
    updater.take_result = lambda: answers["result"]
    updater.clean = lambda seconds=0: calls.append("clean")
    os.environ["PATCHSMITH_UPDATES"] = "1"
    try:
        root, app = window()
        texts = [w.cget("text") for w in app.news.winfo_children() if w.winfo_manager()][1:]
        theme.ask = lambda _g, _c, title_text, text: asked.append((title_text, text)) or False
        check("'Update' next to the notice, with 'What's new'; nothing starts on its own (%s)" % texts,
              texts == ["Update", "What's new", "Don't check again"] and "prepare" not in calls)

        def failed():
            raise updater.UpdateError("The downloaded file isn't the right one.")

        answers["prepare"] = failed
        press(root, app)
        check("'Update' starts without asking; if it fails, dialog with the reason and PatchSmith stays open and usable",
              alive(root) and calls == ["prepare"] and asked == [] and WINDOWS[-1][0] == "PatchSmith not updated"
              and "isn't the right one" in WINDOWS[-1][1] and app.btn_translate.instate(["!disabled"]))

        def stopped():
            raise gui.interruption.Interrupted("stopped at your request")

        answers["prepare"] = stopped
        press(root, app)
        check("'Update' stopped: PatchSmith has not changed", alive(root) and calls == ["prepare"]
              and app.state.get() == "Update stopped: PatchSmith hasn't changed.")
        asked.clear()
        theme.ask = lambda _g, _c, title_text, text: asked.append((title_text, text)) or False
        closing = threading.Event()
        app.work, app._operation = threading.Thread(target=closing.wait, daemon=True), "update"
        app.work.start()
        app._close()
        closing.set()
        app.work.join()
        theme.ask = lambda *_a: True
        check("closing the window during the update: it says that the version you have stays (%s)" % asked,
              alive(root) and len(asked) == 1 and "the version you have stays" in asked[0][1])
        answers["prepare"] = lambda: None
        press(root, app)
        check("'Update' with the latest version already there: it says so and the notice goes away",
              alive(root) and calls == ["prepare"] and not app.news.winfo_manager())
        root.destroy()
        root, app = window()
        answers["prepare"] = lambda: "99.0"
        press(root, app)
        check("'Update': the new version ready, the window closes for the files to be replaced",
              calls == ["prepare", "launch"] and not alive(root))
        root, app = window({"ok": True, "error": "", "detail": ""})
        done = app.state.get()
        root.destroy()
        warnings = len(WARNINGS)
        root, app = window({"ok": False, "error": "in_use", "detail": "docs"})
        root.destroy()
        check("opened again after an update: it says how it went, and deletes what was left",
              done == "PatchSmith has been updated to version %s." % gui.__version__
              and WARNINGS[warnings:] == ["PatchSmith not updated"] and calls == ["clean"])
        with open(os.path.join(gui.logs_folder(), "20260101-000000-a-game.log"), "w", encoding="utf-8") as f:
            f.write("a log of the game")
        logs = [p for p in report.game_logs(["a-game"]) if p.endswith("-update.log")]
        check("the update that didn't succeed is among the logs of \"Create report\", with the game's (%d)" % len(logs),
              len(logs) == 1 and "in_use docs" in open(logs[0], encoding="utf-8").read())
    finally:
        theme.ask = real_ask
        for n in names:
            setattr(updater, n, real[n])
        os.environ["PATCHSMITH_UPDATES"] = "0"


def _trial(folder, reports):
    root = tk.Tk()
    app = gui.App(root)
    start = time.time()
    while app.local_model.get() != gui.LOCAL_MODELS["7b"] and time.time() - start < 5:
        root.update()  # (the model suited to the graphics card comes from a thread)
        time.sleep(0.02)
    check("first start without a saved translator: 'Local translator' to install with 'Install…' and the model "
              "suited to the graphics card (7B with 8 GB)", app.translator.get() == gui.TRANSLATORS["local"]
              and app._chosen == "local" and app.translator_status.cget("text") == "to install"
              and app.btn_install.winfo_manager() == "pack" and app.local_model.get() == gui.LOCAL_MODELS["7b"])
    app.folder.set(folder)
    app.forced_backend = "fake"  # test translator, not in the menu
    app._translate()
    # while it works: no second job, no change of translator or installation halfway
    first = app.work
    app._start("Second job", lambda _c: None)
    one_job = app.work is first and all(w.instate(["disabled"]) for w in (
        app.btn_install, app.translator_choice, app.model_choice, app.btn_translate, app.btn_report))
    print("one job at a time, controls disabled:", "OK" if one_job else "NO")
    _wait_for(app, root)
    log_file = app.text.get("1.0", "end")
    state = app.state.get()
    outcome_ok = "Done. Start the game" in log_file and "ERROR" not in log_file and one_job \
        and app.translator_choice.instate(["!disabled", "readonly"])
    print("state:", state)
    print("\n".join(log_file.strip().splitlines()[-6:]))

    # end dialog and log on disk
    check("end dialog 'Translation installed' also for a web game, with the summary",
              WINDOWS and WINDOWS[-1][0] == "Translation installed" and "Translated texts:" in WINDOWS[-1][1])
    saved_items = _logs()
    text = _read_text(saved_items[-1]) if saved_items else ""
    check("log saved to disk (logs/YYYYMMDD-HHMMSS-<game>.log) with the operation and the outcome",
              saved_items and "Analysis and translation" in text and "Done. Start the game" in text
              and "Result: OK" in text and os.path.basename(saved_items[-1])[:8].isdigit())

    # a dialog for each outcome, with its title
    app._operation = "translate"
    wrong_seeds = []
    for code, expected in TITLES.items():
        before = len(WINDOWS)
        app._show_outcome("Analysis and translation", outcome.Outcome(code, "Test reason.", engine="gamemaker",
                                                              written=code in ("OK", "PARTIAL"), translated_items=3,
                                                              remaining=1 if code == "PARTIAL" else 0,
                                                              remaining_examples=["Quit"]))
        if len(WINDOWS) != before + 1 or WINDOWS[-1][0] != expected or "smith.py" in WINDOWS[-1][1]:
            wrong_seeds.append(code)
    check("dialog title for each outcome%s" % (": wrong " + ", ".join(wrong_seeds) if wrong_seeds else ""),
              not wrong_seeds)
    windows = len(WINDOWS)
    app._show_outcome("Analysis and translation", outcome.Outcome("NOT_SUPPORTED", actions=["experimental"],
                                                             extra={"detected_engine": "RenPy"}))
    check("unsupported engine with text files: question about the experimental translation",
              len(WINDOWS) == windows + 1 and WINDOWS[-1][0] == "Engine not yet supported"
              and "RenPy" in WINDOWS[-1][1] and ("Yes", "experimental") in WINDOWS[-1][2])
    reason = "The game's files are packed in one archive (app.asar), which PatchSmith cannot open yet."
    app._show_outcome("Analysis and translation", outcome.Outcome("NOT_SUPPORTED", reason, actions=["experimental"],
                                                             extra={"left_in": "app.asar"}))
    check("game packed in an archive with other files with text: the question says why and what stays in the original",
              len(WINDOWS) == windows + 2 and WINDOWS[-1][0] == "Game not yet supported"
              and WINDOWS[-1][1].startswith(reason) and "stays in the original language" in WINDOWS[-1][1]
              and ("Yes", "experimental") in WINDOWS[-1][2])

    # GameMaker YYC: before changing the game's program, the consent; the answer decides how the translation starts
    started, asked, states, was = [], [], [], (app._translate, theme.choose)
    app._translate = lambda **k: started.append((k["consent"], k["regenerate"], k["reuse"], k["shared"], k["force"]))
    app._translate_choices = {"force": False, "translate_anyway": False, "shared": "a file"}
    for others, answer in ((True, "yes"), ("experimental", "files"), (True, "files"), (False, None)):
        theme.choose = lambda _g, _c, title_text, text, buttons, kind, a=answer: asked.append(buttons) or a
        app._show_outcome("Analysis and translation", outcome.Outcome(
            "NOT_SUPPORTED", "The question.", extra={"change_program": True, "other_files": others, "regenerate": True,
                                                     "reuse": "a profile"}))
        states.append(app.state.get())
    app._translate, theme.choose = was
    app._translate_choices = {"force": False, "translate_anyway": False, "shared": None}
    check("texts inside the game's program: yes, only the other files, or nothing at all, with the same choices",
          started == [(c, True, "a profile", "a file", force) for c, force in (
              (True, False), (None, True), (None, False))]
          and [v for _, v in asked[0]] == ["yes", "files"] and [v for _, v in asked[3]] == ["yes", None])
    check("after that question, without a yes: the window no longer waits for an answer",
          "waiting" in states[0] and states[3] == "Analysis and translation: Not started.")

    # that answer is only for that game: the next one, translated from the button of a window, asks again
    works, real_start, real_work = [], app._start, automatic.analyze_and_translate
    app._start = lambda _d, work, **_k: works.append(work)
    automatic.analyze_and_translate = lambda *_a, **k: ("a profile", True, {"outcome": outcome.Outcome("OK")})
    try:
        for consent in (True, None, False):
            app._translate(consent=consent)
        after = [app._choices(w(folder))["consent"] for w in works]
        other = app._choices(outcome.Outcome("TRANSLATOR_MISSING", "Test"))["consent"]
        app._translate(consent=None)  # (then the translator is missing, or has to be installed)
        missing = outcome.Outcome("TRANSLATOR_MISSING", "Test")
        refused = [app._choices(missing)["consent"]]
        here, app._last_folder = app._last_folder, os.path.join(folder, "another game")
        refused.append(app._choices(missing)["consent"])
        app._last_folder = here
        app._translate()
        refused.append(app._choices(missing)["consent"])
    finally:
        automatic.analyze_and_translate = real_work
        app._start = real_start
        app._translate_choices = {"force": False, "translate_anyway": False, "shared": None}
    check("the yes to change a program is not remembered for another game; the no stays with its outcome",
          after == [False, None, False] and other is False and "consent" not in app._translate_choices)
    check("the no also stays if the translation stops on an error, only for that game and until the next translation",
          refused == [None, False, False])

    # unexpected error during the job: dialog with the type, traceback in the log on disk
    real = automatic.analyze_and_translate

    def faulty(*_a, **_k):
        return {}["game_folder"]

    automatic.analyze_and_translate = faulty
    try:
        app._translate()
        _wait_for(app, root)
    finally:
        automatic.analyze_and_translate = real
    text = _read_text(_logs()[-1])
    check("unexpected error: 'Unexpected error' dialog with the type and 'Create report'",
              WINDOWS[-1][0] == "Unexpected error" and "KeyError" in WINDOWS[-1][1]
              and ("Create report", "create_report") in WINDOWS[-1][2])
    check("unexpected error: in the log on disk with the traceback",
              "Traceback (most recent call last)" in text and "KeyError: 'game_folder'" in text
              and "in faulty" in text)

    # error in a window command (report_callback_exception): log and dialog
    windows = len(WINDOWS)
    root.after(0, lambda: 1 / 0)
    for _ in range(10):
        root.update()
        time.sleep(0.02)
    text = _read_text(_logs()[-1])
    check("error in a window command: in the log on disk and in a dialog",
              "ZeroDivisionError" in text and "Traceback" in text and len(WINDOWS) == windows + 1
              and WINDOWS[-1][0] == "Unexpected error")

    # after an operation without a folder (installation of the local translator) a window error still goes to the
    # 'interface' log; a permission error in a command does not offer "Try again" (it would repeat the last
    # operation on the game) nor advice about the game
    app._start("Installing the local translator", lambda _c: True, needs_folder=False, operation="install")
    _wait_for(app, root)
    windows = len(WINDOWS)

    def permissions():
        raise PermissionError(13, "Accesso negato", "C:/test/blocked.json")

    root.after(0, permissions)
    for _ in range(10):
        root.update()
        time.sleep(0.02)
    names = [os.path.basename(p) for p in _logs()]
    check("window error after installing the local translator: 'interfaccia' log, dialog without "
              "'Try again'", names[-1].endswith("-interfaccia.log") and names[-2].endswith("-traduttore-locale.log")
              and len(WINDOWS) == windows + 1 and WINDOWS[-1][0] == "Unexpected error"
              and not any(a == "close_game" for _, a in WINDOWS[-1][2]) and "Program Files" not in WINDOWS[-1][1])

    # an error while looking for the game profile for the log name does not leave the buttons disabled
    real = automatic.find_profile

    def broken_profile(_c):
        raise AttributeError("'list' object has no attribute 'get'")

    automatic.find_profile = broken_profile
    try:
        app._start("Log test", lambda _c: True)
        _wait_for(app, root)
    finally:
        automatic.find_profile = real
    check("log: a damaged profile does not block the operation (buttons active again, log open)",
              app.btn_translate.instate(["!disabled"]) and "Log test" in _read_text(_logs()[-1]))

    # "Use the local translator" after an error (which has no choices in the outcome): Analyze and translate again
    # with the same choices as last time (e.g. "Translate anyway")
    calls, chosen = [], app.translator.get()
    app._translate = lambda **kw: calls.append(kw)
    app._local_ready = lambda: True
    app._change_translator = lambda first=False: None
    app._translate_choices = {"force": True, "translate_anyway": True}
    try:
        app._action("use_local", outcome.Outcome("TRANSLATOR_MISSING", "Test", actions=["install_local"]))
    finally:
        del app._translate, app._local_ready, app._change_translator
        app._translate_choices = {"force": False, "translate_anyway": False}
        app.translator.set(chosen)
    check("'Use the local translator' after an error: same choices as the last Analyze and translate",
              calls == [{"force": True, "translate_anyway": True, "consent": False}])

    _trial_check(app, root, folder)
    _trial_symptoms(app, root, folder)
    _trial_retranslate(app, root)
    _trial_preflight(app, root, folder)
    _trial_install(app, root)
    _trial_fixes(app, root, folder)

    # restore from the window: outcome OK, 'Originals restored'
    app._restore(ask=False)
    _wait_for(app, root)
    check("restore: 'Originals restored' dialog", WINDOWS[-1][0] == "Originals restored")

    # Create report: zip in the test folder (instead of the Desktop) with the operation's log
    already_present = set(glob.glob(os.path.join(glob.escape(reports), "*.zip")))  # from a previous run
    app._create_report()
    _wait_for(app, root)
    created = sorted(set(glob.glob(os.path.join(glob.escape(reports), "*.zip"))) - already_present)
    names = zipfile.ZipFile(created[0]).namelist() if created else []
    check("Create report: 'Report generated' dialog and zip with the logs (also that of the window error), "
              "profile and settings", WINDOWS[-1][0] == "Report generated" and len(created) == 1
              and any(n.startswith("logs/") and n.endswith("-lantern-keeper.log") for n in names)
              and any(n.endswith("-interfaccia.log") for n in names)
              and "settings.json" in names and any(n.startswith("profile/") for n in names))

    # Desktop that cannot be written to (e.g. controlled folder access): the report goes to the logs
    blocked = os.path.join(reports, "not-a-folder")
    open(blocked, "w").close()  # a file instead of the folder: nothing can be written inside
    already_present = set(glob.glob(os.path.join(glob.escape(gui.logs_folder()), "*.zip")))
    report.desktop_folder = lambda: blocked
    try:
        app._create_report()
        _wait_for(app, root)
    finally:
        report.desktop_folder = lambda: reports
        os.remove(blocked)
    fallback = sorted(set(glob.glob(os.path.join(glob.escape(gui.logs_folder()), "*.zip"))) - already_present)
    check("Create report with the Desktop blocked: report in the logs folder, 'Report generated' dialog",
              len(fallback) == 1 and WINDOWS[-1][0] == "Report generated" and fallback[0] in WINDOWS[-1][1])
    for p in fallback:  # it does not stay among the test data
        os.remove(p)

    automatic.restore(folder, print)
    path = automatic.find_profile(folder)
    root.destroy()
    return path, outcome_ok


def _trial_symptoms(app, root, folder):
    """"Something wrong?": the list of what the player can see in the game, and what each choice opens."""
    from patchsmith import symptoms
    opened, asked, answers = [], [], []
    real = theme.choose, app._fix, app._glossary, app._restore

    def choose(_g, _c, title_text, text, buttons, kind="info", column=False):
        asked.append((title_text, text, [v for _, v in buttons], column))
        return answers.pop(0) if answers else None

    app._fix = lambda filter_=None: opened.append(("fix", filter_))
    app._glossary = lambda: opened.append("glossary")
    app._restore = lambda ask=True: opened.append("restore")
    theme.choose = choose
    try:
        answers[:] = ["wrong"]
        app._symptoms()
        answers[:] = ["names"]
        app._symptoms()
        answers[:] = []
        app._symptoms()
        check("Something wrong?: the list, one below the other; wrong phrases and names open their windows, closing "
              "it does nothing", opened == [("fix", None), "glossary"] and len(asked) == 3 and all(
                  a[0] == "Something wrong?" and a[2] == [s for _, s in symptoms.SYMPTOMS] and a[3] for a in asked))
        work = app.work
        answers[:] = ["original"]
        app._symptoms()
        _wait_for(app, root)
        check("Something wrong? The game is still in its original language: looked for, put back in the game, and how "
              "to see it (%s)" % (asked[-1][:2],), app.work is not work and asked[-1][0] == "Translation reapplied"
              and asked[-1][1].startswith("PatchSmith found nothing wrong") and "Start the game" in asked[-1][1])
        from patchsmith.outcome import Outcome
        before = Outcome("OK", "", extra={"checks": [], "to_do": 5, "game": "x",
                                          "profile": automatic.find_profile(folder)})
        app.check_outcomes = [before]
        app._update_check_line()
        answers[:] = ["crash", "restore"]
        app._symptoms()
        _wait_for(app, root)
        check("Something wrong? The line of the after-play check is the one of now (%s)" % app.check_status.get(),
              app.check_outcomes[0] is not before and "5" not in app.check_status.get())
        check("Something wrong? The game closes: \"Restore originals\" from the same window",
              asked[-1][0] == "What to do" and "restore" in asked[-1][2] and opened[-1] == "restore")
        app.folder.set("")
        windows = len(asked)
        app._symptoms()
        check("Something wrong? without a game: it asks for the folder", len(asked) == windows)
    finally:
        theme.choose, app._fix, app._glossary, app._restore = real
        app.folder.set(folder)
    pressed = []
    for steps in (0, 2):  # Enter: the first one, or the one chosen with Tab
        def press(n=steps):
            top = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.title() == "Keys")
            buttons = [b for f in top.winfo_children() for b in f.winfo_children() if b.winfo_class() == "TButton"]
            buttons[n].focus_force()
            top.update()
            buttons[n].event_generate("<Return>")
        root.after(300, press)
        pressed.append(theme.window(root, app.colors, "Keys", "?", buttons=(("a", "a"), ("b", "b"), ("c", "c")),
                                    column=True))
    check("Enter presses the button that is chosen (%s)" % pressed, pressed == ["a", "c"])


def _trial_check(app, root, folder):
    """After-play check: check of the chosen game, at startup (without dialogs), line under the folder,
    "Last session details" with the buttons for the right game, notice that PatchSmith was updated while the window
    is open."""
    from patchsmith import checks
    # from the button, on the web game just translated: nothing to do, end dialog and line
    windows = len(WINDOWS)
    app._check()
    _wait_for(app, root)
    check("check of the chosen game: end dialog and line 'After the last session of ...'",
              len(WINDOWS) == windows + 1 and WINDOWS[-1][0] == "Check after playing"
              and app.check_status.get() == "After the last session of %s: no problem"
              % os.path.basename(os.path.normpath(folder)))
    check("check: log on disk with the result", "Check after playing" in _read_text(
        _logs()[-1]) and "Result: OK" in _read_text(_logs()[-1]))
    # at startup, with a problem to do in another game: no dialog, the line with 'Last session details'
    other = os.path.join(os.path.dirname(os.path.abspath(folder)), "Other Game")
    real = checks.check

    def fake(path, apply=True, log=print, translator=None, events=None, **_k):
        log("Check after playing: test")
        return [checks.Problem("CRASH", "error", "The game closed suddenly.", action="restore",
                                   state="to_do"),
                checks.Problem("TEMP_FILES", "info", "Removed 2 temporary files.", state="fixed")]

    real_as_outcome = checks.as_outcome
    checks.check = fake
    checks.as_outcome = lambda problems, path=None, title_text=None: real_as_outcome(problems, None, "Other Game")
    try:
        windows = len(WINDOWS)
        app._check(["fake-profile"])
        _wait_for(app, root)
    finally:
        checks.check, checks.as_outcome = real, real_as_outcome
    check("check at startup: no dialog, line '1 problem fixed, 1 to do' and 'Last session details'",
              len(WINDOWS) == windows and app.check_status.get() == "After the last session of Other Game: "
              "1 problem fixed, 1 to do" and app.btn_details.winfo_manager() == "pack")
    names = [os.path.basename(p) for p in _logs()]
    check("check at startup: 'controllo' log", names[-1].endswith("-controllo.log"))
    # Last session details: the dialog with "To do" and "Restore originals"; once chosen, it applies to that game
    app.check_outcomes[0].extra["folder"] = other
    choices, real_restore, real_choose = [], app._restore, theme.choose

    def choose(_g, _c, title_text, text, buttons, kind="info"):
        _choose(_g, _c, title_text, text, buttons, kind)
        return "restore"

    app._restore = lambda ask=True: choices.append(app.folder.get())
    theme.choose = choose
    try:
        app._check_details()
    finally:
        app._restore, theme.choose = real_restore, real_choose
        app.folder.set(folder)
    check("Last session details: 'Something to do' with 'Restore originals', for that game's folder",
              WINDOWS[-1][0] == "Something to do" and "To do:" in WINDOWS[-1][1]
              and ("Restore originals", "restore") in WINDOWS[-1][2] and choices == [os.path.normpath(other)])
    # a game that cannot be checked (unexpected error) does not stop the others: "to do" with the report
    def broken(path, apply=True, log=print, translator=None, events=None, **_k):
        if path == "broken":
            raise KeyError("game_folder")
        return []

    checks.check = broken
    try:
        app._check(["broken", "good"])
        _wait_for(app, root)
    finally:
        checks.check = real
    errors = [p for e in app.check_outcomes for p in e.extra.get("checks", []) if p["code"] == "ERROR"]
    check("check at startup: a game with an error does not stop the others (error to do, with the report)",
              len(app.check_outcomes) == 2 and len(errors) == 1 and errors[0]["action"] == "create_report"
              and "KeyError" in errors[0]["message"] and "1 to do" in app.check_status.get())
    # "Try again" in the dialog of a check (game open): the check of that game again, not the last operation done
    # (e.g. a translation)
    redone_calls, real_check = [], app._check
    app._check = lambda profiles=None, at_open=None: redone_calls.append((profiles, at_open))
    try:
        app._action("close_game", outcome.Outcome("GAME_OPEN", actions=["close_game"],
                                                extra={"checks": [], "profile": "profile-x"}))
    finally:
        app._check = real_check
    check("'Try again' after a check with the game open: redoes the check of that game, with the dialog",
              redone_calls == [(["profile-x"], False)])
    # at startup, but you have already started something: it does not start right away, the line says so; it starts
    # by itself as soon as that finishes
    work_before, finished = app.work, threading.Event()
    app.work = threading.Thread(target=finished.wait, daemon=True)
    app.work.start()
    app._check = lambda profiles=None, at_open=None: redone_calls.append((profiles, at_open))
    try:
        redone_calls.clear()
        app._start_initial_check(["fake-profile"])
        line = app.check_status.get()
        for _ in range(10):
            root.update()
            time.sleep(0.02)
        during = list(redone_calls)
        finished.set()
        start = time.time()
        while not redone_calls and time.time() - start < 4:
            root.update()
            time.sleep(0.02)
    finally:
        app._check = real_check
        app.work = work_before
    del app._check
    check("check at startup during another operation: the line says so and it starts as soon as that finishes "
              "(%s)" % redone_calls, "as soon as the current operation finishes" in line and during == []
              and redone_calls == [(["fake-profile"], None)])
    # "Create report" from the Last session details of another game: the report is for that game, with its outcome
    requested_reports, real_create_report = [], report.create
    report.create = lambda c, dest_lang=None, outcome=None, **_k: requested_reports.append((c, outcome)) or \
        os.path.join(dest_lang or "", "fake-report.zip")
    e_other = outcome.Outcome("PARTIAL", actions=["create_report"], extra={"checks": [], "folder": other})
    try:
        app._action("create_report", e_other)
        _wait_for(app, root)
    finally:
        report.create = real_create_report
        app.folder.set(folder)
    check("'Create report' from the Last session details of another game: report of that game with its outcome",
              requested_reports == [(os.path.normpath(other), e_other)])
    # PatchSmith updated while the window is open: notice, only once
    real_fingerprint = gui.code_fingerprint
    gui.code_fingerprint = lambda: ("9.9.9", 0)
    try:
        before = len(WARNINGS)
        app._start("Test", lambda _c: None, needs_folder=False, keep_log=False)
        _wait_for(app, root)
        app._start("Test", lambda _c: None, needs_folder=False, keep_log=False)
        _wait_for(app, root)
    finally:
        gui.code_fingerprint = real_fingerprint
    check("PatchSmith updated with the window open: warning to reopen it, only once",
              WARNINGS[before:] == ["PatchSmith has been updated"])


def _trial_retranslate(app, root):
    """The check at startup does not re-translate the journal's lines (the window would freeze): a
    "Re-translate N lines" button in the line, which (like "Re-translate the phrases" in the Last session details)
    redoes the check with the re-translation."""
    from patchsmith import checks
    received, real, real_as_outcome = [], checks.check, checks.as_outcome

    def fake(path, apply=True, log=print, translator=None, events=None, retranslate=True):
        received.append(retranslate)
        return [checks.Problem("SENTENCES_TO_RETRANSLATE", "warning", "While you were playing, 3 phrases were left "
                                   "untranslated.", action="retranslate", state="to_do", extra={"sentences": 3})]

    def fake_as_outcome(problems, path=None, title_text=None):
        e = real_as_outcome(problems, None, "Journal Game")
        e.extra["profile"] = path
        return e

    checks.check, checks.as_outcome = fake, fake_as_outcome
    try:
        app._check(["journal-profile"])
        _wait_for(app, root)
    finally:
        checks.check, checks.as_outcome = real, real_as_outcome
    check("check at startup: the journal's phrases are not re-translated now, 'Re-translate 3 phrases' button "
              "in the line", received == [False] and app.btn_retranslate.winfo_manager() == "pack"
              and app.btn_retranslate.cget("text") == "Re-translate 3 phrases")
    redone_calls = []
    app._check = lambda profiles=None, at_open=None, retranslate=None: redone_calls.append(
        (profiles, at_open, retranslate))
    try:
        app._retranslate()
        app._action("retranslate", app.check_outcomes[0])
    finally:
        del app._check
    check("'Re-translate' (line and Last session details): the check of that game with re-translation and dialogs",
              redone_calls == [(["journal-profile"], False, True)] * 2)
    app.check_outcomes = []
    app._update_check_line()


def _trial_preflight(app, root, folder):
    """The preliminary checks: with a problem the operation does not start (_start is not called) and the dialog
    offers the right step; then a copy of the game in another folder reuses its translations."""
    from patchsmith import limiter, system
    started, responses = [], []
    app._start = lambda description, *_a, **_k: started.append(description)
    real_choose = theme.choose

    def choose(_g, _c, title_text, text, buttons, kind="info"):
        _choose(_g, _c, title_text, text, buttons, kind)
        return responses.pop(0) if responses else None  # no answer: Cancel (or OK)

    theme.choose = choose
    real_is_open = system.game_open
    try:
        # game open: "Try again"; when cancelled nothing starts
        system.game_open = lambda _c: True
        try:
            app._translate()
            app._reapply()
            app._restore(ask=False)
        finally:
            system.game_open = real_is_open
        check("game open before Analyze and translate, Reapply and Restore: 'The game is open' with "
                  "'Try again', no operation started", started == []
                  and [f[0] for f in WINDOWS[-3:]] == ["The game is open"] * 3 and ("Try again", "retry")
                  in WINDOWS[-1][2])
        state = {"is_open": True}
        system.game_open = lambda _c: state["is_open"]
        responses[:] = ["retry"]
        try:
            app._translate()
            state["is_open"] = False  # game closed: "Try again" redoes the checks and starts
            for _ in range(15):
                root.update()
                time.sleep(0.02)
        finally:
            system.game_open = real_is_open
        check("'Try again' with the game closed: the checks again, then the operation starts",
                  started == ["Analysis and translation"])
        started.clear()
        # protected folder and wrong language: it stops, with the reason
        real_write_check = automatic.check_writable
        automatic.check_writable = lambda _c: PermissionError(13, "Accesso negato")
        try:
            app._translate()
        finally:
            automatic.check_writable = real_write_check
        check("protected folder: dialog with the reason and only OK, no operation",
                  started == [] and WINDOWS[-1][0] == "Protected game folder" and WINDOWS[-1][2] == [("OK", None)]
                  and "administrator" in WINDOWS[-1][1])
        a_before = app.a.get()
        app.a.set("Italianoo")
        try:
            app._translate()
        finally:
            app.a.set(a_before)
        check("unrecognized language in To: 'Language to check', no operation",
                  started == [] and WINDOWS[-1][0] == "Language to check" and "Italianoo" in WINDOWS[-1][1])
        # Google paused: "Install the local translator" chooses it, installs it and then repeats Analyze and translate
        chosen, app.forced_backend = app.translator.get(), None
        app.translator.set(gui.TRANSLATORS["google"])
        app._change_translator()
        limiter.Limiter("google", log=None).blocked(429, "test")
        installs = []
        app._install_local = lambda then=None, lengths=None: installs.append(then)
        try:
            app._translate()
            pause = WINDOWS[-1]
            responses[:] = ["install_local"]
            app._translate()
            after_pause = app._chosen
            windows = len(WINDOWS)
            app._translate()  # now the local translator is chosen, and it is not installed
            absent = (list(started), [f[0] for f in WINDOWS[windows:]])
            started.clear()
            # the yes to the official language (consent) translates nothing: no questions about the translator
            windows = len(WINDOWS)
            app._translate(consent=True)
            consent = (list(started), [f[0] for f in WINDOWS[windows:]])
            started.clear()
        finally:
            limiter.Limiter("google", log=None).reset()
            del app._install_local
            app.translator.set(chosen)
            app._change_translator()
            app.forced_backend = "fake"
        check("Google paused: 'Translator paused' with 'Install the local translator' and 'Continue anyway'; "
                  "chosen: local translator and installation, then Analyze and translate again",
                  started == [] and pause[0] == "Translator paused" and ("Install the local translator",
                                                                        "install_local") in pause[2]
                  and ("Continue anyway", "continue") in pause[2] and after_pause == "local"
                  and len(installs) == 1 and callable(installs[0]))
        check("local translator not installed: the game is read first, with no questions about the translator",
                  absent == (["Analysis and translation"], []))
        check("consent to the official language with the local translator to install: it starts with no questions "
                  "about the translator (no translation needed)", consent == (["Analysis and translation"], []))
    finally:
        system.game_open = real_is_open
        del app._start
        theme.choose = real_choose

    # a copy of the game (same folder name, elsewhere): "Yes, use them again" -> the original's translation memory
    copy_dir = os.path.join(os.path.dirname(os.path.abspath(folder)), "copy-gui-test",
                         os.path.basename(os.path.normpath(folder)))
    shutil.rmtree(os.path.dirname(copy_dir), ignore_errors=True)
    for p, prof in list(automatic.list_profiles()):  # (from a previous run of the test launched on its own)
        if prof.get("game_folder") and automatic._inside(prof["game_folder"], os.path.dirname(copy_dir)):
            os.remove(p)
    fake_web_game.create(copy_dir)
    original = json.load(open(automatic.find_profile(folder), encoding="utf-8"))
    entries = json.load(open(project.memory_path(original, test=True), encoding="utf-8"))
    theme.choose = lambda _g, _c, title_text, text, buttons, kind="info": (
        _choose(_g, _c, title_text, text, buttons, kind)
        or ("reuse" if title_text == "Same game already translated?" else None))
    try:
        app.folder.set(copy_dir)
        windows = len(WINDOWS)
        decided = [app._preflight("translate", lambda: None, "fake", reuse)["reuse"] for reuse in (False, "a profile")]
        check("'Same game already translated?' is not asked again after the answer", decided == [False, "a profile"]
              and len(WINDOWS) == windows)
        app._translate()
        _wait_for(app, root)
    finally:
        theme.choose = real_choose
        app.folder.set(folder)
    question = next((f for f in WINDOWS[windows:] if f[0] == "Same game already translated?"), None)
    new = automatic.find_profile(copy_dir)
    profile_copy = json.load(open(new, encoding="utf-8")) if new else {}
    copy_memory = json.load(open(project.memory_path(profile_copy, test=True), encoding="utf-8")) \
        if new else {}
    log_file = app.text.get("1.0", "end")
    check("copy of the game in another folder: 'Same game already translated?' with 'Yes, use them again'; its "
              "translations reused (new profile with the same memory)", question
              and ("Yes, use them again", "reuse") in question[2]
              and new and profile_copy.get("name") != original["name"]
              and all(copy_memory.get(k) == v for k, v in entries.items())
              and "I'm reusing the translations" in log_file
              and WINDOWS[-1][0] == "Translation installed")
    automatic.restore(copy_dir, print)


def _trial_install(app, root):
    """The installation of the local translator with an operation waiting for it: after the successful test sentence
    that operation restarts by itself; if the test fails a dialog says so and the operation does not start. Then: the
    check at startup waits for an open dialog to close (the operation chosen there would not start, one job at a
    time)."""
    from patchsmith import backend
    actual = ollama.installed, ollama.model_present, ollama.install, backend.probe_local, theme.choose
    chosen = app._model_chosen, app.local_model.get()
    redone, tests, trial_outcomes = [], [], [
        {"ok": True, "message": "ready, on the graphics card: \"Start game\" -> \"Inizia\".", "gpu": 1.0},
        {"ok": False, "message": "the translation test failed: the local translator is not responding.",
         "gpu": None}]
    ollama.installed, ollama.model_present = lambda: False, lambda _k: False
    ollama.install = lambda selected, log=print: True
    backend.probe_local = lambda model=None, log=print, **_k: tests.append(model) or trial_outcomes.pop(0)
    windows = []
    theme.choose = lambda _g, _c, title_text, _text, buttons, kind="info": windows.append(
        (title_text, [v for _, v in buttons])) or "1.8b"
    try:
        warnings = len(WARNINGS)
        app._install_local(then=lambda: redone.append("again"))
        _wait_for(app, root)
        first_result = (list(redone), app.state.get(), len(WARNINGS) - warnings)
        app._install_local(then=lambda: redone.append("again"))
        _wait_for(app, root)
    finally:
        ollama.installed, ollama.model_present, ollama.install, backend.probe_local, theme.choose = actual
    check("installation with an operation waiting: the chosen model, test sentence succeeded -> the operation "
              "restarts by itself", first_result[0] == ["again"] and "Local translator installed: ready" in
              first_result[1] and not first_result[2] and tests == ["1.8b", "1.8b"]
              and windows[0][0] == "Install the local translator?" and {"1.8b", None} <= set(windows[0][1]))
    check("test sentence failed: dialog with the reason, the waiting operation does not start",
              redone == ["again"] and WARNINGS[-1] == "Local translator test failed"
              and "not responding" in app.state.get())
    # already installed: the waiting operation runs right away; preliminary checks that fail
    # (unexpected error): it starts anyway, and the log says so
    ollama.installed, ollama.model_present = lambda: True, lambda _k: True
    immediate, real_cp = [], automatic.preflight_checks
    automatic.preflight_checks = lambda *_a, **_k: 1 / 0
    try:
        app._install_local(then=lambda: immediate.append("immediately"))
        choices = app._preflight("translate", lambda: None, "fake")
        for _ in range(10):
            root.update()
            time.sleep(0.02)
    finally:
        (ollama.installed, ollama.model_present), automatic.preflight_checks = actual[:2], real_cp
        app._model_chosen = chosen[0]
        app.local_model.set(chosen[1])
    check("local translator already installed: the waiting operation starts right away; pre-start checks "
              "failed: it starts anyway, with a line in the log", immediate == ["immediately"]
              and choices == {"reuse": None}
              and "Pre-start checks failed" in app.text.get("1.0", "end"))

    # the check at startup arrives while a dialog is open: it waits for it to close
    window = tk.Toplevel(root)
    window.grab_set()
    check_list, work = [], app.work
    app.work = None
    app._check = lambda profiles=None, **_k: check_list.append(profiles)
    try:
        app._start_initial_check(["waiting-profile"])
        for _ in range(25):
            root.update()
            time.sleep(0.02)
        during = list(check_list)
        window.grab_release()
        window.destroy()
        root.update()
        # (right after closing it still waits a moment: the choice made there starts first)
        immediate = list(check_list)
        start = time.time()
        while not check_list and time.time() - start < 3:
            root.update()
            time.sleep(0.02)
    finally:
        del app._check
        app.work = work
    check("check at startup with a dialog open: it starts only after the dialog is closed",
              during == [] and immediate == [] and check_list == [["waiting-profile"]])
    # dialog closed with a choice that starts an operation right after (e.g. "Try again"): the check does not start
    # right away, it waits for the operation to finish
    window = tk.Toplevel(root)
    window.grab_set()
    check_list[:] = []
    app.work = None
    app._check = lambda profiles=None, **_k: check_list.append(profiles)
    try:
        app._start_initial_check(["waiting-profile"])
        for _ in range(20):
            root.update()
            time.sleep(0.02)
        window.grab_release()
        window.destroy()
        finished = threading.Event()
        chosen = threading.Thread(target=finished.wait, daemon=True)
        chosen.start()
        root.after(250, lambda: setattr(app, "work", chosen))  # the operation chosen in the dialog (within 300 ms)
        start = time.time()
        while time.time() - start < 1.2:
            root.update()
            time.sleep(0.02)
    finally:
        del app._check
        finished.set()
        app.work = work
    check("dialog closed with an operation that starts right after: the check at startup waits for it to finish",
              check_list == [] and "as soon as the current operation finishes" in app.check_status.get())
    if app._pending_check:  # (in the test it must not restart later)
        root.after_cancel(app._pending_check)
        app._pending_check = None
    app.check_status.set("")


def _trial_fixes(app, root, folder):
    """"Fix translations…" (step 6): the window with the list, a translation changed in the line and "Save and apply to
    the game": the translation memory (the test translator's) stays valid JSON with the new value and Reapply starts on
    its own and changes the game's file. Then "Fix translations" in the end dialog with some texts left."""
    import hashlib
    app.folder.set(folder)
    texts_file = os.path.join(folder, *fake_web_game.TEXTS_FILE.split("/"))
    with open(texts_file, "rb") as f:
        before = hashlib.sha256(f.read()).hexdigest()
    window = app._fix()
    lines = len(window.tree.get_children()) if window else 0
    window._go_to("Start a new game")
    window.translation_text.delete("1.0", "end")
    window.translation_text.insert("1.0", "Nuova partita (corretta)")
    for _ in range(5):
        root.update()
    cell = window.tree.item(window.tree.selection()[0], "values")[1]
    window.save()
    _wait_for(app, root)
    profile = json.load(open(automatic.find_profile(folder), encoding="utf-8"))
    try:
        memory = json.load(open(project.memory_path(profile, test=True), encoding="utf-8"))
    except ValueError:
        memory = {}
    with open(texts_file, "rb") as f:
        after = f.read()
    check("Fix translations: window with the list, line changed and saved: valid memory with the new value, "
              "Reapply on its own that changes the game's file", lines > 10 and cell == "Nuova partita (corretta)"
              and memory.get("Start a new game") == "Nuova partita (corretta)"
              and hashlib.sha256(after).hexdigest() != before and "Nuova partita (corretta)" in after.decode("utf-8")
              and WINDOWS[-1][0] == "Translation reapplied" and not window.top.winfo_exists())
    windows = len(WINDOWS)
    app._show_outcome("Analysis and translation", outcome.Outcome("PARTIAL", written=True, translated_items=3,
                                                             remaining=1, remaining_examples=["Quit"]))
    check("end dialog with texts left: 'Fix translations' button",
              len(WINDOWS) == windows + 1 and ("Fix translations", "fix") in WINDOWS[-1][2])


def _read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    path, outcome_ok = main(sys.argv[1])
    print("profile used:", path)
    sys.exit(0 if outcome_ok else 1)
