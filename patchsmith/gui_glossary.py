"""The "Glossary" window: how the user wants some terms of a game translated ("Slime" -> "Melma"), or left as they are.

A list of terms, with the fields to add, change or remove one. Nothing is filled in by the program. The terms go next to
the game's translations (see glossary.py) and are used from the next "Analyze and translate".
"""
import os
import tkinter as tk
from tkinter import ttk

from . import glossary, theme, ui_language as ui

EXPLANATION = ("Write here how you want some terms of the game translated: names of characters and places, items, "
               "skills. A text that is only the term always gets this translation; inside the sentences the local "
               "translator and the AI services follow it, Google, DeepL and MyMemory don't. A term with a capital "
               "letter is looked for only with the capital letter.")
AFTERWARDS = ("The translations already done that don't respect it are redone at the next \"Analyze and translate\" "
              "(those you fixed by hand are not touched).")


class Window:
    """app: gui.App. profile: the game's profile (already translated once)."""

    def __init__(self, app, profile, test=False):
        self.app, self.c = app, app.colors
        self.file = glossary.path(profile, test)
        self.base = glossary.read(self.file)  # ValueError or OSError: the main window explains it
        self.terms = dict(self.base)
        self.is_closed = False
        top = self.top = tk.Toplevel(app.root, bg=self.c["background"])
        top.withdraw()
        top.title("Glossary - %s" % profile.get("name", ""))
        top.transient(app.root)
        top.minsize(620, 440)
        frame = ttk.Frame(top, padding=10)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        ttk.Label(frame, text=EXPLANATION, wraplength=640, justify="left").grid(row=0, column=0, sticky="w")

        items = ttk.Frame(frame)
        items.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        items.columnconfigure(0, weight=1)
        items.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(items, columns=("term", "translation"), show="headings", selectmode="extended",
                                 height=10)
        self.tree.heading("term", text="Original", anchor="w")
        self.tree.heading("translation", text="Translation", anchor="w")
        for column in ("term", "translation"):
            self.tree.column(column, width=310, minwidth=80, anchor="w")
        scrollbar = ttk.Scrollbar(items, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._select())
        self.tree.bind("<Delete>", lambda _e: self.remove())
        self.tree.bind("<Escape>", lambda _e: self.close())

        editor = ttk.Frame(frame)
        editor.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        for column in (1, 3):
            editor.columnconfigure(column, weight=1)
        self.term, self.translation = tk.StringVar(), tk.StringVar()
        ttk.Label(editor, text="Original:").grid(row=0, column=0, sticky="w", padx=(0, 4))
        self.term_entry = ttk.Entry(editor, textvariable=self.term, width=26)
        self.term_entry.grid(row=0, column=1, sticky="ew", padx=(0, 10))
        ttk.Label(editor, text="Translation:").grid(row=0, column=2, sticky="w", padx=(0, 4))
        self.translation_entry = ttk.Entry(editor, textvariable=self.translation, width=26)
        self.translation_entry.grid(row=0, column=3, sticky="ew")
        self.term_entry.bind("<Return>", lambda _e: self.translation_entry.focus_set())
        self.translation_entry.bind("<Return>", lambda _e: self.add())
        for entry in (self.term_entry, self.translation_entry):
            entry.bind("<Escape>", lambda _e: self.close())
        actions = ttk.Frame(frame)
        actions.grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.btn_add = ttk.Button(actions, text="Add or change", command=self.add)
        self.btn_add.pack(side="left")
        self.btn_keep = ttk.Button(actions, text="Leave as it is", command=self.leave)
        self.btn_keep.pack(side="left", padx=6)
        self.btn_remove = ttk.Button(actions, text="Remove", command=self.remove)
        self.btn_remove.pack(side="left")
        self.note = ui.TextVar()
        ttk.Label(frame, textvariable=self.note, foreground=theme.ICONS["warning"][1], wraplength=640,
                  justify="left").grid(row=4, column=0, sticky="w", pady=(4, 0))
        ttk.Label(frame, text=AFTERWARDS, style="Status.TLabel", wraplength=640, justify="left").grid(
            row=5, column=0, sticky="w", pady=(4, 0))

        buttons = ttk.Frame(frame)
        buttons.grid(row=6, column=0, sticky="ew", pady=(10, 0))
        self.btn_save = ttk.Button(buttons, text="Save", command=self.save)
        self.btn_save.pack(side="left")
        ttk.Button(buttons, text="Close", command=self.close).pack(side="right")
        for hotkey in ("<Control-s>", "<Control-S>"):
            top.bind(hotkey, lambda _e: self.save() or "break")
        top.protocol("WM_DELETE_WINDOW", self.close)
        self._show()
        top.update_idletasks()
        root = app.root
        x = root.winfo_rootx() + max(0, (root.winfo_width() - top.winfo_reqwidth()) // 2)
        y = root.winfo_rooty() + max(0, (root.winfo_height() - top.winfo_reqheight()) // 4)
        top.geometry("+%d+%d" % (max(0, x), max(0, y)))
        top.deiconify()
        theme._title_bar(top, self.c.get("name") == "dark")
        self._resume()
        self.term_entry.focus_set()

    # --- list -------------------------------------------------------------------------------------------------------

    def _show(self, selected=None):
        """The terms in alphabetical order; selected: the one to show chosen."""
        self.tree.delete(*self.tree.get_children())
        self._lines = {}  # {row: term} (a term can be a text Tk would not take as a name)
        for i, term in enumerate(sorted(self.terms, key=str.casefold)):
            value = self.terms[term]
            iid = str(i)
            self._lines[iid] = term
            self.tree.insert("", "end", iid=iid, values=(
                term, ui.translate("(stays as it is)") if value == term else value))
            if term == selected:
                self.tree.see(iid)

    def _selected(self):
        return [self._lines[iid] for iid in self.tree.selection()]

    def _select(self):
        """The chosen term goes into the fields, to be changed."""
        chosen = self._selected()
        if len(chosen) == 1:
            self.term.set(chosen[0])
            self.translation.set(self.terms[chosen[0]])
            self.note.set("")

    # --- changes (saved with "Save") --------------------------------------------------------------------------------

    def add(self):
        term, translated = glossary.tidy(self.term.get()), glossary.tidy(self.translation.get())
        if not term or not translated:
            self.note.set("Write both the original term and its translation (to leave the term as it is, press \"Leave "
                          "as it is\").")
            (self.translation_entry if term else self.term_entry).focus_set()
            return False
        if max(len(term), len(translated)) > glossary.MAX_TERM:
            self.note.set("A term can have at most %d characters: to change a whole sentence use \"Fix translations\"."
                          % glossary.MAX_TERM)
            return False
        if not any(c.isalpha() for c in term):
            self.note.set("A term must contain at least one letter.")
            return False
        self.terms[term] = translated
        self._show(term)
        self.term.set("")
        self.translation.set("")
        self.note.set("")
        self.term_entry.focus_set()
        return True

    def leave(self):
        """"Leave as it is": the translation is the term itself."""
        self.translation.set(self.term.get())
        return self.add()

    def remove(self):
        chosen = self._selected() or [t for t in (glossary.tidy(self.term.get()),) if t in self.terms]
        if not chosen:
            self.note.set("Choose the terms to remove in the list.")
            return False
        for term in chosen:
            self.terms.pop(term, None)
        self._show()
        self.term.set("")
        self.translation.set("")
        self.note.set("")
        return True

    # --- closing ---------------------------------------------------------------------------------------------------

    def _resume(self):
        """This window is the only active one (again, after a question)."""
        if self.is_closed:
            return
        try:
            self.top.grab_set()
            self.top.lift()
        except tk.TclError:
            pass

    def _close_window(self):
        self.is_closed = True
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        self.top.destroy()

    def _typed(self):
        """A term written in the fields and not added yet."""
        term, translated = glossary.tidy(self.term.get()), glossary.tidy(self.translation.get())
        return bool(term and translated and self.terms.get(term) != translated)

    def save(self):
        if self._typed() and not self.add():
            return False
        changed = self.terms != self.base
        if changed:
            try:
                glossary.save(self.file, self.terms, self.base)
            except (OSError, RuntimeError, ValueError) as e:
                try:
                    theme.warn(self.top, self.c, "Glossary not saved", "I wasn't able to save the glossary: %s" % e)
                finally:
                    self._resume()
                return False
        self._close_window()
        if changed:
            self.app._glossary_saved(len(self.terms))
        return True

    def close(self):
        if self.terms != self.base or self._typed():
            try:
                choice = theme.choose(self.top, self.c, "Save the glossary?", "You changed the glossary: save it?",
                                      [("Save", "save"), ("Don't save", "exit"), ("Cancel", None)], "question")
            finally:
                self._resume()
            if choice == "save":
                return self.save()
            if choice != "exit":
                return False
        self._close_window()
        return True


def open_window(app):
    """The "Glossary…" button: the window for the game of the chosen folder, or the reason why there is none yet."""
    from . import auto as automatic
    folder = app.folder.get().strip().strip('"')
    try:
        path = automatic.find_profile(folder) if folder and os.path.isdir(folder) else None
        profile = automatic._read_profile(path) if path else None
    except Exception:  # noqa: BLE001 - damaged game profile: as if untranslated (Analyze and translate says so)
        profile = None
    if not profile:
        theme.inform(app.root, app.colors, "Glossary", "The glossary is for one game, in one language: use \"Analyze "
                                                       "and translate\" first, then come back here.")
        return None
    try:
        return Window(app, profile, test=app._backend() == "fake")
    except (OSError, ValueError, RuntimeError) as e:
        theme.error(app.root, app.colors, "Glossary", "The glossary of this game can't be read (%s): the file is %s."
                    % (type(e).__name__, glossary.path(profile, app._backend() == "fake")))
        return None
