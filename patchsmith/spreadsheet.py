"""The translations of a game in an Excel file (.xlsx), to correct them there and bring them back: the "Excel…" button
of "Fix translations" (gui_corrections.py).

An .xlsx file is a zip with XML files inside: the two functions that write and read one need nothing else than Python's
library. What comes back may have been saved by Excel, LibreOffice or Google Sheets, with its rows sorted or some of
them deleted, and with other columns: each row is found again by its original text.
"""
import io
import os
import re
import struct
import zipfile
import zlib
from xml.etree import ElementTree

from . import corrections, ui_language as ui
from .adapter_webjson import write_atomic

EXTENSION = ".xlsx"
MAX_CELL = 32767  # characters in a cell, for Excel
MAX_ROWS = 1048575  # below the row of the names
MAX_FILE, MAX_UNPACKED = 64 << 20, 512 << 20  # bytes of a file to read, and of one of its parts
NOT_A_SHEET = "This file isn't an Excel file (.xlsx), or it's damaged."
NO_COLUMNS = ('I can\'t find the columns "%s" and "%s" in the first row of the file: use a file made with "Export to '
              'Excel", and leave those two names as they are.')

_COLUMNS = (("Original", 60), ("Translation", 60), ("Problem", 40))  # (name, width in characters)
# characters that XML can't have, which Excel writes as _x0007_; and a text that is already like that
_TO_ESCAPE = re.compile("[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]|_(?=x[0-9A-Fa-f]{4}_)")
_ESCAPED = re.compile(r"_x([0-9A-Fa-f]{4})_")
_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_PACKAGE = "http://schemas.openxmlformats.org/package/2006/"
_PART = "application/vnd.openxmlformats-officedocument.spreadsheetml."
SCRIPT_PARTS = {
    "[Content_Types].xml": '<Types xmlns="' + _PACKAGE + 'content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="' + _PART + 'sheet.main+xml"/>'
    '<Override PartName="/xl/styles.xml" ContentType="' + _PART + 'styles+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="' + _PART + 'worksheet+xml"/></Types>',
    "_rels/.rels": '<Relationships xmlns="' + _PACKAGE + 'relationships"><Relationship Id="rId1" Type="' + _LINKS +
    '/officeDocument" Target="xl/workbook.xml"/></Relationships>',
    "xl/workbook.xml": '<workbook xmlns="' + _MAIN + '" xmlns:r="' + _LINKS + '"><sheets>'
    '<sheet name="PatchSmith" sheetId="1" r:id="rId1"/></sheets></workbook>',
    "xl/_rels/workbook.xml.rels": '<Relationships xmlns="' + _PACKAGE + 'relationships"><Relationship Id="rId1" Type="'
    + _LINKS + '/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="' + _LINKS +
    '/styles" Target="styles.xml"/></Relationships>',
    # cells: 0 as they are, 1 the names of the columns, 2 a text to read, 3 the one to correct. All are texts (49): a
    # translation that begins with "=" is not a formula
    "xl/styles.xml": '<styleSheet xmlns="' + _MAIN + '"><fonts count="3">'
    '<font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font>'
    '<font><sz val="11"/><color rgb="FF666666"/><name val="Calibri"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFF0E0D0"/></patternFill></fill></fills>'
    '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="4"><xf/>'
    '<xf fontId="1" fillId="2" applyFont="1" applyFill="1"/>'
    '<xf numFmtId="49" fontId="2" applyNumberFormat="1" applyFont="1" applyAlignment="1">'
    '<alignment vertical="top" wrapText="1"/></xf><xf numFmtId="49" applyNumberFormat="1" applyAlignment="1">'
    '<alignment vertical="top" wrapText="1"/></xf></cellXfs></styleSheet>'}


class SheetError(ValueError):
    """The file can't be used; the message is for the player."""


def _escape(text):
    text = _TO_ESCAPE.sub(lambda m: "_x%04X_" % ord(m.group()), text)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _unescape(text):
    # (half of a character that takes two, D800-DFFF, is no character: it could not be saved)
    return _ESCAPED.sub(lambda m: m.group() if 0xD800 <= int(m.group(1), 16) < 0xE000 else
                        chr(int(m.group(1), 16)), text)


def _cell(column, row, text, style):
    return '<c r="%s%d" s="%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (
        "ABC"[column], row, style, _escape(text))


def export(entries, translation_of, path):
    """Writes the lines (corrections.Entry) in the file. Returns (lines written, lines left out because a cell of Excel
    can't hold them)."""
    rows, left_out = [], 0
    for x in entries:
        values = x.text, translation_of(x), ui.translate(x.reasons())
        # (Excel counts a character outside the first 65536 as two)
        if max(len(_TO_ESCAPE.sub("_x0000_", v)) + sum(c > "\uffff" for c in v) for v in values) > MAX_CELL or \
                len(rows) == MAX_ROWS:
            left_out += 1
            continue
        n = len(rows) + 2
        rows.append('<row r="%d">%s</row>' % (n, "".join(
            _cell(i, n, v, 3 if i == 1 else 2) for i, v in enumerate(values) if v or i == 1)))
    sheet = ('<worksheet xmlns="%s"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
             'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>%s</cols><sheetData><row r="1">%s'
             '</row>%s</sheetData><autoFilter ref="A1:C%d"/></worksheet>') % (
        _MAIN, "".join('<col min="%d" max="%d" width="%d" customWidth="1"/>' % (i + 1, i + 1, width)
                       for i, (_, width) in enumerate(_COLUMNS)),
        "".join(_cell(i, 1, ui.translate(name), 1) for i, (name, _) in enumerate(_COLUMNS)), "".join(rows),
        len(rows) + 1)
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in dict(SCRIPT_PARTS, **{"xl/worksheets/sheet1.xml": sheet}).items():
            z.writestr(name, _HEAD + content)
    write_atomic(path, data.getvalue())
    return len(rows), left_out


# --- reading -----------------------------------------------------------------------------------------------------

def _part(z, name):
    info = z.getinfo(name)
    if info.file_size > MAX_UNPACKED:
        raise SheetError(NOT_A_SHEET)
    data = z.read(info)
    if b"<!DOCTYPE" in data[:4096]:  # (no program writes one here: it could make the file grow without end)
        raise SheetError(NOT_A_SHEET)
    return ElementTree.fromstring(data)


def _name(element):
    return element.tag.rsplit("}", 1)[-1]  # (the "strict" files have other addresses in front of the same names)


def _text(element):
    """The text of a cell or of a shared one: in pieces, if some words are bold; without the pronunciation that Excel
    keeps next to the Japanese words."""
    output = []
    for child in element:
        if _name(child) == "t":
            output.append(child.text or "")
        elif _name(child) == "r":
            output += [t.text or "" for t in child if _name(t) == "t"]
    return _unescape("".join(output))


def _column(reference):
    n = 0
    for c in re.match(r"[A-Z]*", reference or "").group():
        n = n * 26 + ord(c) - 64
    return n - 1


def _rows(sheet, strings):
    """The rows of a sheet: [{column: text}]."""
    for row in sheet.iter():
        if _name(row) != "row":
            continue
        cells, i = {}, -1
        for cell in row:
            if _name(cell) != "c":
                continue
            i = _column(cell.get("r")) if cell.get("r") else i + 1
            value = next((v.text or "" for v in cell if _name(v) == "v"), None)
            kind = cell.get("t", "n")
            if kind == "inlineStr":
                value = "".join(_text(v) for v in cell if _name(v) == "is")
            elif kind == "s" and value is not None:
                value = strings[int(value)]
            elif kind == "str" and value is not None:
                value = _unescape(value)
            elif kind == "e":
                value = None
            if value is not None:
                cells[i] = value
        yield cells


def read(path):
    """[(original, translation)] of the file. SheetError with the reason if it can't be used."""
    def names(word):
        return {word.lower()} | {ui.texts_of(c).get(word, word).lower() for c in ui.languages()}

    originals, translations = names("Original"), names("Translation")
    try:
        if os.path.getsize(path) > MAX_FILE:
            raise SheetError(NOT_A_SHEET)
        with zipfile.ZipFile(path) as z:
            parts = z.namelist()
            strings = [_text(s) for s in _part(z, "xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in parts else []
            sheets = sorted((p for p in parts if re.match(r"xl/worksheets/[^/]+\.xml$", p)),
                            key=lambda p: (len(p), p))
            for name in sheets:
                rows = _rows(_part(z, name), strings)
                first = {i: v.strip().lower() for i, v in next(rows, {}).items()}
                original = next((i for i, v in sorted(first.items()) if v in originals), None)
                translation = next((i for i, v in sorted(first.items()) if v in translations), None)
                if original is not None and translation is not None:
                    return [(r[original], r.get(translation, "")) for r in rows if r.get(original)]
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, IndexError, ValueError, NotImplementedError,
            EOFError, RuntimeError, zlib.error, struct.error) as e:
        raise e if isinstance(e, SheetError) else SheetError(NOT_A_SHEET) from e
    raise SheetError((NO_COLUMNS if sheets else NOT_A_SHEET) % (
        (ui.translate("Original"), ui.translate("Translation")) if sheets else ()))


def _plain(text):
    """A text without what a program may change when it saves the file: the kind of line breaks, the spaces around."""
    return re.sub(r"\r\n?", "\n", text).strip()


def changes(items, rows, translation_of):
    """What the rows of a file change in the translations of the game (corrections.Items):
    ({original: new translation}, number of texts that the game doesn't have). Empty translations don't count."""
    known = {x.text: x for x in items.entries}
    similar = {}
    for x in items.entries:
        similar.setdefault(_plain(x.text), []).append(x)
    new, unknown = {}, 0
    for original, translated in rows:
        same = similar.get(_plain(original), [])
        x = known.get(original) or (same[0] if len(same) == 1 else None)
        if x is None:
            unknown += 1
            continue
        current = translation_of(x)
        if not translated.strip() or _plain(translated) == _plain(current):
            continue
        translated = re.sub(r"\r\n?", "\n", translated)
        new[x.text] = translated.replace("\n", "\r\n") if "\r\n" in x.text else translated
    return new, unknown


def with_problems(items, new):
    """The originals of 'new' whose translation has something wrong (see corrections.warnings)."""
    return [t for t, v in new.items() if corrections.warnings(t, v, items.protected, items.dest)]
