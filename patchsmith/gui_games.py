"""The "Installed games" window: the list of the games installed by Steam, Epic Games, GOG and the other stores
(stores.installed_games: names and folders from the stores' own files and from the Windows registry, no network), each
with its store, and a search field. Double click, Enter or "Choose" put the game's folder in the main window's field,
as "Browse…" does. If there are none, the window says so.

The third column says which games PatchSmith translated, and which of them lost the translation or got new files with an
update (checks.translated_games: read only, it comes a moment after the list). The translated games whose folder was
chosen with "Browse…" are listed too. Of the Steam games that PatchSmith has not translated it says whether they are
already in the chosen language ("To"), from Steam's data on this PC (with_languages: no network); "Hide those already
in..." leaves the games still to translate, and those of which it is not known.

With more than one game selected (Ctrl or Shift, as in Explorer; Ctrl+A for the whole list) the button translates them
one after the other (gui_queue.py).

Keyboard: what you type searches (also the store and the state: "gog", "translated"); down arrow (or Enter) from the
search goes to the list (or chooses the selected game); Enter in the list chooses; Ctrl+F goes back to the search; Esc
empties the search, then closes the window. The list is read in the background: a disk that has to wake up does not
freeze the window.
"""
import os
import threading
import tkinter as tk
import unicodedata
from tkinter import font as tkfont, ttk

from . import auto as automatic, checks, language, official_language, steam, stores, theme, ui_language as ui

# of the list, in characters (name and store) and lines: the window's size follows the font's (high-DPI screens)
WIDTH, STORE_WIDTH, STATE_WIDTH, LINES = 44, 15, 20, 14
STATES = {"translated": "Translated", "updated": "Game updated", "removed": "Translation lost"}
OTHER_LANGUAGE = "Translated (%s)"  # by PatchSmith, but not into the chosen language
LANGUAGES = {True: "Already in %s", False: "Not in %s"}  # the Steam games without one of those states
OTHER_FOLDER = "Other folder"  # in place of the store
NO_GAMES = ("I haven't found any games installed by Steam, Epic Games, GOG or the other stores on this PC. Choose the "
            "game's folder with \"Browse…\" in the main window.")


def _comparable(text):
    """Without capitals and accents ("Pokemon" finds "Pokémon")."""
    letters = unicodedata.normalize("NFKD", text)
    return "".join(c for c in letters if not unicodedata.combining(c)).casefold()


def state_label(game):
    """What the third column says of a game, in the interface's language (a list is not translated by itself)."""
    if game.get("into"):
        return ui.translate(OTHER_LANGUAGE % language.NAMES[game["into"]])
    return ui.translate(STATES[game["state"]] if game.get("state") else game.get("language") or "")


def with_languages(games, dest_lang):
    """The Steam games with their 'language' (see LANGUAGES) and, if they are already in 'dest_lang' (or in its other
    variety, as for "Analyze and translate"), with 'already'. Those of which Steam's data on this PC say nothing, and
    those of the other stores, stay as they are."""
    names = [name for _, name in official_language._steam_names(dest_lang)]
    output = []
    for game in games:
        known = None
        if names and game.get("appid"):
            try:
                known = steam.official_from_info(steam._find_info(game["appid"]) or {})
            except Exception:  # noqa: BLE001 - damaged data: the list is of use without the languages too, at once
                names = []
        if known:
            already = any(known.get(name, {}).get("supported") for name in names)
            game = dict(game, already=already, language=LANGUAGES[already] % language.NAMES[dest_lang])
        output.append(game)
    return output


def to_translate(games):
    """Without the games already in the chosen language, on their own or thanks to PatchSmith. Those that an update
    changed, or that lost the translation, stay."""
    return [g for g in games if g.get("state") in ("updated", "removed")
            or not (g.get("already") or g.get("state") == "translated" and not g.get("into"))]


def search(games, text):
    """The games whose name (or store, or state) contains all the words of the text."""
    words = _comparable(text).split()
    return [g for g in games if all(w in _comparable("%s %s %s" % (
        g["name"], g["store"], state_label(g))) for w in words)]


def with_states(games, translated, dest_lang):
    """The games with their 'state' ([(folder, state, language)] of checks.translated_games: the folder can be inside
    that of the store, or contain it), and with 'into' if they are translated into another language than 'dest_lang',
    plus the translated ones that no store lists; in alphabetical order."""
    games, others = [dict(g) for g in games], []
    for folder, state, into in translated:
        other = {"into": into} if state == "translated" and into in language.NAMES and \
            not language.same_variety(into, dest_lang) else {}
        mine = [g for g in games if automatic._inside(folder, g["folder"])] or \
            [g for g in games if automatic._inside(g["folder"], folder)]
        for g in mine:
            now = g.get("state")
            if now is None or checks.STATE_ORDER.index(state) < checks.STATE_ORDER.index(now):
                g.pop("into", None)
                g.update(other, state=state)
        if not mine:
            others.append(dict(other, name=automatic.game_title(folder), folder=folder,
                               store=ui.translate(OTHER_FOLDER), state=state))
    return sorted(games + others, key=lambda g: _comparable(g["name"])) if others else games


class Window:
    """The (modal) window above the main one. app: gui.App; choose: function that receives the chosen folder;
    choose_more: the one that receives more than one game."""

    def __init__(self, app, choose, choose_more):
        self.app = app
        self.choose, self.choose_more = choose, choose_more
        self.games = None  # None until the list has been read; then those of stores.installed_games
        self.shown = []
        self.is_closed = False
        self._waiting = self._waiting_states = None
        self._read = []  # the background reading puts its results here: the games, then the states
        self._dest_lang = app._target_lang()

        top = self.top = tk.Toplevel(app.root)
        top.withdraw()
        top.title("Installed games")
        top.configure(background=app.colors["background"])
        top.transient(app.root)
        frame = ttk.Frame(top, padding=10)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        bar = ttk.Frame(frame)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ttk.Label(bar, text="Search:").pack(side="left")
        self.search = tk.StringVar()
        self.search_entry = ttk.Entry(bar, textvariable=self.search)
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.search.trace_add("write", lambda *_a: self.update_list())
        # (shown by update_list when there are some)
        self.only_to_translate = tk.BooleanVar(value=False)
        self.check_to_translate = ttk.Checkbutton(
            bar, text="Hide those already in %s" % language.NAMES[self._dest_lang], variable=self.only_to_translate,
            command=self.update_list)

        # the lines as tall as the font (ttk's 20 pixels cut the letters when Windows enlarges the text)
        letters = tkfont.nametofont("TkDefaultFont", root=top)
        line = max(20, letters.metrics("linespace") + 6)
        ttk.Style(app.root).configure("Games.Treeview", rowheight=line)
        width, store, state = (letters.measure("n") * n for n in (WIDTH, STORE_WIDTH, STATE_WIDTH))
        state = max([state] + [letters.measure(ui.translate(text % language.NAMES[self._dest_lang])) + 16
                               for text in LANGUAGES.values()])
        items_frame = ttk.Frame(frame)
        items_frame.grid(row=1, column=0, sticky="nsew")
        items_frame.columnconfigure(0, weight=1)
        items_frame.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(items_frame, columns=("name", "store", "state"), show="", selectmode="extended",
                                 height=LINES, style="Games.Treeview")
        self.tree.column("name", width=width, stretch=True)
        self.tree.column("store", width=store, stretch=False)
        self.tree.column("state", width=state, stretch=False)
        scrollbar = ttk.Scrollbar(items_frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        # over the list, which is empty then: "Looking for the games", no games, nothing found
        self.message = ttk.Label(frame, anchor="center", justify="center", wraplength=width + store + state - 20)

        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.btn_cancel = ttk.Button(buttons, text="Cancel", command=self.close)
        self.btn_cancel.pack(side="right")
        self.btn_choose = ttk.Button(buttons, text="Choose", command=self.confirm)
        self.btn_choose.pack(side="right", padx=6)
        ttk.Label(buttons, text="Ctrl+click: more than one game. Ctrl+A: all.", style="Status.TLabel").pack(side="left")

        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_button())
        self.tree.bind("<Double-1>", self._double_click)
        self.tree.bind("<Return>", self.confirm)
        for hotkey in ("<Control-a>", "<Control-A>"):
            self.tree.bind(hotkey, self._select_all)
        self.search_entry.bind("<Return>", self.confirm)
        self.search_entry.bind("<Down>", self._go_to_list)
        self.btn_choose.bind("<Return>", self.confirm)
        self.btn_cancel.bind("<Return>", lambda _e: self.close() or "break")
        for hotkey in ("<Control-f>", "<Control-F>"):
            top.bind(hotkey, self._go_to_search)
        top.bind("<Escape>", self._esc)
        top.protocol("WM_DELETE_WINDOW", self.close)

        threading.Thread(target=self._look, daemon=True).start()
        self._show("Looking for the installed games…")
        top.update_idletasks()
        root = app.root
        x = root.winfo_rootx() + max(0, (root.winfo_width() - top.winfo_reqwidth()) // 2)
        y = root.winfo_rooty() + max(0, (root.winfo_height() - top.winfo_reqheight()) // 3)
        top.geometry("+%d+%d" % (max(0, x), max(0, y)))
        top.minsize(top.winfo_reqwidth() * 2 // 3, top.winfo_reqheight() * 2 // 3)
        top.deiconify()
        theme._title_bar(top, app.colors.get("name") == "dark")
        try:
            top.grab_set()
        except tk.TclError:
            pass
        self.search_entry.focus_set()
        self._wait()

    # --- reading of the list ------------------------------------------------------------------------------

    def _look(self):
        """(in the background)"""
        try:
            self._read.append(with_languages(stores.installed_games(), self._dest_lang))
        except Exception as e:  # noqa: BLE001 - said by the window (_wait), as for the errors in its commands
            self._read.append(e)
            return
        try:
            self._read.append(checks.translated_games())
        except Exception:  # noqa: BLE001 - the list is of use without the states too
            self._read.append([])

    def _wait(self):
        self._waiting = None
        if not self._read:
            self._waiting = self.top.after(50, self._wait)
            return
        self.games = self._read[0]
        if isinstance(self.games, Exception):
            self.close()
            raise self.games
        self.update_list()
        self._wait_states()

    def _wait_states(self):
        self._waiting_states = None
        if len(self._read) < 2:
            self._waiting_states = self.top.after(100, self._wait_states)
        elif self._read[1]:
            chosen = {self.shown[int(i)]["folder"] for i in self.tree.selection()} if self.shown else ()
            self.games = with_states(self.games, self._read[1], self._dest_lang)
            self.update_list()
            again = [str(i) for i, g in enumerate(self.shown) if g["folder"] in chosen]
            if again:  # what was selected stays selected
                self._select(int(again[0]))
                self.tree.selection_set(again)
            elif chosen:  # hidden now: not another game in its place
                self.tree.selection_set(())

    # --- list ---------------------------------------------------------------------------------------------

    def _show(self, message=None):
        """The list, or a message in its place."""
        if message is None:
            self.message.grid_remove()
        else:
            self.message.configure(text=message)
            self.message.grid(row=1, column=0, sticky="nsew")
        self._update_button()

    def update_list(self):
        if self._waiting is not None:  # still looking for the games: what was typed counts at the end
            return
        games = self.games or []
        if len(to_translate(games)) == len(games):
            self.check_to_translate.pack_forget()
        elif not self.check_to_translate.winfo_manager():
            self.check_to_translate.pack(side="right", padx=(12, 0), before=self.search_entry)
        if self.only_to_translate.get():
            games = to_translate(games)
        self.shown = search(games, self.search.get())
        self.tree.delete(*self.tree.get_children())
        for i, g in enumerate(self.shown):
            self.tree.insert("", "end", iid=str(i), values=(g["name"], g["store"], state_label(g)))
        if self.shown:
            self._select(self._current() if not self.search.get().strip() else 0)
            self._show()
        else:
            self._show("No game with this name." if games else NO_GAMES if not self.games else
                       "All these games are already in %s." % language.NAMES[self._dest_lang])

    def _current(self):
        """The line of the game already in the main window's field (otherwise the first one)."""
        now = os.path.normcase(self.app.folder.get())
        return next((i for i, g in enumerate(self.shown) if os.path.normcase(g["folder"]) == now), 0)

    def _select(self, position):
        iid = str(position)
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self.tree.see(iid)

    def _update_button(self):
        selected = len(self.tree.selection()) if self.shown else 0
        self.btn_choose.state(["!disabled"] if selected else ["disabled"])
        self.btn_choose.configure(text="Translate %d games" % selected if selected > 1 else "Choose")

    def _select_all(self, _event=None):
        self.tree.selection_set(self.tree.get_children())
        return "break"

    def _go_to_list(self, _event=None):
        if self.shown:
            self.tree.focus_set()
        return "break"

    def _go_to_search(self, _event=None):
        self.search_entry.focus_set()
        self.search_entry.select_range(0, "end")
        return "break"

    # --- choice -------------------------------------------------------------------------------------------

    def _double_click(self, event):
        if self.tree.identify_row(event.y):  # (not on the empty space under the last line)
            self.confirm()
        return "break"

    def confirm(self, _event=None):
        """The selected game's folder goes in the main window's field, and the window closes."""
        choice = self.tree.selection()
        if self.shown and len(choice) > 1:
            games = [self.shown[int(i)] for i in sorted(choice, key=int)]
            self.close()
            self.choose_more(games)
        elif self.shown and choice:
            folder = self.shown[int(choice[0])]["folder"]
            self.close()
            self.choose(folder)
        return "break"

    def _esc(self, _event=None):
        if self.search.get():
            self.search.set("")
            self.search_entry.focus_set()
        else:
            self.close()
        return "break"

    def close(self):
        if self.is_closed:
            return
        self.is_closed = True
        for waiting in (self._waiting, self._waiting_states):
            if waiting is not None:
                self.top.after_cancel(waiting)
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        self.top.destroy()
