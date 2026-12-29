"""The "Installed games" window: the list of the games installed by Steam, Epic Games, GOG and the other stores
(stores.installed_games: names and folders from the stores' own files and from the Windows registry, no network), each
with its store, and a search field. Double click, Enter or "Choose" put the game's folder in the main window's field,
as "Browse…" does. If there are none, the window says so.

Keyboard: what you type searches (also the store: "gog"); down arrow (or Enter) from the search goes to the list (or
chooses the selected game); Enter in the list chooses; Ctrl+F goes back to the search; Esc empties the search, then
closes the window. The list is read in the background: a disk that has to wake up does not freeze the window.
"""
import os
import threading
import tkinter as tk
import unicodedata
from tkinter import font as tkfont, ttk

from . import stores, theme

# of the list, in characters (name and store) and lines: the window's size follows the font's (high-DPI screens)
WIDTH, STORE_WIDTH, LINES = 48, 15, 14
NO_GAMES = ("I haven't found any games installed by Steam, Epic Games, GOG or the other stores on this PC. Choose the "
            "game's folder with \"Browse…\" in the main window.")


def _comparable(text):
    """Without capitals and accents ("Pokemon" finds "Pokémon")."""
    letters = unicodedata.normalize("NFKD", text)
    return "".join(c for c in letters if not unicodedata.combining(c)).casefold()


def search(games, text):
    """The games whose name (or store) contains all the words of the text."""
    words = _comparable(text).split()
    return [g for g in games if all(w in _comparable("%s %s" % (g["name"], g["store"])) for w in words)]


class Window:
    """The (modal) window above the main one. app: gui.App; choose: function that receives the chosen folder."""

    def __init__(self, app, choose):
        self.app = app
        self.choose = choose
        self.games = None  # None until the list has been read; then those of stores.installed_games
        self.shown = []
        self.is_closed = False
        self._waiting = None
        self._read = []  # the background reading puts its result here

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

        # the lines as tall as the font (ttk's 20 pixels cut the letters when Windows enlarges the text)
        letters = tkfont.nametofont("TkDefaultFont", root=top)
        line = max(20, letters.metrics("linespace") + 6)
        ttk.Style(app.root).configure("Games.Treeview", rowheight=line)
        width, store = letters.measure("n") * WIDTH, letters.measure("n") * STORE_WIDTH
        items_frame = ttk.Frame(frame)
        items_frame.grid(row=1, column=0, sticky="nsew")
        items_frame.columnconfigure(0, weight=1)
        items_frame.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(items_frame, columns=("name", "store"), show="", selectmode="browse", height=LINES,
                                 style="Games.Treeview")
        self.tree.column("name", width=width, stretch=True)
        self.tree.column("store", width=store, stretch=False)
        scrollbar = ttk.Scrollbar(items_frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        # over the list, which is empty then: "Looking for the games", no games, nothing found
        self.message = ttk.Label(frame, anchor="center", justify="center", wraplength=width + store - 20)

        buttons = ttk.Frame(frame)
        buttons.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.btn_cancel = ttk.Button(buttons, text="Cancel", command=self.close)
        self.btn_cancel.pack(side="right")
        self.btn_choose = ttk.Button(buttons, text="Choose", command=self.confirm)
        self.btn_choose.pack(side="right", padx=6)

        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_button())
        self.tree.bind("<Double-1>", self._double_click)
        self.tree.bind("<Return>", self.confirm)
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
            self._read.append(stores.installed_games())
        except Exception as e:  # noqa: BLE001 - said by the window (_wait), as for the errors in its commands
            self._read.append(e)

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
        self.shown = search(self.games or [], self.search.get())
        self.tree.delete(*self.tree.get_children())
        for i, g in enumerate(self.shown):
            self.tree.insert("", "end", iid=str(i), values=(g["name"], g["store"]))
        if self.shown:
            self._select(self._current() if not self.search.get().strip() else 0)
            self._show()
        else:
            self._show("No game with this name." if self.games else NO_GAMES)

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
        ready = self.shown and self.tree.selection()
        self.btn_choose.state(["!disabled"] if ready else ["disabled"])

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
        if self.shown and choice:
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
        if self._waiting is not None:
            self.top.after_cancel(self._waiting)
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        self.top.destroy()
