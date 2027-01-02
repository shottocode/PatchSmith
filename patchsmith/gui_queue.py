"""More games one after the other (for example at night): chosen together in "Installed games…", or dropped together on
the window.

The games are translated as with "Analyze and translate", without questions: one that needs an answer (to change its
program, to turn on its official language...) is left as it is, and so is one that is open or can't be written. Then
a window says how each one went; the chosen one goes in the main window's field, to answer or to try again. If the
translator stops or is missing, the other games would all stop at the same point: they don't start.
"""
import tkinter as tk
from tkinter import font as tkfont, ttk

from . import ai_service, auto as automatic, interruption, outcome as outcomes, theme, ui_language as ui

QUESTIONS = ("change_program", "needs_consent")  # (of Outcome.extra)
NOT_STARTED = "Not started."
STOPPED = "Stopped: the translations done so far are saved."


def start(app, games):
    """Asks for confirmation and starts. games: [{"name", "folder"}] (as in stores.installed_games)."""
    if app._busy():
        return
    backend = app._backend()
    if backend == "local" and not app._local_ready():
        app._install_local(then=lambda: start(app, games))
        return
    text = ("I'm translating these %d games one after the other:\n%s%s\n\nIf one needs an answer from you, I skip it "
            "and go on: you find it in the list at the end.")
    if backend == "ai" and app.ai.charges():  # (only then it knows how much there is to send)
        text += ("\n\nThe AI service charges your account, so before each game I ask you whether to start it: to leave "
                 "the PC on its own, choose another translator.")
    names = "\n".join("- %s" % g["name"] for g in games[:12])
    choice = theme.choose(
        app.root, app.colors, "Translate more games",
        text % (len(games), names, "\n…" if len(games) > 12 else ""),
        [("Start", "start"), ("Cancel", None)], "question")
    if choice != "start":
        return
    source, dest = app._language_code(app.src_lang.get()), app._target_lang()  # (here: tkinter is only for this thread)
    app._retry = lambda: start(app, games)
    app._start("Translating more games", lambda _folder: translate(
        games, source, dest, backend, app._log, lambda text: app.tail.put(("state", text))), stoppable=True,
               needs_folder=False, operation="queue", log_name="more-games")


def translate(games, source, dest, backend, log=print, state=lambda _text: None):
    """Translates the games one after the other. Returns [(game, outcome.Outcome, or None if it did not start)]."""
    output, stopped = [], False
    for i, game in enumerate(games):
        if stopped or interruption.request():
            output.append((game, None))
            continue
        state("Game %d of %d: %s" % (i + 1, len(games), game["name"]))
        log("\n%s\nGame %d of %d: %s\n%s" % ("-" * 70, i + 1, len(games), game["name"], game["folder"]))
        try:
            e = _one(game["folder"], source, dest, backend, log)
        except ai_service.Declined as error:  # (only this game)
            e = outcomes.Outcome("PARTIAL", str(error))
        except interruption.Interrupted:
            e, stopped = outcomes.Outcome("PARTIAL", STOPPED), True
        except Exception as error:  # noqa: BLE001 - the other games go on: the window says what happened to this one
            e = outcomes.from_exception(error)
            log("ERROR: %s" % error)
        log(e.summary())
        stopped = stopped or e.code in ("TRANSLATOR_BLOCKED", "TRANSLATOR_MISSING")
        output.append((game, e))
    return output


def _one(folder, source, dest, backend, log):
    """The outcome of "Analyze and translate" for a game, after the quick checks of the main window."""
    reuse = None
    for p in automatic.preflight_checks(folder, backend, "translate", source, dest):
        if p.action == "reuse":  # (the same game, translated in another folder)
            reuse = p.data.get("profile")
        elif p.code in ("MAY_BE_IGNORED", "WRITING"):
            log("  ! " + p.message)
        else:
            code = {"GAME_OPEN": "GAME_OPEN", "READ_ONLY": "PERMISSIONS",
                    "TRANSLATOR_PAUSED": "TRANSLATOR_BLOCKED"}.get(p.code, "ERROR")
            return outcomes.Outcome(code, "The game is open." if code == "GAME_OPEN" else p.message)
    path, completed, outcome = automatic.analyze_and_translate(folder, source, dest, backend, log, reuse=reuse)
    return outcome.get("outcome") or outcomes.Outcome("OK" if completed else "PARTIAL", written=bool(path))


def result(e):
    """How a game went, in a few words."""
    if e is None:
        return NOT_STARTED
    if any(e.extra.get(k) for k in QUESTIONS) or "experimental" in e.actions:
        return "It needs an answer from you"
    if e.code == "OFFICIAL":  # (on its own, or turned on now)
        return "Official language activated." if e.extra.get("is_set") else \
            "The game already has its official language."
    if e.written:
        return "Translated, %d texts left" % e.remaining if e.remaining else "Translated"
    return e.reason.split("\n")[0] or outcomes.STATE[e.code]


class Window:
    """How the games went. app: gui.App; results: those of translate."""

    def __init__(self, app, results):
        self.app, self.results = app, results
        top = self.top = tk.Toplevel(app.root)
        top.withdraw()
        top.title("Translated games")
        top.configure(background=app.colors["background"])
        top.transient(app.root)
        frame = ttk.Frame(top, padding=10)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        letters = tkfont.nametofont("TkDefaultFont", root=top)
        ttk.Style(app.root).configure("Games.Treeview", rowheight=max(20, letters.metrics("linespace") + 6))
        n = letters.measure("n")
        self.tree = ttk.Treeview(frame, columns=("name", "result"), show="", selectmode="browse",
                                 height=min(14, max(4, len(results))), style="Games.Treeview")
        self.tree.column("name", width=34 * n, stretch=True)
        self.tree.column("result", width=44 * n, stretch=True)
        scrollbar = ttk.Scrollbar(frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        for i, (game, e) in enumerate(results):
            self.tree.insert("", "end", iid=str(i), values=(game["name"], ui.translate(result(e))))
        self.reason = ui.TextVar()  # (of the selected game: whole, while the list only shows its beginning)
        ttk.Label(frame, textvariable=self.reason, style="Status.TLabel", wraplength=78 * n, justify="left").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Button(buttons, text="Close", command=self.close).pack(side="right")
        self.btn_choose = ttk.Button(buttons, text="Choose", command=self.choose)
        self.btn_choose.pack(side="right", padx=6)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._select())
        self.tree.bind("<Double-1>", lambda event: self.tree.identify_row(event.y) and self.choose())
        self.tree.bind("<Return>", lambda _e: self.choose())
        top.bind("<Escape>", lambda _e: self.close())
        top.protocol("WM_DELETE_WINDOW", self.close)
        first = next((i for i, (_, e) in enumerate(results) if e is None or not e.written), 0)
        self.tree.selection_set(str(first))
        self.tree.focus(str(first))
        self.tree.see(str(first))
        self._select()
        top.update_idletasks()
        root = app.root
        top.geometry("+%d+%d" % (
            max(0, root.winfo_rootx() + (root.winfo_width() - top.winfo_reqwidth()) // 2),
            max(0, root.winfo_rooty() + (root.winfo_height() - top.winfo_reqheight()) // 3)))
        top.deiconify()
        theme._title_bar(top, app.colors.get("name") == "dark")
        try:
            top.grab_set()
        except tk.TclError:
            pass
        self.tree.focus_set()

    def _select(self):
        choice = self.tree.selection()
        e = self.results[int(choice[0])][1] if choice else None
        self.reason.set(e.reason if e is not None and e.reason else "")

    def choose(self):
        """The game goes in the main window's field."""
        choice = self.tree.selection()
        if choice:
            folder = self.results[int(choice[0])][0]["folder"]
            self.close()
            self.app._choose_folder(folder)
        return "break"

    def close(self):
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        self.top.destroy()


def finished(app, results):
    """The end of the work: the line at the bottom and the window."""
    done = sum(e is not None and e.written for _, e in results)
    app.state.set("Games translated: %d of %d." % (done, len(results)))
    app._dialog_sound("info")
    return Window(app, results)
