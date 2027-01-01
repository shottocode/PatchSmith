"""Correcting the translations in an Excel file (spreadsheet.py and the "Excel..." button of "Fix translations").

Usage: python -I test/test_spreadsheet.py <empty_temp_folder>
- the file: every kind of text comes back as it was (codes, line breaks, "=", characters that XML can't have); texts too
  long for a cell; the names of the columns in every language of the interface;
- files saved by other programs: shared strings, words in bold, rows sorted or deleted, columns added, numbers;
- damaged files, other files and files without the columns: refused with the reason;
- the window: the lines of the list go in the file, those corrected come back as changes to save, the ones with a
  warning first; then they are saved in the game's translations.
PatchSmith's window opens for a few seconds.
"""
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ["PATCHSMITH_UPDATES"] = "0"  # no network: the window does not ask for a newer version

import tkinter as tk  # noqa: E402

from patchsmith import (auto as automatic, corrections, gui, gui_corrections, project, spreadsheet, steam,  # noqa: E402
                        theme, ui_language as ui)

OUTCOMES = []
WINDOWS = []  # (title, text) of the dialogs
ANSWERS = []
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


def _choose(_g, _c, title_text, text, _buttons, _kind="info"):
    WINDOWS.append((title_text, text))
    return ANSWERS.pop(0) if ANSWERS else None


def items_of(texts, path="fake.json", protected=()):
    entries = []
    for original, translated in texts.items():
        x = corrections.Entry(original)
        x.memory = translated
        entries.append(x)
    return corrections.Items(path, {"name": "Harbor", "target_language": "it"}, entries, False, "en", protected, True)


def saved(x):
    return x.translation


def workbook(path, sheet, strings=None, **parts):
    """An .xlsx file as another program writes it."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0"?><x:worksheet xmlns:x="%s"><x:sheetData>%s'
                                               "</x:sheetData></x:worksheet>" % (MAIN, sheet))
        if strings is not None:
            z.writestr("xl/sharedStrings.xml", '<sst xmlns="%s">%s</sst>' % (MAIN, strings))
        for name, content in parts.items():
            z.writestr(name, content)


def refused(path):
    try:
        return "read: %s" % spreadsheet.read(path)
    except spreadsheet.SheetError as e:
        return str(e)


def test_file(base):
    texts = {"Start": "Inizia", "=1+1": "=SOMMA(A1)", "Two\nlines": "Due\nrighe", "Win\r\ndows": "Fine\r\nriga",
             " casts": " lancia ", "<b>A & B</b> {0}": "<b>A e B</b> {0}", "Bell \x07 _x0041_": "Campana \x07 _x0041_",
             "\u65e5\u672c\u8a9e \U0001f600": "Giapponese \U0001f600", "12": "12", "Nothing yet": None}
    items, path = items_of(texts), os.path.join(base, "a.xlsx")
    items.entries[0].problems["suspicious"] = "the text looks strange"
    done = spreadsheet.export(items.entries, saved, path)
    rows = dict(spreadsheet.read(path))
    check("every kind of text comes back as it was (%s)" % (done,), done == (len(texts), 0)
          and rows == {k: v or "" for k, v in texts.items()})
    check("a file that was not changed changes nothing", spreadsheet.changes(
        items, spreadsheet.read(path), saved) == ({}, 0))
    with zipfile.ZipFile(path) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        check("the problem of the line is in the third column, the first row stays in view, no formulas",
              "the text looks strange" in sheet and 'state="frozen"' in sheet and "<f>" not in sheet
              and z.testzip() is None and {"[Content_Types].xml", "_rels/.rels", "xl/styles.xml"} <= set(z.namelist()))
    long_ = items_of({"a" * 32767: "b", "c" * 32768: "d", "e": "\U0001f600" * 16384})
    check("a text that a cell of Excel can't hold is left out",
          spreadsheet.export(long_.entries, saved, path) == (1, 2))

    for code in ui.languages():
        ui.set_(code)
        spreadsheet.export(items.entries, saved, os.path.join(base, code + ".xlsx"))
    ui.set_("en")
    found = {c: dict(spreadsheet.read(os.path.join(base, c + ".xlsx"))) == rows for c in ui.languages()}
    check("a file made with another language of the interface is read too (%s)" % " ".join(sorted(found)),
          all(found.values()) and len(found) >= 7)


def test_other_programs(base):
    path = os.path.join(base, "b.xlsx")
    items = items_of({"Start": "Inizia", "Quit": "Esci", "Level 5": "Livello 5", "Wide\r\ntext": "Testo\r\nlargo",
                      "Twice ": "Due", "Twice": "Doppio", "Odd \x07": "Strano \x07"})
    strings = ("<si><t>Notes</t></si><si><t> original </t></si><si><t>Traduzione</t></si><si><t>Quit</t></si>"
               "<si><r><rPr><b/></rPr><t>Ab</t></r><r><t xml:space=\"preserve\">bandona</t></r>"
               "<rPh><t>no</t></rPh></si>"
               "<si><t>Level 5</t></si><si><t>Wide\ntext</t></si><si><t>Testo\nampio</t></si><si><t>Not mine</t></si>"
               "<si><t>Start</t></si><si><t>Odd _x0007_</t></si>")

    def row(n, *cells):
        return '<x:row r="%d">%s</x:row>' % (n, "".join(
            '<x:c r="%s%d" t="s"><x:v>%d</x:v></x:c>' % (c, n, v) if kind == "s" else
            '<x:c r="%s%d"><x:v>%s</x:v></x:c>' % (c, n, v) for c, kind, v in cells))

    sheet = (row(1, ("A", "s", 0), ("B", "s", 1), ("AA", "s", 2)) + row(2, ("B", "s", 3), ("AA", "s", 4))
             + row(3, ("A", "s", 0), ("B", "s", 5), ("AA", "n", 7)) + row(4, ("B", "s", 6), ("AA", "s", 7))
             + row(5, ("B", "s", 8), ("AA", "s", 4)) + row(6, ("B", "s", 9)) + row(7, ("A", "s", 0))
             + row(8, ("B", "s", 10), ("AA", "s", 10)))
    workbook(path, sheet, strings)
    new, unknown = spreadsheet.changes(items, spreadsheet.read(path), saved)
    check("saved by another program: shared texts, bold words, other columns, rows sorted or missing (%s)" % new,
          new == {"Quit": "Abbandona", "Level 5": "7", "Wide\r\ntext": "Testo\r\nampio", "Odd \x07": "Odd \x07"}
          and unknown == 1)
    items.entries[0].memory = "{0} punti"
    check("an empty translation is not a change; a text that could be two of the game is not guessed",
          spreadsheet.changes(items, [("Start", " "), ("Twice  ", "Tre")], saved) == ({}, 1))


def test_refused(base):
    path = os.path.join(base, "c.xlsx")
    good = '<x:row r="1"><x:c r="A1" t="inlineStr"><x:is><x:t>Name</x:t></x:is></x:c></x:row>'
    workbook(path, good)
    check("without the two columns: the reason says which ones", "Original" in refused(path)
          and "first row" in refused(path))
    for name, make in (
            ("text", lambda: open(path, "wb").write(b"Original;Translation")),
            ("empty", lambda: open(path, "wb").close()),
            ("another zip", lambda: workbook_without(path)), ("XML cut", lambda: workbook(path, "<x:row>")),
            ("shared text missing", lambda: workbook(
                path, '<x:row r="1"><x:c r="A1" t="s"><x:v>9</x:v></x:c></x:row>')),
            ("entities", lambda: entities(path))):
        make()
        check("damaged or another file (%s): refused" % name, refused(path) == spreadsheet.NOT_A_SHEET)
    items = items_of({"Text number %d" % n: "Testo numero %d" % n for n in range(300)})
    spreadsheet.export(items.entries, saved, path)
    with open(path, "rb") as f:
        whole = f.read()
    odd = set()
    for at in range(0, len(whole), max(1, len(whole) // 150)):  # an incomplete download, a failed copy
        for data in (whole[:at], whole[:at] + bytes([whole[at] ^ 0x5A]) + whole[at + 1:],
                     whole[:at] + bytes(200) + whole[at + 200:]):
            with open(path, "wb") as f:
                f.write(data)
            try:
                spreadsheet.read(path)
            except spreadsheet.SheetError:
                pass
            except Exception as e:  # noqa: BLE001 - what the window would show as an unexpected error
                odd.add(type(e).__name__)
    check("a file damaged at any point is refused, or read if the damage is elsewhere (%s)" % sorted(odd), not odd)
    workbook(path, '<x:row r="1"><x:c r="A1" t="inlineStr"><x:is><x:t>Original</x:t></x:is></x:c><x:c r="B1" '
             't="inlineStr"><x:is><x:t>Translation</x:t></x:is></x:c></x:row><x:row r="2"><x:c r="A2" t="inlineStr">'
             '<x:is><x:t>Start</x:t></x:is></x:c><x:c r="B2" t="inlineStr"><x:is><x:t>_xD83D_ _x0041_</x:t></x:is>'
             '</x:c></x:row>')
    check("half of a character stays written as it was: it could not be saved (%r)" % (spreadsheet.read(path),),
          spreadsheet.read(path) == [("Start", "_xD83D_ A")])


def workbook_without(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", "<document/>")


def entities(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", '<!DOCTYPE a [<!ENTITY b "ha">]><worksheet><sheetData/></worksheet>')


def test_window(base):
    folder = os.path.join(base, "Harbor")
    os.makedirs(folder)
    with open(os.path.join(folder, "texts.json"), "w", encoding="utf-8") as f:
        json.dump({"a": "Start", "b": "You have {0} coins", "c": "Quit"}, f)
    profile = os.path.join(base, "harbor.json")
    with open(profile, "w", encoding="utf-8") as f:
        json.dump({"name": "harbor", "game_folder": folder.replace(os.sep, "/"), "source_language": "en",
                   "target_language": "it", "backend": "fake",
                   "file": [{"path": "texts.json", "include": ["/*"], "exclude": []}]}, f)
    p = project.Project(profile, lambda _m: None)
    p.fix({"Start": "Inizia", "You have {0} coins": "Hai {0} monete", "Quit": "Esci"})
    root = tk.Tk()
    try:
        app = gui.App(root)
        window = gui_corrections.Window(app, corrections.load(profile))
        path = os.path.join(base, "fixes.xlsx")
        gui_corrections.filedialog.asksaveasfilename = lambda **_kw: path
        gui_corrections.filedialog.askopenfilename = lambda **_kw: path
        window.search.set("it")
        window.update_list()
        ANSWERS[:] = ["export", None]
        window.excel()
        rows = dict(spreadsheet.read(path))
        check("Export to Excel: the lines of the list (%s)" % rows, set(rows) == {"Quit"}
              and WINDOWS[-1][0] == "File ready" and path in WINDOWS[-1][1])
        ANSWERS[:] = ["import"]
        window.excel()
        check("Import from Excel: nothing was corrected, said", WINDOWS[-1][0] == "No corrections"
              and not window.changes)
        fixed = corrections.load(profile).entries
        new = {"Start": "Comincia", "You have {0} coins": "Hai delle monete", "Quit": "Esci"}
        spreadsheet.export(fixed, lambda x: new.get(x.text, ""), path)
        ANSWERS[:] = ["import"]
        window.excel()
        lines = [window.tree.item(i, "values") for i in window.tree.get_children()]
        check("Import from Excel: the two corrected lines are in the list, first the one with a warning (%s)" % (
            [v[:2] for v in lines],), window.changes == {k: new[k] for k in ("Start", "You have {0} coins")}
            and [v[0] for v in lines] == ["You have {0} coins", "Start"] and "missing {0}" in lines[0][-1]
            and WINDOWS[-1][0] == "Corrections imported" and "the first ones: 1" in WINDOWS[-1][1])
        with open(path, "wb") as f:
            f.write(b"not a sheet")
        ANSWERS[:] = ["import"]
        window.excel()
        check("a damaged file: said, the changes are still there", WINDOWS[-1] == ("File not used",
              spreadsheet.NOT_A_SHEET) and len(window.changes) == 2)
        done = []
        app._after_fixes = lambda how_many, *_: done.append(how_many)
        ANSWERS[:] = ["save"]
        window.save()
        memory = {x.text: x.translation for x in corrections.load(profile).entries}
        check("saved: the corrections are in the game's translations", done == [2] and memory == new)
    finally:
        root.destroy()


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base, exist_ok=True)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    steam.steam_folder = lambda: None
    theme.choose = _choose
    theme.warn = theme.inform = theme.error = lambda _g, _c, title_text, text: WINDOWS.append((title_text, text))
    gui.SETTINGS = None
    gui.App._initial_check = lambda self: None
    test_file(base)
    test_other_programs(base)
    test_refused(base)
    test_window(base)
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1]))
