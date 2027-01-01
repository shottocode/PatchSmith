"""Files of dialogues inside a Godot game, read as the game shows them (see godot_texts).

- Dialogic 2: the timelines (.dtl), one event per line: 'Emily (happy): Hello![pause=1]', '- Yes | [if {coins} > 3]',
  'join Emily left'. Only what is said goes to the label, without the name and the effects; the characters (.dch);
- Dialogue Manager: its compiled files have for each line the text and, if the developer gave it one, its ID. With an ID
  the plugin asks the engine for the translation of the ID, not of the text, as soon as the game has a translation:
  without an answer the player would read "GREET_1" (see line_ids);
- tables in .csv: the cells, not the lines;
- stories written in ink: the sentences, also those with a variable in the middle.
"""
import csv
import io
import re

from . import adapter_ink, language
from .adapter_csv import column_language
from .names import ordinary

# --- Dialogic 2 ------------------------------------------------------------------------------------------------------

# events that say nothing to the player
_EVENT = re.compile(r"(?:join|leave|update|jump|label|audio|music|sound)\s+\S|set\s+\{|do\s+\w[\w.]*\s*(?:\(|$)|"
                    r"return\s*$|(?:if|elif|while)\b.*:\s*$|else\s*:\s*$|#")
_SHORT_EVENT = re.compile(r"\[\w+(?:\s+\w+\s*=\s*\"(?:\\.|[^\"\\])*\")*\s*\]$", re.S)
_SHOWN_ARGUMENT = re.compile(r"\b(?:text|placeholder|alt_text)\s*=\s*\"((?:\\.|[^\"\\])*)\"")
# 'Emily (happy): ', '"Old Man": '
_SPEAKER = re.compile(r"(?:\"[^\"\n]*\"|[^\s(:\"\\]+)\s*(?:\([^)\n]*\))?\s*:\s*")
# what the plugin takes out of a text before showing it
_EFFECT = re.compile(r"\[(?:pause|speed|lspeed|signal|sound|mood|portrait|aa|ns|input|extra_data|voice|style|"
                     r"autoadvance|choice)\b[^\[\]]*\]")
_NAME = re.compile(r"&?\"display_name\"\s*:\s*\"((?:\\.|[^\"\\])*)\"")


def timeline(text):
    """The texts of a timeline: what is said, a text for each time the box is filled again ([n]), and the choices."""
    output, lines = [], iter(text.replace("\r\n", "\n").split("\n"))
    for line in lines:
        line = line.strip()
        while line.endswith("\\"):  # it goes on in the next line
            line = line[:-1].rstrip() + "\n" + next(lines, "").strip()
        if not line or _EVENT.match(line):
            continue
        if _SHORT_EVENT.match(line):
            output += [_unescaped(m) for m in _SHOWN_ARGUMENT.findall(line)]
            continue
        if line.startswith("- "):
            output += [_unescaped(m) for m in _SHOWN_ARGUMENT.findall(line)]
            line = re.sub(r"\s*\[(?:if|else)\b.*$", "", re.split(r"(?<!\\)\|", line[2:], maxsplit=1)[0], flags=re.S)
        else:
            m = _SPEAKER.match(line)
            line = line[m.end():] if m else line
        for piece in re.split(r"\[n\+?\]", _EFFECT.sub("", line)):
            output.append(re.sub(r"\\([:|\[\]{}\-])", r"\1", piece.replace("[br]", "\n")).strip())
    return [t for t in output if t]


def character(text):
    """The name of a character (.dch), if it is to be translated ("Old Man", not "Emily")."""
    return [t for t in map(_unescaped, _NAME.findall(text)) if ordinary(t)]


def _unescaped(text):
    return text.replace("\\n", "\n").replace('\\"', '"').replace("\\\\", "\\")


# --- Dialogue Manager ------------------------------------------------------------------------------------------------

_LINES_FILE = re.compile(r"\.dialogue\b[^/]*\.(?:tres|res)$", re.I)
_STORY_FILES = (".json", ".csv", ".dtl", ".dch", ".dialogue", ".yarn", ".ink")
_ID_KEYS = ("translation_key", "static_id", "static_line_id")


def has_lines(name):
    """True if a file of the game is a compiled file of Dialogue Manager."""
    return bool(_LINES_FILE.search(name))


def is_story(name):
    """True if a file of the game holds texts on purpose (dialogues, data), unlike a scene or a script."""
    return name.lower().endswith(_STORY_FILES) or has_lines(name)


def line_ids(value):
    """{ID: text} of the lines in a value of a resource: dictionaries, as they are or as lists of pairs."""
    output, todo = {}, [value]
    while todo:
        v = todo.pop()
        if isinstance(v, dict) or isinstance(v, list) and v and all(isinstance(x, tuple) and len(x) == 2 for x in v):
            pairs = v if isinstance(v, dict) else {x[0]: x[1] for x in v if isinstance(x[0], str)}
            text = pairs.get("text")
            for key in _ID_KEYS:
                if isinstance(text, str) and isinstance(pairs.get(key), str) and pairs[key] not in ("", text):
                    output[pairs[key]] = text
            todo += [x for x in pairs.values() if isinstance(x, (dict, list))]
        elif isinstance(v, list):
            todo += [x for x in v if isinstance(x, (dict, list))]
    return output


# --- tables ----------------------------------------------------------------------------------------------------------

def languages(text):
    """The languages of the columns of a .csv file that are filled at least by half."""
    rows = _table(text) or [[]]
    found = {i: column_language(c) for i, c in enumerate(rows[0])}
    return [c for i, c in found.items() if c and 2 * sum(bool(r[i].strip()) for r in rows[1:] if i < len(r))
            >= len(rows) - 1 > 0]


def cells(text, code=None):
    """The cells of a .csv file; if its columns are languages, only those of the game's language (the first one, if it
    is not there). None if it is not a table (each line is a text)."""
    rows = _table(text)
    if not rows:
        return None
    columns = {i: column_language(c) for i, c in enumerate(rows[0])}
    columns = {i: c for i, c in columns.items() if c}
    wanted = range(len(rows[0]))
    if len(columns) > 1:
        wanted = [i for i, c in columns.items() if language.same_language(c, code or "en")] or [min(columns)]
    header = bool(columns) or all(c.strip() and " " not in c.strip() for c in rows[0])
    return [r[i].strip() for r in rows[header:] for i in wanted if i < len(r) and r[i].strip()]


def _table(text):
    """The rows of a .csv file, None if it is not a table."""
    first = text.lstrip("\ufeff").split("\n", 1)[0]
    separator = max(",;\t|", key=first.count)
    if not first.count(separator):
        return None
    try:
        rows = [r for r in csv.reader(io.StringIO(text.lstrip("\ufeff"), newline=""), delimiter=separator,
                                      strict=True) if any(c.strip() for c in r)]
    except csv.Error:
        return None
    width = len(rows[0]) if rows else 0
    if width < 2 or sum(len(r) != width for r in rows) > len(rows) // 10:  # (commas of the sentences)
        return None
    return rows


# --- ink -------------------------------------------------------------------------------------------------------------

def story(data):
    """The texts of a story of ink: its pieces and, for those with something in the middle that is known only while
    playing, the whole sentence: "You have {x} coins."."""
    pieces = [t for _, t in adapter_ink.texts(data, whole=True)]
    whole, todo = [], [data["root"]]

    def finish(line):
        text = "".join(line).strip()
        if len(line) > 1 and "{x}" in line and any(len(t) > 1 and t != "{x}" and any(c.isalpha() for c in t)
                                                   for t in line):
            whole.append(text)
        del line[:]

    while todo:
        items, line, counting, tag = todo.pop(), [], False, False
        for item in items:
            if isinstance(item, str):
                if item in ("ev", "/ev"):
                    counting = item == "ev"
                elif item in ("#", "/#"):
                    tag = item == "#"
                elif counting:
                    line += ["{x}"] if item == "out" else []
                elif item.startswith("^") and not tag:
                    line.append(item[1:])
                elif item in ("\n", "done", "end"):
                    finish(line)
            elif isinstance(item, list):
                finish(line)
                todo.append(item)
            elif isinstance(item, dict) and not counting:
                finish(line)
                todo += [v for v in item.values() if isinstance(v, list)]
        finish(line)
    return list(dict.fromkeys(whole + pieces))
