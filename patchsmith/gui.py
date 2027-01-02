"""Graphical interface (Tkinter, included in Python): choose the game's folder and press Translate.

Every operation ends with a dialog chosen by its outcome (outcome.py: translated, partly, not supported, game
open, translator stopped...) with the buttons for the next step. The log of every operation is also saved to
disk, in logs/ among the user's data (the last MAX_LOGS), with the technical details of the errors; "Create
report" puts them in a zip on the Desktop (report.py).
On opening, the games with new signals after the last session (crash, translator stopped, files put back by the
game...) are checked on their own (checks.py): the result is in the line under the folder, with "Details" (and
"Re-translate" for the lines translated while playing that need redoing).
Once a day, on opening, GitHub is asked whether a newer version exists (github.py): if so, a line at the bottom says
it, with the "Update" button (updater.py: PatchSmith closes, its files are replaced and it opens again; from the
source code, the button of the page to download it from).
"Fix translations…" opens the window with the list of the game's translations and their problems
(gui_corrections.py): the fixes saved there are written to the game on their own ("Reapply"); from there also start
the re-translation of the chosen texts, "Re-translate everything with Quality" and "Start over".
"Installed games…", next to "Browse…", opens the list of the games installed by Steam, Epic Games, GOG and the other
stores (gui_games.py): the chosen one's folder goes in the field, as with "Browse…". So does a folder (or a game's
shortcut) dropped on the window (drop.py).
"Shared translation…" uses a translation of the game made by someone else, or puts this one in a file (gui_shared.py).
"""
import datetime
import glob
import json
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
from tkinter import filedialog, ttk

from . import (__version__, ai_service, auto as automatic, checks, chosen_folder, drop, github, gui_ai, gui_install,
               gui_queue, gui_shared, gui_trial, icon, interruption, language, launch, outcome as outcomes, report,
               steam_store, system, updater, xunity_service)
from . import ui_language as ui, legacy, music, ollama, other_copy, progress, project, sounds, symptoms, theme
from .backend import verify_translator
from .outcome import Outcome
from .project import data_folder
from .text import DETAIL, readable, slug

SETTINGS = None  # None = settings.json among the user's data (project.data_folder); the tests change it
SETTINGS_VERSION = 2
# Translator used by the interface. The "fake" test translator is only available from the command line
# (--backend fake) and for the automatic tests (App.forced_backend).
DEFAULT_BACKEND = "local"  # fallback: the real default is backend.default()
TRANSLATORS = {"local": "Local translator (on your PC)", "google": "Free Google (unofficial)",
              "deepl": "DeepL (with your free key)", "mymemory": "MyMemory (free)",
              "ai": "AI service (with your key)"}
GOOGLE_WARNING = ("Free Google uses the address of Google's web translator, which isn't made for programs: Google can "
                  "reject requests after a few phrases (from some PCs, from the very first) and block them for "
                  "hours.\n\nWhen this happens, PatchSmith stops on its own, pauses Google and saves what it has "
                  "already translated; next to the translator you'll see until when the pause lasts. If you then "
                  'choose another translator, "Analyze and translate" resumes from where you had got to: it only '
                  "translates the missing phrases.\n\nFor translating an entire game, it's best to use a local "
                  "translator (on your PC, with no limits) or DeepL with your free key.")
LOCAL_MODELS = {"1.8b": "Fast (1.8B)", "7b": "Quality (7B)", "4b": "Previous Fast (4B)",
                "12b": "Previous Quality (12B, slower)"}
FOLLOW_GLOSSARY = ("local", "ai")  # the translators that use the terms of the glossary inside the sentences too
# the preliminary checks (automatic.preflight_checks): title and type of the dialog
PREFLIGHT_WINDOWS = {"GAME_OPEN": ("The game is open", "warning"), "LANGUAGE": ("Language to check", "warning"),
                        "READ_ONLY": ("Protected game folder", "error"),
                        "DISK_SPACE": ("Low free space", "warning"),
                        "WRITING": ("Language hard to read", "warning"),
                        "TRANSLATOR_PAUSED": ("Translator paused", "warning"),
                        "SAME_GAME": ("Same game already translated?", "question")}
_STOPPED = object()  # result of a work stopped with the "Stop" button
PADDING = 12  # around the contents of the window
MAX_LOGS = 30  # operation logs kept on disk (the oldest are deleted)


def _settings():
    return SETTINGS or data_folder("settings.json")


def _notepad():
    """Windows Notepad, with the full path (never a notepad.exe from the current folder)."""
    return os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "notepad.exe")


def _open(path):
    """Opens the file with the default program; if Windows has none for that file type (e.g. .json on a new PC),
    with Notepad. OSError if neither works."""
    if sys.platform.startswith("win"):
        try:
            os.startfile(path)  # noqa: S606 - opens the file with the default program
        except OSError:
            subprocess.Popen([_notepad(), path])
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])


def show_file(path):
    """Opens the folder with the file selected (File Explorer)."""
    if sys.platform.startswith("win"):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        _open(os.path.dirname(path))


def open_page(address):
    """Opens a web page in the user's browser; False if it does not work."""
    try:
        return webbrowser.open(address)
    except (OSError, webbrowser.Error):
        return False


def logs_folder():
    return data_folder("logs")


def code_fingerprint():
    """(version written in patchsmith/__init__.py, most recent date of the program's files): if it changes while the
    window is open, PatchSmith was updated and the window still uses the old code."""
    folder = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(folder, "__init__.py"), encoding="utf-8") as f:
            m = re.search(r"__version__\s*=\s*[\"']([^\"']+)[\"']", f.read())
        version = m.group(1) if m else None
    except OSError:
        version = None
    dates = []
    for p in glob.glob(os.path.join(glob.escape(folder), "*.py")):
        try:
            dates.append(os.path.getmtime(p))
        except OSError:
            pass
    return version, max(dates, default=0)


def _fixed_label(n, singular, many):
    return "%d %s" % (n, singular if n == 1 else many)


def _music_note(master, color, on):
    """16x16 musical note drawn here (like the speaker): crossed out if the music is off."""
    img = tk.PhotoImage(master=master, width=16, height=16)
    periods = [(x, y) for x in range(2, 8) for y in range(10, 15)
               if ((x - 4.5) / 2.6) ** 2 + ((y - 12) / 1.9) ** 2 <= 1]
    periods += [(x, y) for x in (7, 8) for y in range(2, 12)]  # the stem
    periods += [(9, 3), (10, 3), (10, 4), (11, 4), (11, 5), (12, 6), (12, 7), (12, 8), (11, 9)]  # the flag
    if not on:
        periods += [(i, 15 - i) for i in range(1, 15)] + [(i, 14 - i) for i in range(1, 14)]
    for x, y in set(periods):
        img.put(color, (x, y))
    return img


def _speaker(master, color, is_on):
    """16x16 speaker drawn here (like the flags): with the waves if on, with the x if off."""
    img = tk.PhotoImage(master=master, width=16, height=16)
    periods = [(x, y) for x in range(1, 4) for y in range(6, 10)]  # the body
    periods += [(x, y) for x in range(4, 8) for y in range(6 - (x - 3), 10 + (x - 3))]  # the cone
    if is_on:
        for radius in (3.0, 5.6):  # two waves
            periods += [(x, y) for x in range(9, 16) for y in range(16)
                      if abs(((x - 7.5) ** 2 + (y - 7.5) ** 2) ** 0.5 - radius) < 0.6 and abs(y - 7.5) < radius * 0.8]
    else:
        periods += [(10 + i, 5 + i) for i in range(6)] + [(10 + i, 10 - i) for i in range(6)]
    for x, y in periods:
        img.put(color, (x, y))
    return img


class App:
    def __init__(self, root):
        self.root = root
        self.tail = queue.Queue()
        self._log_lines = []  # the window's log lines as written (to change language)
        self.work = None
        self._log_file = None  # log file of the running operation (logs/YYYYMMDD-HHMMSS-<game>.log)
        self._lock = threading.Lock()
        self._operation = None  # translate / reapply / restore / install / report / check / retranslate
        self._retry = None  # for "Try again": repeats the last operation on the game
        # of the last Analyze and translate
        self._translate_choices = {"force": False, "translate_anyway": False, "shared": None}
        self._in_error = False
        self.last_outcome = None
        self.check_outcomes = []  # outcomes of the last after-play check (one per game), for "Details"
        self._auto_check = False  # the running check is the one started on its own on opening
        # the loaded code: if the program's files change (update) the user is told to reopen the window
        self._code = code_fingerprint()
        self._warned_code = False
        # errors in the window's commands (pythonw has no console): in the log on disk and in a dialog
        root.report_callback_exception = self._ui_error
        root.title("PatchSmith")  # (the version is in the logs and in the reports)
        try:  # hammer and folder (icon.py) on this window and on those that open later
            icon.apply(root)
        except tk.TclError:  # damaged images: Tk's icon stays
            pass
        prefs = self._read_settings()
        # interface language (flag at the top right): the texts are translated when the window shows them
        self.ui_lang = ui.set_(prefs.get("interface") or ui.default_language())
        ui.hook_tk()
        _translate_constants()
        self.theme_choice = prefs.get("theme", "auto")  # auto (like Windows) / dark / light
        self.sounds_on = bool(prefs.get("sounds", False))  # off by default (button with the speaker)
        self.music_on = bool(prefs.get("music", False))  # off by default (button with the note)
        self.updates_on = prefs.get("updates") is not False  # the daily check for a newer version (github.py)
        self._updates_checked = prefs.get("updates_checked")  # the day of the last answer (YYYY-MM-DD)
        self._ask_steam = steam_store.wanted(_settings())  # only from the file, no button
        self._latest_version = prefs.get("latest_version")  # ... and the version it gave
        self._sound_pending = False  # true at the end of an operation, until the first dialog (_dialog_sound)
        self._forced_sound = None  # the sound to use for the next dialog instead of the one of its type
        theme.ON_SHOW = self._dialog_sound
        # the click of every button, also in the other windows (dialogs, "Fix translations")
        root.bind_class("TButton", "<ButtonPress-1>", self._button_click, add="+")
        if prefs.get("version", 1) < 2:  # since 0.2.1 the game's language is detected on its own
            prefs["from"] = language.AUTO
        self.colors = theme.apply(root, self.theme_choice)

        frame = ttk.Frame(root, padding=PADDING)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="Game folder:").grid(row=0, column=0, sticky="w")
        self.folder = tk.StringVar(value=prefs.get("folder", ""))
        # only from "Browse…", "Installed games…" and a folder dropped on the window: no paths typed by hand (wrong or
        # half-typed); the text can be copied
        self.folder_entry = ttk.Entry(frame, textvariable=self.folder, state="readonly")
        self.folder_entry.grid(row=0, column=1, sticky="ew", padx=6)
        self.btn_browse = ttk.Button(frame, text="Browse…", style="Field.TButton", command=self._browse)
        self.btn_browse.grid(row=0, column=2, sticky="nsew", padx=(0, 6))
        # as wide as the column (that is, as "Create report"): the right edges are all aligned; as tall as the
        # folder field
        self.btn_games = ttk.Button(frame, text="Installed games…", style="Field.TButton",
                                    command=self._installed_games)
        self.btn_games.grid(row=0, column=3, sticky="nsew")
        self._games_window = None
        # flag: interface language (the languages are the files in patchsmith/ui_language/)
        self._flags = {c: ui.flag(c, root) for c in ui.languages()}
        # (a drop-down drawn here: Windows menus have a light border even in the dark theme)
        corner = ttk.Frame(frame)  # under "Browse…": music, sounds, light/dark theme and language
        corner.grid(row=2, column=2, columnspan=2, sticky="e", pady=(8, 0))
        self.btn_music = ttk.Button(corner, style="Bandiera.TButton", command=self._change_music)
        self.btn_music.pack(side="left", padx=(0, 4))
        self.btn_sounds = ttk.Button(corner, style="Bandiera.TButton", command=self._change_sounds)
        self.btn_sounds.pack(side="left", padx=(0, 4))
        self.btn_theme = ttk.Button(corner, style="Bandiera.TButton", command=self._change_theme)
        self.btn_theme.pack(side="left", padx=(0, 4))
        self.btn_language = ttk.Button(corner, image=self._flags.get(self.ui_lang),
                                     style="Bandiera.TButton", command=self._languages_menu)
        self.btn_language.pack(side="left")
        self._theme_symbol()
        self._sounds_symbol()
        self._music_symbol()
        self._language_dropdown = None

        # bottom row, under the log: on the left the buttons of the after-play check ("Last session details",
        # "Re-translate N lines"), visible only when there is something to do (the result is already in the
        # log), then the status line; "Create report" on the right. check_status stays the summary of the check
        # (for the tests and the log).
        self.bottom = ttk.Frame(frame)
        self.bottom.grid(row=7, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        check_row = self.check_row = ttk.Frame(self.bottom)
        self.check_status = tk.StringVar(value="")
        self.btn_details = ttk.Button(check_row, text="Last session details",
                                       command=self._check_details)
        # lines translated while playing that need redoing: the check on opening does not re-translate them on its
        # own (loading the local translator or waiting for Google's pauses would block the window), this button does
        self.btn_retranslate = ttk.Button(check_row, text="Re-translate", command=self._retranslate)

        options = ttk.Frame(frame)
        options.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(options, text="From:").pack(side="left")
        # languages only from the list; a saved language that is not there (old settings) goes back to the default
        source_items, target_items = language.labels(with_auto=True), language.labels()
        # (in the menus the language names are in the interface language: from there _code goes back to the code)
        self._labels = {ui.translate(e): e for e in source_items + target_items}
        src_lang = language.label(prefs.get("from") or language.AUTO)
        self.src_lang = tk.StringVar(value=ui.translate(src_lang if src_lang in source_items
                                                        else language.label(language.AUTO)))
        self.source_choice = ttk.Combobox(options, textvariable=self.src_lang, values=source_items, state="readonly")
        self.source_choice.pack(side="left", padx=(4, 12))
        ttk.Label(options, text="To:").pack(side="left")
        a = language.label(prefs.get("to") or language.windows_language())
        self.a = tk.StringVar(value=ui.translate(a if a in target_items else
                                                        language.label(language.windows_language())))
        self.target_choice = ttk.Combobox(options, textvariable=self.a, values=target_items, state="readonly")
        self.target_choice.pack(side="left", padx=(4, 12))
        # forced_backend is for the automatic tests ("fake")
        self.forced_backend = None

        services = ttk.Frame(frame)
        services.grid(row=3, column=0, columnspan=4, sticky="w", pady=(8, 0))
        ttk.Label(services, text="Translator:").pack(side="left")
        self.deepl_key = prefs.get("deepl_key", "")
        self.email_mymemory = prefs.get("email_mymemory", "")
        from .backend import default as default_translator
        default = default_translator()
        chosen = prefs.get("backend") if prefs.get("backend") in TRANSLATORS else default
        self.translator = tk.StringVar(value=TRANSLATORS[chosen])
        self._chosen = chosen
        self.translator_choice = ttk.Combobox(services, textvariable=self.translator, values=list(TRANSLATORS.values()),
                                              state="readonly")
        self.translator_choice.pack(side="left", padx=(4, 8))
        self.translator_choice.bind("<<ComboboxSelected>>", lambda _e: self._change_translator(just_chosen=True))
        self.credential_label = ttk.Label(services, text="")
        self.credential = tk.StringVar()
        self.credential_entry = ttk.Entry(services, textvariable=self.credential, width=30)
        # tests the DeepL key or the MyMemory email right away, without waiting for "Analyze and translate"
        self.btn_verify = ttk.Button(services, text="Check", command=self._verify_credential)
        self.ai = gui_ai.Fields(self, services, prefs)  # service, key and model of the AI services
        ai_service.ASK = self.ai.ask
        self._warned_google = False
        self.translator_status = ttk.Label(services, text="", style="Status.TLabel")
        self.btn_reactivate = ttk.Button(services, text="Reactivate", command=self._reactivate)
        # the model: the saved one, otherwise the best one already downloaded; with neither, the one suited to the
        # graphics card is proposed (ollama.recommended_model, looked up in the background: _suggest_model)
        saved = ollama.in_use(prefs.get("local_model"))
        self._model_chosen = saved in LOCAL_MODELS
        model = saved if self._model_chosen else ollama.default_model()
        self._local_probe = None  # the last test of the local translator (backend.probe_local)
        self._last_folder = None  # the game of the last operation
        self._refused = None  # the game whose program the user has just chosen not to change
        self._game_start = None  # how to start it (see launch.way)
        self._works_on_a_game = False  # the operation in progress is on that game
        self._then = None  # to redo after installing the local translator (e.g. "Analyze and translate")
        self.local_model = tk.StringVar(value=LOCAL_MODELS[model])
        self.model_choice = ttk.Combobox(services, textvariable=self.local_model,
                                           values=[LOCAL_MODELS[k] for k in ollama.offered()], state="readonly")
        self.model_choice.bind("<<ComboboxSelected>>", lambda _e: self._choose_model())
        self.btn_install = ttk.Button(services, text="Install…", command=self._install_local)
        self._change_translator(first=True)
        self.root.after(60_000, lambda: self._update_service_status(repeat=True))
        if not self._model_chosen and not any(ollama.model_present(k) for k in LOCAL_MODELS):
            threading.Thread(target=lambda: self.tail.put(("model", ollama.recommended_model())),
                             daemon=True).start()

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=4, sticky="ew", pady=10)
        self.btn_translate = ttk.Button(buttons, text="Analyze and translate", command=self._translate)
        self.btn_translate.pack(side="left")
        self.btn_try = ttk.Button(buttons, text="Try 20 phrases", command=self._try)
        self.btn_try.pack(side="left", padx=(6, 0))
        self.btn_fix = ttk.Button(buttons, text="Fix translations…", command=self._fix)
        self.btn_fix.pack(side="left", padx=6)
        self.btn_glossary = ttk.Button(buttons, text="Glossary…", command=self._glossary)
        self.btn_glossary.pack(side="left")
        self.btn_shared = ttk.Button(buttons, text="Shared translation…", command=self._shared)
        self.btn_shared.pack(side="left", padx=6)
        self.btn_restore = ttk.Button(buttons, text="Restore originals", command=self._restore)
        self.btn_restore.pack(side="right")
        # enabled only while an operation is running: it stops at the first safe point (translations saved)
        self.btn_stop = ttk.Button(buttons, text="Stop", command=self._stop)
        self.btn_stop.pack(side="right", padx=6)
        self.btn_stop.state(["disabled"])
        self._rows = (corner, options, services, buttons)  # (see _fit_window)
        # disabled while a work is running: never two works at once (nor translator changes halfway)
        self.buttons = [self.btn_translate, self.btn_try, self.btn_fix, self.btn_glossary, self.btn_shared,
                         self.btn_restore, self.btn_install, self.btn_reactivate, self.translator_choice,
                         self.model_choice, self.btn_retranslate] + self.ai.widgets

        # progress bar: visible only while an operation is running. It bounces, except while translating: then it fills
        # up, and next to it there is how much is done and how much time is left (see _show_progress)
        self.bar_row = ttk.Frame(frame)
        self.bar_row.grid(row=5, column=0, columnspan=4, sticky="ew")
        self.bar_row.grid_remove()
        self.bar = ttk.Progressbar(self.bar_row, mode="indeterminate", maximum=100)
        self.bar.pack(side="left", fill="x", expand=True)
        self.progress_text = ui.TextVar(value="")
        self.progress_label = ttk.Label(self.bar_row, textvariable=self.progress_text)

        log_file = ttk.Frame(frame)
        log_file.grid(row=6, column=0, columnspan=4, sticky="nsew", pady=(8, 0))
        frame.rowconfigure(6, weight=1)
        self.text = tk.Text(log_file, wrap="word", height=18, font=("Consolas", 9), state="disabled")
        theme.color_text(self.text, self.colors)
        scrollbar = ttk.Scrollbar(log_file, command=self.text.yview)
        self.text.configure(yscrollcommand=scrollbar.set)
        self.text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.state = ui.TextVar(value="")
        self.status_label = ttk.Label(self.bottom, textvariable=self.state, style="Status.TLabel")
        self.status_label.pack(side="left")
        # while the game is open with its translator on (see _watch_live)
        self.btn_stop_live = ttk.Button(self.bottom, text="Stop the game translator",
                                         command=self._stop_live)
        self._live_on = None  # name of the game with the translator on, the last time it was checked
        self._journal_read = {}  # game -> how far its journal has already been summarized in the log
        # logs, settings (without key or email) and useful files in a zip on the Desktop, to send to whoever helps
        self.btn_report = ttk.Button(frame, text="Create report", command=self._create_report)
        self.btn_report.grid(row=7, column=3, sticky="ew", pady=(6, 0))
        self.buttons.append(self.btn_report)
        # what the player sees in the game, and its fix (symptoms.py)
        self.btn_symptoms = ttk.Button(self.bottom, text="Something wrong?", command=self._symptoms)
        self.btn_symptoms.pack(side="right", padx=(10, 6), before=self.status_label)
        self.buttons.append(self.btn_symptoms)

        # last row, only when there is a newer version (see _show_update)
        self.news = ttk.Frame(frame)
        self.news_text = ui.TextVar(value="")
        ttk.Label(self.news, textvariable=self.news_text).pack(side="left")
        self.btn_update = ttk.Button(self.news, text="Update", command=self._update)
        self.btn_news = ttk.Button(self.news, text="What's new", command=self._open_download_page)
        self.buttons.append(self.btn_update)
        self.btn_updates_off = ttk.Button(self.news, text="Don't check again", command=self._change_updates)
        self._fit_window()
        self._drop = drop.attach(root, lambda: not self._busy())

        self.root.after(100, self._drain_queue)
        self.root.after(3000, self._watch_live)
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.after(500, self._initial_check)
        self.root.after(1000, self._check_updates)
        self.root.after(1200, self._show_update_result)
        if self.music_on:  # on last time: it starts again
            music.launch()

    def _close(self):
        """Do not close halfway through an installation or a write to the game's files."""
        if self.work is not None and self.work.is_alive() and self._operation != "try":  # (a trial changes nothing)
            if self._operation == "update":
                if not theme.ask(self.root, self.colors, "Update in progress",
                                 "PatchSmith is preparing its update.\nIf you close now, the version you have stays. "
                                 "Close anyway?"):
                    return
            elif self._operation == "install":
                if not theme.ask(self.root, self.colors, "Installation in progress",
                                 "The local translator is being installed.\nIf you close now, next time the download "
                                 "resumes from where it was. Close anyway?"):
                    return
            elif not theme.ask(self.root, self.colors, "Operation in progress",
                               "PatchSmith is still translating.\nThe texts translated so far are saved: next time "
                               '"Analyze and translate" resumes from there. Close anyway?'
                               if self._operation in ("translate", "retranslate") else
                               "PatchSmith is still working on the game files.\nIf you close now, the operation is "
                               "left half-done. Close anyway?"):
                return
        self._save_settings()  # chosen translator, key/email, folder and languages: found again on reopening
        music.stop()
        self.root.destroy()

    # --- settings ------------------------------------------------------------------------------

    def _read_settings(self):
        try:
            with open(_settings(), encoding="utf-8") as f:
                return legacy.load(f)
        except (OSError, ValueError):
            return {}

    def _change_translator(self, first=False, just_chosen=False):
        """Shows the right field (DeepL key, email for MyMemory) and the status of the chosen translator. just_chosen:
        chosen just now from the menu (for Google, once per session, the dialog that explains the blocks)."""
        if not first:  # keeps what was written in the previous translator's field
            if self._chosen == "deepl":
                self.deepl_key = self.credential.get().strip()
            elif self._chosen == "mymemory":
                self.email_mymemory = self.credential.get().strip()
        self._chosen = next((k for k, v in TRANSLATORS.items() if v == self.translator.get()), DEFAULT_BACKEND)
        for w in (self.credential_label, self.credential_entry, self.btn_verify, self.translator_status,
                  self.btn_reactivate, self.model_choice, self.btn_install):
            w.pack_forget()
        if self._chosen == "deepl":
            self.credential_label.configure(text="DeepL key:")
            self.credential.set(self.deepl_key)
            self.credential_entry.configure(show="•")
        elif self._chosen == "mymemory":
            self.credential_label.configure(text="Email (optional):")
            self.credential.set(self.email_mymemory)
            self.credential_entry.configure(show="")
        if self._chosen in ("deepl", "mymemory"):
            self.credential_label.pack(side="left")
            self.credential_entry.pack(side="left", padx=(4, 4))
            self.btn_verify.pack(side="left", padx=(0, 8))
        if self._chosen == "local":
            self.model_choice.pack(side="left", padx=(0, 8))
        self.ai.show(self._chosen == "ai", self.translator_choice.master.winfo_children()[0])
        self._update_service_status()
        if not first:
            self._fit_window()
        if just_chosen:
            self._save_settings()
        if just_chosen and self._chosen == "ai":
            self.ai.explain()
        if just_chosen and self._chosen == "google" and not self._warned_google:
            self._warned_google = True
            theme.warn(self.root, self.colors, "Free Google: it may get blocked", GOOGLE_WARNING)

    def _verify_credential(self):
        """"Check" button: the DeepL key or the MyMemory email, in the background (one small request)."""
        name = self._chosen
        value_ = "".join(self.credential.get().split()) if name == "deepl" else self.credential.get().strip()
        if name == "deepl":
            self.deepl_key = value_
            if not value_:
                theme.warn(self.root, self.colors, "DeepL key", "First, paste your DeepL key in the field next to "
                                                                   'it. You can get one for free with a "DeepL API '
                                                                   'Free" account (500,000 characters per month).')
                return
        elif name == "mymemory":
            self.email_mymemory = value_
        self._save_settings()
        self.btn_verify.state(["disabled"])
        self.btn_verify.configure(text="Checking…")

        def _work():
            self.tail.put(("verify", (name, verify_translator(name, value_))))

        threading.Thread(target=_work, daemon=True).start()

    def _finish_verify(self, name, result):
        self.btn_verify.state(["!disabled"])
        self.btn_verify.configure(text="Check")
        ok, message = result
        title_text = {"deepl": "DeepL key", "mymemory": "MyMemory"}.get(name, "Check")
        if ok:
            theme.inform(self.root, self.colors, title_text, message)
        else:
            theme.error(self.root, self.colors, title_text, message)

    def _model_key(self):
        return next((k for k, v in LOCAL_MODELS.items() if v == self.local_model.get()), "1.8b")

    def _quality_key(self):
        """The Quality model chosen in the menu, or with Fast chosen the one that is downloaded."""
        key = self._model_key()
        return key if key in ollama.QUALITY else ollama.quality_model()

    def _choose_model(self):
        self._model_chosen = True  # chosen by the user: the graphics card no longer changes it
        self._update_service_status()

    def _suggest_model(self, recommendation):
        """The model suited to the graphics card (ollama.recommended_model: (key, reason)), if the user has not
        chosen one and none is downloaded."""
        if self._model_chosen or self._busy() or any(ollama.model_present(k) for k in LOCAL_MODELS):
            return
        key = recommendation[0] if recommendation and recommendation[0] in LOCAL_MODELS else None
        if key and self.local_model.get() != LOCAL_MODELS[key]:
            self.local_model.set(LOCAL_MODELS[key])
            self._update_service_status()

    def _busy(self):
        return self.work is not None and self.work.is_alive()

    def _install_local(self, then=None, lengths=None, only=None):
        """Guided installation of the local translator: gui_install proposes the models, with what they download and
        how long they take (lengths: those of the game's texts to translate, if they are known), and it starts only
        after the choice. At the end a test sentence (_install_and_test) tells whether it works and how fast it is;
        then (if it succeeds) runs 'then', for example the "Analyze and translate" that was waiting for the
        translator. only: the model that 'then' needs."""
        if self._busy():
            return
        chosen = only or (self._model_key() if self._model_chosen or any(
            ollama.model_present(k) for k in LOCAL_MODELS) else None)
        if chosen and ollama.installed() and ollama.model_present(chosen):
            self._update_service_status()
            if then:
                then()
            return
        key = gui_install.choose(self, chosen, lengths, only)
        if key:
            self.local_model.set(LOCAL_MODELS[key])
            self._choose_model()
            self._then = then
            a = self._target_lang()
            self._start("Installing the local translator", lambda _c: self._install_and_test([key], a),
                        stoppable=True, needs_folder=False, operation="install")

    def _install_and_test(self, selected, a="it"):
        """(in the background work) Installs and then translates a test sentence, measuring the times: the result
        (backend.probe_local) goes to the status line at the bottom."""
        from . import backend
        ollama.install(selected, self._log)
        self._log('Testing the local translator: translating "Start game" (the first time, the model loads into the '
                  "graphics card: it can take a minute)…")
        result = backend.probe_local(selected[0], self._log, a=a)
        self._log(("  " if result["ok"] else "  ! ") + result["message"])
        return result

    def _update_service_status(self, repeat=False):
        """Next to the translator: whether it is paused after a block (until when) or disabled (Reactivate button);
        for the local translator whether it is ready or to install. With repeat=True it refreshes every minute."""
        from .limiter import Limiter
        self.translator_status.pack_forget()
        self.btn_reactivate.pack_forget()
        self.btn_install.pack_forget()
        if self._chosen == "local":
            is_ready = ollama.installed() and ollama.model_present(self._model_key())
            slow = is_ready and (self._local_probe or {}).get("gpu") == 0  # the test: processor only
            # installed: no text (only the warning if it uses the processor); otherwise "to install" with "Install…"
            text = ("slow: without a graphics card" if slow else "") if is_ready else "to install"
            self.translator_status.configure(text=text)
            if text:
                self.translator_status.pack(side="left")
            if not is_ready:
                self.btn_install.pack(side="left", padx=(6, 0))
            if repeat:
                self.root.after(60_000, lambda: self._update_service_status(repeat=True))
            return
        short = self.ai.status() if self._chosen == "ai" else Limiter(self._chosen, log=None).short_status()
        if short:
            self.translator_status.configure(text=short)
            self.translator_status.pack(side="left")
            if short.startswith("disabled"):
                self.btn_reactivate.pack(side="left", padx=(6, 0))
        if repeat:
            self.root.after(60_000, lambda: self._update_service_status(repeat=True))

    def _reactivate(self):
        from .limiter import NAMES, Limiter
        name = NAMES.get(self._chosen, self._chosen)
        if theme.ask(self.root, self.colors, "Reactivate %s?" % name,
                       "%s has rejected the requests several times. If you reactivate it and it keeps rejecting them, "
                       "insisting may extend the block. Reactivate?" % name):
            Limiter(self._chosen, log=None).reset()
            self._update_service_status()

    def _save_settings(self):
        if self._chosen == "deepl":  # no spaces or newlines pasted by mistake inside the key
            self.deepl_key = "".join(self.credential.get().split())
        elif self._chosen == "mymemory":
            self.email_mymemory = self.credential.get().strip()
        labels = getattr(self, "_labels", {})
        data = {"folder": self.folder.get(),
                "from": language.code(labels.get(self.src_lang.get(), self.src_lang.get())),
                "to": self._target_lang(),
                "backend": self._chosen, "version": SETTINGS_VERSION,
                "theme": self.theme_choice, "sounds": getattr(self, "sounds_on", False),
                "music": getattr(self, "music_on", False),
                "deepl_key": self.deepl_key, "email_mymemory": self.email_mymemory,
                # (not the one only proposed for the graphics card: it is still to be chosen)
                "local_model": self._model_key() if self._model_chosen or self._local_ready() else None,
                "interface": getattr(self, "ui_lang", ui.current()),
                "updates": self.updates_on, "updates_checked": self._updates_checked,
                "latest_version": self._latest_version, "ask_steam": self._ask_steam}
        if getattr(self, "ai", None):
            data.update(self.ai.settings())
        try:
            os.makedirs(os.path.dirname(_settings()), exist_ok=True)
            with open(_settings(), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def _language_code(self, label):
        """The language code from a label of the "From" or "To" menu (also translated into the interface language)."""
        return language.code(self._labels.get(label, label))

    def _theme_symbol(self):
        """On the theme button the symbol of the current theme: moon = dark, sun = light."""
        self.btn_theme.configure(text="☾" if self.colors.get("name") == "dark" else "☀")

    def _change_theme(self):
        """Sun/moon button: switches from the dark theme to the light one and vice versa, at once, and remembers it."""
        self.theme_choice = "light" if self.colors.get("name") == "dark" else "dark"
        self.colors = theme.apply(self.root, self.theme_choice)
        theme.color_text(self.text, self.colors)
        self._theme_symbol()
        self._sounds_symbol()  # (the speaker and the note are drawn with the text color)
        self._music_symbol()
        self._close_dropdown()
        self._save_settings()

    def _sounds_symbol(self):
        """On the sounds button the speaker with the waves (on) or with the x (off), in the text color."""
        self._sounds_img = _speaker(self.root, self.colors["text"], self.sounds_on)
        self.btn_sounds.configure(image=self._sounds_img)

    def _change_sounds(self):
        """Button with the speaker: turns the sounds on or off (turning them on plays the click) and remembers it."""
        self.sounds_on = not self.sounds_on
        self._sounds_symbol()
        self._close_dropdown()
        self._save_settings()
        if self.sounds_on:
            sounds.play("click")

    def _music_symbol(self):
        """On the music button the note (on) or the crossed-out note (off), in the text color."""
        self._music_img = _music_note(self.root, self.colors["text"], self.music_on)
        self.btn_music.configure(image=self._music_img)

    def _change_music(self):
        """Button with the note: turns the background music (music.py) on or off and remembers it."""
        self.music_on = not self.music_on
        self._music_symbol()
        self._close_dropdown()
        self._save_settings()
        if self.music_on:
            music.launch()
        else:
            music.stop()

    def _button_click(self, event):
        """With the sounds on, the click when a button is pressed (not a disabled one)."""
        try:
            active = not event.widget.instate(["disabled"])
        except (AttributeError, tk.TclError):
            return
        if self.sounds_on and active:
            sounds.play("click")

    def _dialog_sound(self, kind):
        """With the sounds on every dialog plays a sound, at any moment: "error" for errors, "question" for
        questions, warnings and information (also the Google warning when you choose it). The first dialog at the end
        of an operation, if it is information, plays "done" instead; so does a translation written to the game only
        in part (a warning, but the game is translated: _show_window)."""
        forced, self._forced_sound = self._forced_sound, None
        end, self._sound_pending = self._sound_pending, False
        if not self.sounds_on:
            return
        if kind == "error":
            sounds.play("error")
        elif end and (forced or kind == "info"):
            sounds.play(forced or "done")
        else:
            sounds.play("question")

    def _languages_menu(self):
        """The language drop-down under the flag, with the theme's colors (border included)."""
        if self._language_dropdown is not None:
            self._close_dropdown()
            return
        c = self.colors
        t = self._language_dropdown = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.configure(background=c["border"])
        inside = tk.Frame(t, background=c["field"])
        inside.pack(padx=1, pady=1)
        self._language_entries = []
        for code, info in ui.languages().items():
            entry = tk.Label(inside, image=self._flags[code], text=ui.VERBATIM + " %s (%s)" % (
                info["name"], code), compound="left", anchor="w", padx=8, pady=3, background=c["field"],
                foreground=c["text"], cursor="hand2")
            entry.pack(fill="x")
            entry.bind("<Enter>", lambda _e, v=entry: v.configure(background=c["selection"]))
            entry.bind("<Leave>", lambda _e, v=entry: v.configure(background=c["field"]))
            entry.bind("<Button-1>", lambda _e, k=code: (self._close_dropdown(), self._change_ui(k)))
            self._language_entries.append((code, entry))
        t.update_idletasks()
        b = self.btn_language
        x = b.winfo_rootx() + b.winfo_width() - t.winfo_reqwidth()  # right-aligned with the button
        t.geometry("+%d+%d" % (x, b.winfo_rooty() + b.winfo_height() + 2))
        t.bind("<Escape>", lambda _e: self._close_dropdown())
        t.bind("<FocusOut>", lambda _e: self.root.after(150, self._close_dropdown))
        t.focus_force()

    def _close_dropdown(self):
        if self._language_dropdown is not None:
            try:
                self._language_dropdown.destroy()
            except tk.TclError:
                pass
            self._language_dropdown = None

    def _change_ui(self, code):
        """The flag: the window switches at once to the chosen language (log included), which stays in the settings.
        Without reopening PatchSmith: the original texts are remembered in the widgets (ui.retranslate)."""
        if code == self.ui_lang:
            return
        if self._busy():
            theme.warn(self.root, self.colors, "Operation in progress",
                       "Wait for the process to finish, then change the language.")
            return
        # the choices of the drop-down menus as codes, before their labels change
        src_lang, a, model = (self._language_code(self.src_lang.get()), self._language_code(self.a.get()),
                              self._model_key())
        self.ui_lang = ui.set_(code)
        _translate_constants()
        ui.retranslate(self.root)
        self._labels = {ui.translate(e): e for e in language.labels(with_auto=True) + language.labels()}
        self.src_lang.set(ui.translate(language.label(src_lang)))
        self.a.set(ui.translate(language.label(a)))
        # (the names of the translators and models reached the menus already translated: they are set again here)
        self.translator_choice.configure(values=list(TRANSLATORS.values()))
        self.translator.set(TRANSLATORS[self._chosen])
        self.ai.change_language()
        self.model_choice.configure(values=[LOCAL_MODELS[k] for k in ollama.offered()])
        self.local_model.set(LOCAL_MODELS[model])
        self.btn_language.configure(image=self._flags.get(self.ui_lang))
        self._fit_window()
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", "".join(self._shown_line(r) + "\n" for r in self._log_lines))
        self.text.see("end")
        self.text.configure(state="disabled")
        self._save_settings()

    def _fit_window(self):
        """The drop-down menus and the window as wide as their texts need in this language."""
        for box, minimum in ((self.source_choice, 22), (self.target_choice, 32), (self.translator_choice, 32),
                             (self.model_choice, 22)):
            ui.widen(box, minimum)
        self.root.update_idletasks()
        # (not the status line: a long message must not leave the window wide)
        corner, options, *others = [w.winfo_reqwidth() for w in self._rows]
        self.root.minsize(max(770, 2 * PADDING + max([corner + options] + others)), 480)

    def _target_lang(self):
        a = language.code(getattr(self, "_labels", {}).get(self.a.get(), self.a.get()))
        return language.windows_language() if a == language.AUTO else a

    def _backend(self):
        return self.forced_backend or self._chosen

    # --- log and background work ------------------------------------------------------------

    def _log(self, message):
        original = str(message)
        line = readable(original)
        if DETAIL in line:  # technical detail: only in the log on disk (and in "Create report")
            self._write_log(line.replace(DETAIL, ""))
            return
        self.tail.put(("log", original))  # in the window in the interface language (_shown_line)
        self._write_log(line)  # on disk as originally written

    def _shown_line(self, original):
        """A log line as seen in the window: translated, or in Italian with the accents."""
        if self.ui_lang != ui.SOURCE:
            return ui.translate(original)
        return readable(original)

    def _open_log(self, folder, description, name=None):
        """New log on disk for the operation: logs/YYYYMMDD-HHMMSS-<name>.log, with the name of the game
        profile (or of its folder); without a folder 'interfaccia' (window errors outside an operation) or the given
        name. The oldest beyond MAX_LOGS are deleted. Without a log the work goes on anyway: there must never be
        an error here (the buttons are already disabled)."""
        self._close_log()
        if not name:
            name = slug(os.path.basename(os.path.normpath(folder))) if folder else "interfaccia"
            try:  # a damaged game profile is reported later by the operation, with its dialog
                profile = automatic.find_profile(folder) if folder and os.path.isdir(folder) else None
                if profile:
                    name = os.path.splitext(os.path.basename(profile))[0]
            except Exception:  # noqa: S110
                pass
        now = datetime.datetime.now()
        try:
            header = "PatchSmith %s - %s - %s\nFolder: %s\nTranslator: %s, languages: %s -> %s\n" % (
                __version__, description, now.strftime("%Y-%m-%d %H:%M:%S"), folder or "-", self._backend(),
                self._language_code(self.src_lang.get()), self._target_lang())
        except Exception:  # noqa: BLE001 - the header must not prevent the log
            header = "PatchSmith %s - %s - %s\n" % (__version__, description, now)
        try:
            os.makedirs(logs_folder(), exist_ok=True)
            path = os.path.join(logs_folder(), "%s-%s.log" % (now.strftime("%Y%m%d-%H%M%S"), name))
            f = open(path, "a", encoding="utf-8")
            f.write(header)
            f.flush()
        except OSError:
            return
        with self._lock:
            self._log_file = f
        for old in sorted(glob.glob(os.path.join(glob.escape(logs_folder()), "*.log")))[:-MAX_LOGS]:
            try:
                os.remove(old)
            except OSError:
                pass

    def _write_log(self, text):
        with self._lock:
            if self._log_file is None:
                return
            try:
                self._log_file.write(text + "\n")
                self._log_file.flush()
            except (OSError, ValueError):
                pass

    def _close_log(self):
        with self._lock:
            if self._log_file is not None:
                try:
                    self._log_file.close()
                except OSError:
                    pass
            self._log_file = None

    def log_path(self):
        """The log on disk of the running operation (or None)."""
        with self._lock:
            return self._log_file.name if self._log_file is not None else None

    def _drain_queue(self):
        try:
            while True:
                kind, value_ = self.tail.get_nowait()
                if kind == "log":
                    self._log_lines.append(value_)
                    self.text.configure(state="normal")
                    self.text.insert("end", self._shown_line(value_) + "\n")
                    self.text.see("end")
                    self.text.configure(state="disabled")
                elif kind == "end":
                    self._finish(*value_)
                elif kind == "state":
                    self.state.set(value_)
                elif kind == "checks":
                    self._start_initial_check(value_)
                elif kind == "model":
                    self._suggest_model(value_)
                elif kind == "verify":
                    self._finish_verify(*value_)
                elif kind == "update":
                    self._finish_updates(value_)
                elif kind == "ai":
                    self.ai.receive(*value_)
        except queue.Empty:
            pass
        finally:  # even if an end-of-operation dialog fails, the window keeps reading the queue
            self.root.after(100, self._drain_queue)
            self._show_progress()
        dropped = self._drop.take() if self._drop else None
        if dropped:
            self._choose_dropped(dropped)

    def _show_progress(self):
        """While texts are being translated the bar fills up, with how much is done and how much time is left; in the
        phases without a count (and after "Stop") it bounces."""
        under_way = progress.current() if self._busy() and not interruption.request() else None
        if under_way is None:
            if self.progress_label.winfo_manager():
                self.progress_label.pack_forget()
                self.progress_text.set("")
                self.bar.configure(mode="indeterminate", value=0)
                self.bar.start(12)
            return
        if not self.progress_label.winfo_manager():
            self.bar.stop()
            self.bar.configure(mode="determinate")
            self.progress_label.pack(side="left", padx=(10, 0))
        self.bar.configure(value=under_way.percent())
        text = under_way.text()
        if text != self.progress_text.original:
            self.progress_text.set(text)

    def _ui_error(self, kind, value_, tb):
        """Error in a window command: the technical detail goes to the log on disk, the user gets a dialog with the
        type of error and the offer to create a report (never "Try again": it would repeat the last operation on the
        game, which has nothing to do with this error)."""
        text = "".join(traceback.format_exception(kind, value_, tb))
        is_open = self._log_file is not None
        if not is_open:
            self._open_log("", "Error in the interface", "interfaccia")
        self._write_log("UNEXPECTED INTERFACE ERROR (%s: %s)\n%s" % (kind.__name__, value_, text))
        if not is_open:
            self._close_log()
        if self._in_error or not issubclass(kind, Exception):
            return
        self._in_error = True
        try:
            e = Outcome("ERROR", str(value_).strip(), actions=["create_report"],
                      extra={"unexpected": True, "kind": kind.__name__})
            self.last_outcome = e
            self.state.set("Unexpected error: %s" % kind.__name__)
            self._show_window(e, "interface")
        except Exception:  # noqa: S110 - an error here too: it is already in the log, no further attempt
            pass
        finally:
            self._in_error = False

    def _start(self, description, func, stoppable=False, needs_folder=True, operation=None, keep_log=True,
               log_name=None):
        """Runs func(folder) in a thread. operation: translate/reapply/restore/install/report/check/retranslate
        (chooses the final dialog); keep_log=False: without a log on disk (e.g. creating the report);
        log_name: the end of the log's name (default: the game)."""
        folder = self.folder.get().strip().strip('"')
        if self._busy():  # one work at a time: reset() would cancel a "Stop" still in progress
            return
        if needs_folder and (not folder or not os.path.isdir(folder)):
            theme.warn(self.root, self.colors, "Missing folder", "Choose a valid game folder.")
            return
        self._check_code()
        self._operation = operation
        self._works_on_a_game = needs_folder
        if needs_folder:
            self._last_folder = folder
        self._save_settings()
        for b in self.buttons:
            b.state(["disabled"])
        interruption.reset()
        self.btn_stop.state(["!disabled"] if stoppable else ["disabled"])  # only where it can be stopped
        self.bar_row.grid()
        self.bar.start(12)
        self.state.set(description + "…")
        if keep_log:
            self._open_log(folder if needs_folder else "", description,
                                log_name or ("traduttore-locale" if operation == "install" else None))
        self._log("\n" + "=" * 70 + "\n" + description + (": " + folder if needs_folder else ""))

        def _run():
            try:
                with system.stay_awake():  # (hours, for a big game: the PC must not go to sleep in the meantime)
                    result = func(folder)
                self.tail.put(("end", (description, result, None)))
            except interruption.Interrupted as e:
                self.tail.put(("end", (description, _STOPPED, e)))
            except Exception as e:  # the error must be shown to the user, it must not close the app
                # the technical detail (traceback) only in the log on disk: it is for whoever helps, not for the player
                self._write_log("ERROR (%s: %s)\n%s" % (type(e).__name__, e, traceback.format_exc()))
                self.tail.put(("end", (description, None, e)))

        self.work = threading.Thread(target=_run, daemon=True)
        self.work.start()

    def _stop(self):
        interruption.request_stop()
        self.btn_stop.state(["disabled"])
        self.state.set("Stopping as soon as possible (the translations done so far stay saved)…")
        self._log("Stop requested: stopping at the first safe point.")

    def _finish(self, description, result, error):
        # at the end of an operation the first dialog plays a sound (if sounds are on; not the check on opening)
        self._sound_pending = not (self._operation == "check" and self._auto_check)
        try:
            self._finish_operation(description, result, error)
        finally:
            self._sound_pending = False

    def _finish_operation(self, description, result, error):
        self._show_progress()  # (back to the bar without a count, for the next operation)
        self.bar.stop()
        self.bar_row.grid_remove()
        self.btn_stop.state(["disabled"])
        self._update_service_status()  # a block just received shows at once next to the translator
        for b in self.buttons:
            b.state(["!disabled"])
        operation = self._operation
        then = None  # the operation that was waiting for the local translator's installation (only if it succeeded)
        if operation == "install":
            then, self._then = self._then, None
        if result is _STOPPED:
            if operation == "update":
                self.state.set("Update stopped: PatchSmith hasn't changed.")
            elif operation == "try":
                self.state.set("%s: stopped." % description)
            elif description.startswith("Installing"):
                self.state.set("%s: stopped. 'Install…' resumes the download where it left off." % description)
            else:
                self.state.set("%s: stopped. The translations done are saved: 'Analyze and translate' resumes from "
                               "there." % description)
            self._log("Stopped.")
            self._close_log()
            if operation == "translate" and getattr(error, "new", 0):
                self._offer_what_is_ready(error)
            return
        if error:
            e = outcomes.from_exception(error)
            if getattr(error, "from_scratch", False):  # "Start over" did not start (see _translate)
                e.extra["from_scratch"] = True
            self._log("Unexpected error (%s): %s" % (type(error).__name__, error) if e.extra.get("unexpected")
                      else "ERROR: %s" % error)
            if getattr(error, "command", None):
                self._write_log("(from command line: %s)" % error.command)
            self._write_log(e.summary())
            self._close_log()
            self.last_outcome = e
            self.state.set("%s: %s" % (description, outcomes.STATE[e.code]))
            if operation == "check" and self._auto_check:  # on opening: no error dialogs
                self.check_status.set("Check after the last session failed (the details are in the log): you can "
                                      "create a report.")
                return
            if operation in ("translate", "try") and getattr(error, "texts", None) is not None:
                # the game has been read, and only the local translator is missing (see backend.NotInstalled)
                again = self._again(e)
                self._install_local(then=self._same_game(lambda: again(**self._choices(e))), lengths=error.texts)
                return
            self._show_window(e, operation)
            return
        if operation == "check" and isinstance(result, list):
            for e in result:
                self._write_log(e.summary())
            self._close_log()
            self.check_outcomes = result
            self.last_outcome = result[-1] if result else None
            self._update_check_line()
            self.state.set("")  # the result is in the log (and in the bottom buttons, if there is something to do)
            if not self._auto_check:
                self._show_check()
            return
        if operation == "install" and isinstance(result, dict):  # installed, with the test sentence
            self._close_log()
            self._local_probe = result
            self._update_service_status()
            self.state.set("Local translator installed: %s" % result["message"])
            if then and result.get("ok"):  # again the operation that was waiting for the local translator
                self.root.after(100, then)
            elif not result.get("ok"):  # after downloads of a few GB the bottom line is not enough
                text = "The local translator is installed, but %s" % result["message"]
                if then:
                    text += ("\n\nThat's why the operation that was waiting for the translator didn't start: press its "
                             "button again to try again.")
                if "report" not in text:
                    text += "\n\nIf it happens again, create a report (button in the bottom right)."
                theme.warn(self.root, self.colors, "Local translator test failed", text)
            return
        if operation == "update":
            self._close_log()
            self._finish_update(result)
            return
        if operation == "queue":
            self._close_log()
            gui_queue.finished(self, result)
            return
        if operation == "export":
            self._close_log()
            gui_shared.exported(self, result)
            return
        if operation == "report" and result:
            self.state.set("Report created: %s" % result)
            choice = theme.choose(self.root, self.colors, "Report generated",
                                 "I've created the report:\n%s\n\nIt contains the logs and settings that will help you "
                                 "understand what happened, without your keys (DeepL, AI services) or your email "
                                 "address. You can send it to whoever is helping you with PatchSmith." % result,
                                 [("OK", None), ("Open the folder", "open")])
            if choice == "open":
                show_file(result)
            return
        if isinstance(result, Outcome):
            if operation == "symptom":  # (the window is the one of what was done)
                self._operation = result.extra.get("operation", operation)
                self._refresh_checked()
            self._write_log(result.summary())
            self._close_log()
            self._show_outcome(description, result)
            return
        if operation == "try":
            self._close_log()
            self.state.set(description + ": completed.")
            choices = dict(self._translate_choices)
            gui_trial.Window(self, result, self._same_game(lambda: self._translate(**choices)))
            return
        self._close_log()
        self.state.set(description + ": completed.")

    def _refresh_checked(self):
        """The line of the after-play check, after another check of one of its games ("Something wrong?")."""
        now = [checks.saved_outcome(e.extra["profile"]) or e if e.extra.get("profile") else e
               for e in self.check_outcomes]
        if now:
            self.check_outcomes = now
            self._update_check_line()

    def _offer_what_is_ready(self, stopped):
        """After "Stop" during a translation: the texts translated until then can already go in the game (stopped: the
        Interrupted of Project.translate_texts, with how many they are)."""
        choice = theme.choose(
            self.root, self.colors, "Translation stopped",
            "%d of the game's %d texts are translated and saved.\n\nDo you want to put them in the game now? The "
            'others stay in the original language until you press "Analyze and translate" again: it resumes from where '
            "it stopped." % (stopped.translated, stopped.total),
            [("Put them in the game", "write"), ("Not now", None)], "question")
        if choice == "write":
            self.root.after(50, self._same_game(self._reapply))

    def _back_to_its_game(self):
        """The dialogs at the end of an operation are about its game: so are their buttons, also if meanwhile the user
        has chosen another folder."""
        if self._works_on_a_game and self._last_folder:
            self.folder.set(self._last_folder)

    def _same_game(self, func):
        """func on the game of the operation just finished: meanwhile the user may have chosen another folder."""
        folder = self._last_folder

        def on_that_game():
            if folder:
                self.folder.set(folder)
            return func()
        return on_that_game

    def _local_ready(self):
        try:
            return ollama.state() == "ready"
        except OSError:
            return False

    def _way_to_play(self, e):
        """How to start the game just translated (see launch.way). It can be in a folder inside the chosen one: then
        the window also says which game it is."""
        chosen = self._last_folder
        path = automatic.find_profile(chosen) if chosen else None
        profile = automatic._read_profile(path) if path else {}
        game = e.extra.get("game_folder") or profile.get("game_folder")  # (the second one for "Reapply")
        if chosen and game and automatic._normalize(game) == automatic._normalize(chosen):
            inside = chosen_folder.games(chosen)  # (some engines are translated from the folder above the game's)
            files = [os.path.join(chosen, f["path"]) for f in profile.get("file", []) if f.get("path")]
            # (the texts can also be those of another game, next to the only one that is recognized)
            game = inside[0] if len(inside) == 1 and (profile.get("engine") == "unreal" or files and all(
                automatic._inside(f, inside[0]) for f in files)) else None
        if not chosen or not game:
            return launch.way(chosen)
        name = automatic.game_title(game)
        if automatic._inside(game, chosen) and name in os.path.relpath(game, chosen).split(os.sep):
            e.extra["inside"] = name
        way = launch.way(game) or launch.way(chosen)
        # (from the chosen folder only the program above the game's files: never another game next to it)
        return way if way and (way.startswith("steam://") or automatic._inside(way, game)
                               or automatic._inside(game, os.path.dirname(way))) else None

    def _show_window(self, e, operation):
        """The end-of-operation dialog for the outcome (text and buttons from outcome.window) and the chosen action."""
        operation = operation or "translate"
        self._game_start = self._way_to_play(e) if outcomes.to_play(e, operation) else None
        data = outcomes.window(e, operation, local_ready=self._local_ready(), current=self._backend(),
                               can_start=bool(self._game_start))
        if e.code == "PARTIAL" and e.written and operation != "restore":  # translated, with a few texts left
            self._forced_sound = "done"
        choice = theme.choose(self.root, self.colors, data["title"], data["text"], data["buttons"], data["kind"])
        self._action(choice, e)
        return data

    def _show_outcome(self, description, e):
        """End of Analyze and translate / Reapply / Restore: one dialog for each outcome, with the next step."""
        self.last_outcome = e
        x = e.extra
        if e.code == "OFFICIAL" and x.get("official_language"):  # official language present (official_language.py)
            lines = x.get("lines") or [e.reason]
            if x.get("needs_consent"):
                self.state.set("The game already has its official language: you need to give your consent to activate "
                               "it.")
                if theme.ask(self.root, self.colors, "Activate the game's language?",
                               "\n\n".join(lines) + "\n\nShall I proceed? (I'm only asking you this once, specifically "
                                                    "for this game.)"):
                    self._back_to_its_game()
                    self._translate(force=x.get("force", False), consent=True, shared=self._choices(e).get("shared"))
                return
            if not x.get("is_supported", True):
                self.state.set("Official language activated." if x.get("is_set") else
                               "The game already has its official language.")
                theme.inform(self.root, self.colors, "Official language", "\n\n".join(lines))
                return
            self.state.set("The game already has its official language.")
            if theme.ask(
                self.root, self.colors, "Official language available",
                "\n\n".join(lines) + "\n\nDo you still want an automatic translation? (Usually, this isn't necessary: "
                                     "the official one is better)",
            ):
                self._back_to_its_game()
                self._translate(force=x.get("force", False), translate_anyway=True,
                                shared=self._choices(e).get("shared"))
            return
        if x.get("change_program"):  # GameMaker YYC: the texts are inside the game's program
            self.state.set("%s: %s" % (description, "waiting for your answer."))
            buttons = [("Yes", "yes"), ("No, only the other files", "files") if x.get("other_files") else ("No", None)]
            choice = theme.choose(self.root, self.colors, "Change the game's program?",
                                  e.reason + "\n\nShall I proceed?", buttons, "question")
            if choice:
                self._back_to_its_game()
                choices = self._choices(e)
                if choice == "files" and x["other_files"] == automatic.EXPERIMENTAL:
                    choices["force"] = True
                self._translate(**dict(choices, consent=True if choice == "yes" else None,
                                       regenerate=x.get("regenerate", False), reuse=x.get("reuse")))
            else:
                self.state.set("%s: Not started." % description)
            return
        if e.code == "NOT_SUPPORTED" and "experimental" in e.actions:
            self.state.set("%s: %s" % (description, outcomes.STATE[e.code]))
            if x.get("left_in"):  # the game's own texts cannot be read: only some files next to them
                title, question = "Game not yet supported", e.reason + (
                    "\n\nHowever, I found other files with text. Would you like to try translating them "
                    "experimentally?\nThe rest of the game stays in the original language.\n(The original files are "
                    "still backed up, though.)")
            else:
                title, question = "Engine not yet supported", (
                    "This game's engine (%s) is not supported automatically yet.\n\nHowever, I found files with text. "
                    "Would you like to try translating them experimentally?\n(The original files are still backed up, "
                    "though.)" % x.get("detected_engine", "not recognized"))
            choice = theme.choose(
                self.root, self.colors, title, question,
                [("Yes", "experimental"), ("No", None), ("Create report", "create_report")], "question")
            if choice == "experimental":
                self._back_to_its_game()
                choices = self._choices(e)
                self._again(e)(force=True, translate_anyway=choices["translate_anyway"], shared=choices.get("shared"))
            else:
                self._action(choice, e)
            return
        self.state.set("%s: %s" % (description, outcomes.STATE[e.code]))
        if self._operation == "translate" and e.written and e.live is not None and e.engine in ("unity", "web"):
            self._ask_live(e)
        self._show_window(e, self._operation)

    # --- live translation (while playing) -------------------------------------------------------------------------

    def _ask_live(self, e):
        """At the end of "Analyze and translate": keep the translator on while playing? The choice stays in the game
        profile (automatic.set_live) and holds until the next "Analyze and translate"."""
        self._back_to_its_game()
        folder = self.folder.get().strip().strip('"')
        try:
            _profile, enable = automatic.live_translation(folder)
        except Exception:  # noqa: BLE001 - only an extra question
            enable = None
        if enable is None:
            return
        if self._backend() == "ai":  # it costs money: it is a choice of its own
            self.ai.ask_live(e, folder, enable, _profile)
            return
        choice = theme.choose(
            self.root, self.colors, "Translation while playing",
            "The phrases found now are already translated. While you play, PatchSmith can keep its translator on to "
            "also translate the new phrases that appear (the first time they show in the original language for a "
            "moment).\n\nIt starts with the game and closes on its own when you close the game. It uses the graphics "
            "card (about 3 GB of memory) only while you play. While it's on, below you'll see from time to time what "
            "it has translated, and you can stop it with a button.\n\nKeep it on?",
            [("Yes, keep it on", True), ("No, only the saved translations", False)], "question")
        if choice is None:  # dialog closed: it stays as it was
            return
        if choice != enable:
            try:
                automatic.set_live(folder, choice, self._log)
            except Exception as ex:  # noqa: BLE001 - the translation is already in the game: say so and go on
                self._log(("! I couldn't turn on the translation while you play (%s): try again with 'Analyze and "
                           "translate'." if choice else "! I couldn't turn off the translation while you play (%s): "
                           "try again with 'Analyze and translate'.") % ex)
                return
        if not choice:
            e.live = "none"

    def _watch_live(self):
        """Every 5 seconds: if the game of the chosen folder is open with its translator on, the button to stop it
        and, in the log, the new lines translated since the last time."""
        try:
            self._check_live()
        except Exception as e:  # noqa: BLE001 - only a help: it must never disturb the window
            self._write_log("(game translator monitoring: %s: %s)" % (type(e).__name__, e))
        finally:
            self.root.after(5000, self._watch_live)

    def _check_live(self):
        folder = self.folder.get().strip().strip('"')
        profile, enable = automatic.live_translation(folder) if folder and os.path.isdir(folder) else \
            (None, None)
        name = profile.get("name") if profile and enable else None
        if name and name not in self._journal_read:  # the earlier history is not repeated: only the lines from now on
            try:
                self._journal_read[name] = os.path.getsize(xunity_service.journal_path(name))
            except OSError:
                self._journal_read[name] = 0
        is_on = bool(name) and xunity_service.is_on(name, wait=0.2)
        if is_on:
            if not self.btn_stop_live.winfo_manager():
                self.btn_stop_live.pack(side="left", padx=(0, 10), before=self.status_label)
            if self._live_on != name:
                self._log("The game is open with the PatchSmith translator on: here you'll see, every now and then, "
                          "the new phrases it translates.")
        else:
            self.btn_stop_live.pack_forget()
        if name:
            self._summarize_journal(name)
        if self._live_on and not is_on:
            self._log("The game translator has closed (game closed or stopped).")
        self._live_on = name if is_on else None

    def _summarize_journal(self, name):
        """The new lines of the translator's journal since the last reading, in one log line."""
        path = xunity_service.journal_path(name)
        try:
            size = os.path.getsize(path)
        except OSError:
            return
        was_read = self._journal_read.get(name, 0)
        if size < was_read:  # journal restarted (too big): from the beginning
            was_read = 0
        if size == was_read:
            return
        with open(path, "rb") as f:
            f.seek(was_read)
            data = f.read(size - was_read)
        end = data.rfind(b"\n") + 1  # only whole lines: the rest at the next reading
        self._journal_read[name] = was_read + end
        new_lines, remaining_count = [], 0
        for line in data[:end].decode("utf-8", "replace").splitlines():
            try:
                r = legacy.loads(line)
            except ValueError:
                continue
            if r.get("outcome") == "ok" and r.get("backend") not in ("memory", "shared", "already_translated", None):
                new_lines.append((r.get("text", ""), r.get("response", "")))
            elif r.get("outcome") in ("rejected", "error"):
                remaining_count += 1
        if not new_lines and not remaining_count:
            return
        text = "While playing: %s" % _fixed_label(len(new_lines), "new phrase translated", "new phrases translated")
        if new_lines:
            example = new_lines[-1]
            text += ' (e.g., "%s" → "%s")' % (" ".join(example[0].split())[:50], " ".join(example[1].split())[:50])
        if remaining_count:
            text += ", %s untranslated" % _fixed_label(remaining_count, "left", "left")
        self._log(text)

    def _stop_live(self):
        folder = self.folder.get().strip().strip('"')
        profile, _active = automatic.live_translation(folder)
        if profile and xunity_service.stop(profile.get("name", "")):
            self._log("Game translator stopped: new phrases remain in the original language until the next time you "
                      "start the game (graphics card free).")
        self.btn_stop_live.pack_forget()
        self._live_on = None

    def _action(self, action, e):
        """The button chosen in the end-of-operation dialog."""
        if e is not None and e.extra.get("folder") and action in ("restore", "reapply", "translate",
                                                                     "translate_anyway", "use_local",
                                                                     "create_report", "fix"):
            # from the after-play check of another game (on opening): the action (the report too) is for
            # that game
            self.folder.set(os.path.normpath(e.extra["folder"]))
        elif action and e is not None:
            self._back_to_its_game()
        if action == "show_remaining":
            choice = theme.choose(self.root, self.colors, "Texts left untranslated", outcomes.remaining_text(e),
                                 [("OK", None), ("Fix translations", "fix"),
                                  ("Create report", "create_report")])
            self._action(choice, e)
        elif action == "fix":  # the window with the right list (left untranslated, not written to the game)
            self._fix(outcomes.fixes_filter(e))
        elif action == "create_report":
            self._create_report(e)
        elif action == "reapply":
            self._reapply()
        elif action == "close_game" and e is not None and "checks" in e.extra and e.extra.get("profile"):
            self._check([e.extra["profile"]], at_open=False)  # the check of that game again
        elif action == "close_game" and self._retry:
            self._retry()
        elif action in ("use_local", "install_local"):
            self.translator.set(TRANSLATORS["local"])
            self._change_translator()
            if action == "install_local" or not self._local_ready():
                waiting = e is not None and e.code == "TRANSLATOR_MISSING" and self._operation in ("translate", "try")
                again = self._again(e)
                self._install_local(then=self._same_game(lambda: again(**self._choices(e))) if waiting else None)
            else:  # Analyze and translate again with the same choices (e.g. "Translate anyway"), also after an error
                self._again(e)(**self._choices(e))
        elif action == "translate_anyway":
            choices = self._choices(e)
            self._again(e)(force=choices["force"], translate_anyway=True, shared=choices.get("shared"))
        elif action in ("plain_letters", "all_letters"):
            self._write_letters(action == "plain_letters")
        elif action == "restore":  # asks for confirmation before putting the originals back
            self._restore()
        elif action == "translate":
            self._translate()
        elif action == "start_game" and self._game_start:
            try:
                launch.start(self._game_start)
            except OSError as error:
                self._log("  ! The game didn't start (%s): start it as usual." % (error.strerror or error))
        elif action == "quality":
            if ollama.model_present(self._quality_key()) or self._backend() == "fake":
                self._retranslate_fixes(model=self._quality_key(), for_fast=True)
            else:  # (chosen in the menu, but never downloaded)
                self._install_quality_and_retranslate(for_fast=True)
        elif action == "retranslate" and e is not None and e.extra.get("profile"):
            self._check([e.extra["profile"]], at_open=False, retranslate=True)

    def _again(self, e):
        """The operation that a button of the outcome's window repeats with other choices: the trial, if it was one, or
        the translation."""
        from_check = e is not None and "checks" in e.extra
        return self._try if self._operation == "try" and not from_check else self._translate

    def _choices(self, e):
        """force, translate_anyway and shared of the last Analyze and translate (from the outcome, or remembered: an
        outcome born from an error does not have them); consent (None if the user said no); from_scratch if the outcome
        is from a "Start over" that did not start (translator not ready: with the new one it starts over, it does not
        just translate)."""
        choices = dict(self._translate_choices)
        choices.update({k: e.extra[k] for k in choices if k in e.extra})
        # (it is only for the game of the outcome: one born from an error does not have it)
        choices["consent"] = e.extra.get("consent", None if self._refused and self._refused == self._last_folder and
                                         not e.extra.get("folder") else False)
        if e.extra.get("from_scratch"):
            choices["from_scratch"] = True
        if e.extra.get("folder"):  # (the after-play check of another game)
            choices["shared"] = None
        return choices

    # --- actions -------------------------------------------------------------------------------

    def _browse(self):
        choice = filedialog.askdirectory(title="Game folder", initialdir=self.folder.get() or None)
        if choice:
            self._choose_folder(choice)

    def _choose_folder(self, folder):
        self.folder.set(os.path.normpath(folder))

    def _choose_dropped(self, paths):
        """What was dropped on the window. Not while a dialog is open: it is asking about the game already chosen."""
        if self._busy() or str(self.root.tk.call("grab", "current")):
            return
        games = drop.game_folders(paths)
        if len(games) > 1:
            gui_queue.start(self, [{"name": automatic.game_title(f), "folder": f} for f in games])
            return
        folder = drop.game_folder(paths[0])
        if folder:
            self._choose_folder(folder)
        else:
            theme.warn(self.root, self.colors, "Missing folder", "Choose a valid game folder.")

    def _installed_games(self):
        """"Installed games…": the window with the games installed by the stores; the chosen one's folder goes in the
        field as with "Browse…". Returns the window."""
        from . import gui_games
        if self._games_window is None or self._games_window.is_closed:
            self._games_window = gui_games.Window(self, self._choose_folder, lambda games: gui_queue.start(
                self, games))
        else:  # (still open behind a dialog that came in the meantime)
            self._games_window.top.lift()
        return self._games_window

    def _preflight(self, operation, repeat, backend=None, reuse=None):
        """Before a long operation, the quick checks of automatic.preflight_checks (game open, languages,
        protected folder, space, translator paused, same game already translated elsewhere), with a
        dialog for each problem found. Returns the choices to start ({'reuse': profile, False (the user said no) or
        None (not asked); reuse: the one already made, which is not asked again}), or None if it does
        not start: cancelled, or another way chosen ("Try again" and "Use the local translator" redo 'repeat', so
        the checks run again; "Install" installs the local translator and then redoes 'repeat')."""
        folder = self.folder.get().strip().strip('"')
        if self._busy():
            return None
        if not folder or not os.path.isdir(folder):
            return {"reuse": reuse}  # "Missing folder" is said by _start
        try:
            found = automatic.preflight_checks(folder, backend, operation, self._language_code(self.src_lang.get()),
                                                       self._target_lang())
        except Exception as e:  # noqa: BLE001 - a check that fails must not prevent working
            self._log("  ! Pre-start checks failed (%s: %s): starting anyway." % (type(e).__name__, e))
            return {"reuse": reuse}
        choices = {"reuse": reuse}
        self._last_folder = folder  # after an installation or "Try again": on this game, also if another is chosen
        repeat = self._same_game(repeat)
        for p in found:
            if p.action == "reuse" and reuse is not None:
                continue
            title_text, kind = PREFLIGHT_WINDOWS.get(p.code, ("Before starting", "warning"))
            buttons = {
                "retry": [("Try again", "retry"), ("Cancel", None)],
                "continue": [("Cancel", None), ("Continue anyway", "continue")],
                "use_local": [("Use the local translator", "use_local"), ("Continue anyway", "continue"),
                               ("Cancel", None)],
                "install_local": [("Install the local translator", "install_local"),
                                  ("Continue anyway", "continue"), ("Cancel", None)],
                "reuse": [("Yes, use them again", "reuse"), ("No, translate from scratch", "start_over"),
                          ("Cancel", None)],
            }.get(p.action, [("OK", None)])
            self.state.set("%s: %s" % (title_text, p.message.split("\n")[0][:120]))
            choice = theme.choose(self.root, self.colors, title_text, p.message, buttons, kind)
            if choice == "retry":
                self.root.after(50, repeat)
                return None
            if choice in ("use_local", "install_local"):
                self.translator.set(TRANSLATORS["local"])
                self._change_translator()
                if choice == "use_local" and self._local_ready():
                    self.root.after(50, repeat)
                else:
                    self._install_local(then=repeat)
                return None
            if choice == "reuse":
                choices["reuse"] = p.data.get("profile")
            elif choice == "start_over":
                choices["reuse"] = False
            elif choice != "continue":  # Cancel, OK of a problem that stops, dialog closed
                self.state.set("%s: Not started." % title_text)
                return None
        return choices

    def _shared(self):
        gui_shared.choose(self)

    def _translate(self, force=False, translate_anyway=False, consent=False, from_scratch=False, regenerate=False,
                   shared=None, reuse=None):
        """Analyze and translate. from_scratch ("Start over" in Fix translations): first the game's saved translations
        are set aside in a copy (automatic.start_over) and the game profile is rebuilt (regenerate). Once those are
        set aside, "Try again" (e.g. the game opened halfway through the work) continues the new translation with
        regenerate: it does not set aside again the one just made. shared: the file with a translation of the game made
        by someone else, already accepted (gui_shared.use): it also works without a translator ready. consent: to
        change the game's executables: True, False (not asked yet) or None (the user said no). reuse: the game profile
        whose translations to use again, or False for none, if already chosen."""
        from .backend import BackendError
        src_lang, a, backend = self._language_code(self.src_lang.get()), self._target_lang(), self._backend()
        repeat = lambda: self._translate(force=force, translate_anyway=translate_anyway, consent=consent,  # noqa: E731
                                       from_scratch=from_scratch, regenerate=regenerate, shared=shared, reuse=reuse)
        # (the yes to the game's official language translates nothing: no translator checks)
        choices = self._preflight("translate", repeat, None if consent or shared and backend != "fake" else backend,
                                  reuse)
        if choices is None:
            return
        self._refused = self._last_folder if consent is None else None
        used = choices["reuse"]
        model = self._model_key() if backend == "local" else ""  # (here: tkinter is only for this thread)

        def _work(folder):
            """The outcome of Analyze and translate (outcome.Outcome), with the choices made so they can be repeated."""
            if from_scratch:  # (with a translator that is missing or paused it stops before touching anything)
                try:
                    automatic.start_over(folder, self._log, test=backend == "fake", backend=backend)
                except BackendError as error:
                    error.from_scratch = True  # nothing touched: "Use the local translator" starts over (_choices)
                    raise
                self._retry = lambda: self._translate(force=force, translate_anyway=translate_anyway,
                                                     consent=consent, regenerate=True)
            path, completed, outcome = automatic.analyze_and_translate(
                folder, src_lang, a, backend, self._log, force=force, regenerate=from_scratch or regenerate,
                translate_anyway=translate_anyway, consent=consent, reuse=used, shared=shared)
            e = outcome.get("outcome") or Outcome("OK" if completed else "PARTIAL", written=bool(path))
            e.extra.update(force=force, translate_anyway=translate_anyway, consent=None if consent is None else False)
            if model in ollama.QUALITY:
                automatic.offer_quality(path, e, self._log, model)
            return e

        self._retry = repeat
        self._translate_choices = {"force": force, "translate_anyway": translate_anyway, "shared": shared}
        self._start("Analysis and translation", _work, stoppable=True, operation="translate")

    def _try(self, force=False, translate_anyway=False, **_others):
        """"Try 20 phrases": a few phrases of the game with the chosen translator, next to the originals (trial.py, and
        gui_trial for the window). _others: choices of Analyze and translate that a trial does not have."""
        src_lang, a, backend = self._language_code(self.src_lang.get()), self._target_lang(), self._backend()
        repeat = lambda: self._try(force=force, translate_anyway=translate_anyway)  # noqa: E731
        if self._preflight("try", repeat) is None:
            return
        self._retry = repeat
        self._translate_choices = {"force": force, "translate_anyway": translate_anyway, "shared": None}
        self._start("Trial translation", lambda folder: automatic.try_phrases(
            folder, src_lang, a, backend, self._log, force=force, translate_anyway=translate_anyway), stoppable=True,
                    operation="try")

    def _reapply(self):
        test = self._backend() == "fake"
        if self._preflight("reapply", self._reapply) is None:
            return

        def _work(folder):
            outcome = {}
            done = automatic.reapply(folder, self._log, test=test, outcome=outcome)
            e = outcome.get("outcome") or Outcome("OK" if done else "PARTIAL")
            if outcome.get("added_language"):
                e.extra["added_language"] = outcome["added_language"]
            return e

        self._retry = self._reapply
        self._start("Reapplying", _work, operation="reapply")

    def _symptoms(self):
        """"Something wrong?": what the player sees in the game; PatchSmith looks for the cause and offers the fix."""
        if self._busy():
            return
        folder = self.folder.get().strip().strip('"')
        if not folder or not os.path.isdir(folder):
            theme.warn(self.root, self.colors, "Missing folder", "Choose a valid game folder.")
            return
        choice = theme.choose(self.root, self.colors, "Something wrong?", "What do you see in the game?",
                              symptoms.choices(folder), "question", column=True)
        if choice == "wrong":
            self._fix()
        elif choice == "names":
            self._glossary()
        elif choice:
            self._look(choice)

    def _look(self, symptom):
        translator = self._backend()
        if self._preflight("reapply", lambda: self._look(symptom)) is None:
            return
        self._retry = lambda: self._look(symptom)
        self._start("Looking for the cause", lambda folder: symptoms.look(
            folder, symptom, self._log, translator, test=translator == "fake"), stoppable=True, operation="symptom")

    def _write_letters(self, plain):
        test = self._backend() == "fake"
        if self._preflight("reapply", lambda: self._write_letters(plain)) is None:
            return
        self._retry = lambda: self._write_letters(plain)
        self._start("Reapplying", lambda folder: symptoms.write_letters(folder, plain, self._log, test),
                    operation="reapply")

    def _restore(self, ask=True):
        if ask and not theme.ask(self.root, self.colors, "Restore", "Restore the original game files?\nYour "
                                                                       'translations are saved. "Analyze and '
                                                                       'translate" will restore them instantly.'):
            return
        if self._preflight("restore", lambda: self._restore(ask=False)) is None:
            return

        def _work(folder):
            outcome = {}
            done = automatic.restore(folder, self._log, outcome=outcome)
            return outcome.get("outcome") or Outcome("OK" if done else "PARTIAL")

        self._retry = lambda: self._restore(ask=False)
        self._start("Restoring", _work, operation="restore")

    def _create_report(self, e=None):
        """Zip on the Desktop with logs, game profile, settings without key or email and useful files of the game. If
        the Desktop cannot be written to (e.g. Windows "Controlled folder access"), in the logs folder. e: the outcome
        of the dialog it was requested from (default: the last one; from the "Details" of the after-play check it is
        the one of the chosen game, not of the last one checked)."""
        if self._busy():
            return
        last, chosen = e if e is not None else self.last_outcome, self._chosen

        def _work(folder):
            extra = ["Selected translator: %s" % chosen]
            try:
                return report.create(folder, report.desktop_folder(), outcome=last, extra=extra)
            except OSError as e:
                self._log("  ! I can't write the report to the Desktop (%s): I'm putting it in PatchSmith's logs "
                          "folder." % e)
                return report.create(folder, logs_folder(), outcome=last, extra=extra)

        self._start("Creating the report", _work, needs_folder=False, operation="report", keep_log=False)

    # --- after-play check ----------------------------------------------------------------------

    def say_taken(self, folder, games):
        """The translations of another copy of PatchSmith are now here too (other_copy.take)."""
        self._log("Found the PatchSmith you used before, in %s: its settings and its translations (%s) are now here "
                  "too." % (folder, _fixed_label(games, "game", "games")))
        inside = os.path.normcase(os.path.abspath(ollama.folder())).startswith(
            os.path.normcase(os.path.abspath(folder)) + os.sep)
        if inside:
            self._log("The local translator is still in that folder, and this copy uses it from there: if you delete "
                      "the folder, it has to be downloaded again.")

    def _initial_check(self):
        """On opening: the games with new signals after the last session are looked for (in the background, file
        dates only); if there are any, the check starts on its own (see _start_initial_check)."""
        def search():
            try:
                found = checks.to_check()
            except Exception as e:  # noqa: BLE001 - it must never prevent using PatchSmith
                self._log("  ! Check after the last session failed (%s: %s)" % (type(e).__name__, e))
                found = []
            self.tail.put(("checks", found))

        threading.Thread(target=search, daemon=True).start()

    def _start_initial_check(self, found, window_open=False):
        modal_open = bool(found) and not self._busy() and bool(str(self.root.tk.call("grab", "current")))
        if modal_open or (found and not self._busy() and window_open):
            # a dialog is open (e.g. the checks before "Analyze and translate" or "Install the local
            # translator?"): wait for it to close, and a moment more (the choice made there, e.g. "Try again", starts
            # right after), otherwise the chosen operation would not start (one work at a time)
            self.root.after(300, lambda: self._start_initial_check(found, window_open=modal_open))
            return
        if not found:
            self._show_last_check()
            return
        if self._busy():  # meanwhile you already started an operation: the check starts afterwards
            if not self.check_status.get().startswith("There's something new"):  # (only one line in the log)
                self._log("There's something new after the last session (%s): I'll check it as soon as the current "
                          "operation finishes." % _fixed_label(len(found), "game", "games"))
            self.check_status.set("There's something new after the last session (%s): I'll check it as soon as the "
                                  "current operation finishes." % _fixed_label(len(found), "game", "games"))
            if getattr(self, "_pending_check", None):
                self.root.after_cancel(self._pending_check)
            self._pending_check = self.root.after(2000, lambda: self._start_initial_check(found))
            return
        self._pending_check = None
        self._check(found)

    def _show_last_check(self):
        """Without news: if something was left to do at the last check of the chosen game, it reminds of it."""
        folder = self.folder.get().strip().strip('"')
        try:
            path = automatic.find_profile(folder) if folder and os.path.isdir(folder) else None
            e = checks.saved_outcome(path) if path else None
        except Exception:  # noqa: BLE001 - only a reminder
            e = None
        if e is not None and e.extra.get("to_do"):
            self.check_outcomes = [e]
            self._update_check_line(last=True)

    def _check(self, profiles=None, at_open=None, retranslate=None):
        """After-play check: the game of the chosen folder (profiles=None) or the given games. at_open
        (default: with the given games) = the check started on its own on opening: no dialogs at the end, the
        result goes to the line under the folder. retranslate (default: not on opening): re-translate now the lines
        translated while playing that stayed provisional; not on opening (loading the local translator or
        waiting for Google's pauses would freeze the window): they stay to do, with the "Re-translate" button."""
        translator = self._backend()
        at_open = profiles is not None if at_open is None else at_open
        retranslate = not at_open if retranslate is None else retranslate

        def _work(folder):
            if profiles is None:
                path = automatic.find_profile(folder)
                if not path:
                    self._log("There is no PatchSmith translation to check for this folder.")
                    return [Outcome("NOTHING_TO_DO", "There is no PatchSmith translation to check for this folder: use "
                                                     '"Analyze and translate" first.')]
                items = [path]
            else:
                items = profiles
            results = []
            for path in items:
                interruption.check()
                try:
                    problems = checks.check(path, apply=True, log=self._log, translator=translator,
                                                   retranslate=retranslate)
                except interruption.Interrupted:
                    raise
                except Exception as e:  # noqa: BLE001 - a game that cannot be checked does not stop the others
                    self._write_log("ERROR (%s: %s)\n%s" % (type(e).__name__, e, traceback.format_exc()))
                    problems = [checks.error_problem(e)]
                results.append(checks.as_outcome(problems, path))
            return results

        if self._busy():
            return
        self._auto_check = at_open
        self._retry = lambda: self._check(profiles, at_open=False)  # "Try again": with the dialog at the end
        self._start("Check after playing", _work, stoppable=True, needs_folder=profiles is None,
                    operation="check", log_name="controllo" if profiles is not None else None)

    def _update_check_line(self, last=False):
        """The line under the folder: 'After the last session of X: 2 problems fixed, 1 to do' and 'Details'."""
        with_problems = [e for e in self.check_outcomes if e.extra.get("checks")]
        self.btn_details.pack_forget()
        self.btn_retranslate.pack_forget()
        if not self.check_outcomes or all(e.code == "NOTHING_TO_DO" for e in self.check_outcomes):
            self.check_status.set("")
            self._show_check_line()
            return
        fixed_count = sum(e.extra.get("fixed_count", 0) for e in self.check_outcomes)
        to_do = sum(e.extra.get("to_do", 0) for e in self.check_outcomes)
        if len(self.check_outcomes) == 1:
            text = "%s %s: " % ("At the last check of" if last else "After the last session of",
                                 self.check_outcomes[0].extra.get("game", "the game"))
        else:
            text = "After the last session (%s): " % _fixed_label(len(self.check_outcomes), "game", "games")
        if with_problems:
            self.btn_details.pack(side="left")
        if fixed_count or to_do:
            text += "%s, %s" % (_fixed_label(fixed_count, "problem fixed", "problems fixed"),
                                 _fixed_label(to_do, "to do", "to do"))
        else:
            text += "no problem"
        if any(e.code == "GAME_OPEN" for e in self.check_outcomes):
            text += " (Some fixes will be applied right after the game closes)"
        self.check_status.set(text)
        profiles, sentences = self._to_retranslate()
        if profiles:
            self.btn_retranslate.configure(text="Re-translate %s" % _fixed_label(sentences, "phrase", "phrases")
                                           if sentences else "Re-translate the phrases")
            self.btn_retranslate.pack(side="left", padx=(6, 0) if with_problems else 0)
        self._show_check_line()

    def _show_check_line(self):
        """The check's buttons (at the bottom, on the left) only if there is one to use."""
        if self.btn_details.winfo_manager() or self.btn_retranslate.winfo_manager():
            if not self.check_row.winfo_manager():
                self.check_row.pack(side="left", padx=(0, 10), before=self.status_label)
        else:
            self.check_row.pack_forget()

    def _to_retranslate(self):
        """([profiles], how many lines) with lines translated while playing that need re-translating (left by the check
        on opening: problems with the 'retranslate' action still to do)."""
        profiles, sentences = [], 0
        for e in self.check_outcomes:
            entries = [p for p in e.extra.get("checks") or [] if p.get("action") == "retranslate"
                    and outcomes.GROUP_STATES.get(p.get("state")) == "to_do"]
            if entries and e.extra.get("profile"):
                profiles.append(e.extra["profile"])
                sentences += sum(int(p.get("sentences") or 0) for p in entries)
        return list(dict.fromkeys(profiles)), sentences

    def _retranslate(self):
        """The "Re-translate N lines" button: the check of the games with lines to re-translate, this time with the
        re-translation (and the dialogs at the end)."""
        profiles, _ = self._to_retranslate()
        if profiles:
            self._check(profiles, at_open=False, retranslate=True)

    def _check_details(self):
        self._show_check(all_=True)

    def _show_check(self, all_=False):
        """One dialog per game with the problems (fixed, to do, to know) and the buttons for those to do; at the
        end of the check started from the button, even without problems. A chosen button closes the other dialogs."""
        outcomes_to_show = [e for e in self.check_outcomes if e.extra.get("checks")] if all_ else \
            list(self.check_outcomes)
        for e in outcomes_to_show:
            data = outcomes.window(e, "check", local_ready=self._local_ready(), current=self._backend())
            choice = theme.choose(self.root, self.colors, data["title"], data["text"], data["buttons"],
                                 data["kind"])
            if choice:
                self._action(choice, e)
                break

    def _check_code(self):
        """PatchSmith updated while the window was open: the user is told (once) to close and reopen it."""
        if self._warned_code:
            return
        current = code_fingerprint()
        if current != self._code or (current[0] and current[0] != __version__):
            self._warned_code = True
            theme.warn(self.root, self.colors, "PatchSmith has been updated",
                        "PatchSmith has been updated while this window was open: please close and reopen PatchSmith, "
                        "otherwise you will continue to use the older version.")

    # --- a newer version (github.py) -------------------------------------------------------------

    def _check_updates(self):
        """On opening, at most once a day: which is the latest version (in the background). Without an answer (no
        connection) nothing is said, and it is asked again on the next opening."""
        if not self.updates_on or not github.updates_allowed():
            return
        self._show_update()  # what the last check found
        if self._updates_checked != datetime.date.today().isoformat():
            threading.Thread(target=lambda: self.tail.put(("update", github.latest_version())), daemon=True).start()

    def _finish_updates(self, version):
        if not version or not self.updates_on:
            return
        self._latest_version, self._updates_checked = version, datetime.date.today().isoformat()
        self._save_settings()
        self._show_update()

    def _show_update(self):
        """The line at the bottom, only if the latest version known is newer than this one."""
        for w in (self.btn_update, self.btn_news, self.btn_updates_off):
            w.pack_forget()
        if not github.is_newer(self._latest_version):
            self.news.grid_remove()
            return
        self.news_text.set("PatchSmith %s is out (you have %s)." % (self._latest_version.lstrip("v"), __version__))
        self.btn_updates_off.configure(text="Don't check again")
        self.btn_update.pack(side="left", padx=(8, 0))
        if updater.possible():
            self.btn_update.configure(text="Update", command=self._update)
            self.btn_news.pack(side="left", padx=(6, 0))
        else:  # from the source code, or in a folder that cannot be written to
            self.btn_update.configure(text="Open the download page", command=self._open_download_page)
        self.btn_updates_off.pack(side="left", padx=(6, 0))
        self.news.grid(row=8, column=0, columnspan=4, sticky="w", pady=(8, 0))

    def _open_download_page(self):
        self._open_address(github.DOWNLOAD_PAGE)

    def _change_updates(self):
        """"Don't check again": from now on GitHub is not asked anymore; the same button turns it back on."""
        self.updates_on = not self.updates_on
        if self.updates_on:
            self._check_updates()
        else:
            self.btn_update.pack_forget()
            self.btn_news.pack_forget()
            self.news_text.set("PatchSmith will no longer check for new versions.")
            self.btn_updates_off.configure(text="Check again")
        self._save_settings()

    def _update(self):
        """The "Update" button: downloads and tests the new version (updater.prepare), then PatchSmith closes and
        opens again updated. Without asking: whoever presses it has already chosen, and there is "Stop"."""
        self._start("Updating PatchSmith", lambda _c: updater.prepare(self._log), stoppable=True,
                    needs_folder=False, operation="update", log_name="update")

    def _finish_update(self, version):
        """The new version is ready: PatchSmith closes, update_swap.py replaces the files and opens it again."""
        if not version:
            self.state.set("PatchSmith is already updated.")
            self._latest_version = __version__
            self._show_update()
            return
        for b in self.buttons:
            b.state(["disabled"])
        if getattr(self, "_pending_check", None):  # the check waiting for this operation: PatchSmith does it when it
            self.root.after_cancel(self._pending_check)  # opens again
            self._pending_check = None
        self.state.set("PatchSmith closes and opens again updated…")
        self.root.after(300, self._close_to_update)

    def _close_to_update(self):
        if str(self.root.tk.call("grab", "current")):  # a dialog is open: after the answer
            self.root.after(300, self._close_to_update)
            return
        try:
            updater.launch()
        except OSError:  # (an antivirus...) PatchSmith stays open as it is, and _ui_error says it
            for b in self.buttons:
                b.state(["!disabled"])
            self.state.set("")
            raise
        self._save_settings()
        music.stop()
        self.root.destroy()

    def _show_update_result(self):
        """On opening, after an update: how it went (once), then its folder is deleted (in the background)."""
        try:
            result = updater.take_result()
        except Exception as e:  # noqa: BLE001 - it must never prevent using PatchSmith
            self._log("  ! I couldn't check the last update (%s: %s)" % (type(e).__name__, e))
            return
        threading.Thread(target=lambda: updater.clean(15), daemon=True).start()
        if result is None:
            return
        if result.get("ok"):
            self._log("PatchSmith has been updated to version %s." % __version__)
            self.state.set("PatchSmith has been updated to version %s." % __version__)
            return
        error, detail = result.get("error"), result.get("detail")
        log_here = self._log_file is None  # (also on disk, for "Create report")
        if log_here:
            self._open_log("", "Updating PatchSmith", "update")
        self._log("The update didn't succeed: %s %s" % (error, detail))
        if log_here:
            self._close_log()
        if error == "broken":
            text = ("The PatchSmith update stopped halfway. Download the zip from PatchSmith's page on GitHub and "
                    "extract it over this folder: translations and settings are safe.\n\n%s" % detail)
        else:
            text = {
                "in_use": "Windows didn't let me replace a file of PatchSmith that was in use. Close the documents, the "
                          "folders and the terminals open in PatchSmith's folder, then press \"Update\" again.\n\n%s"
                          % detail,
                "others_open": "PatchSmith is also being used by another window or by a game open with its translator "
                               "on: close them and press \"Update\" again.",
                "still_open": "The previous PatchSmith took too long to close: press \"Update\" again."}.get(
                error, "There was an unexpected error: the details are in the log below.")
            text += "\n\nThe previous version is back in place, with nothing lost."
        theme.warn(self.root, self.colors, "PatchSmith not updated", text)

    def _open_address(self, address):
        if not open_page(address):  # no browser: the address can be copied from the log
            self._log("I couldn't open the browser. The address is: %s" % address)

    # --- fix translations (gui_corrections.py) ---------------------------------------------------------------

    def _fix(self, filter_=None):
        """"Fix translations…": the window with the translations of the chosen folder's game and their problems;
        filter_: the list to show at once (see corrections.FILTERS). Returns the window (or None)."""
        from . import corrections, gui_corrections
        if self._busy():
            return None
        folder = self.folder.get().strip().strip('"')
        try:
            path = automatic.find_profile(folder) if folder and os.path.isdir(folder) else None
        except Exception:  # noqa: BLE001 - damaged game profile: as if untranslated (Analyze and translate says so)
            path = None
        if not path:
            theme.inform(self.root, self.colors, "No translation", "There are no translations for this folder yet: "
                                                                       'use "Analyze and translate" first.')
            return None
        try:
            items = corrections.load(path, test=self._backend() == "fake", log=self._log)
        except (OSError, ValueError, KeyError, RuntimeError) as e:
            reason = ("The translation file for this game is corrupted (possibly manually edited with an error) and is "
                      "unreadable." if isinstance(e, RuntimeError) and "JSON" in str(e) else
                      "I can't read this game's translations (%s)." % e)
            # the detail goes to the interface log (outside an operation none is open) and to the
            # outcome: "Create report" below must be about this, not about the last operation
            is_open = self._log_file is not None
            if not is_open:
                self._open_log("", "Fix translations", "interfaccia")
            self._write_log("Fix translations did not open (%s: %s)" % (type(e).__name__, e))
            if not is_open:
                self._close_log()
            self.last_outcome = Outcome("ERROR", reason, actions=["create_report"])
            choice = theme.choose(self.root, self.colors, "Unreadable translations",
                                  reason + "\n\nYou can open the file and edit it manually (advanced), or create a "
                                           "report to send to whoever is helping you with PatchSmith.",
                                  [("OK", None), ("Open the file (advanced)", "open"),
                                   ("Create report", "create_report")], "error")
            if choice == "open":
                self._open_translations_file()
            elif choice:
                self._action(choice, None)
            return None
        return gui_corrections.Window(self, items, filter_)

    def _glossary(self):
        """"Glossary…": how the user wants the terms of the chosen folder's game translated."""
        from . import gui_glossary
        return None if self._busy() else gui_glossary.open_window(self)

    def _glossary_saved(self, count, profile_path=None):
        """The glossary, or the main character, has changed: the machine translations that do not respect it can be
        redone at once."""
        self._log("Glossary saved (terms: %d): press 'Analyze and translate' to use it in the game." % count)
        backend = self._backend()
        try:
            texts = project.Project(profile_path, lambda *_: None, test=backend == "fake").to_adapt(
                backend in FOLLOW_GLOSSARY) if profile_path else []
        except (OSError, ValueError, RuntimeError):
            texts = []
        self._offer_to_redo(texts)

    def _offer_to_redo(self, texts, fixes=False):
        """Asks whether to redo at once the translations that do not respect the user's choices. fixes: there are also
        fixes to write into the game, whatever happens. True if the work has started."""
        if texts and theme.choose(
                self.root, self.colors, "Re-translate now?", "Translations that don't respect your choices: %d. "
                "PatchSmith can re-translate only these now, and write them into the game.\n\nOtherwise they are "
                "redone at the next \"Analyze and translate\"." % len(texts),
                [("Re-translate now", "now"), ("Later", None)], "question") == "now":
            self._retranslate_fixes(texts, for_glossary=True, fixes=fixes)
            return True
        return False

    def _open_translations_file(self):
        """"Open the file (advanced)": the translations file in the default program (or in Notepad)."""
        folder = self.folder.get().strip().strip('"')
        try:
            path = automatic.memory_file(folder, self._target_lang()) if folder else None
        except Exception:  # noqa: BLE001 - as without a file
            path = None
        if not path or not os.path.exists(path):
            theme.inform(self.root, self.colors, "No translation", "There are currently no translations for this "
                                                                       "folder.")
            return
        theme.inform(
            self.root, self.colors, "Open the translation file",
            "The translation file opens: on the left, the original text, on the right, the translation.\nOnly edit the "
            'text on the right, save the file and then press "Analyze and translate".\n\n"Fix translations…" is '
            "usually more convenient, as it also checks placeholders and lengths.")
        try:
            _open(path)
        except OSError as e:
            theme.warn(self.root, self.colors, "File not opened", "I can't open the file (%s). You can find it "
                                                                  "here:\n%s" % (e.strerror or e, path))
            show_file(path)

    def _after_fixes(self, how_many, names=(), profile_path=None):
        """Fixes saved in the "Fix translations" window: they are written to the game on their own, with "Reapply"
        (first the checks: if the game is open, "Try again" once you have closed it). names: the texts fixed: the
        sentences that say one of them in another way can be redone at once."""
        self._log("Fix translations: %s saved, writing them into the game." % _fixed_label(how_many, "fix",
                                                                                    "fixes"))
        if names and profile_path and self._backend() in FOLLOW_GLOSSARY:
            try:
                linked = project.Project(profile_path, lambda *_: None).linked_to(names)
            except (OSError, ValueError, RuntimeError):
                linked = []
            if self._offer_to_redo(linked, fixes=True):
                return
        self.state.set("Corrections saved: writing them into the game…")
        self._reapply()

    def _retranslate_fixes(self, texts=None, model=None, for_glossary=False, for_fast=False, fixes=False):
        """From "Fix translations": re-translates the chosen texts (texts=None: "Re-translate everything";
        for_glossary: those that do not respect the glossary; for_fast: those of the Fast model; fixes: see
        automatic.retranslate) with the chosen
        translator or with the local translator and the given model, then writes them to the game
        (automatic.retranslate)."""
        backend = self._backend()
        if model and backend != "fake":  # a chosen model is the local translator's
            backend = "local"
        test = backend == "fake"
        repeat = lambda: self._retranslate_fixes(texts, model, for_glossary, for_fast, fixes)  # noqa: E731
        if self._preflight("reapply", repeat) is None:
            return

        def _work(folder):
            outcome = {}
            done = automatic.retranslate(folder, texts, backend, self._log, test=test, outcome=outcome, model=model,
                                         for_glossary=for_glossary, for_fast=for_fast, fixes=fixes)
            return outcome.get("outcome") or Outcome("OK" if done else "PARTIAL")

        self._retry = self._reapply  # (the new translations are already saved: "Try again" writes them to the game)
        self._start("Re-translation", _work, stoppable=True, operation="retranslate")

    def _install_quality_and_retranslate(self, for_fast=False):
        """"Re-translate everything with Quality" without the model: the local translator's Quality model is
        chosen, installed (with the usual question) and then the re-translation starts on its own."""
        self.translator.set(TRANSLATORS["local"])
        self._change_translator()
        key = self._quality_key()
        self.local_model.set(LOCAL_MODELS[key])
        self._choose_model()
        self._last_folder = self.folder.get().strip().strip('"')
        self._install_local(then=self._same_game(
            lambda: self._retranslate_fixes(None, key, for_fast=for_fast)), only=key)


_TRANSLATORS_IT, _MODELS_IT = dict(TRANSLATORS), dict(LOCAL_MODELS)


def _translate_constants():
    """The names of the translators and models in the interface language (the drop-down menus compare them)."""
    global TRANSLATORS, LOCAL_MODELS
    TRANSLATORS = {k: ui.translate(v) for k, v in _TRANSLATORS_IT.items()}
    LOCAL_MODELS = {k: ui.translate(v) for k, v in _MODELS_IT.items()}


def main():
    project.migrate_data()  # the data with the former Italian names (profiles, memory...) move to the English ones
    taken = other_copy.take()  # (a new version extracted in another folder: the translations already made come here)
    if sys.platform.startswith("win"):
        try:  # on the taskbar PatchSmith with its own icon, not grouped under Python
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PatchSmith.PatchSmith")
        except (AttributeError, OSError):
            pass
        # PatchSmith.exe with the icon next to PatchSmith.pyw (if missing or old: building it takes a second)
        threading.Thread(target=icon.executable, daemon=True).start()
    # the music ready in advance, even if it is off: the button with the note starts it at once
    threading.Thread(target=music.prepare, daemon=True).start()
    root = tk.Tk()
    app = App(root)  # the theme (light/dark like Windows) is applied by App
    if taken:
        app.say_taken(*taken)
    root.mainloop()
    other_copy.remember()
