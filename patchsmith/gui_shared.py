"""The "Shared translation…" button of the main window: a translation of the game in one small file, to use or to give
to whoever has the same game (shared_translation.py: the file does not have the game's own texts in it).

"Use a shared translation…" reads the file, says what it is (another language is refused, another game needs a second
yes) and starts "Analyze and translate" with it: its translations go in first, the rest is translated as usual, and
without a translator ready the rest stays as it is. "Export translation…" writes the file from the saved translations.
"Fix translations" lists the translations that came from a file and takes them out again ("Remove the shared
translation…").
"""
import os
from tkinter import filedialog

from . import auto as automatic, language, report, shared_translation, theme
from .outcome import Outcome

FILE_TYPES = [("PatchSmith translation", "*" + shared_translation.EXTENSION)]


def _folder(app):
    """The chosen game's folder, or None (said in a dialog)."""
    folder = app.folder.get().strip().strip('"')
    if folder and os.path.isdir(folder):
        return folder
    theme.warn(app.root, app.colors, "Missing folder", "Choose a valid game folder.")
    return None


def choose(app):
    """"Shared translation…": which of the two."""
    if app._busy() or not _folder(app):
        return
    choice = theme.choose(
        app.root, app.colors, "Shared translation",
        "The translation of a game fits in one small file, which works on every PC with the same game. The file "
        "doesn't contain the game's files or its original texts.\n\nYou can use a file someone gave you, or make one "
        "from the translation of this game (your corrections included).",
        [("Use a shared translation…", "use"), ("Export translation…", "export"), ("Cancel", None)], "question")
    if choice == "use":
        use(app)
    elif choice == "export":
        export(app)


def use(app):
    """Chooses the file, asks for confirmation and starts "Analyze and translate" with it."""
    folder = _folder(app)
    if not folder:
        return
    path = filedialog.askopenfilename(parent=app.root, title="Use a shared translation", filetypes=FILE_TYPES)
    if not path:
        return
    path = os.path.normpath(path)
    try:
        header = shared_translation.read_header(path)
        shared_translation.check_language(header, app._target_lang())
        same, name = shared_translation.is_for(header, folder)
    except (OSError, ValueError) as e:
        reason = str(e) if isinstance(e, shared_translation.SharedError) else "I can't read the file (%s)." % e
        theme.warn(app.root, app.colors, "Shared translation not used", reason)
        return
    if not same:
        choice = theme.choose(
            app.root, app.colors, "Another game?",
            'This file says it\'s the translation of "%s", while the chosen folder is "%s". If they are two different '
            "games, almost none of its texts will match.\n\nUse it anyway?" % (header["game"] or "?", name),
            [("Cancel", None), ("Use it anyway", "yes")], "warning")
    else:
        choice = theme.choose(
            app.root, app.colors, "Use this translation?",
            'The file has %d texts of "%s", from %s to %s.\n\nPatchSmith puts them in the game after checking each one '
            "(placeholders, numbers, lines), then translates the texts it doesn't have. They take the place of the "
            "automatic translations already saved, while the ones you corrected by hand stay. You can take them out "
            'again from "Fix translations".\n\nPatchSmith can\'t tell whether they are well written: use only files '
            "from people you trust." % (header["texts"], header["game"] or name, language.label(header["from"]),
                                   language.label(header["to"])),
            [("Use it", "yes"), ("Cancel", None)], "question")
    if choice == "yes":
        app._translate(shared=path)


def export(app):
    """Chooses where to save the file and writes it (in the background, see exported for the end)."""
    folder = _folder(app)
    if not folder:
        return
    profile_path = shared_translation.profile_of(folder)
    if not profile_path:
        theme.inform(app.root, app.colors, "No translation", "There are no translations for this folder yet: use "
                                                             '"Analyze and translate" first.')
        return
    path = filedialog.asksaveasfilename(
        parent=app.root, title="Export translation", filetypes=FILE_TYPES,
        defaultextension=shared_translation.EXTENSION, initialdir=report.desktop_folder(),
        initialfile=shared_translation.file_name(automatic._read_profile(profile_path)))
    if path:
        _export(app, profile_path, os.path.normpath(path))


def _export(app, profile_path, path):
    test = app._backend() == "fake"
    app._retry = lambda: _export(app, profile_path, path)
    app._start("Exporting the translation", lambda _folder: shared_translation.export(profile_path, path, app._log,
                                                                                      test=test), operation="export")


def exported(app, result):
    """The end of the export: what the file has in it."""
    app.state.set("Translation exported: %s" % result["path"])
    lines = ["I've put %d texts in the file:\n%s" % (result["texts"], result["path"]),
             "Whoever has the same game can use it with \"Shared translation…\" in PatchSmith."]
    if result["left_out"]:
        lines.append("Left out because they don't pass the checks: %d." % result["left_out"])
    if result["personal"]:
        lines.append("Left out because they contain your user name, an address or a path: %d." % result["personal"])
    choice = theme.choose(app.root, app.colors, "Translation exported", "\n\n".join(lines),
                          [("OK", None), ("Open the folder", "open")])
    if choice == "open":
        from .gui import show_file
        show_file(result["path"])


def remove(app):
    """"Remove the shared translation…" of "Fix translations" (already confirmed): the translations that came from a
    file go away, then the game is written again."""
    if app._preflight("reapply", lambda: remove(app)) is None:
        return
    test = app._backend() == "fake"

    def _work(folder):
        outcome = {}
        done = shared_translation.remove_from_game(folder, app._log, test=test, outcome=outcome)
        return outcome.get("outcome") or Outcome("OK" if done else "PARTIAL")

    app._retry = lambda: remove(app)
    app._start("Removing the shared translation", _work, operation="reapply")
