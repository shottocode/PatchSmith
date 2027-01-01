"""RPG Maker XP, VX and VX Ace: the texts of the data files (Data/*.rxdata, *.rvdata, *.rvdata2).

The files are objects of Ruby written with Marshal (ruby_marshal). They hold the same things as the JSON of MV and MZ,
with almost the same names, so they are read into the same form and everything else is the work of adapter_rpgmaker:
which texts are for the player, joining the lines of a message, wrapping, names to leave alone. What changes:
- XP keeps the first line of a message in the command 101 and shows four lines, no more: a longer message goes on in
  another one. VX and VX Ace open a new page by themselves;
- the descriptions have one line in XP and VX, which the engine squeezes a little if it is long, two in VX Ace;
- the words of the menus are in System (words, terms) and, in VX and VX Ace, also in the script Vocab: there only the
  strings of its constants are translated (VocabFile). No other script changes, nor do the notes and the comments;
- the letters are drawn by Windows with the font that the scripts choose, installed on the PC or in the folder Fonts:
  a letter that the font lacks would be an empty square.

A game packed with the engine's own option (Game.rgssad, .rgss2a, .rgss3a) is encrypted: it is not opened.
"""
import collections
import copy
import os
import re
import struct
import zlib

from . import adapter_renpy, adapter_rpgmaker as rpg, font_unity, interruption, ruby_marshal as ruby
from .adapter_webjson import MARKER

VERSIONS_WORDS = {".rxdata": "XP", ".rvdata": "VX", ".rvdata2": "VX Ace"}
XP, VX, ACE = VERSIONS_WORDS.values()
ARCHIVES = (".rgssad", ".rgss2a", ".rgss3a")
# pixels: (height of the font, width of the messages, less with a face, scrolling text, description, rows of the last)
_WINDOWS = {XP: (22, 440, 0, 0, 600, 1), VX: (20, 512, 112, 0, 504, 1), ACE: (24, 520, 112, 516, 516, 2)}
_SCREEN = 544  # the width of the screen of VX and VX Ace, if no script changes it: their windows are as wide
# the texts of the database: as in MV (adapter_rpgmaker.DATABASE), with the fields of these versions
_DATABASE = dict(rpg.DATABASE, **{
    "actors.json": (("name", "actor"), ("nickname", "nickname"), ("description", "help")),
    "classes.json": (("name", "name"), ("skill_name", "short"))})


# --- finding the game ------------------------------------------------------------------------------------------------

def _data_folder(root):
    return next((d for d in os.listdir(root) if d.lower() == "data" and os.path.isdir(os.path.join(root, d))), None)


def roots(folder):
    """([(folder with Data/, "XP", "VX" or "VX Ace")], [encrypted archives]) of the games in the folder."""
    found, archives = [], []
    base = os.path.abspath(folder)
    for root, dirs, files in os.walk(base):
        depth = 0 if root == base else os.path.relpath(root, base).count(os.sep) + 1
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")) if depth <= rpg.MAX_DEPTH else []
        archives += [os.path.join(root, f) for f in sorted(files) if f.lower().endswith(ARCHIVES)]
        if os.path.basename(root).lower() != "data":
            continue
        names = {f.lower() for f in files}
        version = next((v for e, v in VERSIONS_WORDS.items() if {"system" + e, "mapinfos" + e} <= names), None)
        if version:
            found.append((os.path.dirname(root), version))
    return found, archives


def archive_of(root, archives):
    """The encrypted archive of the game in 'root', or None: with it the engine does not read the folder Data.
    root None: there is no such folder, any archive is the game."""
    return next((a for a in archives if root is None or
                 os.path.normcase(os.path.dirname(a)) == os.path.normcase(root)), None)


def data_files(root):
    """The paths (relative to 'root', with /) of the data files with texts, in the order of adapter_rpgmaker."""
    folder = _data_folder(root)
    names = [n for n in os.listdir(os.path.join(root, folder)) if MARKER not in n and n.lower().endswith(rpg.RUBY_DATA)
             and (_as_json(n) in rpg.FILES or rpg._MAP.match(_as_json(n)))] if folder else []
    names.sort(key=lambda n: (rpg.FILES.index(_as_json(n)) if _as_json(n) in rpg.FILES else len(rpg.FILES), n.lower()))
    return [folder + "/" + n for n in names]


def _as_json(name):
    """The name the file has in MV: Map001.rvdata2 -> map001.json."""
    return os.path.splitext(name)[0].lower() + ".json"


def _ini(root, key):
    """The value of a key of Game.ini, or an empty string."""
    try:
        with open(os.path.join(root, "Game.ini"), "rb") as f:
            m = re.search(r"(?im)^\s*%s\s*=\s*(.+?)\s*$" % key, f.read().decode("latin-1"))
        return m.group(1) if m else ""
    except OSError:
        return ""


def scripts_file(root):
    """The path (relative to 'root') of the file with the scripts, which Game.ini may call in another way, or None."""
    folder = _data_folder(root)
    names = [n for n in os.listdir(os.path.join(root, folder)) if n.lower().endswith(rpg.RUBY_DATA)] if folder else []
    wanted = _ini(root, "scripts").replace("\\", "/").rsplit("/", 1)[-1].lower()
    name = next((n for n in names if n.lower() == wanted),
                next((n for n in names if os.path.splitext(n)[0].lower() == "scripts"), None))
    return folder + "/" + name if name else None


def without_scripts(root, unreadable):
    """True if the scripts are not there or cannot be read (see analyse): the names they look for are not known."""
    rel = scripts_file(root)
    return not rel or any(("/" + p).endswith("/" + rel) for p, _why in unreadable)


# --- a data file -----------------------------------------------------------------------------------------------------

def _plain(value, seen):
    """A value of ruby_marshal in the form of the JSON of MV: an object is {"": its class, "code": ...}, a string that
    cannot be read stays bytes, what is not a list, an object or a string is a tuple (never looked at, only compared).
    An object met twice is the same object here too."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, ruby.Symbol):
        return ":", value.name
    if id(value) in seen:
        return seen[id(value)]
    kind = value.kind
    if kind == '"' and not value.wraps:
        text = ruby.text(value)
        output = value.value if text is None else text
    elif kind == "[":
        output = seen[id(value)] = []
        output += [_plain(v, seen) for v in value.value]
    elif kind == "o":
        output = seen[id(value)] = {"": str(value.name)}
        for k, v in value.value:
            output[k.name.decode("latin-1").lstrip("@")] = _plain(v, seen)
    elif kind in "{}":
        output = seen[id(value)] = {}
        for k, v in value.value:
            key = _plain(k, seen)
            output[key if isinstance(key, (int, str)) else repr(key)] = _plain(v, seen)
    else:
        inside = value.value
        if not isinstance(inside, bytes):
            inside = [(str(k), repr(_plain(v, seen))) for k, v in inside] if isinstance(inside, list) else \
                repr(_plain(inside, seen))
        output = kind, str(value.name), inside, value.extra
    seen[id(value)] = output
    return output


def _slot(tree, path):
    """(list, index) of the place of a value in the nodes of ruby_marshal, given its path in the plain form."""
    place = None
    for step in path:
        node = place[0][place[1]] if place else tree
        if node.kind == "[":
            place = node.value, step
        else:
            name = b"@" + step.encode("latin-1") if node.kind == "o" else None
            pair = next(p for p in node.value if (p[0].name == name if name else _plain(p[0], {}) == step))
            place = pair, 1
    return place


class RgssFile(rpg.RpgMakerFile):
    """A data file, with the same work as adapter_rpgmaker.RpgMakerFile on another format."""
    database = _DATABASE
    margin = 0.7  # (the size of the windows is known, and in XP a line too many opens another message)

    def __init__(self, path, settings=None, name=None):
        with open(path, "rb") as f:
            self.raw = f.read()
        name = name or os.path.basename(path)
        version = VERSIONS_WORDS.get(os.path.splitext(name)[1].lower(), ACE)
        self.name, self.settings = _as_json(name), settings or default_settings(version)
        self.first_line = version == XP
        self.encoded = version == ACE  # Ruby 1.9: the strings say their encoding
        try:
            tree, tail = ruby.load(self.raw)
            if ruby.dump(tree, tail) != self.raw:
                raise ruby.MarshalError("it would not be written back identical")
            self.data = _plain(tree, {})
        except (ruby.MarshalError, RecursionError) as e:
            raise rpg.RpgMakerError("not readable as RPG Maker data (%s)" % str(e)[:80]) from e
        if not self._shape():
            raise rpg.RpgMakerError("not in the form of RPG Maker data")
        self.read_units(self.settings)

    def _shape(self):
        if self.name == "system.json":
            return isinstance(self.data, dict)
        if rpg._MAP.match(self.name):
            return isinstance(self.data, dict) and isinstance(self.data.get("events"), dict)
        return isinstance(self.data, list)

    # --- which texts -------------------------------------------------------------------------------------------------

    def read_units(self, settings):
        self._lists = set()
        super().read_units(settings)

    def _units(self):
        if not rpg._MAP.match(self.name):
            yield from super()._units()
            return
        yield from self._simple(("display_name",), self.data.get("display_name"), "place")
        for i, event in self.data["events"].items():
            pages = event.get("pages") if isinstance(event, dict) else None
            for j, page in enumerate(pages if isinstance(pages, list) else ()):
                if isinstance(page, dict):
                    yield from self._commands(("events", i, "pages", j, "list"), page.get("list"))

    def _system(self):
        yield from self._simple(("currency_unit",), self.data.get("currency_unit"), "short")
        for group in ("words", "terms"):
            values = self.data.get(group)
            for key, v in values.items() if isinstance(values, dict) else ():
                if key and isinstance(v, list):  # VX Ace: basic, params, etypes, commands
                    for i, x in enumerate(v):
                        yield from self._simple((group, key, i), x, "type" if key == "etypes" else "short")
                elif key:
                    yield from self._simple((group, key), v, "short")
        for group in ("elements", "skill_types", "weapon_types", "armor_types") if self.encoded else ():
            values = self.data.get(group)
            for i, v in enumerate(values if isinstance(values, list) else ()):
                yield from self._simple((group, i), v, "type")

    def _simple(self, pos, value, kind):
        yield from super()._simple(pos, value.replace("\r\n", "\n") if isinstance(value, str) else None, kind)

    def _commands(self, path, commands):
        if id(commands) not in self._lists:  # (the same list may be in two places)
            self._lists.add(id(commands))
            yield from super()._commands(path, commands)

    def _count(self, pos):
        commands, start = rpg._at(self.data, pos[:-1]), pos[-1]
        code, n = rpg._command(commands[start])[0], 1
        while start + n < len(commands) and rpg._command(commands[start + n])[0] == (401 if code == 101 else code):
            n += 1
        return n

    def arrange(self, pos, translated, ruler):
        output = super().arrange(pos, translated, ruler)
        if isinstance(output, str) and self.units[pos].kind != "box" and "\r\n" in rpg._at(self.data, pos):
            output = output.replace("\n", "\r\n")
        return output

    # --- writing -----------------------------------------------------------------------------------------------------

    def _rows_of(self, pos, lines):
        """[(command to start from, code, text)] of the commands of a message with these lines."""
        count, xp = self._count(pos), self.first_line and rpg._command(rpg._at(self.data, pos))[0] == 101
        output = []
        for i, line in enumerate(lines):
            # XP: another message after four lines
            first = xp and i % (self.settings.get("message_rows") or rpg.MESSAGE_ROWS) == 0
            code = 101 if first else 401 if xp else None
            output.append((0 if first and i else min(i, count - 1), code, line))
        return output

    def serialize(self, replacements):
        """See adapter_rpgmaker. The nodes are read again from the file: self.data stays the original."""
        values, messages = self._changes(replacements)
        tree, tail = ruby.load(self.raw)
        symbols = ruby.Symbols(tree)

        def text(node, new):
            return node if ruby.text(node) == new else ruby.with_text(node, new, self.encoded, symbols)
        for path, new in values.items():
            place, i = _slot(tree, path)
            place[i] = text(place[i], new)
        for pos in sorted(messages, key=lambda p: p[-1], reverse=True):  # from the end: the others stay put
            place, i = _slot(tree, pos[:-1])
            commands, start = place[i].value, pos[-1]
            old, new_items = commands[start:start + self._count(pos)], []
            for n, (k, code, line) in enumerate(self._rows_of(pos, messages[pos])):
                node = old[k]
                parameters = node.get("parameters").value
                string = text(parameters[0], line)
                if n != k or string is not parameters[0] or code not in (None, node.get("code")):
                    changed = {b"@parameters": ruby.Node("[", [string] + parameters[1:]), b"@code": code}
                    node = ruby.Node("o", [[s, changed[s.name] if changed.get(s.name) is not None else v]
                                           for s, v in node.value], node.name)
                new_items.append(node)
            commands[start:start + len(old)] = new_items
        output = ruby.dump(tree, tail)
        if _plain(ruby.load(output)[0], {}) != self._expected(values, messages):
            raise rpg.RpgMakerError("the rewritten file doesn't match the original")
        return output

    def _expected(self, values, messages):
        data = copy.deepcopy(self.data)
        for path, new in values.items():
            rpg._at(data, path[:-1])[path[-1]] = new
        for pos in sorted(messages, key=lambda p: p[-1], reverse=True):
            commands, start, count = rpg._at(data, pos[:-1]), pos[-1], self._count(pos)
            old = commands[start:start + count]
            commands[start:start + count] = [
                dict(old[k], code=code or old[k]["code"], parameters=[line] + old[k]["parameters"][1:])
                for k, code, line in self._rows_of(pos, messages[pos])]
        return data


# --- the words of the scripts ----------------------------------------------------------------------------------------

_MODULE = re.compile(r"(?m)^([ \t]*)module[ \t]+Vocab[ \t]*(?:#.*)?$")
_INNER = re.compile(r"([ \t]*)(?:module|class)\b")
_CONSTANT = re.compile(r"[ \t]*([A-Z]\w*)[ \t]*=[ \t]*(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')[ \t]*(?:#.*)?$")
_ESCAPED = re.compile(r"\\(.)", re.S)
_FORMAT = re.compile(r"%(?:%|[-+0# ]*\d*(?:\.\d+)?[a-zA-Z])")


MAX_SCRIPT = 32 * 1024 * 1024  # bytes: a script larger than this is not one


def sections(tree, errors="strict"):
    """[(node with the compressed source, its text)] of the file of the scripts; None for a source not readable."""
    output = []
    for item in tree.value if isinstance(tree, ruby.Node) and tree.kind == "[" else ():
        parts = item.value if isinstance(item, ruby.Node) and item.kind == "[" else ()
        node = parts[2] if len(parts) > 2 and isinstance(parts[2], ruby.Node) and parts[2].kind == '"' else None
        try:
            source = zlib.decompressobj().decompress(node.value, MAX_SCRIPT + 1) if node else b""
            output.append((node, source.decode("utf-8", errors) if node and len(source) <= MAX_SCRIPT else None))
        except (zlib.error, UnicodeDecodeError):
            output.append((node, None))
    return output


def vocab(source):
    """[(constant, start, end, text)] of the module Vocab: only the constants that are a plain string on one line, and
    that have one value (a script may choose between two)."""
    output, indent, inner, comment, at = [], None, None, False, 0
    if not _MODULE.search(source.replace("\r", "")):
        return output
    for line in source.splitlines(keepends=True):
        start, at = at, at + len(line)
        line = line.rstrip("\r\n")
        if line.startswith(("=begin", "=end")):
            comment = line.startswith("=begin")
        elif comment:
            continue
        elif indent is None:
            m = _MODULE.match(line)
            indent = m.group(1) if m else None
        elif re.match(r"%s(?:end)\b" % re.escape(indent if inner is None else inner), line):
            indent, inner = (None, None) if inner is None else (indent, None)
        elif inner is None:
            nested, m = _INNER.match(line), _CONSTANT.match(line)
            text = _unquoted(m.group(2)) if m else None
            if nested:
                inner = nested.group(1)
            elif text is not None:
                output.append((m.group(1), start + m.start(2), start + m.end(2), text))
    times = collections.Counter(re.findall(r"(?m)^[ \t]*([A-Z]\w*)[ \t]*=(?!=)", source))
    return [v for v in output if times[v[0]] == 1]


_BLOCK_COMMENT = re.compile(r"(?ms)^=begin\b.*?^=end\b")
_STRING_OR_COMMENT = re.compile(r"\"((?:[^\"\\\n]|\\.)*)\"|'((?:[^'\\\n]|\\.)*)'|#[^\n]*")
_FOR_DEVELOPERS = re.compile(r"\b(?:raise|print|puts|p|msgbox|msgbox_p|warn|fail)\b[ (]*$")


def sentences(source):
    """The sentences written in a script, which stay in the original language: not those of the comments, nor the
    messages for the developers."""
    source, output = _BLOCK_COMMENT.sub("", source), set()
    for m in _STRING_OR_COMMENT.finditer(source):
        text = m.group(1) or m.group(2) or ""
        if rpg.is_sentence(text) and not _FOR_DEVELOPERS.search(source[max(0, m.start() - 20):m.start()]):
            output.add(text)
    return output


def _unquoted(literal):
    """The text of a Ruby string, or None if it has something more than quotes and backslashes written with one."""
    body, double = literal[1:-1], literal[0] == '"'
    allowed = "\\\"'#" if double else "\\'"  # (in single quotes a backslash before anything else is itself)
    if double and re.search(r"#[{$@]", _ESCAPED.sub("", body)) or set(_ESCAPED.findall(body)) - set(allowed):
        return None
    return _ESCAPED.sub(r"\1", body)


def _quoted(text):
    return '"%s"' % re.sub(r"[\\\"]|#(?=[{$@])", lambda m: "\\" + m.group(), text)


class VocabFile(rpg.RpgMakerFile):
    """The file of the scripts: only the words of the module Vocab."""
    refusal = "the values it shows aren't in the same order as in the original"

    def __init__(self, path, settings=None, name=None):
        with open(path, "rb") as f:
            self.raw = f.read()
        self.name, self.settings = "scripts", settings or default_settings(ACE)
        try:
            tree, tail = ruby.load(self.raw)
            if ruby.dump(tree, tail) != self.raw:
                raise ruby.MarshalError("it would not be written back identical")
        except (ruby.MarshalError, RecursionError) as e:
            raise rpg.RpgMakerError("not readable as the scripts of RPG Maker (%s)" % str(e)[:80]) from e
        self.data = [source for _node, source in sections(tree)]
        self.sources = [source for _node, source in sections(tree, "replace") if source]  # (to look for the names)
        self.read_units(self.settings)

    def _units(self):
        leave = self.settings.get("vocab_leave") or ()
        for i, source in enumerate(self.data):
            for name, _start, _end, text in vocab(source) if source else ():
                if text not in leave and rpg._has_words(text) and not rpg._BROKEN.search(text) and \
                        not rpg._ABBREVIATION.match(text.strip()) and not re.search(r"^\S*[_/.]\w+$", text):
                    yield rpg.Unit((i, name), "vocab", text, [text], None, "")

    def key_of(self, pos):
        return "vocab." + pos[1]

    def engine_words(self):
        return [u.text for u in self.units.values()]

    def arrange(self, pos, translated, ruler):
        text = self.units[pos].text
        if _FORMAT.findall(text) != _FORMAT.findall(translated) or "\n" in translated:
            return None
        first, last = re.match(r"\s*", text).group(), re.search(r"\s*$", text).group()
        return first + translated.strip() + last  # (another word may follow it)

    def room(self, pos, ruler):
        return None

    def serialize(self, replacements):
        tree, tail = ruby.load(self.raw)
        found, wanted = sections(tree), list(self.data)
        for i in sorted({pos[0] for pos in replacements}):
            output, last = [], 0
            for name, start, end, _text in vocab(self.data[i]):
                if (i, name) in replacements:
                    output += [self.data[i][last:start], _quoted(replacements[i, name])]
                    last = end
            wanted[i] = "".join(output) + self.data[i][last:]
            words = {name: text for name, _s, _e, text in vocab(wanted[i])}
            if any(words.get(n) != t for (k, n), t in replacements.items() if k == i) or \
                    len(words) != len({v[0] for v in vocab(self.data[i])}):
                raise rpg.RpgMakerError("the rewritten words of the menus don't match")
            found[i][0].value = zlib.compress(wanted[i].encode("utf-8"))
        output = ruby.dump(tree, tail)
        if [source for _node, source in sections(ruby.load(output)[0])] != wanted:
            raise rpg.RpgMakerError("the rewritten file doesn't match the original")
        return output


def open_file(path, settings, name):
    is_data = _as_json(name) in rpg.FILES or rpg._MAP.match(_as_json(name))
    return (RgssFile if is_data else VocabFile)(path, settings, name)


# --- the font and the windows ----------------------------------------------------------------------------------------

_FONT_NAME = re.compile(r"(?m)^[^#\n]*?(?:Font\.default_name|\$(?:defaultfonttype|fontface))\s*=\s*"
                        r"(\[[^\]]*\]|\"[^\"\n]*\"|'[^'\n]*')")
_FONT_SIZE = re.compile(r"(?m)^[^#\n]*?(?:Font\.default_size|\$(?:defaultfontsize|fontsize))\s*=\s*(\d+)")
_RESIZE = re.compile(r"(?m)^[^#\n]*?Graphics\.resize_screen\(?\s*(\d+)")
_STRING = re.compile(r"\"([^\"]*)\"|'([^']*)'")
# the font of the engine's English edition (Library=RGSS104E.dll in Game.ini), if the scripts do not choose one
_ENGLISH_FONTS = {XP: '"Arial"', VX: '"Verdana"'}
# the fonts of Windows that the scripts may name, if they are not in the folder Fonts (a table, not messages)
_FONTS_WORDS = {
    "arial": "arial.ttf", "verdana": "verdana.ttf", "tahoma": "tahoma.ttf", "georgia": "georgia.ttf",
    "times new roman": "times.ttf", "courier new": "cour.ttf", "trebuchet ms": "trebuc.ttf",
    "comic sans ms": "comic.ttf", "calibri": "calibri.ttf", "segoe ui": "segoeui.ttf", "impact": "impact.ttf",
    "consolas": "consola.ttf", "lucida console": "lucon.ttf", "palatino linotype": "pala.ttf",
    "microsoft sans serif": "micross.ttf", "arial black": "ariblk.ttf", "ms gothic": "msgothic.ttc",
    "ms pgothic": "msgothic.ttc", "meiryo": "meiryo.ttc"}
# the size these games ask for is the whole height of a font, tails and accents included: how much more than its em
_CELL = 1.2


def default_settings(version):
    """The settings of a game nothing else is known about (see adapter_rpgmaker.default_settings)."""
    size, message, face, scroll, description, rows = _WINDOWS[version]
    widths = {k: round(v * _CELL / size, 2) for k, v in {
        "message": message, "face": message - face, "scroll": scroll or message, "help": description}.items()}
    return dict(rpg.default_settings("MV"), version=version, font_size=size, window=widths, widths=widths,
                join={k: int(2 * w) for k, w in widths.items()}, help_rows=rows)


def _family(data):
    """The names of the family of a TrueType font (table 'name'), in lowercase."""
    names = set()
    try:
        start = (font_unity._tables(data, 0) or {})[b"name"]
        _format, count, strings = struct.unpack_from(">HHH", data, start)
        for i in range(count):
            platform, _e, _l, number, length, at = struct.unpack_from(">6H", data, start + 6 + 12 * i)
            if number in (1, 4, 16):
                raw = data[start + strings + at:start + strings + at + length]
                names.add(raw.decode("utf-16-be" if platform in (0, 3) else "latin-1", "replace").strip().lower())
    except (struct.error, KeyError):
        pass
    return names


def _cell(path):
    """The height of the font's cell (table OS/2), in its em; _CELL if it is not known."""
    try:
        with open(path, "rb") as f:
            data = f.read()
        tables = font_unity._tables(data, 0)
        above, below = struct.unpack_from(">HH", data, tables[b"OS/2"] + 74)
        height = (above + below) / struct.unpack_from(">H", data, tables[b"head"] + 18)[0]
        return height if 0.9 <= height <= 2 else _CELL
    except (OSError, struct.error, KeyError, TypeError, ZeroDivisionError):
        return _CELL


def _font(root, sources, version):
    """(path of the font the scripts choose or "", its name or None if they choose none): in the folder Fonts of the
    game (relative to 'root'), or one of Windows (whole path)."""
    chosen = [m.group(1) for text in sources for m in _FONT_NAME.finditer(text)]
    if not chosen and re.search(r"RGSS\d+E", _ini(root, "library"), re.I):
        chosen = [_ENGLISH_FONTS.get(version, "")]
    names = [a or b for a, b in _STRING.findall(chosen[-1])] if chosen else []
    folder = next((d for d in os.listdir(root) if d.lower() == "fonts" and os.path.isdir(os.path.join(root, d))), None)
    own = {}
    for name in sorted(os.listdir(os.path.join(root, folder))) if folder else ():
        if name.lower().endswith((".ttf", ".otf", ".ttc")):
            try:
                with open(os.path.join(root, folder, name), "rb") as f:
                    own.update({family: name for family in _family(f.read(32 * 1024 * 1024))})
            except OSError:
                continue
    for name in names:
        if name.lower() in own:
            return folder + "/" + own[name.lower()], name
        windows = os.path.join(adapter_renpy.windows_fonts(), _FONTS_WORDS.get(name.lower(), ""))
        if os.path.isfile(windows):
            return windows.replace(os.sep, "/"), name
    return "", ", ".join(names) or None


def _whole_path(folder, font):
    return font if os.path.isabs(font) else os.path.join(folder, *font.split("/"))


def draws(folder, settings, dest_lang):
    """False if the game's font lacks the letters of the language. If the scripts do not choose one, it is the engine's
    own: a Japanese font, with the Latin, Greek and Cyrillic letters."""
    font = settings.get("font")
    if font:
        widths = rpg.font_widths(_whole_path(folder, font))
        return not widths or adapter_renpy.draws(set(widths), dest_lang)
    if settings.get("font_name"):
        return True  # (a font that is not on this PC)
    known = set(map(chr, range(32, 0x250))) | set(map(chr, range(0x370, 0x460)))
    return adapter_renpy.draws(known | {chr(c) for c in range(0x3000, 0xA000) if _in_japanese(chr(c))}, dest_lang)


def _in_japanese(c):
    try:
        return bool(c.encode("cp932"))
    except UnicodeEncodeError:
        return False


# --- what is learned from the whole game -----------------------------------------------------------------------------

def analyse(folder, root, version, old=None):
    """Reads all the data of the game (only reads): the Analysis of adapter_rpgmaker."""
    files, unreadable = [], []
    settings, system = default_settings(version), {}
    for rel in data_files(root):
        interruption.check()
        full = os.path.join(root, *rel.split("/"))
        try:
            f = open_file(rpg.original_path(full), settings, os.path.basename(full))
        except (OSError, rpg.RpgMakerError) as e:
            unreadable.append((rpg._relative(full, folder), str(e)))
            continue
        files.append((full, f))
        f.raw = b""  # all the files are in memory together
        if f.name == "system.json":
            system = f.data
    scripts, sources = None, []
    rel = scripts_file(root)
    if rel:
        full = os.path.join(root, *rel.split("/"))
        try:
            scripts = VocabFile(rpg.original_path(full), settings)
            sources = scripts.sources
            scripts.raw = b""
        except (OSError, rpg.RpgMakerError) as e:
            unreadable.append((rpg._relative(full, folder), str(e)))
    settings = _fitted(settings, version, root, folder, sources)
    words = system.get("words") or system.get("terms")
    unit = system.get("currency_unit") or isinstance(words, dict) and words.get("gold")
    settings["currency"] = unit if rpg._whole(unit) else "G"
    font = settings["font"]
    widths = rpg.font_widths(_whole_path(folder, font)) if font else None
    data = [f for _, f in files]
    title = system.get("game_title") or _ini(root, "title")  # (XP and VX: only in Game.ini)
    title = title if rpg._whole(title) and (system.get("game_title") or title.isascii()) else None
    code = []  # the scripts without the words of the menus, which look for nothing
    for source in sources:
        for _name, start, end, _text in reversed(vocab(source)):
            source = source[:start] + source[end:]
        code.append(source)
    kept = rpg.learn(files, settings, widths, old, title, lambda names: rpg.code_names(names, data, root, [], code))
    window, longest = settings["window"], settings["widths"]
    for kind in rpg.MESSAGES:  # a longer line of the author's is cut by the window
        longest[kind] = min(longest[kind], window[kind])
    if settings["help_rows"] == 1:  # a single line has the whole window; the engine squeezes a longer one, down to 60%
        longest["help"] = round(min(1.15 * max(longest["help"], window["help"]), window["help"] / 0.6), 2)
    if scripts:
        others = {piece for source in code for piece in rpg._pieces(source)}
        settings["vocab_leave"] = sorted({u.text for u in scripts.units.values() if u.text.strip() in others})
        files.append((full, scripts))
    output, _plugins = rpg.counted(folder, files, settings)
    in_code = len({s for source in code for s in sentences(source)})
    return rpg.Analysis(settings, output, unreadable, kept, settings["font_name"] if font else None, 0, in_code,
                        rpg.to_type(data, system))


def _fitted(settings, version, root, folder, sources):
    """The settings with the font, its size and the width of the screen that the scripts choose."""
    size, screen = ([int(m.group(1)) for text in sources for m in regex.finditer(text)][-1:]
                    for regex in (_FONT_SIZE, _RESIZE))
    size = size[0] if size and 8 <= size[0] <= 100 else settings["font_size"]
    wider = screen[0] - _SCREEN if screen and version != XP and 320 <= screen[0] <= 4096 else 0
    font, name = _font(root, sources, version)
    if font and not os.path.isabs(font):
        font = rpg._relative(os.path.join(root, *font.split("/")), folder)
    letters = size / (_cell(_whole_path(folder, font)) if font else _CELL)  # the size of the letters (em) in pixels
    widths = {k: round((w * settings["font_size"] / _CELL + wider) / letters, 2)
              for k, w in settings["window"].items()}
    return dict(settings, font=font, font_name=name, font_size=size, window=widths, widths=dict(widths),
                join={k: int(2 * w) for k, w in widths.items()})
