"""Tests of "Try 20 phrases" (trial.py), without games, network or downloads: which texts are chosen, the fake games of
each engine that stay as they were (also when they are already translated), the errors, the command line and the window.

Usage: python -I test/test_trial.py <empty_temp_folder>
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_added_language as added  # noqa: E402
import test_first_use as first  # noqa: E402  (the fake games of each engine, with a fake translator)
import test_paths as paths  # noqa: E402
from patchsmith import adapter_unity, ai_service, auto as automatic, backend, cli, gui, gui_trial  # noqa: E402
from patchsmith import interruption, official_language, outcome, project, trial  # noqa: E402

OUTCOMES = []
WATCHED = {"folder": None, "writes": []}  # what is written under a folder, also if it is put back right after


def _watch(event, arguments):
    folder = WATCHED["folder"]
    if folder is None or not (event == "open" or event.startswith(("os.", "shutil."))):
        return
    if event == "open":
        mode, flags = arguments[1], arguments[2] or 0
        writes = isinstance(mode, str) and any(c in mode for c in "wax+") or \
            mode is None and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)
    else:
        writes = event in ("os.rename", "os.remove", "os.mkdir", "os.rmdir", "os.truncate", "os.utime", "os.chmod",
                           "os.link", "os.symlink")
    if writes and any(isinstance(a, str) and os.path.abspath(a).startswith(folder) for a in arguments[:2]):
        WATCHED["writes"].append((event, arguments[0]))


sys.addaudithook(_watch)


def try_watched(folder, *arguments, **options):
    """(result of the trial, what it wrote under the folder of the game)."""
    WATCHED.update(folder=os.path.abspath(folder), writes=[])
    try:
        return automatic.try_phrases(folder, *arguments, **options), WATCHED["writes"]
    finally:
        WATCHED["folder"] = None


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def silent(_):
    pass


def data_files():
    """What PatchSmith has saved: the profiles, the translations, the settings (not what it has read in the data of an
    Unreal game, which the translation will use)."""
    read = os.path.join("memory", "unreal") + os.sep
    return {k: v for k, v in paths.fingerprints(automatic.data_folder()).items() if not k.startswith(read)}


def test_choice():
    menu = ["Play", "Options", "Level 1", "Level 2", "Level 3", "Exit", "12", "{0}", "x" * 300, "Save", "Load"]
    story = ["The dragon number %s sleeps under the mountain." % w for w in (
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
        "eighteen nineteen twenty twenty-one twenty-two twenty-three twenty-four twenty-five").split()]
    chosen = trial.choose(menu + story)
    check("chosen: 20 phrases, 4 of them short, in the order of the game and from its beginning to its end",
          len(chosen) == trial.HOW_MANY and len([t for t in chosen if t in menu]) == trial.LABELS
          and chosen == [t for t in menu + story if t in chosen] and chosen[-1] == story[-1] and story[0] in chosen)
    check("chosen: no numbers, codes, very long texts, nor the same text with another number",
          not {"12", "{0}", "x" * 300, "Level 2", "Level 3"} & set(chosen) and chosen == trial.choose(menu + story))
    check("a game with few texts, or only with short ones: those there are",
          trial.choose(["Play", "Exit"]) == ["Play", "Exit"] and len(trial.choose(menu)) == 7 and trial.choose([]) == []
          and len(trial.choose(["Word" + chr(97 + i) * 3 for i in range(26)])) == trial.HOW_MANY)
    japanese = ["ドラゴンは山の下で眠っている。" + "あいうえおかきくけこ"[i] for i in range(10)] + ["はい", "いいえ"]
    check("the languages without spaces have sentences too", len(trial.choose(japanese, 6)) == 6
          and len([t for t in trial.choose(japanese, 6) if len(t) > 5]) == 4)
    pages = ["Page %s. " % (chr(97 + i % 26) * (i // 26 + 1)) + "The old king told the same story. " * (7 + i % 5)
             for i in range(300)]
    chosen = trial.choose(["Play", "Exit"] + pages)
    check("a game with only long texts: the shortest of them, with the few labels", len(chosen) == trial.HOW_MANY
          and chosen[:2] == ["Play", "Exit"] and sorted(map(len, chosen[2:])) == sorted(map(len, pages))[:18])
    started = time.time()
    trial.choose(["%s %s sees the gate" % (a, b) for a in map(str.upper, _words(200)) for b in _words(200)])
    check("40,000 texts are chosen from in a moment", time.time() - started < 10)


def _words(n):
    return [chr(97 + i % 26) * (1 + i // 26) + "o" for i in range(n)]


def test_engines(base):
    for name, create in first.GAMES.items():
        folder = os.path.join(base, "games", re.sub(r"\W", "", name) + " Trial")
        create(folder)
        before, saved = paths.fingerprints(folder), data_files()
        result, writes = try_watched(folder, "auto", "it", "local", silent)
        pairs = result["pairs"] if isinstance(result, dict) else []
        check("%s: %d phrases translated, the game and PatchSmith's data as they were" % (name, len(pairs)),
              pairs and all(t and t != o for o, t in pairs) and result["texts"] >= len(pairs)
              and paths.fingerprints(folder) == before and data_files() == saved and not writes
              and automatic.find_profile(folder) is None)

        automatic.analyze_and_translate(folder, "auto", "it", "local", silent)
        before, saved = paths.fingerprints(folder), data_files()
        again, writes = try_watched(folder, "auto", "it", "local", silent, translate_anyway=True)
        check("%s, already translated: the same phrases, everything as it was" % name,
              isinstance(again, dict) and [o for o, _ in again["pairs"]] == [o for o, _ in pairs]
              and again["texts"] == 0 and paths.fingerprints(folder) == before and data_files() == saved and not writes)
        polish, writes = try_watched(folder, "auto", "pl", "local", silent)
        check("%s, then a trial in another language: everything as it was" % name,
              isinstance(polish, dict) and polish["texts"] >= len(pairs) and not writes
              and paths.fingerprints(folder) == before and data_files() == saved)


def test_odd_data(base):
    folder = os.path.join(base, "games", "Odd Harbor")
    first.GAMES["web"](folder)
    automatic.analyze_and_translate(folder, "auto", "it", "local", silent)
    info = next(os.path.join(r, n) for r, _, names in os.walk(folder) for n in names if n.endswith(".patchsmith-info"))
    path = automatic.find_profile(folder)
    # (saved by a very old version: PatchSmith cleans them when it opens the game, but not for a trial)
    memory = project.memory_path(automatic._read_profile(path))
    with open(memory, encoding="utf-8") as f:
        texts = json.load(f)
    texts[next(iter(texts))] += chr(0x200b)
    with open(memory, "w", encoding="utf-8") as f:
        json.dump(texts, f)
    before, saved = paths.fingerprints(folder), data_files()
    result, writes = try_watched(folder, "auto", "it", "local", silent)
    check("translations to clean: a trial leaves them to the next translation", isinstance(result, dict)
          and data_files() == saved and paths.fingerprints(folder) == before and not writes)
    with open(info, "rb") as f:
        content = f.read()
    os.remove(info)
    try:
        before = paths.fingerprints(folder)
        _result, writes = try_watched(folder, "auto", "it", "local", silent)
        check("a backup without its information: not even that is written", not writes
              and paths.fingerprints(folder) == before)
    except RuntimeError as e:
        check("a backup without its information: refused, and nothing is written (%s)" % str(e)[:60],
              not WATCHED["writes"] and paths.fingerprints(folder) == before)
    with open(info, "wb") as f:
        f.write(content)
    with open(path, "wb") as f:
        f.write(b'{"name": "odd-harbor", ')
    saved = data_files()
    try:
        automatic.try_phrases(folder, "auto", "it", "local", silent)
    except (RuntimeError, ValueError):
        pass
    check("a damaged profile stays there, as it was", data_files() == saved)
    names = [n for n in os.listdir(tempfile.gettempdir()) if n.startswith("patchsmith-")]
    check("the copy of the data is thrown away (%d left), and the functions that write into a game refuse to" % len(
        names), not names and _refused(folder))


def _refused(folder):
    with trial.run(automatic.profiles_folder(), project.data_folder("memory")):
        for function in (lambda: project.save_info(folder, {}), lambda: project.create_backup(folder),
                         lambda: project.restore_file(folder, silent), lambda: adapter_unity.uninstall(folder, "x"),
                         lambda: adapter_unity.install(folder, "en", "it", "x"),
                         lambda: official_language.set_(folder, {}, "it"), lambda: official_language.restore(folder)):
            try:
                function()
            except RuntimeError as e:
                if "a trial doesn't change the game" in str(e):
                    continue
            return False
    return not trial.running()


def test_added_language(base):
    """A GameMaker game with the language added by PatchSmith: its options, outside the game's folder, stay as the
    player left them also if there is nothing to translate (from Portuguese to Brazilian Portuguese)."""
    folder = os.path.join(base, "games", "Foragers")
    os.makedirs(os.path.join(folder, "local"))
    with open(os.path.join(folder, "data.win"), "wb") as f:
        f.write(added.data_win(["local/*.json", added.CHAR_MAP], [("sprFont", len(added.CHAR_MAP)), ("sprPlayer", 4)]))
    for name, texts in (("english", added.EN), ("french", added.FR), ("spanish", added.ES), ("portuguese", added.PT)):
        with open(os.path.join(folder, "local", name + ".json"), "w", encoding="utf-8") as f:
            json.dump(texts, f)
    automatic.analyze_and_translate(folder, "auto", "pt-BR", "local", silent, translate_anyway=True)
    options = os.path.join(os.environ["LOCALAPPDATA"], "FakeGame", "config.txt")
    os.makedirs(os.path.dirname(options), exist_ok=True)
    with open(options, "w", encoding="utf-8", newline="") as f:
        f.write('{ "mvc": "1.2", "config": "%s" }' % added.ds_map(
            [("extrasUnlocked", 10), ("options", added.ds_list(["portuguese", 0, 1, "yes"]))]))
    before = paths.fingerprints(folder), paths.fingerprints(os.path.dirname(options)), data_files()
    lines = []
    for origin in ("pt", "auto"):
        result, writes = try_watched(folder, origin, "pt-BR", "local", lines.append, translate_anyway=True)
        check("a game with an added language, from %r: its saved options are left alone" % origin, not writes
              and before == (paths.fingerprints(folder), paths.fingerprints(os.path.dirname(options)), data_files()))
        check("...and %s" % ("the reason is said" if origin == "pt" else "the phrases are there"),
              getattr(result, "code", None) == "NOTHING_TO_DO" and not any("Partly done" in x for x in lines)
              if origin == "pt" else isinstance(result, dict) and result["pairs"])


CLOSED = """
import os, sys, threading, time
sys.path.insert(0, sys.argv[1])
from patchsmith import trial
started = threading.Event()
def work():
    with trial.run(sys.argv[2], sys.argv[2]):
        print(trial.folder(), len(os.listdir(trial.path_of(("profiles",)))), flush=True)
        started.set()
        time.sleep(60)
threading.Thread(target=work, daemon=True).start()
started.wait()
"""


def test_closed(base):
    data = os.path.join(base, "some-data")
    os.makedirs(data)
    with open(os.path.join(data, "game.json"), "w") as f:
        f.write("{}")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    r = subprocess.run([sys.executable, "-I", "-c", CLOSED, root, data], capture_output=True, text=True, timeout=50)
    copy, _, copied = r.stdout.strip().rpartition(" ")
    check("PatchSmith closed during a trial: the copy of the data is thrown away too %s" % r.stderr[-200:],
          copied == "1" and "patchsmith-" in copy and not os.path.exists(copy)
          and os.listdir(data) == ["game.json"])


def test_errors(base):
    folder = os.path.join(base, "games", "Errors")
    first.GAMES["web"](folder)
    before, saved = paths.fingerprints(folder), data_files()
    paths.STATE["local"], error = "not installed", None
    try:
        automatic.try_phrases(folder, "auto", "it", "local", silent)
    except backend.BackendError as e:
        error = e
    finally:
        paths.STATE["local"] = "ready"
    check("the local translator is still to be installed: the installation knows how long the whole game takes",
          getattr(error, "code", None) == "TRANSLATOR_MISSING" and len(error.texts) > 1)

    class Down(paths.Translator):
        def translate_lines(self, lines, origin, dest_lang):
            raise backend.BackendError("the service does not answer")

    paths.STATE["translator"], error = Down, None
    try:
        automatic.try_phrases(folder, "auto", "it", "local", silent)
    except backend.BackendError as e:
        error = e
    finally:
        paths.STATE["translator"] = paths.Translator
    check("the translator does not answer: its error, not an empty trial", "does not answer" in str(error))

    class Paid(paths.Translator):
        def confirm(self, game, missing):
            asked.append(len(missing))
            ai_service.agree((game, "address", "model"), sum(map(len, missing)))

    asked, paths.STATE["translator"] = [], Paid
    try:
        result = automatic.try_phrases(folder, "auto", "it", "local", silent)
    finally:
        paths.STATE["translator"] = paths.Translator
    check("a paid service: the cost is asked for the phrases, and that yes ends with the trial",
          asked == [len(result["pairs"])] and not ai_service._AGREED)

    paths.STATE["translator"], stopped = first.Stopping, False
    try:
        automatic.try_phrases(folder, "auto", "it", "local", silent)
    except interruption.Interrupted:
        stopped = True
    finally:
        paths.STATE["translator"] = paths.Translator
        interruption.reset()
    check("Stop: it stops, and nothing is saved", stopped and data_files() == saved
          and paths.fingerprints(folder) == before and not trial.running())
    nothing = os.path.join(base, "games", "Nothing")
    os.makedirs(nothing)
    result = automatic.try_phrases(nothing, "auto", "it", "local", silent)
    check("a folder that is not a game: the reason", isinstance(result, outcome.Outcome)
          and result.code == "NOT_SUPPORTED")
    window = outcome.window(outcome.Outcome("TRANSLATOR_BLOCKED", "Paused.", actions=["use_local"]), "try")
    check("the window of a paused translator does not speak of saved translations", window["text"] == "Paused.")


def test_command(base):
    folder = os.path.join(base, "games", "Command")
    first.GAMES["web"](folder)
    before, out = paths.fingerprints(folder), io.StringIO()
    with contextlib.redirect_stdout(out):
        code = cli.main(["auto", folder, "--to", "it", "--backend", "local", "--try"])
    check("command line: --try shows the phrases and leaves the game as it was",
          code == 0 and out.getvalue().count("\n  -> ") > 10
          and paths.fingerprints(folder) == before)


def test_window():
    import tkinter as tk
    from patchsmith import theme
    try:
        root = tk.Tk()
    except tk.TclError as e:
        return check("no screen for the window (%s)" % e, True)

    class App:
        pass

    app, started = App(), []
    app.root, app.colors = root, theme.apply(root, "light")
    result = {"pairs": [("Hello there", "Ciao"), ("Left as it was", None)], "texts": 1200, "seconds": 600}
    w = gui_trial.Window(app, result, lambda: started.append(True))
    shown = w.text.get("1.0", "end-1c").splitlines()
    said = str(w.summary.cget("text"))
    check("window: each phrase with its translation below, how many are left and how long they take",
          shown[:4] == ["Hello there", "Ciao", "Left as it was", "–"] and "1200" in said and "10" in said)
    w.close()
    check("window: Close starts nothing", w.is_closed and not started)
    w = gui_trial.Window(app, dict(result, seconds=None), lambda: started.append(True))
    w.btn_translate.invoke()
    check("window: Translate the whole game closes it and starts", w.is_closed and started == [True])
    root.destroy()


def test_button(base):
    """From the button "Try 20 phrases" to the game translated, with another folder chosen in the meantime."""
    folder, other = (os.path.join(base, "games", n) for n in ("Button Harbor", "Other Harbor"))
    for f in (folder, other):
        first.GAMES["web"](f)
    before, untouched = paths.fingerprints(folder), paths.fingerprints(other)
    at_start, gui.App._initial_check = gui.App._initial_check, lambda _app: None  # (it would check the other games)
    root, app = paths.open_window()
    opened, waiting = [], []

    class Shown(gui_trial.Window):
        def __init__(self, *arguments):
            super().__init__(*arguments)
            opened.append(self)

    window, gui.gui_trial.Window = gui_trial.Window, Shown
    app._install_local = lambda then=None, lengths=None, **_k: waiting.append((then, lengths))
    try:
        app.folder.set(folder)
        paths.STATE["local"], n = "not installed", len(paths.WINDOWS)
        app._try()
        paths.wait_for(app, root)
        paths.STATE["local"] = "ready"
        check("button, translator to be installed: it is proposed with the times of the whole game",
              len(waiting) == 1 and len(waiting[0][1] or []) > 1 and not opened)
        app.folder.set(other)
        waiting[0][0]()
        paths.wait_for(app, root)
        root.update()
        check("...then the trial of the same game starts by itself, and shows its phrases",
              len(opened) == 1 and "Start a new game" in opened[0].text.get("1.0", "end")
              and app.folder.get() == folder and paths.fingerprints(folder) == before
              and app.btn_try.instate(["!disabled"]) and "completed" in app.state.get())
        app.folder.set(other)
        opened[0].btn_translate.invoke()
        paths.wait_for(app, root)
        check("'Translate the whole game': the game of the trial is translated, not the other one",
              [w[1] for w in paths.windows_from(n)] == ["Translation installed"]
              and paths.fingerprints(folder) != before and paths.fingerprints(other) == untouched)

        paths.STATE["translator"], n = first.Stopping, len(paths.WINDOWS)
        app.folder.set(other)
        app._try()
        paths.wait_for(app, root)
        check("Stop during a trial: no window, no question about translations to write",
              not paths.windows_from(n) and len(opened) == 1 and "stopped" in app.state.get()
              and paths.fingerprints(other) == untouched)
        after_check = outcome.Outcome("PARTIAL", extra={"checks": []})
        check("the buttons of a trial repeat the trial, those of the after-play check don't",
              app._again(outcome.Outcome("OFFICIAL")) == app._try and app._again(after_check) == app._translate)

        class Working:
            @staticmethod
            def is_alive():
                return True

        destroyed, app.work, n = [], Working(), len(paths.WINDOWS)
        actual, root.destroy = root.destroy, lambda: destroyed.append(True)
        app._close()
        root.destroy = actual
        check("PatchSmith closed during a trial: no question, there is nothing to lose",
              destroyed and not paths.windows_from(n))
    finally:
        paths.STATE["translator"], paths.STATE["local"] = paths.Translator, "ready"
        gui.gui_trial.Window, gui.App._initial_check = window, at_start
        interruption.reset()
        root.destroy()


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base, exist_ok=True)
    test_choice()
    paths.prepare(base)
    test_engines(base)
    test_odd_data(base)
    test_added_language(base)
    test_closed(base)
    test_errors(base)
    test_command(base)
    test_window()
    test_button(base)
    passed = sum(1 for _, ok in OUTCOMES if ok)
    print("\nRESULT: %d/%d checks passed" % (passed, len(OUTCOMES)))
    return 0 if passed == len(OUTCOMES) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    sys.exit(main(sys.argv[1]))
