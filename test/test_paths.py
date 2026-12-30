"""Complete paths of someone who only uses the interface (final review of 0.16): fake games, fake translators,
no network, no real game, no Ollama.

Usage: python -I test/test_paths.py <empty_temp_folder>
Opens PatchSmith's window (like test/test_gui.py: the dialogs are recorded and answered from here) and
does what a player would do:
- a new web game: Analyze and translate, after-play check, Fix translations, Restore and Reapply,
  Create report;
- a new GameMaker game (language files in the style of Another Door): translation, a translation the font cannot
  draw (rejected and shown in "Fix translations");
- a new Unity Mono game: BepInEx and XUnity (fake packages), PatchSmith's translator of new lines; after a
  session (real logs, reduced, from test/data/signals) the check on opening, "Details" and "Re-translate";
  a fix made with the game open, written by the check afterwards, Restore and Reapply, the report;
- the game open before starting and during the work, the online translator paused or blocked halfway, the local
  translator not installed, texts left untranslated.
For each dialog it checks that it tells the next step in plain Italian (a button or an instruction), without
technical names (smith.py, JSON file, traceback).
PatchSmith's data go to PATCHSMITH_DATA (test/run_all.py creates one for the test); without it, to a
folder inside the test's folder.
"""
import glob
import hashlib
import json
import os
import re
import shutil
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["PATCHSMITH_UPDATES"] = "0"  # no network: the window does not ask for a newer version

import tkinter as tk  # noqa: E402

import fake_web_game  # noqa: E402
import test_checks as pc  # noqa: E402  (fake Unity game, fake packages, reduced real logs)
import test_formats as pf  # noqa: E402  (GameMaker game in the style of Another Door, fake translator)
import fake_unity  # noqa: E402
from patchsmith import (adapter_unity, auto as automatic, backend, checks, corrections,
                        outcome, gui, limiter, ollama, project, report,
                        xunity_service, system, steam, theme)

OUTCOMES = []
WINDOWS = []  # (type, title, text, buttons)
ANSWERS = {}  # title -> answer (or list of answers): None = OK/Cancel/dialog closed
# words that tell the player what to do next (a button or an instruction in the text)
STEP = re.compile(r"\b(press|start|choose|close|try|install|use|open|create|fix|leave|play|check|reapply|wait|"
                   r"you can|need|just|move|paste|restart|go back|return|stay|remain|tell me|do\b)\w*",
                   re.I)
TECHNICAL = re.compile(r"smith\.py|Traceback|\.json\b|\bNone\b|%[sd]\b|\{\}|Errno|Exception|KeyError|TypeError|"
                     r"\bprofile\b|PATCHSMITH_", re.I)


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name, flush=True)


def silent(_):
    pass


def _dialog_answer(title_text, default_language=None):
    r = ANSWERS.get(title_text, default_language)
    if isinstance(r, list):
        r = r.pop(0) if r else default_language
    return r


def _choose(_g, _c, title_text, text, buttons, kind="info"):
    WINDOWS.append(("choose", title_text, text, list(buttons)))
    print("WINDOW [%s] %s | %s | %s" % (kind, title_text, " ".join(text.split()), [p for p, _ in buttons]))
    return _dialog_answer(title_text)


def _ask(_g, _c, title_text, text):
    WINDOWS.append(("ask", title_text, text, [("Yes", True), ("No", False)]))
    response = bool(_dialog_answer(title_text, False))
    print("QUESTION %s | %s | answer: %s" % (title_text, " ".join(text.split()), "yes" if response else "no"))
    return response


def _inform(_g, _c, title_text, text):
    WINDOWS.append(("inform", title_text, text, [("OK", None)]))
    print("WARNING %s | %s" % (title_text, " ".join(text.split())))


def is_clear(f):
    """The dialog tells the next step (a button other than OK/Cancel, or an instruction in the text) without technical
    names."""
    _, title_text, text, buttons = f
    others = [p for p, v in buttons if v not in (None, False, True)]
    finished = re.search(r"no problem|Start the game", text)  # nothing to do: OK is enough
    return not TECHNICAL.search(title_text + " " + text) and bool(others or finished or STEP.search(text))


def windows_from(n):
    return WINDOWS[n:]


def latest(title_text=None, src_lang=0):
    choices = [f for f in WINDOWS[src_lang:] if title_text is None or f[1] == title_text]
    return choices[-1] if choices else ("", "", "", [])


def buttons(f):
    return [v for _, v in f[3]]


def wait_for(app, root, seconds=120):
    """Waits for the end of the running work and lets the last messages (and the final dialog) arrive."""
    start = time.time()
    for _ in range(3):
        root.update()
        time.sleep(0.02)
    while app.work is not None and app.work.is_alive() and time.time() - start < seconds:
        root.update()
        time.sleep(0.03)
    for _ in range(25):
        root.update()
        time.sleep(0.03)


def fingerprints(folder):
    output = {}
    for r, _, fs in os.walk(folder):
        for n in fs:
            p = os.path.join(r, n)
            with open(p, "rb") as f:
                output[os.path.relpath(p, folder)] = hashlib.sha256(f.read()).hexdigest()
    return output


class Translator(backend.Backend):
    """A "real" fake translator (not the 'fake' backend: real translation memory): words reversed, recognizable;
    those in ODD come back with a character no font has, or the same as the original."""
    name = "dictionary"
    ODD = {}

    def __init__(self):
        self.received = []

    def translate_lines(self, lines, origin, dest_lang, *_a, **_k):
        from patchsmith import interruption
        interruption.check()
        self.received += list(lines)
        return [self.ODD.get(r, pf.ITALIAN.get(r, pf.mock(r))) for r in lines]


class Blocked(Translator):
    """Translates the first group of texts, then the online service blocks the requests (like a Google 429)."""
    max_texts = 3

    def translate_lines(self, lines, origin, dest_lang, *_a, **_k):
        if self.received:
            limiter.Limiter("google", log=None).blocked(429, "test")
            raise backend.Blocked("Google rejected the requests (too many requests): I'll try again later.",
                                   "TRANSLATOR_BLOCKED")
        return super().translate_lines(lines, origin, dest_lang)


# --- setup -------------------------------------------------------------------------------------------------

def prepare(base):
    theme.inform = theme.warn = theme.error = _inform
    theme.ask = _ask
    theme.choose = _choose
    gui.show_file = lambda _p: None
    gui._open = lambda _p: None
    report.desktop_folder = lambda: os.path.join(base, "Desktop")
    ollama.folder = lambda: os.path.join(base, "ollama")
    automatic.GAME_SPACE = automatic.DATA_SPACE = 0
    ollama.recommended_model = lambda gb=None: ("1.8b", "Your graphics card has 4 GB of memory: I recommend the Fast "
                                                      "model.")
    if not os.environ.get("PATCHSMITH_DATA"):
        project.DATA_ROOT = os.path.join(base, "data_folder")
    gui.SETTINGS = None
    for v, rel in (("LOCALAPPDATA", "appdata"), ("USERPROFILE", "user"), ("TEMP", "temp")):
        if not os.environ.get("PATCHSMITH_DATA"):  # (with run_all they are already test folders)
            os.environ[v] = os.path.join(base, rel)
        os.makedirs(os.environ[v], exist_ok=True)
    steam.steam_folder = lambda: None
    steam.game_installed = lambda folder, steam=None: None
    steam.identify_from_executables = lambda folder: None
    checks.crash_events = lambda since: []  # never the real Windows log
    # the local translator "installed" (simulated state) and the fake translator in place of all of them
    STATE["local"] = "ready"
    ollama.state = lambda: STATE["local"]
    ollama.installed = lambda: STATE["local"] == "ready"
    ollama.model_present = lambda key=None: STATE["local"] == "ready"
    automatic.create_backend = checks.create_backend = create_backend
    STATE["translator"] = Translator
    # Unity: BepInEx and XUnity packages already "downloaded", the translator's plugin without a compiler
    pc.prepare_components(os.path.join(base, "components"))
    adapter_unity._compile_plugin = pc._fake_plugin


STATE = {}


def create_backend(name, log=print):
    """Like backend.create_backend, but with the fake translator: the local translator not installed does not start,
    the online one, if paused, says so (pause(), like GoogleFree)."""
    if name == "local" and STATE["local"] != "ready":
        raise backend.BackendError(backend.NOT_INSTALLED, "TRANSLATOR_MISSING", command=backend.INSTALL_COMMAND)
    t = STATE["translator"]()
    if name in ("google", "deepl", "mymemory"):
        t.pause = lambda: limiter.Limiter(name, log=None).pause()
    return t


def open_window():
    root = tk.Tk()
    app = gui.App(root)
    for _ in range(20):
        root.update()
        time.sleep(0.02)
    app.translator.set(gui.TRANSLATORS["local"])
    app._change_translator()
    return root, app


# --- 1. web game -------------------------------------------------------------------------------------------

def web_path(app, root, base):
    game = os.path.join(base, "games", "Lantern Keeper")
    fake_web_game.create(game)
    originals = fingerprints(game)
    app.folder.set(game)
    n = len(WINDOWS)
    app._translate()
    wait_for(app, root)
    end = latest(src_lang=n)
    check("web: 'Analyze and translate' with the local translator -> 'Translation installed' with the summary and "
              "the next step (%s)" % end[1], end[1] == "Translation installed" and "Translated texts" in end[2]
              and is_clear(end))
    texts_file = os.path.join(game, *fake_web_game.TEXTS_FILE.split("/"))
    with open(texts_file, encoding="utf-8") as f:
        translated = f.read()
    check("web: the game's file is translated", "Start a new game" not in translated)

    # after-play check from the button: nothing to do
    n = len(WINDOWS)
    app._check()
    wait_for(app, root)
    end = latest(src_lang=n)
    check("web: check after playing -> no problems, with the next step",
              end[1] == "Check after playing" and is_clear(end)
              and "no problem" in app.check_status.get())

    # Fix translations: one line fixed and saved, then Reapply on its own
    window = app._fix()
    window._go_to("Start a new game")
    window.translation_text.delete("1.0", "end")
    window.translation_text.insert("1.0", "Inizia una nuova partita")
    for _ in range(5):
        root.update()
    n = len(WINDOWS)
    window.save()
    wait_for(app, root)
    end = latest(src_lang=n)
    with open(texts_file, encoding="utf-8") as f:
        check("web: fix saved and written to the game on its own ('Translation reapplied')",
                  "Inizia una nuova partita" in f.read() and end[1] == "Translation reapplied" and is_clear(end))

    # Restore (confirm) and then Reapply
    ANSWERS["Restore"] = True
    n = len(WINDOWS)
    app._restore()
    wait_for(app, root)
    end = latest(src_lang=n)
    check("web: 'Restore originals' -> 'Originals restored', files identical to the original",
              end[1] == "Originals restored" and fingerprints(game) == originals and is_clear(end))
    n = len(WINDOWS)
    app._reapply()
    wait_for(app, root)
    end = latest(src_lang=n)
    with open(texts_file, encoding="utf-8") as f:
        check("web: 'Reapply' after Restore -> translated again, with the fix",
                  "Inizia una nuova partita" in f.read() and end[1] == "Translation reapplied" and is_clear(end))

    # Create report: the zip with the logs, the game profile and the texts with problems, without game files
    n = len(WINDOWS)
    app._create_report()
    wait_for(app, root)
    end = latest(src_lang=n)
    zips = glob.glob(os.path.join(glob.escape(report.desktop_folder()), "*.zip"))
    names = zipfile.ZipFile(zips[-1]).namelist() if zips else []
    check("web: 'Create report' -> 'Report generated' on the Desktop with the logs and the profile",
              end[1] == "Report generated" and any(x.startswith("logs/") for x in names)
              and any(x.startswith("profile/") for x in names) and not any(x.endswith(".html") for x in names))
    return game


class Fast(Translator):
    """The local translator's Fast model."""
    name, key = "local", "1.8b"


class Quality(Translator):
    name, key = "local", "7b"

    def translate_lines(self, lines, origin, dest_lang, *_a, **_k):
        return ["Ecco: " + pf.mock(r) for r in lines]


def start_path(app, root, base):
    """"Start the game" in the final dialog: it starts the game just translated, also if another folder is chosen."""
    game, started = os.path.join(base, "games", "Paper Planes"), []
    fake_web_game.create(game)
    folder, way, start = app.folder.get(), gui.launch.way, gui.launch.start
    gui.launch.way, gui.launch.start = lambda f: os.path.join(f, "Planes.exe"), started.append
    ANSWERS["Translation installed"] = ["start_game"]
    app.folder.set(game)
    try:
        n = len(WINDOWS)
        app._translate()
        wait_for(app, root)
        final = latest("Translation installed", n)
        check("the final dialog offers to start the game, and starts it (%s)" % [os.path.basename(p) for p in started],
              "start_game" in buttons(final) and started == [os.path.join(game, "Planes.exe")])

        def refused(_target):
            raise OSError(5, "Access denied")
        gui.launch.start, lines, log = refused, [], app._log
        app._log = lambda m: lines.append(m) or log(m)
        ANSWERS["Translation reapplied"] = ["start_game"]
        app._reapply()
        wait_for(app, root)
        check("a game that Windows doesn't start: a line in the log, no crash",
              any("The game didn't start (Access denied)" in m for m in lines))
    finally:
        app.__dict__.pop("_log", None)
        gui.launch.way, gui.launch.start = way, start
        ANSWERS.pop("Translation installed", None)
        ANSWERS.pop("Translation reapplied", None)
        app.folder.set(folder)


def quality_path(app, root, base):
    """A game translated with Fast, then "Analyze and translate" with Quality chosen: the button that redoes them."""
    from patchsmith import corrections
    game = os.path.join(base, "games", "Paper Boats")
    fake_web_game.create(game)
    folder, model = app.folder.get(), app.local_model.get()
    app.folder.set(game)
    app.local_model.set(gui.LOCAL_MODELS["1.8b"])
    STATE["translator"] = Fast
    real, real_estimate = corrections.create_translator, ollama.expected_seconds
    corrections.create_translator = lambda name, model=None, log=print: Quality() if model == "7b" else Fast()
    ollama.expected_seconds = lambda *_a, **_k: 240
    try:
        n = len(WINDOWS)
        app._translate()
        wait_for(app, root)
        first = latest("Translation installed", n)
        app.local_model.set(gui.LOCAL_MODELS["7b"])
        STATE["translator"] = Quality
        ANSWERS["Translation installed"] = ["quality"]
        n = len(WINDOWS)
        app._translate()
        wait_for(app, root)
        second = latest("Translation installed", n)
        wait_for(app, root)
        third = latest("Translations redone", n)
        with open(os.path.join(game, *fake_web_game.TEXTS_FILE.split("/")), encoding="utf-8") as f:
            text = f.read()
        ANSWERS.pop("Translation installed", None)
        n = len(WINDOWS)
        app._translate()
        wait_for(app, root)
        fourth = latest("Translation installed", n)
        asked, install, present = [], app._install_local, ollama.model_present
        app._install_local, ollama.model_present = lambda then=None, only=None: asked.append((only, then)), \
            lambda key=None: key != "7b"
        try:
            app._action("quality", None)
        finally:
            app._install_local, ollama.model_present = install, present
        check("Quality chosen but never downloaded: it is installed first, then the texts are redone",
              [(only, callable(then)) for only, then in asked] == [("7b", True)])
        check("Fast, then Quality chosen: the final dialog offers to redo those texts (with the time), it does, and "
              "then does not offer it again (%s)" % [[b for b in buttons(x) if b] for x in (first, second, fourth)],
              first[1] and "quality" not in buttons(first) and "quality" in buttons(second)
              and "translated with the Fast model" in second[2] and third[1] and text.count("Ecco: ") > 10
              and fourth[1] and "quality" not in buttons(fourth))
    finally:
        corrections.create_translator, ollama.expected_seconds = real, real_estimate
        STATE["translator"] = Translator
        ANSWERS.pop("Translation installed", None)
        app.local_model.set(model)
        app.folder.set(folder)


# --- 2. game open, translator paused or blocked, local one not installed, texts left untranslated -------------

def unexpected_path(app, root, base):
    game = os.path.join(base, "games", "Ember Road")
    fake_web_game.create(game)
    app.folder.set(game)
    real_is_open = system.game_open
    # game open before starting: nothing starts, "Try again" with the game closed starts
    state = {"is_open": True}
    system.game_open = lambda _c: state["is_open"]
    ANSWERS["The game is open"] = ["retry"]
    try:
        n = len(WINDOWS)
        app._translate()
        question = latest(src_lang=n)
        state["is_open"] = False
        wait_for(app, root)
    finally:
        system.game_open = real_is_open
    end = latest(src_lang=n)
    check("game open before starting: 'The game is open' with 'Try again'; once closed, 'Try again' translates",
              question[1] == "The game is open" and "retry" in buttons(question) and is_clear(question)
              and end[1] == "Translation installed")

    # online translator paused before starting: "Continue anyway" -> only the saved translations
    other = os.path.join(base, "games", "Frost Hollow")
    fake_web_game.create(other)
    app.folder.set(other)
    app.translator.set(gui.TRANSLATORS["google"])
    app._change_translator()
    limiter.Limiter("google", log=None).blocked(429, "test")
    ANSWERS["Translator paused"] = ["continue"]
    try:
        n = len(WINDOWS)
        app._translate()
        wait_for(app, root)
    finally:
        limiter.Limiter("google", log=None).reset()
    pause = latest("Translator paused", src_lang=n)
    end = latest(src_lang=n)
    check("Google paused: dialog with 'Use the local translator'; 'Continue anyway' -> outcome with the next step "
              "(%s: %s)" % (end[1], buttons(end)), pause[1] and "use_local" in buttons(pause) and is_clear(pause)
              and end[1] in ("Translation interrupted", "Translation partially installed") and is_clear(end)
              and "use_local" in buttons(end))
    # "Use the local translator" from the final dialog: selects it and translates
    n = len(WINDOWS)
    app._action("use_local", app.last_outcome)
    wait_for(app, root)
    end = latest(src_lang=n)
    check("... 'Use the local translator': chosen and translated ('%s')" % end[1],
              app._chosen == "local" and end[1] == "Translation installed")

    # Google blocked halfway through the work: "Translation interrupted", the translations done stay
    third = os.path.join(base, "games", "Moss Gate")
    fake_web_game.create(third)
    app.folder.set(third)
    app.translator.set(gui.TRANSLATORS["google"])
    app._change_translator()
    STATE["translator"] = Blocked
    try:
        n = len(WINDOWS)
        app._translate()
        wait_for(app, root)
    finally:
        STATE["translator"] = Translator
        limiter.Limiter("google", log=None).reset()
    end = latest(src_lang=n)
    check("Google blocked halfway: '%s' with the next step and 'Use the local translator' (%s)"
              % (end[1], buttons(end)), end[1] in ("Translation interrupted", "Translation partially installed")
              and is_clear(end) and "use_local" in buttons(end))

    # local translator not installed: the game is read, then the proposal with its texts and the times; once installed
    # (fake) -> the translation starts again on its own
    app.translator.set(gui.TRANSLATORS["local"])
    app._change_translator()
    STATE["local"] = "not installed"
    fourth = os.path.join(base, "games", "Salt Marsh")
    fake_web_game.create(fourth)
    originals = fingerprints(fourth)
    app.folder.set(fourth)
    n = len(WINDOWS)
    app._translate()
    wait_for(app, root)
    end = latest(src_lang=n)
    check("local translator not installed: the game is read, one dialog (%s) with its texts, the two models and "
              "'Cancel', game not touched" % end[1], len(WINDOWS) == n + 1
              and end[1] == "Install the local translator?"
              and re.search(r"The game has \d+ texts to translate", end[2])
              and buttons(end) == ["1.8b", "7b", None] and end[2].count("for this game") == 2
              and fingerprints(fourth) == originals)
    actual = ollama.install, backend.probe_local

    def install(selected, log=print):
        STATE["local"] = "ready"
        return True

    ollama.install = install
    backend.probe_local = lambda model=None, log=print, **_k: {
        "ok": True, "message": "ready, on the graphics card: \"Start game\" -> \"Inizia\".", "gpu": 1.0}
    ANSWERS["Install the local translator?"] = "1.8b"
    try:
        STATE["local"] = "not installed"
        n = len(WINDOWS)
        app._translate()
        wait_for(app, root)  # the installation
        wait_for(app, root)  # and then the translation that was waiting
    finally:
        ollama.install, backend.probe_local = actual
        STATE["local"] = "ready"
    end = latest(src_lang=n)
    check("the model chosen there: installs (fake), test sentence, then translates on its own ('%s')"
              % end[1], end[1] == "Translation installed")

    # a text left untranslated (the translator never translates it): "Show remaining" and "Fix translations"
    fifth = os.path.join(base, "games", "Tide Bell")
    fake_web_game.create(fifth)
    app.folder.set(fifth)
    Translator.ODD = {"Rest here to save your progress and recover your strength.": ""}
    try:
        n = len(WINDOWS)
        app._translate()
        wait_for(app, root)
    finally:
        Translator.ODD = {}
    end = latest(src_lang=n)
    check("texts left untranslated: '%s' with 'Show remaining' and 'Fix translations' (%s)"
              % (end[1], buttons(end)), end[1] == "Translation partially installed" and is_clear(end)
              and "fix" in buttons(end)
              and "Rest here" in end[2] + json.dumps(app.last_outcome.remaining_examples))
    open_toplevels = []
    app._fix = lambda filter_=None: open_toplevels.append(filter_)
    try:
        app._action("fix", app.last_outcome)
    finally:
        del app._fix
    check("... 'Fix translations' opens the list of the remaining ones", open_toplevels == ["remaining"])
    window = app._fix("remaining")
    lines = len(window.tree.get_children()) if window else 0
    check("... the window shows the remaining texts (%d)" % lines, lines >= 1)
    if window:
        window.close()


# --- 3. GameMaker game -------------------------------------------------------------------------------------

def gamemaker_path(app, root, base):
    game = os.path.join(base, "games", "Fake Door")
    pf.door_game(game)
    originals = fingerprints(game)
    app.folder.set(game)
    # the game open during the work (opened after the checks before starting): the translations stay saved and
    # nothing is written; "Try again" with the game closed writes them. One translation has a character that no font
    # of the game has (a star): the game could not show it
    real_is_open = project.game_open
    project.game_open = lambda _c: True
    Translator.ODD = {"VULTURE TOKEN": "GETTONE ★ AVVOLTOIO"}
    try:
        n = len(WINDOWS)
        app._translate()
        wait_for(app, root)
    finally:
        project.game_open = real_is_open
    end = latest(src_lang=n)
    check("GameMaker open during the work: 'The game is open' (translations ready, not written) with Try again "
              "(%s: %s)" % (end[1], buttons(end)), end[1] == "The game is open" and "close_game" in buttons(end)
              and is_clear(end) and fingerprints(game) == originals)
    try:
        n = len(WINDOWS)
        app._action("close_game", app.last_outcome)  # "Try again", with the game closed
        wait_for(app, root)
    finally:
        Translator.ODD = {}
    end = latest(src_lang=n)
    check("GameMaker: '%s' with the next step; the translation the font cannot draw leads to the list "
              "'Not written to the game' (%s)" % (end[1], buttons(end)),
              end[1] == "Translation partially installed" and is_clear(end) and "fix" in buttons(end)
              and outcome.fixes_filter(app.last_outcome) == "game" and "\"Not written to the game\"" in end[2]
              and "\"Left untranslated\"" not in end[2])
    with open(os.path.join(game, "localization", "stringsEN.json"), encoding="utf-8") as f:
        translated = f.read()
    check("GameMaker: English file translated, the star never written to the game", "Gioca" in translated
              and "★" not in translated)
    # the after-play check: nothing to do
    n = len(WINDOWS)
    app._check()
    wait_for(app, root)
    end = latest(src_lang=n)
    check("GameMaker: check after playing with the next step (%s)" % end[1], is_clear(end))
    window = app._fix("game")
    entries = [window.tree.item(i, "values")[0] for i in window.tree.get_children()] if window else []
    check("GameMaker: the translation with the star is in 'Not written to the game' (%s)" % entries[:3],
              any("VULTURE" in v for v in entries))
    if window:
        window.close()
    ANSWERS["Restore"] = True
    app._restore()
    wait_for(app, root)
    check("GameMaker: Restore -> files identical to the original", fingerprints(game) == originals)
    return game


# --- 4. Unity Mono game ------------------------------------------------------------------------------------

COMPANY, PRODUCT = "Fake Studio", "Lumen Mine"


def create_unity(game):
    pc.create_unity_game(game, PRODUCT, "2022.3.10f1", COMPANY, PRODUCT)
    open(os.path.join(game, "UnityPlayer.dll"), "wb").write(b"fake")
    sentences = ["Start a new game", "Welcome to the old mine. Collect all the gems!", "Press any key to continue",
             "The door is locked. Find the key first.", "Settings and options", "Your lantern is running out of oil."]
    with open(os.path.join(game, PRODUCT + "_Data", "Managed", "Assembly-CSharp.dll"), "wb") as f:
        f.write(fake_unity.dll(sentences))


UNITY_ORIGINALS = {}


def unity_path(app, root, base):
    game = os.path.join(base, "games", PRODUCT)
    create_unity(game)
    originals = fingerprints(game)
    UNITY_ORIGINALS.update(originals)
    app.folder.set(game)
    n = len(WINDOWS)
    Translator.ODD = {"The door is locked. Find the key first.": "La porta è chiusa. Trova prima la chiave."}
    try:
        app._translate()
        wait_for(app, root)
    finally:
        Translator.ODD = {}
    end = latest(src_lang=n)
    check("Unity: 'Translation installed' with ALT+T and who translates the new phrases (%s)" % end[1],
              end[1] == "Translation installed" and "ALT+T" in end[2] and "PatchSmith" in end[2] and is_clear(end))
    ini = adapter_unity.read_ini(os.path.join(game, *adapter_unity.CONFIG_XUNITY.split("/")))
    check("Unity: new phrases to PatchSmith's translator (CustomTranslate), Unity log enabled",
              (ini.get("Service") or {}).get("Endpoint") == "CustomTranslate"
              and adapter_unity.service_installed(game) and adapter_unity.unity_log_enabled(game))
    path = automatic.find_profile(game)
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    name = profile["name"]

    # a fix made with the game open: it stays waiting ("Try again" not pressed, the player plays)
    real_is_open = system.game_open
    window = app._fix()
    window._go_to("Start a new game")
    window.translation_text.delete("1.0", "end")
    window.translation_text.insert("1.0", "Nuova partita")
    for _ in range(5):
        root.update()
    system.game_open = lambda _c: True
    try:
        n = len(WINDOWS)
        window.save()
        wait_for(app, root)
    finally:
        system.game_open = real_is_open
    question = latest(src_lang=n)
    check("Unity: fix saved with the game open: 'The game is open' with 'Try again' (%s)" % question[1],
              question[1] == "The game is open" and is_clear(question))
    check("Unity: the fix is waiting to be written", "Start a new game" in corrections.to_write(profile))

    # after the session: the reduced real logs (Google stopped in Player-prev.log, letters the font lacks in
    # Player.log, crash on start) and the journal of new lines
    time.sleep(1.2)
    after = time.time() - 0.5  # (after PatchSmith's last write to the game, before the check)
    user = os.environ["USERPROFILE"]
    locallow = os.path.join(user, "AppData", "LocalLow", COMPANY, PRODUCT)
    google_error = pc.with_path(pc.read_file(os.path.join(pc.SIGNALS, "unity-player-google-error.log")),
                                    pc.NEW_COPY, game)
    google_error = google_error.replace("One Million Coins_Data", PRODUCT + "_Data")
    pc.write(os.path.join(locallow, "Player-prev.log"), google_error, after)
    letters = ("Mono path[0] = '%s/%s_Data/Managed'\n" % (game.replace("\\", "/"), PRODUCT) +
               "The character with Unicode value \\u00E8 was not found in the [LiberationSans SDF] font asset or any "
               "potential fallbacks. It was replaced by Unicode character \\u25A1 in text object [Text].\n")
    pc.write(os.path.join(locallow, "Player.log"), letters, after)
    pc.write(xunity_service.journal_path(name), pc.read_file(os.path.join(pc.SIGNALS, "journal-requests.jsonl")))
    os.utime(xunity_service.journal_path(name), (after, after))
    return game, name, path


def unity_path_after(app, root, base, game, name, path):
    """At the next opening of PatchSmith (new window): the after-play check starts on its own, without
    dialogs; the line under the folder, "Details", "Re-translate"; then Restore, Reapply and the report."""
    originals = UNITY_ORIGINALS
    n = len(WINDOWS)
    start = time.time()
    while (app.work is None or app.work.is_alive()) and time.time() - start < 60:
        root.update()
        time.sleep(0.03)
    wait_for(app, root)
    line = app.check_status.get()
    print("LINE:", line, "| Re-translate:", app.btn_retranslate.winfo_manager() and app.btn_retranslate.cget("text"))
    check("Unity: check on opening without dialogs, the line under the folder with 'Details' (%s)" % line,
              len(WINDOWS) == n and line.startswith("After the last session") and
              app.btn_details.winfo_manager() == "pack")
    with open(path, encoding="utf-8") as f:
        profile = json.load(f)
    entries = adapter_unity.xunity_cache_entries(game, "it")
    check("Unity: letters the font lacks noted and phrases already written adapted (è -> e')",
              "è" in (profile.get("missing_chars") or "") and not any("è" in v for v in entries.values()))
    check("Unity: the fix made with the game open written to the cache by the check on opening (%s)"
              % entries.get("Start a new game"), entries.get("Start a new game") == "Nuova partita"
              and not corrections.to_write(profile))
    n = len(WINDOWS)
    app._check_details()
    details = windows_from(n)
    check("Unity: 'Details' -> dialogs with the next step for each problem, the fix written on its own too "
              "(%s)" % [f[1] for f in details], details and all(is_clear(f) for f in details)
              and any("while the game was open was not in the game yet" in f[2] for f in details))
    check("Unity: 'Re-translate 5 phrases' button in the line (the journal's phrases)",
              app.btn_retranslate.winfo_manager() == "pack"
              and app.btn_retranslate.cget("text") == "Re-translate 5 phrases")
    n = len(WINDOWS)
    app._retranslate()
    wait_for(app, root)
    end = latest(src_lang=n)
    check("Unity: 'Re-translate 5 phrases' -> translated and put in the game, dialog with the next step (%s)" % end[1],
              is_clear(end) and "5 phrases translated and written to the game" in end[2])

    # Restore and Reapply: everything removed and everything back, with the adapted letters
    ANSWERS["Restore"] = True
    n = len(WINDOWS)
    app._restore()
    wait_for(app, root)
    end = latest(src_lang=n)
    remaining = sorted(set(fingerprints(game)) - set(originals))
    check("Unity: Restore -> no PatchSmith, BepInEx or XUnity files in the game (%s)" % remaining[:5],
              end[1] == "Originals restored" and fingerprints(game) == originals)
    n = len(WINDOWS)
    app._reapply()
    wait_for(app, root)
    end = latest(src_lang=n)
    entries = adapter_unity.xunity_cache_entries(game, "it")
    check("Unity: Reapply -> installed again, with the fix and the adapted letters (%s)" % end[1],
              end[1] == "Translation reapplied" and entries.get("Start a new game") == "Nuova partita"
              and not any("è" in v for v in entries.values()) and adapter_unity.unity_log_enabled(game))

    # the report: the Unity and BepInEx logs, the configuration, the check, the fonts' letters
    n = len(WINDOWS)
    app._create_report()
    wait_for(app, root)
    zips = sorted(glob.glob(os.path.join(glob.escape(report.desktop_folder()), "*.zip")), key=os.path.getmtime)
    names = zipfile.ZipFile(zips[-1]).namelist() if zips else []
    print("REPORT:", names)
    check("Unity: report with Player.log, XUnity and BepInEx configuration, check and journal",
              any(x.endswith("Player.log") for x in names) and any("AutoTranslatorConfig.ini" in x for x in names)
              and any("BepInEx.cfg" in x for x in names) and any(x.endswith(".controllo.json") for x in names)
              and any(x.endswith(".richieste.jsonl") for x in names))
    return game


def main(base):
    base = os.path.abspath(base)
    if os.path.exists(base) and os.listdir(base):
        raise SystemExit("The test folder must be empty: %s" % base)
    os.makedirs(base, exist_ok=True)
    prepare(base)
    root, app = open_window()
    try:
        web_path(app, root, base)
        unexpected_path(app, root, base)
        gamemaker_path(app, root, base)
        start_path(app, root, base)
        quality_path(app, root, base)  # (its short texts enter the shared memory: after the others)
        game, name, path = unity_path(app, root, base)
        root.destroy()  # PatchSmith closed, the player plays; then it is reopened
        root, app = open_window()
        unity_path_after(app, root, base, game, name, path)
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
    unclear = [f for f in WINDOWS if not is_clear(f) and f[1] not in ("Restore", "Install the local translator?")]
    for f in unclear:
        print("WINDOW WITHOUT A NEXT STEP OR WITH TECHNICAL NAMES:", f[1], "|", " ".join(f[2].split()), f[3])
    check("every dialog shown tells the next step, without technical names (%d dialogs)" % len(WINDOWS), not unclear)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return not failed


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(0 if main(sys.argv[1]) else 1)
