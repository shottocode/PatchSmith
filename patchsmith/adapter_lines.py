"""Localization files "in lines with an id" (e.g. Dokimon/GameMaker: Localization/english_ui.txt).

Three kinds of file, recognized by their content:

  LINES (ui, scene...)                   BLOCKS (npc, char, trainer...)
    // comment: left untouched             12                <- line with only the id
    0 Fight                                Hello there!      <- one line per text box
    5  do next?   (separator: space,       Bye!
                   tab or ideographic space) .               <- end of the section ('.', '. ', '\uff0e')
                                           Second part...    <- another section of the same entry
                                           .                    (e.g. trainer: before/after the battle)

  PAIRS (Minecraft: texts/en_US.lang; also .txt, .ini, .cfg and .loc files, with [sections] and "quoted texts")
    ## comment, also with one '#', ';' or '//'
    menu.play=Play the game    ## comment after a tab

(.properties and .xml files have their own rules, with the same methods: see adapter_properties and adapter_xml.)

Only the text is translated: ids, separators, comments, empty lines, section ends and line breaks (CRLF)
stay identical byte for byte. Lines the format does not allow for (errors in the original files)
are left untouched. Each translation is checked on its own (is_valid): one that would change the way
the game reads the file stays in the original, without blocking the others. After writing, the file
is read back and its structure compared.
"""
import os
import re

from .text import _COLOR, _FILE, _PLACEHOLDER

_SEPARATORS = " \t\u3000"
_ID_TEXT = re.compile(r"^(\d+(?:\.\d+)*)([ \t\u3000])(.*)$", re.S)
_ID_ALONE = re.compile(r"^\d+(?:\.\d+)*[ \t\u3000]*$")
# key=text: the quotes around the text, the comment after it and the ';' or ',' after the quotes are not part of it
_PAIR = re.compile(r"""^([\w$][^=\t"]{0,199}?[ \t]*=[ \t]*(?P<quote>")?)(.*?)"""
                   r"""((?(quote)(?<!\\)"[ \t]*[;,]?[ \t]*(?:(?:\#|//).*)?|[ \t]*(?:\t[ \t]*(?:\#|//).*)?))$""")
_PAIR_COMMENT = re.compile(r"\s*(?:\#|;|//|\[[^\]=]*\]\s*$)|\s*$")
# a name or a value for the game, not a text
_CODE_VALUE = re.compile(r"^(?:[A-Za-z]+://\S+|(?!.*\\n[A-Z])\w+(?:(?:[._:\\]|::)\w+)+|\w+(?:/\w+){2,}|"
                         r"(?:[\w.-]+/)+[\w-]+(?:\.[\w-]+)+|"  # (units/tank_1.mdl)
                         r"true|false|null)$", re.A)
_CLOSERS = {".", "\uff0e"}  # '.' and the full-width period (also with spaces around it)
# numeric prefix that games compare with the id they look for (e.g. Dokimon: every line is a candidate id)
_NUMBER_PREFIX = re.compile(r"^[\s\u3000\ufeff]*[-+]?(?:\d{0,30}\.)?\d{1,30}")
BOM = "\ufeff"
# control characters and Unicode line separators: a game could read them as line breaks
_CONTROL_CHARS = frozenset([chr(c) for c in range(32) if c not in (9, 10)] + ["\x7f", "\x85", "\u2028", "\u2029"])


class LinesError(ValueError):
    pass


def _split(text):
    """Lines with their line breaks; splits only on \\n (not on other Unicode separators)."""
    parts = text.split("\n")
    lines = [p + "\n" for p in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def _split_end(line):
    body = line.rstrip("\r\n")
    return body, line[len(body):]


def _is_text(s):
    return any(c.isalpha() for c in s)


def for_the_game(text):
    """True for a value that is a name, a file, a color or a number for the game, not a text."""
    return bool(not _is_text(text) or _CODE_VALUE.match(text) or _FILE.match(text) or _COLOR.match(text)
                or not _is_text(_PLACEHOLDER.sub("", text)))


def _comment_or_empty(body):
    return body.startswith("//") or not body.strip()


def _is_closer(body):
    return body.strip(" \t\u3000") in _CLOSERS


def _number_prefix(s):
    m = _NUMBER_PREFIX.match(s)
    return m.group(0).strip(" \t\u3000\ufeff") if m else ""


def mode(lines):
    """'pairs' if (almost) every line is key=text, 'blocks' if the file is made of multi-line entries closed by '.',
    otherwise 'lines'."""
    bodies = [_split_end(r)[0] for r in lines]
    used = [c for c in bodies if not _PAIR_COMMENT.match(c)]
    if used and sum(1 for c in used if "=" in c and _PAIR.match(c)) >= 0.95 * len(used):
        return "pairs"
    periods = sum(1 for c in bodies if _is_closer(c))
    line_entries = sum(1 for c in bodies if _ID_TEXT.match(c) and _ID_TEXT.match(c).group(3).strip())
    return "blocks" if periods >= 3 and periods >= line_entries else "lines"


def is_valid(pos, original, translated):
    """True if the translation can replace the original without changing how the game reads the file."""
    if "\r" in translated or any(c in _CONTROL_CHARS for c in translated):
        return False
    if pos[0] in ("pair", "quoted"):  # (the spaces around the text are not part of it: see _analyze_pairs)
        return ("\n" not in translated and _is_text(translated) and translated == translated.strip()
                and not re.search(r"\t|(?:^|\s)##", translated)
                and translated.count('\\"') == original.count('\\"') and (
                    translated.count('"') == original.count('"') if pos[0] == "quoted" or original[0] == '"' else True))
    if pos[0] == "line":
        return ("\n" not in translated and _is_text(translated) and translated.strip(_SEPARATORS) != ""
                and not translated.lstrip(_SEPARATORS).startswith("//"))
    lines_o, lines_t = original.split("\n"), translated.split("\n")
    if len(lines_o) != len(lines_t) or not _is_text(translated):
        return False
    for o, t in zip(lines_o, lines_t):
        if o.strip() and not t.strip():
            return False  # a text line cannot become empty (the first one would open another entry)
        if _is_closer(t) or _ID_ALONE.match(t) or t.startswith("//"):
            return False
        if _number_prefix(t) != _number_prefix(o):
            return False  # a line starting with a different number could "steal" another entry
    return True


def without_the_wrong(write, good_ones):
    """(bytes, rejected positions): what 'write' makes of the translations, without those it refuses to write."""
    try:
        return write(good_ones), []
    except LinesError:
        pass
    # rare case: look for the ones to blame, by halves (a file can have thousands of texts)
    kept, rejected, groups = {}, [], [list(good_ones)]
    while groups:
        group = groups.pop()
        try:
            write({p: good_ones[p] for p in group})
            kept.update((p, good_ones[p]) for p in group)
        except LinesError:
            half = len(group) // 2
            if half:
                groups += [group[half:], group[:half]]
            else:
                rejected += group
    return write(kept), rejected


class LinesFile:
    """File read: lines (with their line breaks), translatable text units and fixed structure."""

    def __init__(self, data_bytes):
        try:
            text = data_bytes.decode("utf-8")
        except UnicodeDecodeError as e:
            raise LinesError("the file is not UTF-8: %s" % e) from e
        self.bom = text.startswith(BOM)
        if self.bom:
            text = text[1:]
        self.lines = _split(text)
        self.mode = mode(self.lines)
        self.units, self.shape, self.anomalies = {
            "blocks": _analyze_blocks, "pairs": _analyze_pairs, "lines": _analyze_lines}[self.mode](self.lines)

    def texts(self):
        """[(position, text)]: position = ('line', i), ('pair', i), ('quoted', i) or
        ('block', i, j) for lines i..j-1."""
        return list(self.units)

    def _write(self, replacements):
        lines = list(self.lines)
        for pos, new in replacements.items():
            if pos[0] in ("pair", "quoted"):
                i = pos[1]
                body, end = _split_end(lines[i])
                m = _PAIR.match(body)
                if not m or "\n" in new or "\r" in new:
                    raise LinesError("translation not valid for row %d" % (i + 1))
                lines[i] = m.group(1) + new + m.group(4) + end
            elif pos[0] == "line":
                i = pos[1]
                body, end = _split_end(lines[i])
                m = _ID_TEXT.match(body)
                if not m or "\n" in new or "\r" in new:
                    raise LinesError("translation not valid for row %d" % (i + 1))
                lines[i] = m.group(1) + m.group(2) + new + end
            else:
                _, i, j = pos
                new_lines = new.split("\n")
                if len(new_lines) != j - i or any("\r" in r for r in new_lines):
                    raise LinesError("the translation of lines %d-%d has a different number of lines" % (i + 1, j))
                for k, r in enumerate(new_lines):
                    lines[i + k] = r + _split_end(lines[i + k])[1]
        data = ((BOM if self.bom else "") + "".join(lines)).encode("utf-8")
        checks = LinesFile(data)
        if (checks.mode, checks.shape) != (self.mode, self.shape) or \
                [p for p, _ in checks.units] != [p for p, _ in self.units]:
            raise LinesError("the file structure would change: I'm not writing")
        return data

    def serialize(self, replacements):
        """Bytes of the file with the texts replaced {position: new text}; structure verified."""
        return self._write(replacements)

    def serialize_robust(self, replacements):
        """(bytes, rejected positions): the translations that would change the structure stay in the original."""
        originals = dict(self.units)
        good_ones = {p: t for p, t in replacements.items() if is_valid(p, originals.get(p, ""), t)}
        data, wrong = without_the_wrong(self._write, good_ones)
        return data, [p for p in replacements if p not in good_ones] + wrong


def _analyze_lines(lines):
    units, shape, anomalies = [], [], []
    for i, line in enumerate(lines):
        body, end = _split_end(line)
        m = _ID_TEXT.match(body)
        if _comment_or_empty(body) or _ID_ALONE.match(body):
            shape.append(("static", line))
        elif m:
            shape.append(("entry", m.group(1), m.group(2), end))
            if _is_text(m.group(3)) and not m.group(3).lstrip(_SEPARATORS).startswith("//"):
                units.append((("line", i), m.group(3)))
        else:
            shape.append(("static", line))
            anomalies.append(i + 1)
    return units, shape, anomalies


def _analyze_pairs(lines):
    units, shape, anomalies = [], [], []
    for i, line in enumerate(lines):
        body, end = _split_end(line)
        comment = _PAIR_COMMENT.match(body)
        m = None if comment else _PAIR.match(body)
        text = m.group(3) if m else ""
        if for_the_game(text):
            shape.append(("static", line))
            if not m and not comment:
                anomalies.append(i + 1)
            continue
        shape.append(("pair", m.group(1), m.group(4), end))
        units.append((("quoted" if m.group("quote") else "pair", i), text))
    return units, shape, anomalies


def _analyze_blocks(lines):
    units, shape, anomalies = [], [], []
    i, n = 0, len(lines)
    while i < n:
        body, _ = _split_end(lines[i])
        if _comment_or_empty(body) or _ID_ALONE.match(body) or _is_closer(body):
            shape.append(("static", lines[i]))
            i += 1
            continue
        # text section: up to the closing line
        j = i
        while j < n and not _is_closer(_split_end(lines[j])[0]):
            j += 1
        if j >= n:  # section without an end: left untouched
            for k in range(i, n):
                shape.append(("static", lines[k]))
                anomalies.append(k + 1)
            break
        content = [_split_end(r)[0] for r in lines[i:j]]
        shape.append(("section", j - i, tuple(_split_end(r)[1] for r in lines[i:j]), lines[j],
                      tuple(_number_prefix(c) for c in content)))
        if _is_text("\n".join(content)) and not any(c.startswith("//") for c in content):
            units.append((("block", i, j), "\n".join(content)))
        else:
            shape.append(("content", tuple(lines[i:j])))
        i = j + 1
    return units, shape, anomalies


def read_file(path):
    """The texts of a language file (or of its backup), read with the rules of its extension."""
    from . import adapter_properties, adapter_xml  # (they use what is here)
    extension = os.path.splitext(os.path.basename(path).split(".patchsmith-")[0])[1].lower()
    reader = {".properties": adapter_properties.PropertiesFile, ".xml": adapter_xml.XMLFile}.get(extension, LinesFile)
    with open(path, "rb") as f:
        return reader(f.read())


def looks_like_localization(path, minimum=5):
    """True if the file is in the 'lines with an id' format and has at least 'minimum' texts. (key=text is also how
    settings are written: those files are looked for by scan.py, with other conditions.)"""
    try:
        f = read_file(path)
    except (LinesError, OSError):
        return False
    return f.mode != "pairs" and len(f.units) >= minimum and len(f.anomalies) <= max(3, len(f.units) // 20)
