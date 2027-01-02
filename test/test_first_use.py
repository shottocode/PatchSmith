"""The first use of PatchSmith, with the local translator still to be installed, and the long works.

Usage: python -I test/test_first_use.py <empty_temp_folder>
- a game of each engine without the local translator: it is read, the error says how many texts it has to translate and
  the game is untouched; the same game stopped halfway: "Reapply" puts in it what is ready, "Restore originals" takes
  it away;
- the models proposed for the installation: which first, download, space and time, for each graphics card and disk;
- the window: its texts, the question after "Stop", the message of who closes it during the installation;
- the progress of the download, the pace of this PC remembered for the next times, the PC kept awake;
- the components: a lost connection is retried, then the message says how to download the file by hand;
- the stories made with Twine: recognized and refused, untouched;
- a wrong folder: with several games, without any, inside a game; the last window starts the game that was translated.
Fake games, translators and downloads: no network, no Ollama, no real game.
"""
import ctypes
import hashlib
import io
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import fake_web_game  # noqa: E402
import test_gettext  # noqa: E402
import test_godot  # noqa: E402
import test_paths as paths  # noqa: E402  (window with recorded dialogs, fake translators)
import test_renpy  # noqa: E402
import test_rpgmaker  # noqa: E402
import test_unreal  # noqa: E402
import test_web_live  # noqa: E402
import test_xna  # noqa: E402
from patchsmith import (adapter_unreal, auto as automatic, backend, chosen_folder, components,  # noqa: E402
                        detection, gui, gui_install, interruption, menu_words, ollama, outcome, progress, project,
                        system)

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name, flush=True)


def silent(_message=""):
    pass


class Stopping(paths.Translator):
    """Translates the first two texts, then the player presses "Stop"."""
    max_texts = 2

    def translate_lines(self, lines, origin, dest_lang, *a, **k):
        output = super().translate_lines(lines, origin, dest_lang, *a, **k)
        interruption.request_stop()
        return output


# --- the engines -------------------------------------------------------------------------------------------------

def xna_game(folder):
    work = folder + "-work"
    os.makedirs(work)
    os.makedirs(folder)
    test_xna.create_game(folder, work)


def unreal_game(folder):
    os.makedirs(folder)
    test_unreal.create_game(folder)
    library = os.path.join(folder, "Engine", "Binaries", "ThirdParty", "Ogg", "ogg.dll")  # (what tells the engine)
    os.makedirs(os.path.dirname(library), exist_ok=True)
    with open(library, "wb") as f:
        f.write(b"MZ")


GAMES = {"web": fake_web_game.create, "Unity": paths.create_unity, "Ren'Py": lambda f: test_renpy.game(f, "rpy"),
         "gettext": test_gettext.compass, "Godot": test_godot.game, "Unreal": unreal_game, "XNA": xna_game}


def test_engines(base):
    for name, create in GAMES.items():
        folder = os.path.join(base, "games", re.sub(r"\W", "", name) + " Story")
        create(folder)
        before = paths.fingerprints(folder)
        paths.STATE["local"] = "not installed"
        try:
            automatic.analyze_and_translate(folder, "auto", "it", "local", silent)
            error = None
        except backend.BackendError as e:
            error = e
        finally:
            paths.STATE["local"] = "ready"
        texts = getattr(error, "texts", [])
        check("%s, no translator: the game is read, %d texts to translate, untouched" % (name, len(texts)),
              getattr(error, "code", None) == "TRANSLATOR_MISSING" and len(texts) > 1 and min(texts) > 0
              and paths.fingerprints(folder) == before)

        paths.STATE["translator"], stopped = Stopping, None
        try:
            automatic.analyze_and_translate(folder, "auto", "it", "local", silent)
        except interruption.Interrupted as e:
            stopped = e
        finally:
            paths.STATE["translator"] = paths.Translator
            interruption.reset()
        ready = (getattr(stopped, "new", 0), getattr(stopped, "translated", 0), getattr(stopped, "total", 0))
        d = {}
        automatic.reapply(folder, silent, outcome=d)
        e = d["outcome"]
        check("%s, stopped halfway (%d new, %d of %d ready): 'Reapply' puts them in the game (%s, %d translated)" % (
            (name,) + ready + (e.code, e.translated_items)),
            0 < ready[0] <= ready[1] < ready[2] and e.written and e.code in ("OK", "PARTIAL")
            and paths.fingerprints(folder) != before)
        automatic.restore(folder, silent)
        check("%s: 'Restore originals' gives everything back" % name, paths.fingerprints(folder) == before)


# --- the proposal ------------------------------------------------------------------------------------------------

def test_choices(base):
    actual = (ollama.installed, ollama.model_present, ollama.recommended_model, ollama.free_space, ollama.folder,
              list(ollama._VIDEO_MEMORY))
    ollama.recommended_model, present = RECOMMENDED, set()
    ollama.installed, ollama.model_present = lambda: "ollama" in present, lambda k: k in present
    ollama.folder = lambda: os.path.join(base, "not", "there", "ollama")
    real_free, ollama.free_space = ollama.free_space, lambda: 500e9

    def options(gb, chosen=None, lengths=(40,) * 2000):
        ollama._VIDEO_MEMORY[:] = [gb]
        return ollama.choices(chosen, lengths)
    try:
        big, six, unknown, medium, small = (options(gb) for gb in (12, 5.9, None, 4, 1))
        start = ollama.MODELS["7b"]["startup_seconds"]
        check("8 GB card or more: Quality first, then Fast; unknown: Fast first",
              [o["key"] for o in big] == ["7b", "1.8b"] and [o["key"] for o in unknown] == ["1.8b", "7b"])
        check("6 GB card: Fast first, then Quality with the time it takes when a part of it stays outside the card",
              [(o["key"], o["slow"]) for o in six] == [("1.8b", False), ("7b", False)]
              and abs(six[1]["seconds"] - start - 5 * (big[0]["seconds"] - start)) < 1
              and six[0]["seconds"] == big[1]["seconds"])
        told = "The times are those of a graphics card with 8 GB"
        ollama._VIDEO_MEMORY[:] = [5.9]
        later = ollama.expected_seconds("7b", (40,) * 2000)
        ollama._VIDEO_MEMORY[:] = [12]
        check("...the same time also after the installation; the window does not say that it is of a card with 8 GB",
              later == six[1]["seconds"] and ollama.expected_seconds("7b", (40,) * 2000) == big[0]["seconds"]
              and told in gui_install.text(big, 2000) and told not in gui_install.text(six, 2000))
        check("smaller card: only Fast, with a time; no card: Fast, without a time",
              [(o["key"], o["slow"]) for o in medium] == [("1.8b", False)] and medium[0]["seconds"] > 0
              and [(o["key"], o["slow"], o["seconds"]) for o in small] == [("1.8b", True, None)])
        chosen = options(4, "7b")
        check("Quality chosen in the menu with a small card: proposed first, as slow",
              [(o["key"], o["slow"]) for o in chosen] == [("7b", True), ("1.8b", False)])
        check("download and space: Ollama counts only if it is missing (%.1f and %.1f GB)" % (
            big[0]["download"] / 1e9, big[0]["space"] / 1e9),
            abs(big[0]["download"] - ollama.ZIP_SIZE - 5.2e9) < 1 and 11e9 < big[0]["space"] < 12e9)
        present.update(("ollama", "1.8b"))
        other = options(12, "7b")
        check("a model already there: only the other one, without Ollama",
              [(o["key"], o["download"]) for o in other] == [("7b", 5.2e9)])
        present.clear()
        present.add("12b")
        former = options(12, "12b")
        said = gui_install.text(former, 2600)
        check("a former model still there, without Ollama: only Ollama is downloaded, and nothing is said of the new ones",
              [(o["key"], o["download"]) for o in former] == [("12b", ollama.ZIP_SIZE)]
              and "Previous Quality (12B)" in said and "Hy-MT3" not in said)
        present.clear()
        seconds = {o["key"]: o["seconds"] for o in big}
        check("times for 2,000 texts: %s with Fast, %s with Quality" % tuple(
            progress.duration(seconds[k]) for k in ("1.8b", "7b")),
            120 < seconds["1.8b"] < seconds["7b"] < 1200)
        ollama.free_space = lambda: 10e9
        tight = options(12)
        text = gui_install.text(tight, 2600)
        check("little space: Quality is not offered, with the reason",
              [o["fits"] for o in tight] == [False, True] and "not enough space on the disk (12 GB needed)" in text)
        ollama.free_space = lambda: 3e9
        windows = len(paths.WINDOWS)
        app = type("App", (), {"root": None, "colors": None})
        result = gui_install.choose(app, None, [40] * 30)
        window = paths.WINDOWS[windows]
        check("no space for either: nothing to choose, the window says what to do", result is None
              and window[1] == "Not enough space" and paths.buttons(window) == [None] and "Free up" in window[2])
        ollama.free_space = lambda: 10e9
        n = len(paths.WINDOWS)
        gui_install.choose(app, None, None, only="7b")
        one = paths.WINDOWS[n]
        ollama.free_space = lambda: 500e9
        gui_install.choose(app, None, None, only="7b")
        check("an operation that needs the Quality model: the other one is not proposed, with or without room",
              paths.buttons(one) == [None] and paths.buttons(paths.WINDOWS[n + 1]) == ["7b", None])
        ollama.free_space = lambda: 3e9
        try:
            ollama.install(["1.8b"], silent)
            message = ""
        except ollama.LocalError as e:
            message = str(e)
        check("...and the installation says it too (%s)" % message[:60], "needs 8 GB and 3 are free" in message)
        test_left_by_a_stop(base)
        ollama.free_space = real_free
        check("the free space is read even if the folder is not there yet", ollama.free_space() > 0)

        ollama.free_space = lambda: 500e9
        text = gui_install.text(options(12), 2600, "I recommend it.")
        print("\n".join("        " + r for r in text.splitlines()))
        check("the window: texts of the game, both models with size, space and time, sources and licenses",
              all(w in text for w in ("The game has 2600 texts", "6.7 GB to download, 12 GB",
                                      "2.9 GB to download, 8 GB", "github.com", "MIT", "huggingface.co",
                                      "Apache 2.0", "I recommend it."))
              and text.count("for this game") == 2)
        check("without a game: the times are for 2,000 texts",
              gui_install.text(options(12)).count("for 2,000 texts") == 2)
    finally:
        (ollama.installed, ollama.model_present, ollama.recommended_model, ollama.free_space, ollama.folder,
         ollama._VIDEO_MEMORY[:]) = actual


def test_left_by_a_stop(base):
    """A download stopped halfway: what is already on the disk is not asked for again."""
    actual, before = (ollama.folder, ollama.MODELS), ollama.space_needed(["7b"])
    ollama.folder = lambda: os.path.join(base, "stopped", "ollama")
    ollama.MODELS = {k: dict(m, gb=m["gb"] / 1000) for k, m in ollama.MODELS.items()}  # (MB instead of GB)
    blobs = os.path.join(ollama.models_folder(), "blobs")
    os.makedirs(blobs)
    try:
        whole = ollama.space_needed(["7b"])
        with open(os.path.join(blobs, "sha256-aa-partial"), "wb") as f:
            f.write(b"x" * 5_000_000)
        with open(os.path.join(blobs, "sha256-bb"), "wb") as f:
            f.write(b"small")
        resumed = ollama.space_needed(["7b"])
        with open(ollama._zip_path() + ollama.PARTIAL, "wb") as f:
            f.write(b"x" * 1_000_000)
        both, other = ollama.space_needed(["7b"]), ollama.space_needed(["1.8b"])
        check("a download stopped halfway: what is on the disk is not needed again (%d and %d MB less)" % (
            (whole - resumed) / 1e6, (resumed - both) / 1e6),
            4.9e6 <= whole - resumed <= 5.1e6 and 1e6 <= resumed - both < 1.1e6
            and other > ollama.ZIP_SIZE * 3.5 + 1e9)
        path = os.path.join(blobs, "sparse")
        with open(path, "wb") as f:
            f.truncate(5_000_000)
        check("...a missing file takes no space", ollama._on_disk(path + "x") == 0 and ollama._on_disk(path) > 0)
    finally:
        ollama.folder, ollama.MODELS = actual
    check("...without anything on the disk: as before", ollama.space_needed(["7b"]) == before)


def test_pace():
    texts = [80] * 100  # 1.5 units each
    before = ollama.expected_seconds("1.8b", texts, ready=True)
    translator = backend.Local("1.8b", log=silent, server=object())
    translator.lines_done, translator.units_done, translator.lines_elapsed = 60, 60.0, 120.0
    translator.remember_pace()
    after = ollama.expected_seconds("1.8b", texts, ready=True)
    check("the pace of this PC is remembered for the next times (%.0f s, then %.0f s)" % (before, after),
          abs(before - ollama.MODELS["1.8b"]["seconds_per_text"] * 150) < 1 and abs(after - 2 * 150) < 1
          and ollama.expected_seconds("7b", texts, ready=True)
          == ollama.MODELS["7b"]["seconds_per_text"] * 150)
    folder = os.path.join(os.environ["LOCALAPPDATA"], "Some folder")
    os.makedirs(folder)
    ollama._remember(folder)
    check("...next to the folder of the local translator", ollama._remembered() == folder and ollama.pace("1.8b") == 2)
    with open(ollama._remembered_path(), "w", encoding="utf-8") as f:
        f.write('{"pace": {"1.8b": "fast"}, "folder": 3}')
    check("...and a damaged note counts as none", ollama._remembered() is None
          and ollama.pace("1.8b") == ollama.MODELS["1.8b"]["seconds_per_text"])
    os.remove(ollama._remembered_path())


# --- the window ----------------------------------------------------------------------------------------------------

def test_second_round(base):
    """The translations that the game refused are redone at once: stopped there, the numbers are those of the game."""
    folder = os.path.join(base, "games", "Second Round")
    fake_web_game.create(folder)
    path, _done, _d = automatic.analyze_and_translate(folder, "auto", "it", "local", silent)
    for translator, name in ((Stopping(), "stopped"), (backend.NotInstalled(backend.BackendError(
            "x", "TRANSLATOR_MISSING"), silent), "without a translator")):
        p = project.Project(path, silent)
        p._problems.clear()  # (what the other one left: here the game has not refused anything yet)
        texts = [t for t in p.memory if p.is_machine(t)][:4]
        written = []

        def apply(p=p, texts=texts, written=written):
            p._refused, p._applied = {}, set()
            for t in () if written else texts:
                p._refuse(t, "different form", {"path": fake_web_game.TEXTS_FILE})
            p._record_applied()
            written.append(True)
            return True
        p.apply, stopped, error = apply, None, None
        try:
            p.translate(translator)
        except interruption.Interrupted as e:
            stopped = e
        except backend.BackendError as e:
            error = e
        finally:
            interruption.reset()
        if name == "stopped":
            numbers = stopped and (stopped.translated, stopped.total)
            check("'Stop' while redoing the refused translations: the numbers are those of the whole game %s" % (
                numbers,), numbers and len(texts) == 4 and numbers[1] > len(texts) and numbers[0] == numbers[1])
        else:
            check("refused translations without a translator: they wait for the next time, no error after writing",
                  error is None and written == [True])


def test_encrypted(base):
    """A web game with its files encrypted: its sentences are translated while playing, so the translator is needed."""
    folder = os.path.join(base, "games", "Closed Door")
    test_web_live.fake_game(folder)
    before = paths.fingerprints(folder)
    paths.STATE["local"] = "not installed"
    try:
        automatic.analyze_and_translate(folder, "en", "it", "local", silent)
        error = None
    except backend.BackendError as e:
        error = e
    finally:
        paths.STATE["local"] = "ready"
    check("web game with encrypted files, no translator: it is proposed, the game is untouched",
          getattr(error, "code", None) == "TRANSLATOR_MISSING" and error.texts == []
          and paths.fingerprints(folder) == before)
    # the player had chosen "only the saved translations": the installation given up does not change it
    path = automatic.find_profile(folder)
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(profile, live="none"), f)
    paths.STATE["local"] = "not installed"
    try:
        automatic.analyze_and_translate(folder, "en", "it", "local", silent)
        error = None
    except backend.BackendError as e:
        error = e
    finally:
        paths.STATE["local"] = "ready"
    check("...the choice not to translate while playing stays",
          getattr(error, "code", None) == "TRANSLATOR_MISSING" and automatic.live_translation(folder)[1] is False)


def test_window(app, root, base):
    folder = os.path.join(base, "games", "Harbor Lights")
    fake_web_game.create(folder)
    texts_file = os.path.join(folder, *fake_web_game.TEXTS_FILE.split("/"))
    app.folder.set(folder)
    paths.STATE["translator"] = Stopping
    paths.ANSWERS["Translation stopped"] = [None, "write"]
    originals = paths.fingerprints(folder)
    try:
        n = len(paths.WINDOWS)
        app._translate()
        paths.wait_for(app, root)
        first, untouched = paths.windows_from(n), paths.fingerprints(folder) == originals
        n = len(paths.WINDOWS)
        app._translate()
        paths.wait_for(app, root)
        paths.wait_for(app, root)  # (the writing starts by itself)
    finally:
        paths.STATE["translator"] = paths.Translator
        paths.ANSWERS.pop("Translation stopped")
    second = paths.windows_from(n)
    counts = re.search(r"^(\d+) of the game's (\d+) texts", first[0][2] if first else "")
    check("'Stop': the window says how many texts are ready (%s) and asks whether to put them in the game; 'Not now' "
          "leaves it as it was" % (counts and counts.groups(),),
          [f[1] for f in first] == ["Translation stopped"] and counts and untouched)
    with open(texts_file, encoding="utf-8") as f:
        translated = f.read()
    check("...'Put them in the game' writes them, and the last window says it (%s)" % [f[1] for f in second],
          len(second) == 2 and second[1][1] == "Translation partially installed"
          and "left untranslated: 13" in second[1][2] and "Start a new game" not in translated
          and "The last lantern is lit" in translated)

    # another game chosen while the first one was being translated: the texts go in the first one
    first, second = (os.path.join(base, "games", n) for n in ("Quiet Bay", "Loud Bay"))
    for f in (first, second):
        fake_web_game.create(f)
    texts_file, untouched = os.path.join(first, *fake_web_game.TEXTS_FILE.split("/")), paths.fingerprints(second)

    class Changing(Stopping):
        def translate_lines(self, *a, **k):
            chosen.append(second)
            return super().translate_lines(*a, **k)
    chosen = []
    app.folder.set(first)
    paths.STATE["translator"] = Changing
    paths.ANSWERS["Translation stopped"] = "write"
    try:
        app._translate()
        app.folder.set(second)
        paths.wait_for(app, root)
        paths.wait_for(app, root)
    finally:
        paths.STATE["translator"] = paths.Translator
        paths.ANSWERS.pop("Translation stopped")
    with open(texts_file, encoding="utf-8") as f:
        check("'Put them in the game' with another folder chosen meanwhile: they go in the game that was translated",
              "Start a new game" not in f.read() and paths.fingerprints(second) == untouched
              and app.folder.get() == first and chosen)

    # ... and so do the installations of the translator and the last window
    started, actual = [], (app._start, app._install_local, automatic.preflight_checks, automatic.live_translation)
    app._start = lambda description, *_a, **_k: started.append((description, app.folder.get()))
    waiting = []
    app._install_local = lambda then=None, **_k: waiting.append(then)
    automatic.preflight_checks = lambda *_a, **_k: [automatic.Preflight(
        "TRANSLATOR_PAUSED", "Paused.", "install_local", {})]
    paths.ANSWERS["Translator paused"] = "install_local"
    try:
        app.folder.set(first)
        app._translate()
        app.folder.set(second)
        automatic.preflight_checks = lambda *_a, **_k: []
        waiting.pop()()
        after_paused = started.pop()
        app.folder.set(first)
        app._install_quality_and_retranslate()
        app.folder.set(second)
        waiting.pop()()
        check("another folder chosen while the translator is installed: the work resumes on the first game (%s)" % (
            [d for d, _f in (after_paused, started[-1])],), after_paused[1] == first == started.pop()[1])
        asked = []
        automatic.live_translation = lambda f: asked.append(f) or (None, None)
        app._last_folder, app._works_on_a_game, app._operation = first, True, "translate"
        app.folder.set(second)
        e = outcome.Outcome("OK", "Done.", engine="web", written=True)
        e.live = "local"
        app._show_outcome("Analysis and translation", e)
        kept = app.folder.get()
        app.folder.set(second)
        app._action("reapply", e)
        check("the last window and its buttons are about the game just translated", asked == [first] and kept == first
              and started.pop()[1] == first)
        app.folder.set(second)
        app._action(None, e)
        check("...closed without choosing anything: the folder chosen meanwhile stays", app.folder.get() == second)
    finally:
        app._start, app._install_local, automatic.preflight_checks, automatic.live_translation = actual
        paths.ANSWERS.pop("Translator paused")
        app._works_on_a_game = False

    # stopped before anything was translated: no question
    class Nothing(paths.Translator):
        def translate_lines(self, *_a, **_k):
            raise interruption.Interrupted("stopped")
    another = os.path.join(base, "games", "Paper Moon")
    fake_web_game.create(another)
    app.folder.set(another)
    paths.STATE["translator"] = Nothing
    try:
        n = len(paths.WINDOWS)
        app._translate()
        paths.wait_for(app, root)
    finally:
        paths.STATE["translator"] = paths.Translator
    check("stopped before the first translation: no question", paths.windows_from(n) == []
          and "stopped" in app.state.get())

    # closing the window during the installation
    app.work, work = type("Work", (), {"is_alive": lambda self: True})(), app.work
    app._operation = "install"
    n = len(paths.WINDOWS)
    app._close()
    app.work = work
    closing = paths.windows_from(n)
    check("window closed during the installation: the question is about the download, not about the game",
          len(closing) == 1 and "resumes from where it was" in closing[0][2] and "game" not in closing[0][2])

    # the recommended model is not a choice of the user
    app._model_chosen, ready = False, paths.STATE["local"]
    paths.STATE["local"] = "not installed"
    app._save_settings()
    not_chosen = app._read_settings().get("local_model")
    app._choose_model()
    app._save_settings()
    paths.STATE["local"] = ready
    check("the model is saved when the user chooses it, not when it is only proposed",
          not_chosen is None and app._read_settings()["local_model"] in gui.LOCAL_MODELS)


# --- downloads ---------------------------------------------------------------------------------------------------

def test_download():
    now = [100.0]
    d = progress.Download(10e9, clock=lambda: now[0])
    d.arrived("ollama", 1.4e9)  # what an earlier download left
    start = d.text()
    for i in range(1, 61):  # 10 MB a second
        now[0] += 1
        d.arrived("ollama", 1.4e9 + i * 1e6)
        d.arrived("model", i * 9e6)
    check("download: how much, how much is left at the speed of now (%s; %s)" % (start, d.text()),
          start == "1.4 of 10.0 GB downloaded" and d.text() == "2.0 of 10.0 GB downloaded, about 15 minutes left"
          and d.percent() == 20)
    d.arrived("ollama", 1.4e9)  # resumed after a lost connection: the same part, not another one
    check("...a part resumed is not counted twice", d.percent() == 19)
    d.arrived("model", 20e9)
    check("...never beyond the total", d.percent() == 99)
    texts = [progress.duration(s) for s in (20, 60, 25 * 60, 3600, 5400, 3 * 3600)]
    check("durations in words: %s" % ", ".join(texts), texts == [
        "less than a minute", "about one minute", "about 25 minutes", "about an hour", "about an hour and a half",
        "about 3 hours"])


class _Response(io.BytesIO):
    status = 200

    def __exit__(self, *_a):
        self.close()


def test_components(base):
    data = b"component" * 5000
    actual = (urllib.request.urlopen, components.FOLDER, components.CATALOG, components.WAITS)
    components.FOLDER = os.path.join(base, "downloaded")
    components.CATALOG = {"x": {"url": "https://example.invalid/x%2B1.zip", "file": "x+1.zip", "size": len(data),
                                "sha256": hashlib.sha256(data).hexdigest()}}
    components.WAITS = (0.01, 0.01)
    answers, asked = [], []

    def urlopen(request, **_k):
        asked.append(request.full_url)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return _Response(answer)

    def attempt(*given, **options):
        answers[:], asked[:] = given, []
        try:
            return components.obtain("x", silent, **options)
        except components.ComponentError as e:
            return e
    lost = urllib.error.URLError(ConnectionResetError(10054, "lost"))
    page = "https://example.invalid/x%2B1.zip"
    urllib.request.urlopen = urlopen
    try:
        path = attempt(lost, data[:4000], data)
        check("component: a lost connection and a file cut short are tried again (%d requests)" % len(asked),
              path == components.path("x") and len(asked) == 3 and components.is_available("x"))
        os.remove(path)
        error = attempt(lost, lost, lost)
        text = str(error)
        check("...after three attempts the message has the address, the file and the folder", len(asked) == 3
              and isinstance(error, components.ComponentError) and page in text and "x+1.zip" in text
              and components.FOLDER in text and outcome.from_exception(error).code == "ERROR")
        error = attempt(urllib.error.HTTPError(page, 404, "Not Found", {}, None))
        check("...a page that does not exist is not tried again", len(asked) == 1 and "404" in str(error))
        error = attempt(urllib.error.HTTPError(page, 503, "Busy", {}, None), data)
        check("...a busy server is", len(asked) == 2 and components.is_available("x"))
        os.remove(components.path("x"))
        error = attempt(lost, attempts=1)
        check("...who can do without it asks once, without instructions", len(asked) == 1 and page not in str(error))
        with open(components.path("x"), "wb") as f:
            f.write(data)
        check("...a file put there by hand is used", attempt() == components.path("x") and not asked)
        with open(components.path("x"), "wb") as f:
            f.write(b"something else")
        check("...unless it is another one", attempt(data) == components.path("x") and len(asked) == 1
              and components.is_available("x"))
    finally:
        urllib.request.urlopen, components.FOLDER, components.CATALOG, components.WAITS = actual


def test_awake():
    ask = ctypes.WinDLL("kernel32").SetThreadExecutionState
    ask.restype = ctypes.c_uint32
    ask(ctypes.c_uint32(0x80000000))
    with system.stay_awake():
        during = ask(ctypes.c_uint32(0x80000001))  # (it answers with the state before)
    after = ask(ctypes.c_uint32(0x80000000))
    try:
        with system.stay_awake():
            raise interruption.Interrupted("stopped")
    except interruption.Interrupted:
        stopped = ask(ctypes.c_uint32(0x80000000))
    check("the PC stays awake during a work, and only then (%x, %x, %x)" % (during, after, stopped),
          during == 0x80000001 and after == stopped == 0x80000000)


# --- Twine ---------------------------------------------------------------------------------------------------------

STORY = """<!DOCTYPE html><html><head><title>%s</title><script>window.story = {};</script></head><body>
<tw-story></tw-story><tw-storydata name="The Well" startnode="1" creator="Twine" format="Harlowe">
<tw-passagedata pid="1" name="Start">You are at the edge of an old well.
[[Look inside]] [[Walk away->Woods]]</tw-passagedata>
<tw-passagedata pid="2" name="Look inside">It is dark and you hear a voice.</tw-passagedata>
</tw-storydata></body></html>"""


def test_twine(base):
    pages = {"index.html": {"index.html": STORY % "The Well"},
             "another name": {"The Well.html": STORY % "The Well", "cover.png": "x"},
             "program with resources/app": {"The Well.exe": "MZ", "resources/app/package.json": '{"main": "a.js"}',
                                            "resources/app/index.html": STORY % "The Well"},
             "Twine 1": {"index.html": '<html><body><div id="storeArea"><div tiddler="Start">You are at the edge of an '
                                       "old well. [[Look inside]]</div></div></body></html>"}}
    for name, files in pages.items():
        folder = os.path.join(base, "twine", name)
        for rel, text in files.items():
            path = os.path.join(folder, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        before = paths.fingerprints(folder)
        _path, _done, d = automatic.analyze_and_translate(folder, "auto", "it", "local", silent)
        e = d["outcome"]
        check("Twine, %s: not supported, with the reason, untouched" % name, e.code == "NOT_SUPPORTED"
              and "Twine" in e.reason and "experimental" not in e.actions and paths.fingerprints(folder) == before)
    translated, actual = [], automatic.installed_translation
    automatic.installed_translation = lambda f: translated.append(f) or True
    try:
        e = automatic.analyze_and_translate(folder, "auto", "it", "local", silent)[2]["outcome"]
    finally:
        automatic.installed_translation = actual
    text = outcome.window(e, "translate")["text"]
    check("...already translated by an earlier version: 'Restore originals' is proposed, and the window says why",
          "restore" in e.actions and "translation is still in the game" in text and "before you play" in text)
    folder = os.path.join(base, "games", "Harbor Lights")
    check("a web game that is not a story goes on as before", detection.twine_page(folder) is None)


def put(folder, *files):
    """A folder with these files, almost empty."""
    for name in files:
        path = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"MZ")
    return folder


UNITY = ("%s.exe", "%s_Data/globalgamemanagers", "UnityCrashHandler64.exe")
UNREAL = ("%s.exe", "%s/Content/Paks/pakchunk0.pak", "%s/Binaries/Win64/%s-Win64-Shipping.exe", "Engine/Extras/x.dll")
GAMEMAKER = ("%s.exe", "data.win")


def files(where, kind, name="Story"):
    return tuple("%s/%s" % (where, f.replace("%s", name)) for f in kind)


# folders of one game, with more programs than one: they go on as before
ONE_GAME = {
    "32 and 64-bit versions": files("Win32", UNITY) + files("Win64", UNITY),
    "versions for more PCs": files("Story-1.2-win_x64", GAMEMAKER) + files("Story-1.2-win_x86", GAMEMAKER),
    "versions made with Electron": files("Story-win32-ia32", UNITY) + files("Story-win32-x64", UNITY)
    + files("Story-win32-arm64", UNITY),
    "the copy for macOS": ("Story/Story.exe", "Story/resources/app.asar", "Story.app/Contents/Resources/app.asar"),
    "a copy of the game next to it": files("Story", UNITY) + files("Story - Copy", UNITY),
    "its demo, server, launcher, editor and mod tools": files("Story", UNITY) + tuple(
        f for other in ("Story Demo", "Dedicated Server", "Launcher", "Level Editor", "Modding Kit", "Tools")
        for f in files(other, UNITY, other)),
    "a soundtrack made as a program": files("Story", GAMEMAKER) + ("Soundtrack/Player.exe", "Soundtrack/nw.dll"),
    "a crack and the redistributables": files("Story", UNITY) + (
        "Crack/Story.exe", "Crack/Story_Data/Plugins/steam_api64.dll", "Files/Story.exe",
        "Files/Story_Data/Plugins/steam_api64.dll", "_Redist/vc_redist.x64.exe"),
    "a launcher at the top, two games below": ("Collection.exe",) + files("One", UNITY) + files("Two", UNITY),
    "a library of the program at the top": ("steam_api64.dll",) + files("One", UNITY) + files("Two", UNITY),
    "a game of GOG": ("goggame-1207658924.info",) + files("One", UNITY) + files("Two", UNITY),
    "Unreal without the small program at the top": files("Story", ("%s/x",)) + (
        "Engine/Binaries/ThirdParty/x.dll", "Story/Content/Paks/a.pak", "Story/Binaries/Win64/Story.exe"),
    "Unreal with its small program": tuple(f.replace("%s", "Story") for f in UNREAL),
    "a BepInEx folder": ("Story.exe", "Story_Data/app.info", "BepInEx/core/x.dll", "BepInEx/Tools/Tool.exe"),
    "Electron and its helpers": ("Story.exe", "resources/app.asar", "swiftshader/libEGL.dll", "bin/helper.exe"),
    "an extracted zip": files("Story v1.2/Story", GAMEMAKER) + ("Story v1.2/readme.txt",),
}


def chosen(folder, dest_lang="it", **options):
    """(profile's folder or None, outcome, log) of "Analyze and translate"."""
    log = []
    path, _done, d = automatic.analyze_and_translate(folder, "auto", dest_lang, "fake", log.append, **options)
    return automatic._read_profile(path)["game_folder"] if path else None, d["outcome"], log


def same(a, b):
    return bool(a and b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def test_more_games(base):
    base = os.path.join(base, "more")
    libraries = {"three engines": {"Ruins": unreal_game, "Space": paths.create_unity, "Drill": test_godot.game},
                 "two Unity": {"Space": paths.create_unity, "Space Two": paths.create_unity},
                 "two Godot": {"Drill": test_godot.game, "Drill Two": test_godot.game},
                 "one already in Italian": {"Harbor": test_rpgmaker.mv_game,
                                            "Drill": lambda f: test_godot.game(f, with_italian=True)},
                 "each in a folder of its own": {"a/Drill/Drill": test_godot.game, "b/Space": paths.create_unity}}
    for name, library in libraries.items():
        folder = os.path.join(base, name)
        for game, create in library.items():
            create(os.path.join(folder, *game.split("/")))
        before = paths.fingerprints(folder)
        made, e, _log = chosen(folder)
        check("%s: choose the folder of just one, nothing written (%s)" % (name, e.reason), made is None
              and e.code == "WRONG_FOLDER" and e.reason.startswith("The folder contains %d games" % len(library))
              and not e.actions and paths.fingerprints(folder) == before)
    check("...no question before saying it", automatic.preflight_checks(folder, "fake", "translate", "en", "it") == [])
    drill = os.path.join(folder, "a", "Drill", "Drill")
    check("...and the folder of one of them is translated", same(chosen(drill)[0], drill))
    check("...afterwards the folder above is still refused", chosen(folder)[1].code == "WRONG_FOLDER")
    automatic.restore(folder, silent)
    check("...while 'Restore originals' works from there", paths.fingerprints(folder) == before)

    for name, names in ONE_GAME.items():
        found = chosen_folder.games(put(os.path.join(base, "one", name), *names))
        check("one game, not refused: %s" % name, len(found) < 2)
    steam = os.path.join(base, "SteamLibrary")
    put(steam, "steam.dll", "steamapps/common/One/one.exe", "steamapps/common/Two/two.exe",
        "steamapps/common/Steamworks Shared/x.txt",
        *files("steamapps/common/Three/A", UNITY) + files("steamapps/common/Three/B", UNITY))
    check("a library of Steam, from any of its folders", [len(chosen_folder.games(os.path.join(steam, *p))) for p in (
        (), ("steamapps",), ("steamapps", "common"), ("steamapps", "common", "Three"))] == [3, 3, 3, 0])
    real, apart = chosen_folder.stores.installed_games, put(os.path.join(base, "apart"), "A/a.exe", "B/b.exe", "C/x")
    both = put(os.path.join(base, "of a store"), *files("One", UNITY) + files("Two", UNITY))
    chosen_folder.stores.installed_games = lambda: [{"folder": f} for f in (
        os.path.join(apart, "A"), os.path.join(apart, "B", "Content"), both)]
    try:
        check("what the stores installed: two games of unknown engines; one game with two programs",
              len(chosen_folder.games(apart)) == 2 and chosen_folder.games(both) == [])
    finally:
        chosen_folder.stores.installed_games = real


def test_no_game(base):
    base = os.path.join(base, "nothing")
    extract, install = "extract the archive first", "install the game first"
    for name, names, words in (
            ("empty", ("Other/",), "choose the one with the game's .exe"),
            ("a zip", ("Night Train.zip",), extract), ("parts of a rar", ("t/a.part1.rar", "t/a.r00"), extract),
            ("an installer", ("setup_night_train_1.0.exe", "setup_night_train_1.0-1.bin"), install),
            ("what is left of a game", ("unins000.exe", "save/1.sav"), install),
            ("saves", ("Studio/save1.sav", "Player.log"), "choose the one with the game's .exe"),
            ("documents", ("letter.docx", "notes.json"), "choose the one with the game's .exe")):
        folder = os.path.join(base, name)
        os.makedirs(folder)
        put(folder, *(n for n in names if not n.endswith("/")))
        if "notes.json" in names:
            with open(os.path.join(folder, "notes.json"), "w", encoding="utf-8") as f:
                json.dump([{"title": "Shopping %d" % n, "text": "Remember to buy the milk, day %d." % n}
                           for n in range(60)], f)
        before = paths.fingerprints(folder)
        made, e, _log = chosen(folder)
        window = outcome.window(e)
        check("no game, %s: what to do, without a report or an experiment (%s)" % (name, window["text"]),
              made is None and e.code == "WRONG_FOLDER" and words in window["text"] and "report" not in window["text"]
              and window["buttons"] == [("OK", None)] and paths.fingerprints(folder) == before)
    made, e, _log = chosen(folder, any_folder=True)
    check("...from the command line: as before, the files can be tried", e.code == "NOT_SUPPORTED"
          and "experimental" in e.actions)
    check("...and with a program next to them too", chosen(put(folder, "Story.exe"))[1].actions == e.actions)
    for name, names in (("a page", ("index.html",)), ("a page of another name", ("Story/story.html",)),
                        ("a launcher", ("Launcher.exe",)), ("a program inside", ("a/b/c/story.exe",)),
                        ("its engine, without the program", ("Engine/Binaries/ThirdParty/Ogg/ogg.dll",))):
        e = chosen(put(os.path.join(base, name), *names))[1]
        check("there may be a game, %s: as before (%s)" % (name, e.code), e.code in ("NOT_SUPPORTED", "OK"))


def test_inside(base):
    """The folders inside a game: the game is translated, and "Restore originals" works from the same folder."""
    base = os.path.join(base, "inside")
    unity = paths.PRODUCT + "_Data"
    for name, create, places in (
            ("Unity", paths.create_unity, (unity, unity + "/Managed")),
            ("Unreal", lambda f: unreal_game(f) or put(f, "Proj/Binaries/Win64/Proj.exe"),
             ("Proj/Content", "Proj/Content/Paks", "Proj/Binaries/Win64")),
            ("RenPy", lambda f: test_renpy.game(f, "rpy"), ("game",)),
            ("RPG Maker MV", test_rpgmaker.mv_game, ("www/data",)),
            ("RPG Maker MZ", test_rpgmaker.mz_game, ("data",))):
        game = os.path.join(base, name)
        create(game)
        before = paths.fingerprints(game)
        for place in places:
            folder = os.path.join(game, *place.split("/"))
            made, e, log = chosen(folder)
            translated = paths.fingerprints(game)
            check("%s from %s: the game above is translated, and the log says so" % (name, place), same(made, game)
                  and e.written and translated != before and any(
                      x.startswith("  Game folder: ") and same(x[15:], game) for x in log))
            again, now = chosen(folder)[1], paths.fingerprints(game)
            changed = [f for f in set(now) | set(translated) if now.get(f) != translated.get(f)]
            check("...a second time nothing changes", again.code == e.code and all(
                re.search(r"patchsmith-\w+\.json$", f) for f in changed))  # (they have the date of the last time)
            if place == places[-1]:  # (without the profile, as with a new copy of PatchSmith)
                os.remove(automatic.find_profile(folder))
            d = {}
            automatic.restore(folder, silent, outcome=d)
            check("...'Restore originals' from there gives everything back (%s)" % d["outcome"].code,
                  d["outcome"].code == "OK" and paths.fingerprints(game) == before)
    nested = put(os.path.join(base, "two"), *(f.replace("%s", n) for n in ("One", "Two") for f in UNITY))
    check("two games next to each other: it is not known whose folder it is",
          chosen_folder.above(os.path.join(nested, "One_Data")) is None)
    put(nested, "Other/Night Train.zip")
    check("a folder that only is next to a game is not a part of it",
          chosen_folder.above(os.path.join(nested, "Other")) is None
          and chosen_folder.above(os.path.join(nested, "missing", "One_Data")) is None)


    beside = os.path.join(base, "beside")  # (an archive extracted straight into the folder of the games)
    unreal_game(beside)
    put(beside, "Proj.exe", "Meadow/Meadow.exe", "Meadow/Content/Fonts/Title.xnb")
    before = paths.fingerprints(beside)
    made, e, _log = chosen(os.path.join(beside, "Meadow", "Content"))
    check("the folder Content of another game, next to one of Unreal: that one is not touched (%s)" % e.code,
          made is None and not e.written and paths.fingerprints(beside) == before)
    check("...while its own is a part of it", same(chosen_folder.above(os.path.join(beside, "Proj", "Content")), beside)
          and same(chosen_folder.above(os.path.join(beside, "Engine", "Binaries")), beside))


def test_new_version(base):
    """The folder above the game's is chosen again, and a new version of the game took the place of the one that was
    translated."""
    for name, create in (("Unity", paths.create_unity), ("RenPy", lambda f: test_renpy.game(f, "rpy"))):
        folder = os.path.join(base, "version", name)
        old, new = os.path.join(folder, "Story-1.0"), os.path.join(folder, "Story-1.1")
        create(old)
        check("%s: the first version is translated from the folder above" % name, same(chosen(folder)[0], old))
        profile = automatic.find_profile(folder)
        shutil.rmtree(old)
        create(new)
        before = paths.fingerprints(folder)
        similar = automatic.same_games(folder, "it", test=True)
        check("...the new one, in another folder: PatchSmith knows the game", [(x["profile"], x["moved"])
              for x in similar] == [(profile, True)])
        made, e, _log = chosen(folder, reuse=profile)
        check("...and translates it with the same profile (%s, %s)" % (e.code, e.reason), same(made, new) and e.written
              and automatic.find_profile(folder) == profile and not automatic.same_games(folder, "it", test=True))
        automatic.restore(folder, silent)
        check("...'Restore originals' works", paths.fingerprints(folder) == before)


def test_which_game(app, root, base):
    """The last window: it starts the game that was translated, and names it if it is in a folder inside the chosen
    one."""
    base = os.path.join(base, "which")
    started, real = [], gui.launch.start
    gui.launch.start = started.append
    answers = {"Translation installed": "start_game", "Translation reapplied": "start_game",
               "Same game already translated?": "start_over"}
    paths.ANSWERS.update(answers)

    def translate(folder, press=app._translate):
        n = len(paths.WINDOWS)
        del started[:]
        app.folder.set(folder)
        press()
        paths.wait_for(app, root)
        return paths.windows_from(n)[-1][2]
    try:
        games = os.path.join(base, "Games")  # a game that PatchSmith does not know, next to one that it translates
        test_rpgmaker.mz_game(os.path.join(games, "Old Mill"))
        put(games, "Old Mill/Game.exe", "Comet/Comet.exe")
        text = translate(games)
        mill = os.path.join(games, "Old Mill", "Game.exe")
        check("a game inside the chosen folder: the window names it and starts it (%s)" % text[:40],
              text.startswith("Translated game: Old Mill\n\n") and len(started) == 1 and same(started[0], mill))
        text = translate(games, app._reapply)
        check("...'Reapply' too", text.startswith("Translated game: Old Mill\n\n") and same(started[0], mill))
        mixed = os.path.join(base, "Mixed")  # (only one of the two is recognized from its files: not this time)
        fake_web_game.create(os.path.join(mixed, "Comet"))
        put(mixed, "Old Mill/Mill.exe", "Old Mill/data.win")
        text = translate(mixed)
        made = automatic._read_profile(automatic.find_profile(mixed))["file"]
        check("the texts are those of the other game: no name, and nothing starts", "Translated game" not in text
              and not started and made and all(f["path"].startswith("Comet/") for f in made))
        text = translate(os.path.dirname(mill))
        check("...from its own folder it starts, and is not named", "Translated game" not in text
              and same(started[0], mill))
        outer = os.path.join(base, "Ruins v1")
        unreal_game(os.path.join(outer, "Ruins"))
        put(outer, "Ruins/Ruins.exe", "_CommonRedist/vc_redist.x64.exe")
        text = translate(outer)
        check("Unreal in a folder inside another, as from a zip: the same", text.startswith("Translated game: Ruins\n")
              and len(started) == 1 and same(started[0], os.path.join(outer, "Ruins", "Ruins.exe")))
        space = os.path.join(base, "Space")
        paths.create_unity(space)
        text = translate(os.path.join(space, paths.PRODUCT + "_Data"))
        check("from a folder inside the game: its program starts, and it is not named", "Translated game" not in text
              and len(started) == 1 and same(started[0], os.path.join(space, paths.PRODUCT + ".exe")))
    finally:
        gui.launch.start = real
        for title in answers:
            del paths.ANSWERS[title]


def main(base):
    global RECOMMENDED
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    RECOMMENDED = ollama.recommended_model
    paths.prepare(base)
    menu_words._tables["it"] = {}  # (the texts here are words with a ready translation: see test_rpgmaker_terms)
    adapter_unreal.game_open = lambda c: False
    test_pace()
    test_choices(base)
    test_download()
    test_components(base)
    test_awake()
    test_engines(base)
    test_encrypted(base)
    root, app = paths.open_window()
    try:
        test_window(app, root, base)
        test_which_game(app, root, base)
    finally:
        root.destroy()
    test_second_round(base)  # (after the window: the other games take its translations)
    test_twine(base)
    test_more_games(base)
    test_no_game(base)
    test_inside(base)
    test_new_version(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(0 if main(sys.argv[1]) else 1)
