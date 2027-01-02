"""The "Glossary" window: how the user wants some terms of a game translated ("Slime" -> "Melma"), or left as they are,
and whether the main character and the others are women or men (main_character.py, speakers.py), in the languages where
the words change.

A list of terms, with the fields to add, change or remove one. Nothing is filled in by the program: the "To check" tab
only shows the terms that the translations call in different ways (terms.py), with the words used, and the user chooses.
The terms go next to the game's translations (see glossary.py); after saving, the translations that do not respect them
can be redone at once, or they are at the next "Analyze and translate".
"""
import os
import threading
import tkinter as tk
from tkinter import ttk

from . import glossary, language, main_character, shared_file, speakers, terms, theme, ui_language as ui

EXPLANATION = ("Write here how you want some terms of the game translated: names of characters and places, items, "
               "skills. A text that is only the term always gets this translation; inside the sentences the local "
               "translator and the AI services follow it, Google, DeepL and MyMemory don't. A term with a capital "
               "letter is looked for only with the capital letter.")
AFTERWARDS = ("The translations already done that don't respect it are redone when you save, if you want, or at the "
              "next \"Analyze and translate\" (those you fixed by hand are not touched).")
TO_CHECK = "To check"
SEARCHING = "Looking for the terms translated in different ways…"
NOTHING_FOUND = "No term of this game is translated in different ways."
CHOOSE_ONE = "Choose a term to see how it was translated: then press the right word, or write another one below."
# the choice of the main character: {what is shown: what is saved}
CHARACTERS = {"Not specified": None, "A woman": main_character.WOMAN, "A man": main_character.MAN}
CHARACTER_NOTE = "For the sentences said to them, with the local translator and the AI services."
# the others, in the games that write who speaks: {what is saved: what is shown}
WHO = {main_character.WOMAN: "A woman", main_character.MAN: "A man", speakers.MAIN: "The main character",
       None: "Not specified"}
WHO_NOTE = ("Choose one or more characters and say who they are: the sentences they say will use the right words, with "
            "the local translator and the AI services. The first ones speak the most.")
MAX_WORDS = 5  # buttons with the words used for a term
EXAMPLE = 160  # characters of a sentence shown as an example


class Window:
    """app: gui.App. profile: the game's profile (already translated once)."""

    def __init__(self, app, profile, test=False, profile_path=None):
        self.app, self.c, self.profile_path = app, app.colors, profile_path
        self.file = glossary.path(profile, test)
        self.base = glossary.read(self.file)  # ValueError or OSError: the main window explains it
        self.terms = dict(self.base)
        self.profile, self.test = profile, test
        self.character_before = main_character.chosen(profile, test)
        self.who_file = speakers.path(profile, test)
        self.who_before, self.lines_of = speakers.read(self.who_file)
        self.who = dict(self.who_before)
        self.recognized = speakers.recognized(self.who_file)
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
        self.explanation = ttk.Label(frame, text=EXPLANATION, wraplength=640, justify="left")
        self.explanation.grid(row=0, column=0, sticky="w")

        self.tabs = ttk.Notebook(frame)
        self.tabs.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        items = ttk.Frame(self.tabs)
        self.tabs.add(items, text=ui.translate("Your terms"))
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
        self._build_checks()
        self._build_people()

        editor = self.editor = ttk.Frame(frame)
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
        actions = self.actions = ttk.Frame(frame)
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

        self._build_character(frame)

        buttons = ttk.Frame(frame)
        buttons.grid(row=7, column=0, sticky="ew", pady=(10, 0))
        self.btn_save = ttk.Button(buttons, text="Save", command=self.save)
        self.btn_save.pack(side="left")
        ttk.Button(buttons, text="Close", command=self.close).pack(side="right")
        for hotkey in ("<Control-s>", "<Control-S>"):
            top.bind(hotkey, lambda _e: self.save() or "break")
        top.protocol("WM_DELETE_WINDOW", self.close)
        self.tabs.bind("<<NotebookTabChanged>>", lambda _e: self._tab_changed())
        self._show()
        self._show_people()
        top.update_idletasks()
        root = app.root
        x = root.winfo_rootx() + max(0, (root.winfo_width() - top.winfo_reqwidth()) // 2)
        y = root.winfo_rooty() + max(0, (root.winfo_height() - top.winfo_reqheight()) // 4)
        top.geometry("+%d+%d" % (max(0, x), max(0, y)))
        top.deiconify()
        theme._title_bar(top, self.c.get("name") == "dark")
        self._resume()
        self.term_entry.focus_set()
        self._search(profile, test)

    # --- main character --------------------------------------------------------------------------------------------

    def _build_character(self, frame):
        """"The main character is": a woman, a man or not specified."""
        self.names = {ui.translate(k): v for k, v in CHARACTERS.items()}
        self.character = tk.StringVar(value=next(k for k, v in self.names.items() if v == self.character_before))
        if not main_character.has_effect(self.profile.get("target_language")):
            return
        row = ttk.Frame(frame)
        row.grid(row=6, column=0, sticky="w", pady=(10, 0))
        ttk.Label(row, text="The main character is:").pack(side="left")
        self.character_menu = ttk.Combobox(row, textvariable=self.character, values=list(self.names), width=16,
                                           state="readonly")
        self.character_menu.pack(side="left", padx=(6, 8))
        self.character_menu.bind("<Escape>", lambda _e: self.close())
        ttk.Label(row, text=CHARACTER_NOTE, style="Status.TLabel").pack(side="left")

    def _character_changed(self):
        return self.names[self.character.get()] != self.character_before or self.who != self.who_before

    # --- the other characters (speakers.py) ---------------------------------------------------------------------------

    def _build_people(self):
        """The "Characters" tab: who speaks in the game, how many sentences they say, who they are. It is there only if
        the game writes who speaks."""
        tab = self.people_tab = ttk.Frame(self.tabs)
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)
        ttk.Label(tab, text=WHO_NOTE, wraplength=620, justify="left").grid(row=0, column=0, columnspan=2, sticky="w",
                                                                           pady=(0, 6))
        self.people = ttk.Treeview(tab, columns=("name", "lines", "who"), show="headings", selectmode="extended",
                                   height=8)
        for column, title, width in (("name", "Character", 300), ("lines", "Sentences", 90),
                                     ("who", "Who they are", 230)):
            self.people.heading(column, text=title, anchor="w")
            self.people.column(column, width=width, minwidth=50, anchor="w", stretch=column != "lines")
        scrollbar = ttk.Scrollbar(tab, command=self.people.yview)
        self.people.configure(yscrollcommand=scrollbar.set)
        self.people.grid(row=1, column=0, sticky="nsew")
        scrollbar.grid(row=1, column=1, sticky="ns")
        self.people.bind("<Escape>", lambda _e: self.close())
        self.people.bind("<<TreeviewSelect>>", lambda _e: self._people_chosen())
        row = ttk.Frame(tab)
        row.grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.who_buttons = {}
        for kind, label in WHO.items():
            self.who_buttons[kind] = ttk.Button(row, text=label, command=lambda k=kind: self._set_who(k))
            self.who_buttons[kind].pack(side="left", padx=(0, 6))
        self._people_chosen()

    def _show_people(self):
        """The characters, who speaks most first, with the user's choice or what the game's texts say of them; those
        chosen before are there also if they no longer speak."""
        if not main_character.has_effect(self.profile.get("target_language")):
            return
        found = speakers.names(self.lines_of)
        spoken = {name for name, _ in found}
        found += [(name, 0) for name in sorted(self.who) if name not in spoken]
        self._people = {str(i): name for i, (name, _) in enumerate(found)}
        chosen = self.people.selection()
        self.people.delete(*self.people.get_children())
        for i, (name, count) in enumerate(found):
            who = self.who.get(name) or self.recognized.get(name)
            self.people.insert("", "end", iid=str(i), values=(
                name, count, "" if who in (None, speakers.UNKNOWN) else ui.translate(WHO[who])))
        self.people.selection_set([iid for iid in chosen if iid in self._people])
        if found and len(self.tabs.tabs()) < 3:
            self.tabs.add(self.people_tab, text=ui.translate("Characters"))

    def _people_chosen(self):
        state = ["!disabled"] if self.people.selection() else ["disabled"]
        for button in self.who_buttons.values():
            button.state(state)

    def _set_who(self, kind):
        """A button: who the chosen characters are."""
        for iid in self.people.selection():
            name = self._people[iid]
            if kind or name in self.recognized:
                self.who[name] = kind or speakers.UNKNOWN
            else:
                self.who.pop(name, None)
        self._show_people()

    def _tab_changed(self):
        """What is about the terms is not shown with the characters."""
        people = self.tabs.select() == str(self.people_tab)
        for part in (self.explanation, self.editor, self.actions):
            part.grid_remove() if people else part.grid()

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

    # --- terms translated in different ways (terms.py) ---------------------------------------------------------------

    def _build_checks(self):
        """The "To check" tab: the terms, and for the chosen one the words used, with a sentence for each."""
        tab = ttk.Frame(self.tabs)
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        self.tabs.add(tab, text=ui.translate(TO_CHECK))
        self.checks = ttk.Treeview(tab, columns=("term", "used", "texts"), show="headings", selectmode="browse",
                                   height=6)
        for column, title, width in (("term", "Original", 170), ("used", "Translated as", 390), ("texts", "Texts", 60)):
            self.checks.heading(column, text=title, anchor="w")
            self.checks.column(column, width=width, minwidth=50, anchor="w", stretch=column == "used")
        scrollbar = ttk.Scrollbar(tab, command=self.checks.yview)
        self.checks.configure(yscrollcommand=scrollbar.set)
        self.checks.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.checks.bind("<<TreeviewSelect>>", lambda _e: self._check())
        self.checks.bind("<Return>", lambda _e: self.translation_entry.focus_set())
        self.checks.bind("<Escape>", lambda _e: self.close())
        self.words = ttk.Frame(tab)
        self.words.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.examples = tk.Text(tab, height=5, width=20, wrap="word", state="disabled", takefocus=0)
        theme.color_text(self.examples, self.c)
        self.examples.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.found, self._checked, self._waiting = None, {}, None  # found: [terms.Term], None while looking for them
        self._explain(SEARCHING)

    def _search(self, profile, test):
        """Looks for the terms in the background: a second for a game with twenty thousand texts."""
        from .project import memory_path
        self._read = []

        def work():
            try:
                self.translations = shared_file.read_json(memory_path(profile, test))
                source = profile.get("source_language") or language.AUTO
                if source == language.AUTO:
                    source = language.detect(list(self.translations)[:5000])[0]
                self._read.append(terms.find(self.translations, source, profile["target_language"]))
            except Exception:  # noqa: BLE001 - (no translations yet, or a damaged file: "Fix translations" says so)
                self._read.append([])

        def people():
            from . import project
            try:
                p = project.Project(self.profile_path, lambda *_: None, test=test)
                if p.says_who():
                    p.read_speakers()
                self._read_who.append(speakers.read(self.who_file)[1])
            except BaseException:  # noqa: BLE001 - (a game that is no longer there or cannot be read; a stop)
                self._read_who.append({})
        threading.Thread(target=work, daemon=True).start()
        self._read_who = []
        # a game translated before 0.10.0, or never: who speaks is read now from its files
        if self.profile_path and not self.lines_of and main_character.has_effect(profile.get("target_language")):
            threading.Thread(target=people, daemon=True).start()
        else:
            self._read_who.append(None)
        self._waiting = self.top.after(100, self._wait)

    def _wait(self):
        self._waiting = None
        if self.found is None and self._read:
            self.found = self._read[0]
            self._show_checks()
        if self._read_who and self._read_who[0]:
            self.lines_of = self._read_who[0]
            self._read_who[0] = None
            self.recognized = speakers.recognized(self.who_file)
            self._show_people()
        if self.found is None or not self._read_who:
            self._waiting = self.top.after(100, self._wait)

    def _show_checks(self, position=0):
        """The terms still without a choice; position: the row to select (the next one, after a choice)."""
        if self.found is None:
            return
        chosen = {t.casefold() for t in self.terms}
        self._checked = {str(i): t for i, t in enumerate(t for t in self.found if t.name.casefold() not in chosen)}
        self.checks.delete(*self.checks.get_children())
        for iid, t in self._checked.items():
            self.checks.insert("", "end", iid=iid, values=(
                t.name, ", ".join("%s (%d)" % (w, len(texts)) for w, texts in t.used), len(t.texts)))
        self.tabs.tab(1, text=ui.translate(TO_CHECK) + (" (%d)" % len(self._checked) if self._checked else ""))
        self._explain(CHOOSE_ONE if self._checked else NOTHING_FOUND if not self.found else "")
        if position and self._checked:
            iid = str(min(position, len(self._checked)) - 1)
            self.checks.selection_set(iid)
            self.checks.focus(iid)
            self.checks.see(iid)

    def _explain(self, message):
        """A message in place of the words and of the examples."""
        for w in self.words.winfo_children():
            w.destroy()
        self._write_examples(ui.translate(message))

    def _write_examples(self, text):
        self.examples.configure(state="normal")
        self.examples.delete("1.0", "end")
        self.examples.insert("1.0", text)
        self.examples.configure(state="disabled")

    def _check(self):
        """The chosen term: a button for each word used, that goes into the field below, and a sentence with it."""
        term = self._checked.get(next(iter(self.checks.selection()), None))
        if term is None:
            return
        self._explain("")
        self.term.set(term.name)
        self.translation.set("")
        self.note.set("")
        for word, _texts in term.used[:MAX_WORDS]:
            ttk.Button(self.words, text=ui.VERBATIM + word, command=lambda w=word: self._use(w)).pack(
                side="left", padx=(0, 6))
        lines = []
        for _word, texts in term.used[:MAX_WORDS]:  # the shortest sentence with something more than the term
            text = min(texts, key=lambda t: (len(t) < len(term.name) + 4, len(t)))
            lines.append(" \u2192 ".join(" ".join(x.split())[:EXAMPLE] for x in (text, self.translations[text])))
        self._write_examples("\n".join(lines))

    def _use(self, word):
        """A word used for the term: in the field, where it can still be corrected (singular, capital letter)."""
        self.translation.set(word)
        self.translation_entry.focus_set()
        self.translation_entry.icursor("end")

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
        checking = next((int(iid) + 1 for iid, t in self._checked.items() if t.name.casefold() == term.casefold()), 0)
        self.terms[term] = translated
        self._show(term)
        self.term.set("")
        self.translation.set("")
        self.note.set("")
        self.term_entry.focus_set()
        self._show_checks(checking if self.tabs.index("current") == 1 else 0)  # (then the next one to check)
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
        self._show_checks()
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
        if self._waiting is not None:
            self.top.after_cancel(self._waiting)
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
        changed = self.terms != self.base or self._character_changed()
        if changed:
            try:
                if self.terms != self.base:
                    glossary.save(self.file, self.terms, self.base)
                    self.base = dict(self.terms)
                main_character.choose(self.profile, self.names[self.character.get()], self.test)
                if self.who != self.who_before:
                    speakers.save(self.who_file, who=self.who)
            except (OSError, RuntimeError, ValueError) as e:
                try:
                    theme.warn(self.top, self.c, "Glossary not saved", "I wasn't able to save the glossary: %s" % e)
                finally:
                    self._resume()
                return False
        self._close_window()
        if changed:
            self.app._glossary_saved(len(self.terms), self.profile_path)
        return True

    def close(self):
        if self.terms != self.base or self._typed() or self._character_changed():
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
    from . import auto as automatic, interruption
    interruption.reset()  # (a stop of the work done before: the window reads the game)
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
        return Window(app, profile, test=app._backend() == "fake", profile_path=path)
    except (OSError, ValueError, RuntimeError) as e:
        theme.error(app.root, app.colors, "Glossary", "The glossary of this game can't be read (%s): the file is %s."
                    % (type(e).__name__, glossary.path(profile, app._backend() == "fake")))
        return None
