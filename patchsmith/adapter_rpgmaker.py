"""RPG Maker MV and MZ: the texts of the data files (www/data/*.json in MV, data/*.json in MZ).

The data mixes the player's texts with names the game looks things up by (pictures, sounds, plugin commands,
scripts), so nothing is guessed: only the fields and the event commands listed here are translated.

- Events (maps, common events, enemy groups): messages (101 with its 401 lines), scrolling texts (105 with its 405
  lines), choices (102, with the label of their 402 branches, which the engine does not compare: it uses the position),
  the speaker's name of MZ (fifth parameter of 101), changes of name, nickname and profile (320, 324, 325).
- Database: names, descriptions and battle messages of items, weapons, armor, skills, states, classes, enemies and
  actors; the map's name shown on entering; in System.json the currency, the menu words and the types.
- What the plugins show (rpgmaker_plugins): their parameters in js/plugins.js, the arguments of their commands (357, and
  356 for a few), their own data files; only what is surely a text for the player.
Never: scripts (355, 655), the other plugin commands (657 too), comments (108, 408), notes, names of switches, variables
and events, files, the code of the plugins.
The older versions (XP, VX, VX Ace) keep the same things in another format: adapter_rgss, built on this module.

Messages: the editor makes one command per line and the engine does not wrap by itself. The lines are joined into
sentences (join_lines), translated whole and wrapped again (wrap) to the longest line the game itself uses for that
kind of message, measured with the widths of the game's font; so the number of 401 commands may change. The engine
shows four lines at a time and opens a new page for the others, with the same face.

Names a plugin or a script may look up (written between quotes in js/, or in commands and notes: code_names; in the
plugins' own data files, or equal to the name of a picture or of a sound: rpgmaker_plugins) stay in the original. The
file is rewritten by replacing only the texts (RpgMakerFile.serialize): everything else stays identical byte by byte,
line layout included, and the result is read back and compared before writing it.
"""
import collections
import copy
import hashlib
import json
import mmap
import os
import re
import struct
import unicodedata
import zipfile

from . import font_unity, interruption, names as game_names, typed_words
from .adapter_webjson import MARKER

CORES = {"rpg_core.js": "MV", "rmmz_core.js": "MZ"}  # the file of the engine that tells the version
BROWSER = tuple(CORES.values())  # the versions whose letters are drawn by a browser, also with a font of Windows
RUBY_DATA = (".rxdata", ".rvdata", ".rvdata2")  # the data of XP, VX and VX Ace (adapter_rgss)
MAX_DEPTH = 8  # folders below the chosen one where the game is looked for
NESTED = ("www", "app", "resources", "package.nw")  # folders that hold the game's files, below its program
_MAP = re.compile(r"map\d+\.json$", re.I)
# {file: ((field, kind), ...)} of the database: every other field stays as it is
_NAMED = (("name", "name"), ("description", "help"))
DATABASE = {
    "actors.json": (("name", "actor"), ("nickname", "nickname"), ("profile", "help")),
    "classes.json": (("name", "name"),),
    "skills.json": _NAMED + (("message1", "battle"), ("message2", "sentence")),
    "items.json": _NAMED,
    "weapons.json": _NAMED,
    "armors.json": _NAMED,
    "enemies.json": (("name", "name"),),
    "states.json": (("name", "name"),) + tuple(("message%d" % n, "battle") for n in (1, 2, 3, 4)),
}
FILES = tuple(DATABASE) + ("commonevents.json", "troops.json", "system.json")
_TYPES = ("elements", "skillTypes", "weaponTypes", "armorTypes", "equipTypes")
MESSAGES = ("message", "face", "scroll")  # kinds made of several commands (one per line)
# a plugin may look for them by name (code_names)
GUARDED = ("name", "type", "choice", "speaker", "box", "place", "actor", "nickname")
# commands whose text is code or data for the plugins: never translated, and searched for names, like the comments (111
# also compares an actor's name; 45 is a script in the route an event always follows)
_CODE_COMMANDS = (45, 111, 122, 205, 209, 355, 356, 357, 505, 509, 655, 657)  # 209, 509: movement routes of XP
MESSAGE_ROWS = 4  # the engine opens a new page beyond them
HELP_ROWS = 2  # the rows of the description window: the others would not be seen
ICON = 36  # pixels taken by an icon (\I[n]) in a line: 32 and the space around it
# choices the plugins write between quotes as their own labels: the engine goes by position, they are translated
_PLAIN_CHOICES = {"yes", "no", "ok", "okay", "cancel", "back", "buy", "sell", "save", "exit", "leave", "quit",
                  "はい", "いいえ", "キャンセル", "是", "否", "取消", "예", "아니오", "아니요", "취소", "oui", "non",
                  "ja", "nein", "sí", "si", "sim", "não", "да", "нет"}
_ABBREVIATION = re.compile(r"(?:[A-Z]{1,3}|EXP|Exp|Lv|LV)\.?$")  # HP, MP, G...: the same in every language

# \C[2]  \c[\v[1]]  \n<Name>  \FS[20]  \{  \.  \!  <tag>
CODE = re.compile(r"\\(?:[A-Za-z]+(?:<[^<>\n]*>|\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\])?|[^A-Za-z\s])|<[^<>\n]{1,80}>")
_PIECE = re.compile(r"(%s)|([ \t\u3000]+)|(.)" % CODE.pattern, re.S)
_NAMED_CODE = re.compile(r"\\([A-Za-z]+)(?:\[(.*)\])?$")
_IDEOGRAPH = re.compile("[\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f]")
_FULL_WIDTH = re.compile("[\u3000-\u303f\uff01-\uff65]")  # Japanese and Chinese punctuation
_LETTER = re.compile(r"[^\W\d_]")
_HYPHENATED = re.compile(r"[^\W\d_]-$")  # "well-", with "known" on the next line
_NO_START = set("、。，．・：；？！゛゜ヽヾゝゞ々ー）」』】〕〉》’”…‥～♪ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ!?),.:;]}%~")
_NO_END = set("（「『【〔〈《‘“([{")
_THAI_NO_START, _THAI_NO_END = set("ะาำๅๆฯ"), set("เแโใไ")  # vowels written after and before their consonant
_SENTENCE_END = re.compile(r"[.!?…:;。！？：」』】）♪~～\"”»)\]*]\s*$")
_BULLET = re.compile(r"\s*(?:[-•*・●○■□◆◇▶→※+]|\d{1,2}[.)])\s*\S")
_DIVIDER = re.compile(r"\s*[-=─—*#_~+/]{2,}")  # "-----Weapons-----": a title in the editor's list
# conditions the choice plugins write after the text: "Open if(s[1])", "Open en(v[2]>3)"
_CONDITION = re.compile(r"\s*(?<![A-Za-z])(?:if|en)\s*\((?=[^\n]*[\[\]<>=$!])[^\n]*\)\s*$")
# control characters and halves of a character: a broken text, left as it is
_BROKEN = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff]")
_BREAK_TAG = re.compile(r"<(?:br|line break)>", re.I)
_WRAP_TAG = re.compile(r"<wordwrap>", re.I)

# \n<Eileen>, and \nc<Eileen>, \nr<Eileen>...: the box with the name, in the middle, on the right
_NAME_CODE = re.compile(r"\s*(?:\\(?!n[clr]?<)[A-Za-z]+(?:\[[^\]]*\]|<[^>]*>)?)*\\n[clr]?<([^<>\n]+)>", re.I)
_NAME_BOX = re.compile(r"(\\n[clr]?<)([^<>\n]+)(?=>)", re.I)  # the same, anywhere in the message

Unit = collections.namedtuple("Unit", "pos kind text lines groups tail")
Group = collections.namedtuple("Group", "text first hang")  # a sentence of a message, with its indentation


class RpgMakerError(ValueError):
    """The file cannot be read (encrypted, not JSON) or the rewritten one does not match."""


# --- finding the game ------------------------------------------------------------------------------------------------

def roots(folder):
    """[(folder with js/ and data/, "MV" or "MZ")] of the RPG Maker games in the folder: www/ in the games made with
    MV, the game's folder itself in those made with MZ."""
    found = []
    base = os.path.abspath(folder)
    for root, dirs, files in os.walk(base):
        depth = 0 if root == base else os.path.relpath(root, base).count(os.sep) + 1
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in ("node_modules", "locales")) \
            if depth <= MAX_DEPTH else []
        if os.path.basename(root).lower() != "js":
            continue
        version = next((v for f, v in CORES.items() if f in [x.lower() for x in files]), None)
        if version:
            found.append((os.path.dirname(root), version))
    return found


def main_root(found, folder):
    """Among several (see roots), the game itself if the others are copies next to it (e.g. "www - Copy"): the only one
    in the place where the program looks for it. None if it cannot be told: several games."""
    def in_place(root):
        rel = os.path.relpath(root, os.path.abspath(folder))
        return rel == "." or all(p.lower() in NESTED for p in rel.split(os.sep))
    place = [f for f in found if in_place(f[0])]
    return place[0] if len(place) == 1 else None


def data_files(root):
    """The paths (relative to 'root', with /) of the data files with texts: database first, then the maps in order."""
    folder = next((os.path.join(root, d) for d in os.listdir(root)
                   if d.lower() == "data" and os.path.isdir(os.path.join(root, d))), None)
    if folder is None:
        return []
    names = [n for n in os.listdir(folder) if MARKER not in n and (n.lower() in FILES or _MAP.match(n))]
    names.sort(key=lambda n: (FILES.index(n.lower()) if n.lower() in FILES else len(FILES), n.lower()))
    return [os.path.basename(folder) + "/" + n for n in names]


def packed(folder):
    """The name of the file the whole game is packed in (package.nw, or a single .exe), or None. Only the list of the
    names is read: a zip after the program, or the list of files of the packer (Enigma Virtual Box)."""
    base = os.path.abspath(folder)
    folders = [base] + [os.path.join(base, d) for d in sorted(os.listdir(base)) if os.path.isdir(os.path.join(base, d))]
    for d in folders:
        try:
            found = sorted(os.listdir(d))
        except OSError:
            continue
        for name in found:
            path = os.path.join(d, name)
            if name.lower().endswith((".nw", ".exe")) and os.path.isfile(path) and _contains_engine(path):
                return os.path.relpath(path, base).replace(os.sep, "/")
    return None


def _contains_engine(path):
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                return any(n.lower().endswith(tuple("js/" + c for c in CORES)) for n in z.namelist())
        with open(path, "rb") as f:
            if not path.lower().endswith(".exe") or b".enigma" not in f.read(4096):
                return False
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
                return any(data.find(c.encode("utf-16-le")) >= 0 for c in CORES)
    except (OSError, ValueError, zipfile.BadZipFile, NotImplementedError):
        return False


def original_path(path):
    """The path to read the original texts from: PatchSmith's backup if the file is the one PatchSmith wrote, the file
    itself otherwise (never translated, or replaced by an update of the game)."""
    from . import project
    backup = path + project.BACKUP_SUFFIX
    info = project.read_info(path) if os.path.exists(backup) else None
    if info:
        with open(path, "rb") as f:
            current = hashlib.sha256(f.read()).hexdigest()
        if current == info.get("original_hash") or current in info.get("written_hashes", ()):
            return backup
    return path


# --- text: codes, joining the lines, wrapping ------------------------------------------------------------------------

def visible(text):
    """The text without the codes the engine or its plugins remove."""
    return CODE.sub("", text)


def _has_words(text):
    """True if there is something to translate: letters outside the codes (a single Latin letter is not enough)."""
    letters = _LETTER.findall(visible(text))
    return len(letters) > 1 or any(ord(c) > 0x2E7F for c in letters)


def ideographic(text):
    """True if the text is mostly Japanese or Chinese (written without spaces; Korean has them)."""
    letters = _LETTER.findall(visible(text))
    return bool(letters) and 2 * len(_IDEOGRAPH.findall("".join(letters))) >= len(letters)


def length(text):
    """The length in characters as they appear on the line: the wide ones (Japanese, Chinese, Korean) count as two."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in visible(text))


def _spaced(before, after, full=True):
    """The two lines one after the other: with a space, except between Japanese or Chinese characters. full: the first
    line reached the edge of the window; if not, those characters get their own wide space, because the author may
    have ended a sentence there without punctuation."""
    a, b = visible(before)[-1:], visible(after)[:1]
    if b.islower() and _HYPHENATED.search(visible(before)):
        return before + after
    glued = a and b and all(map(_solid, (a, b)))
    return before + (("" if full or a in _NO_START else "\u3000") if glued else " " if before and after else "") + after


def _continues(before, after, first, longest, limit):
    """True if 'after' goes on with the sentence of 'before' (the editor's lines are broken by hand, because the engine
    does not do it), False if the line was ended on purpose: a name, an item of a list, a sentence on its own."""
    a, b = visible(before).strip(), visible(after).strip()
    if not a or not b or _BULLET.match(b) or "\\px" in after.lower() or "\\py" in after.lower():
        return False
    la = length(a)
    if ideographic(before + after):
        if _SENTENCE_END.search(a) or b[0] in "「『（【":
            return False
        return a[-1] in "、，," or not (la < 0.6 * longest or first and la <= 16 and la < 0.7 * longest)
    if a[-1] in ",-–—" or b[0].islower() and not (first and la <= 12 and la < 0.4 * longest):
        return True
    if not _SENTENCE_END.search(a):
        return la >= 0.6 * longest and longest >= 0.6 * limit
    # a new sentence: on its own line on purpose if its first word would have fitted on the line before
    return la + 1 + length(b.split()[0]) > limit


def join_lines(lines, limit):
    """[Group] of the message's sentences, from the lines written in the editor; 'limit': the longest line, in
    characters (see _continues). The indentation of the lines is kept apart, to put it back when wrapping."""
    longest = max(map(length, lines), default=0)
    groups = []
    for i, line in enumerate(lines):
        core = line.strip()
        indent = line[:len(line) - len(line.lstrip())] if core else ""
        if i and groups and _continues(lines[i - 1], line, i == 1, longest, limit):
            last = groups[-1]
            text = _spaced(last.text, core, length(lines[i - 1]) >= 0.6 * limit)
            groups[-1] = Group(text, last.first, indent if last.hang is None else last.hang)
        else:
            groups.append(Group(core, indent, None))
    return groups


class Ruler:
    """Measures a text as the game draws it, in units of the size of its font. widths: {character: width} of the font
    (see font_unity.ttf_advances); without it half a unit per letter and one per ideograph. Codes take no space, except
    icons, names of the actors, variables and the currency; \\{ \\} and \\FS change the size of what follows. In XP, VX
    and VX Ace only a backslash begins a code: "<Guard>" is drawn as it is written."""

    def __init__(self, settings=None, widths=None):
        settings = settings or {}
        self.widths = widths or {}
        self.size = settings.get("font_size") or 28
        self.actors = settings.get("actors") or {}
        self.currency = settings.get("currency") or "G"
        self.tags = settings.get("version", "MV") in BROWSER
        self.icon = (ICON if self.tags else 24) / self.size
        self.step = (12, 96, 24) if self.tags else (8, 64, 16)  # of \\{ and \\}, and the engine's limits (VX Ace)

    def char(self, c):
        if c in self.widths:
            return self.widths[c]
        return 1.0 if unicodedata.east_asian_width(c) in "WF" else 0.0 if unicodedata.combining(c) else 0.5

    def plain(self, text):
        return sum(map(self.char, text))

    def code(self, code, scale):
        """(width, new scale) of a code."""
        if code in ("\\{", "\\}"):  # some pixels more or less, between the engine's limits
            (step, high, low), size = self.step, scale * self.size
            size += step if code == "\\{" and size <= high else -step if code == "\\}" and size >= low else 0
            return 0.0, size / self.size
        if code == "\\\\":
            return self.char("\\") * scale, scale
        if code[0] == "<" and not self.tags:
            return self.plain(code) * scale, scale
        m = _NAMED_CODE.match(code)
        name, value = (m.group(1).upper(), m.group(2)) if m else ("", None)
        if name == "I" and value is not None:
            return self.icon, scale
        if name == "FS" and value and value.isdigit() and int(value):
            return 0.0, int(value) / self.size
        if name == "FR":
            return 0.0, 1.0
        if name in ("N", "P") and value is not None:
            actor = self.actors.get(value) if name == "N" else None
            return (self.plain(actor) if actor else 4.0) * scale, scale
        if name == "V" and value is not None:
            return 3 * self.char("0") * scale, scale
        if name == "G":
            return self.plain(self.currency) * scale, scale
        return 0.0, scale

    def text(self, text, scale=1.0):
        """(width, scale at the end) of a line."""
        total = 0.0
        for m in _PIECE.finditer(text):
            if m.group(1):
                width, scale = self.code(m.group(1), scale)
                total += width
            else:
                total += self.plain(m.group()) * scale
        return total, scale


def _solid(c):
    """True for the characters that can start a new line without a space before (Japanese and Chinese)."""
    return bool(_IDEOGRAPH.match(c) or _FULL_WIDTH.match(c))


def _atoms(text):
    """[(spaces before, piece)]: the pieces of the text that must stay on the same line (words with their codes;
    single characters in Japanese and Chinese, with the punctuation that cannot start or end a line)."""
    atoms, spaces, previous = [], "", ""  # previous: the last visible character of the current piece
    for m in _PIECE.finditer(text):
        piece = m.group()
        if m.group(2):
            spaces += piece
            continue
        glued = atoms and (not spaces or len(piece) == 1 and piece in "?!:;»" and spaces == " ")
        if glued and not m.group(1) and previous and (_solid(previous) or _solid(piece)):
            glued = piece in _NO_START or previous in _NO_END
        if glued:
            atoms[-1][1] += spaces + piece
        else:
            atoms.append([spaces, piece])
            previous = ""
        spaces = ""
        if not m.group(1):
            previous = piece
    return atoms


def _parts(piece, room, ruler, scale):
    """A piece wider than a whole line in parts that fit: Thai has no spaces between the words, and what goes past the
    edge of the window is not seen. An accent or a vowel is never separated from its letter."""
    groups, previous = [], ""  # what must stay together: a letter with its codes, accents and vowels
    for m in _PIECE.finditer(piece):
        c = m.group()
        if groups and (m.group(1) or unicodedata.category(c)[0] == "M" or c in _NO_START or c in _THAI_NO_START
                       or previous in _NO_END or previous in _THAI_NO_END):
            groups[-1] += c
        else:
            groups.append(c)
        previous = "" if m.group(1) else c
    parts, used = [""], 0.0
    for group in groups:
        size, scale = ruler.text(group, scale)
        if parts[-1] and used + size > room:
            parts.append("")
            used = 0.0
        parts[-1] += group
        used += size
    return parts


def wrap(text, width, ruler, first="", hang="", scale=1.0):
    """([lines], scale at the end) of the text on lines no wider than 'width' (a single longer word is divided).
    first, hang: indentation of the first line and of the following ones."""
    lines, current, used, empty = [], first, ruler.text(first)[0], True
    pieces = collections.deque(_atoms(text))
    while pieces:
        spaces, piece = pieces.popleft()
        size, after = ruler.text(piece, scale)
        if size > width + 0.01:
            parts = _parts(piece, width - ruler.text(hang)[0], ruler, scale)
            pieces.extendleft(["", p] for p in reversed(parts[1:]))
            piece = parts[0]
            size, after = ruler.text(piece, scale)
        gap = ruler.plain(spaces) * scale
        if not empty and used + gap + size > width + 0.01:
            lines.append(current)
            current, used, empty = hang, ruler.text(hang)[0], True
        if empty:
            gap, spaces = 0.0, ""
        current, used, scale = current + spaces + piece, used + gap + size, after
        empty = False
    lines.append(current)
    return lines, scale


# --- one data file ---------------------------------------------------------------------------------------------------

def _defaults(version, system=None):
    """Font size and widths (in units of the font size) of the engine's windows; MZ keeps them in System.json."""
    advanced = (system or {}).get("advanced") if version == "MZ" else None
    advanced = advanced if isinstance(advanced, dict) else {}

    def number(key, default):
        v = advanced.get(key)
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else default
    if version == "MZ":
        size = number("fontSize", 26)
        inner = number("uiAreaWidth", 816) - 8 - 24
        pixels = {"message": inner - 4, "face": inner - 164, "scroll": inner - 16, "help": inner - 16}
    else:
        size = 28
        pixels = {"message": 780, "face": 612, "scroll": 768, "help": 768}
    return size, {k: round(v / size, 2) for k, v in pixels.items()}


def default_settings(version="MV", system=None):
    """The settings of a game nothing else is known about (see analyse)."""
    size, widths = _defaults(version, system)
    return {"version": version, "font": "", "font_size": size, "window": widths, "widths": widths,
            "join": {k: int(2 * w) for k, w in widths.items()}, "message_rows": MESSAGE_ROWS, "help_rows": HELP_ROWS,
            "word_wrap": "", "help_wrap": False, "keep": [], "names": [], "actors": {}, "currency": "G",
            "boxes": None}  # boxes: the names to translate inside \n<...> (None: not known yet, all)


class RpgMakerFile:
    """A data file: its texts (texts), and the file rewritten with the translations (arrange, serialize)."""
    database = DATABASE
    first_line = False  # XP: the command 101 has the first line of the message itself
    margin = 0.85  # how close to the edge of the window the game's lines must be, to use what is left (see arrange)
    # why the project leaves in the original a translation that 'arrange' does not accept
    refusal = "too long: it doesn't fit in the rows of the game's description window"

    def __init__(self, path, settings=None, name=None):
        """name: the name the file has in the game, if 'path' is its backup."""
        with open(path, "rb") as f:
            raw = f.read()
        self.name = (name or os.path.basename(path)).lower()
        self.settings = settings or default_settings()
        self.bom = raw.startswith(b"\xef\xbb\xbf")
        try:
            self.text = raw[3 if self.bom else 0:].decode("utf-8")
            self.data = json.loads(self.text, strict=False)
        except (ValueError, RecursionError) as e:
            raise RpgMakerError("not readable as RPG Maker data (%s)" % str(e)[:80]) from e
        if not self._shape():
            raise RpgMakerError("not in the form of RPG Maker data")
        # a file saved with \u3042 instead of the characters keeps them that way
        self.ascii = self.text.isascii() and re.search(r"\\u[0-9a-fA-F]{4}", self.text) is not None
        self.read_units(self.settings)

    def read_units(self, settings):
        """Reads the texts (self.units, {position: Unit}) with these settings."""
        self.settings = settings
        self.keep = set(settings.get("keep") or ())
        self._said = {}  # {position of a message: name of who says it}
        self.units = {u.pos: u for u in self._units()}

    def said(self):
        """[(text, name)] of the messages with the name of who speaks (speakers.py): the field of MZ, or the codes of
        Yanfly's and VisuStella's plugins at the start of the message."""
        output = []
        for pos, u in self.units.items():
            m = _NAME_CODE.match(u.text) if u.kind in MESSAGES else None
            name = self._said.get(pos) or (m.group(1) if m else None)
            if name:
                output.append((u.text, name))
        return output

    def actors(self):
        """{number: name} of the characters of the party (\\N[1] in the messages)."""
        return {int(i): name for i, name in (self.settings.get("actors") or {}).items() if i.isdecimal()}

    def _shape(self):
        if self.name == "system.json":
            return isinstance(self.data, dict) and isinstance(self.data.get("terms"), dict)
        if _MAP.match(self.name):
            return isinstance(self.data, dict) and isinstance(self.data.get("events"), list)
        return isinstance(self.data, list)

    def texts(self):
        """[(position, text)]: every text once per position; the paragraphs of a message are separated by \\n."""
        return [(pos, u.text) for pos, u in self.units.items()]

    def key_of(self, pos):
        """Where the text is, as a hint for the translator (e.g. 'items.name'); None for the dialogues."""
        kind = self.units[pos].kind
        if kind in ("plugin", "command"):
            return rpgmaker_plugins.hint(pos, kind)
        if kind in MESSAGES or kind == "choice":
            return None
        if kind in ("speaker", "box") or "parameters" in pos:
            return {"nickname": "actors.nickname", "help": "actors.profile"}.get(kind, "actors.name")
        words = [k for k in pos if isinstance(k, str)]
        return ".".join([self.name.rsplit(".", 1)[0] if not _MAP.match(self.name) else "map"] + words[-2:])

    def engine_words(self):
        """The texts of the menus, the battle messages and the types of System.json (see rpgmaker_terms), also those
        that stay as they are in the file because the game looks them up: they are translated on the screen."""
        if self.name != "system.json":
            return []
        keep, self.keep = self.keep, set()
        try:
            return [u.text for u in self._system()]
        finally:
            self.keep = keep

    # --- which texts -------------------------------------------------------------------------------------------------

    def _units(self):
        if self.name in self.database:
            for i, record in enumerate(self.data):
                for field, kind in self.database[self.name] if isinstance(record, dict) else ():
                    if not (field == "name" and _DIVIDER.match(str(record.get(field)))):
                        yield from self._simple((i, field), record.get(field), kind)
        elif self.name == "system.json":
            yield from self._system()
        elif self.name == "commonevents.json":
            for i, event in enumerate(self.data):
                if isinstance(event, dict):
                    yield from self._commands((i, "list"), event.get("list"))
        else:
            if isinstance(self.data, dict):
                yield from self._simple(("displayName",), self.data.get("displayName"), "place")
            events, base = (self.data, ()) if isinstance(self.data, list) else (self.data["events"], ("events",))
            for i, event in enumerate(events):
                pages = event.get("pages") if isinstance(event, dict) else None
                for j, page in enumerate(pages if isinstance(pages, list) else ()):
                    if isinstance(page, dict):
                        yield from self._commands(base + (i, "pages", j, "list"), page.get("list"))

    def _system(self):
        terms = self.data["terms"]
        yield from self._simple(("currencyUnit",), self.data.get("currencyUnit"), "short")
        for group in ("basic", "params", "commands"):
            values = terms.get(group)
            for i, v in enumerate(values if isinstance(values, list) else ()):
                yield from self._simple(("terms", group, i), v, "sentence" if group == "commands" else "short")
        messages = terms.get("messages")
        for key, v in (messages.items() if isinstance(messages, dict) else ()):
            yield from self._simple(("terms", "messages", key), v, "sentence")
        for group in _TYPES:
            values = self.data.get(group)
            for i, v in enumerate(values if isinstance(values, list) else ()):
                yield from self._simple((group, i), v, "type")

    def _simple(self, pos, value, kind):
        """The unit of a text made of a single value; nothing if there is nothing to translate."""
        if not isinstance(value, str) or not _has_words(value) or _BROKEN.search(value):
            return
        if kind == "help":
            yield self._several(pos, kind, value.split("\n"))
            return
        tail = _CONDITION.search(value) if kind == "choice" else None
        tail = tail.group() if tail else ""
        value = value[:len(value) - len(tail)]
        text = value.strip()
        if text in self.keep and kind in GUARDED and not (kind == "choice" and text.lower() in _PLAIN_CHOICES):
            return
        if not _has_words(value) or kind == "short" and _ABBREVIATION.match(text):
            return
        yield Unit(pos, kind, value, [value], None, tail)

    def _several(self, pos, kind, lines):
        """The unit of a text on several lines, joined into sentences (or whole, if the game wraps by itself)."""
        if self._wrapped(kind, "\n".join(lines)):
            text = ""
            for line in lines:  # with word wrap on, the plugin throws the line breaks away: so are they read here
                text = _spaced(text, line.strip()) if line.strip() else text
            return Unit(pos, kind, text, lines, None, "")
        groups = join_lines(lines, (self.settings.get("join") or {}).get(kind) or 50)
        return Unit(pos, kind, "\n".join(g.text for g in groups), lines, groups, "")

    def _wrapped(self, kind, text):
        """True if a plugin of the game wraps this text by itself (Yanfly's and VisuStella's Message Core)."""
        if _WRAP_TAG.search(text):
            return True
        return bool(self.settings.get("help_wrap")) if kind == "help" else \
            self.settings.get("word_wrap") == "on" and kind != "scroll"

    def _commands(self, path, commands):
        if not isinstance(commands, list):
            return
        i = 0
        while i < len(commands):
            code, values = _command(commands[i])
            here = path + (i, "parameters")
            i += 1
            speaker = values[4] if code == 101 and self.settings.get("version") == "MZ" and len(values) > 4 and \
                isinstance(values[4], str) else None
            if code == 101 and self.settings.get("version") == "MZ" and len(values) > 4:
                yield from self._simple(here + (4,), values[4], "speaker")
            if code in (101, 105):
                lines, start = ([values], i - 1) if self.first_line and code == 101 else ([], i)
                while i < len(commands) and _command(commands[i])[0] == code + 300:
                    lines.append(_command(commands[i])[1])
                    i += 1
                if lines and all(len(v) > 0 and isinstance(v[0], str) for v in lines):
                    kind = "scroll" if code == 105 else "face" if values and values[0] and not self.first_line else \
                        "message"
                    rows = "\n".join(v[0] for v in lines)
                    if _has_words(rows) and not _BROKEN.search(rows):
                        if speaker:
                            self._said[path + (start,)] = speaker
                        yield self._several(path + (start,), kind, rows.split("\n"))
                    yield from self._name_boxes(path + (start,), rows)
            elif code == 102 and values and isinstance(values[0], list):
                for n, choice in enumerate(values[0]):
                    yield from self._simple(here + (0, n), choice, "choice")
            elif code in (320, 324, 325) and len(values) > 1:
                yield from self._simple(here + (1,), values[1],
                                        {320: "actor", 324: "nickname", 325: "help"}[code])
            elif code in (356, 357) and self.settings.get("plugins"):
                yield from rpgmaker_plugins.command_units(self.settings["plugins"], here, code, values)

    def _name_boxes(self, pos, rows):
        """The units of the names inside the codes of a message (\\n<Old Man>), without the codes at their ends."""
        wanted = self.settings.get("boxes", ())
        for name in dict.fromkeys(m.group(2) for m in _NAME_BOX.finditer(rows)) if wanted is None or wanted else ():
            for unit in self._simple(pos + ("box", name), name, "box"):
                start, end = _without_edges(name)
                if wanted is None or name[start:end] in wanted:
                    yield unit._replace(text=name[start:end])

    def _count(self, pos):
        """How many commands (lines of the editor) a message is made of."""
        commands, start = _at(self.data, pos[:-1]), pos[-1]
        code, n = _command(commands[start])[0], 1
        while start + n < len(commands) and _command(commands[start + n])[0] == code:
            n += 1
        return n

    # --- the translation in the form of the game ---------------------------------------------------------------------

    def arrange(self, pos, translated, ruler):
        """The translation as it goes in the file: a list of lines for the messages, a string for the others; None if
        it does not fit where the game shows it (the description window has a fixed number of rows)."""
        unit = self.units[pos]
        if unit.kind in ("plugin", "command"):
            return rpgmaker_plugins.arrange(unit, translated, ruler)
        if unit.kind == "box":  # (these characters would end the code before the name does)
            start, end = _without_edges(pos[-1])
            return None if re.search(r"[<>\n]", translated) else pos[-1][:start] + translated.strip() + pos[-1][end:]
        if unit.kind not in MESSAGES and unit.kind != "help":
            if unit.kind == "battle" and self.settings.get("version") != "MZ" and ideographic(unit.text) and \
                    not ideographic(translated):
                translated = " " + translated.lstrip()  # written right after the name (not in MZ): "Harold attacks!"
            return translated + unit.tail
        width = self._width(unit)
        if unit.groups is None:  # the game wraps by itself
            if max(ruler.text(word)[0] for word in translated.split(" ")) > width:
                # only at the spaces, though, and Japanese, Chinese and Thai have none: the breaks are put here
                translated = "<br>".join("<br>".join(wrap(part.strip(), width, ruler)[0])
                                         for part in _BREAK_TAG.split(translated))
            return [translated] if unit.kind != "help" else translated
        paragraphs = translated.split("\n")
        rows = self._rows(unit.groups, paragraphs, width, ruler)
        limit = self._limit(unit)
        if unit.kind != "scroll" and len(rows) > limit >= len(unit.lines):
            window = (self.settings.get("window") or {}).get(unit.kind) or width
            if width < window <= width / self.margin:  # the game stops a little before the edge of the engine's window
                width = window
                rows = self._rows(unit.groups, paragraphs, width, ruler)
            if len(rows) > limit:
                rows = self._tighter(unit, paragraphs, width, ruler, limit) or rows
        if unit.kind == "help":
            if len(rows) > limit:
                if not ideographic(unit.text) or ideographic(translated):
                    return None
                rows = _shortened(rows, limit, width, ruler)  # better than a description nobody can read
            return "\n".join(rows)
        if self.settings.get("word_wrap") == "mixed":  # wrap turned on now and then: the plugin joins the lines
            rows = [r + " " for r in rows[:-1]] + rows[-1:]
        return rows

    def _width(self, unit):
        return (self.settings.get("widths") or {}).get(unit.kind) or 27.0

    def _limit(self, unit):
        """How many rows the game shows at a time for this text."""
        if unit.kind != "help":
            return self.settings.get("message_rows") or MESSAGE_ROWS
        return max(self.settings.get("help_rows") or HELP_ROWS, len(unit.lines))

    def room(self, pos, ruler):
        """About how many characters fit in the rows of a description (to ask the translator for a shorter one)."""
        sample = "etaoinshrdlu" + "  "  # the commonest letters, with the spaces between the words
        unit = self.units[pos]
        if unit.kind == "box":
            return None
        return int(0.95 * self._limit(unit) * self._width(unit) * len(sample) / (ruler.plain(sample) or 1))

    @staticmethod
    def _rows(groups, paragraphs, width, ruler):
        rows, scale = [], 1.0
        for g, text in zip(groups, paragraphs):
            if not text.strip():
                rows.append("")
                continue
            lines, scale = wrap(text.strip(), width, ruler, g.first, g.first if g.hang is None else g.hang, scale)
            rows += lines
        return rows

    def _tighter(self, unit, paragraphs, width, ruler, limit):
        """The rows within the limit, giving up first the empty lines and then the line breaks between sentences (not
        after the speaker's name, nor in a list); None if there is no way."""
        pairs = [(g, t.strip()) for g, t in zip(unit.groups, paragraphs) if t.strip()]
        rows = self._rows([g for g, _ in pairs], [t for _, t in pairs], width, ruler)
        if len(rows) <= limit:
            return rows
        merged = []
        for g, t in pairs:
            title = len(merged) == 1 and not re.search(r"[.!?…。！？]\s*$", visible(merged[0][0].text))
            if merged and not title and not _BULLET.match(visible(g.text)):
                merged[-1] = (merged[-1][0], _spaced(merged[-1][1], t))
            else:
                merged.append((g, t))
        rows = self._rows([g for g, _ in merged], [t for _, t in merged], width, ruler)
        return rows if len(rows) <= limit else None

    # --- writing -----------------------------------------------------------------------------------------------------

    def _changes(self, replacements):
        """({path of a value: new text}, {position of a message: [lines]}) from {position: what arrange returned},
        with the labels of the branches of the translated choices."""
        values, messages, boxes = {}, {}, {}
        for pos, new in replacements.items():
            if self.units[pos].kind == "box":
                boxes.setdefault(pos[:-2], {})[pos[-1]] = new
                continue
            if self.units[pos].kind in MESSAGES:
                messages[pos] = new
                continue
            values[pos] = new
            if self.units[pos].kind == "choice":
                label = self._branch(pos)
                if label:
                    values[label] = new
        for pos, names in boxes.items():  # in the new lines of the message, or in those it has
            lines = messages.get(pos) or [_command(_at(self.data, pos[:-1] + (pos[-1] + i,)))[1][0]
                                          for i in range(self._count(pos))]
            messages[pos] = [_NAME_BOX.sub(lambda m: m.group(1) + names.get(m.group(2), m.group(2)), line)
                             for line in lines]
        return rpgmaker_plugins.folded(self.data, values), messages

    def _branch(self, pos):
        """The path of the label of the choice's branch (command 402), if the editor wrote there the same text."""
        commands, start, n = _at(self.data, pos[:-4]), pos[-4], pos[-1]
        original = _at(self.data, pos)
        indent = commands[start].get("indent")
        for i in range(start + 1, len(commands)):
            code, values = _command(commands[i])
            if code is None or commands[i].get("indent") != indent:
                continue
            if code == 402 and len(values) > 1 and values[0] == n:
                return pos[:-4] + (i, "parameters", 1) if values[1] == original else None
            if code == 404:
                break
        return None

    def serialize(self, replacements):
        """The bytes of the file with the translations ({position: what arrange returned}). Raises RpgMakerError if the
        result, read back, is not the original data with only those texts changed."""
        values, messages = self._changes(replacements)
        wanted = set(values)
        for pos in messages:
            for i in range(self._count(pos)):
                wanted |= {pos[:-1] + (pos[-1] + i,), pos[:-1] + (pos[-1] + i, "parameters", 0)}
            if pos[-1]:
                wanted.add(pos[:-1] + (pos[-1] - 1,))
        where = _locate(self.text, wanted)
        edits = [where[p] + (self._quoted(new),) for p, new in values.items()]
        for pos, lines in messages.items():
            edits += self._message_edits(pos, lines, where)
        output, last = [], 0
        for start, end, new in sorted(edits):
            output += [self.text[last:start], new]
            last = end
        text = "".join(output) + self.text[last:]
        try:
            reread = json.loads(text, strict=False)
        except ValueError as e:
            raise RpgMakerError("the rewritten file is not valid") from e
        if reread != self._expected(values, messages) or \
                self._skeleton(reread) != self._skeleton(self.data):
            raise RpgMakerError("the rewritten file doesn't match the original")
        return self._encoded(text)

    def _encoded(self, text):
        return (b"\xef\xbb\xbf" if self.bom else b"") + text.encode("utf-8")

    def _quoted(self, value):
        return json.dumps(value, ensure_ascii=self.ascii)

    def _message_edits(self, pos, lines, where):
        """[(start, end, new text)] that give a message its new lines: the commands already there are reused, the
        missing ones are copies of the last one (with the same separator), those left over are removed."""
        path, start, count = pos[:-1], pos[-1], self._count(pos)
        objects = [where[path + (start + i,)] for i in range(count)]
        strings = [where[path + (start + i, "parameters", 0)] for i in range(count)]
        edits = [strings[i] + (self._quoted(line),) for i, line in enumerate(lines[:count])
                 if line != _at(self.data, path + (start + i, "parameters", 0))]
        begin, end = objects[-1]
        if len(lines) > count:
            before = objects[-2][1] if count > 1 else where[path + (start - 1,)][1]
            separator, (a, b) = self.text[before:begin], strings[-1]
            edits.append((end, end, "".join(
                separator + self.text[begin:a] + self._quoted(line) + self.text[b:end] for line in lines[count:])))
        elif len(lines) < count:
            edits.append((objects[len(lines) - 1][1], end, ""))
        return edits

    def _expected(self, values, messages):
        """The data as it must be read back, built without the text of the file."""
        tiles = self.data.get("data") if isinstance(self.data, dict) else None  # many numbers: shared, not copied
        data = copy.deepcopy(self.data, {id(tiles): tiles})
        for path, new in values.items():
            _at(data, path[:-1])[path[-1]] = new
        for pos in sorted(messages, key=lambda p: p[-1], reverse=True):  # from the end: the others stay put
            commands, start, count = _at(data, pos[:-1]), pos[-1], self._count(pos)
            old = commands[start:start + count]
            commands[start:start + count] = [
                dict(old[min(i, count - 1)], parameters=[line] + old[min(i, count - 1)]["parameters"][1:])
                for i, line in enumerate(messages[pos])]
        return data

    def _skeleton(self, value, key=None):
        """The data without the texts that may change: everything else must be the same before and after."""
        if key == "data":  # the map's tiles: compared as they are, one by one it would take most of the time
            return value
        if isinstance(value, list):
            output, previous = [], None
            for v in value:
                code, values = _command(v)
                if code in (401, 405):
                    if code != previous:
                        output.append(code)
                elif code in (101, 102, 320, 324, 325, 402):
                    kept = {101: values[:4], 102: [len(values[0]) if values and isinstance(values[0], list) else None]
                            + values[1:]}.get(code, values[:1])
                    output.append([code, v.get("indent"), kept])
                elif code in (356, 357):
                    output.append([code, v.get("indent"), rpgmaker_plugins.command_shape(code, values)])
                else:
                    output.append(self._skeleton(v, key))
                previous = code
            return output
        if isinstance(value, dict):
            return {k: self._skeleton(v, k) for k, v in value.items()}
        if isinstance(value, str) and (key == "displayName" or self.name == "system.json" and (
                key in _TYPES + ("currencyUnit", "basic", "params", "commands")
                or key in (self.data["terms"].get("messages") or ()))):
            return 0
        if isinstance(value, str) and key in [f for f, _ in self.database.get(self.name, ())]:
            return 0
        return value


def _without_edges(name):
    """(start, end) of a name without the codes and the spaces before and after it ("\\c[2]Old Man\\c[0]")."""
    pieces = [m for m in _PIECE.finditer(name) if m.group(3)]
    return (pieces[0].start(), pieces[-1].end()) if pieces else (0, len(name))


def _command(value):
    """(code, parameters) of an event command, or (None, [])."""
    if isinstance(value, dict) and isinstance(value.get("parameters"), list) and \
            isinstance(value.get("code"), int):
        return value["code"], value["parameters"]
    return None, []


def _at(data, path):
    for k in path:
        data = data[k]
    return data


_SPACES = re.compile(r"[ \t\n\r]*")
_DECODER = json.JSONDecoder(strict=False)


def _locate(text, paths):
    """{path: (start, end)} in the text of the JSON of the wanted values: the others are skipped quickly."""
    tree, found = {}, {}
    for path in paths:
        node = tree
        for k in path:
            node = node.setdefault(k, {})

    def value(i, node, path):
        """Reads the value at i and returns where it ends."""
        start, opening = i, text[i]
        if not node or opening not in "{[":
            i = _DECODER.raw_decode(text, i)[1]
        else:
            i, n = _SPACES.match(text, i + 1).end(), 0
            while text[i] not in "]}":
                key = n
                if opening == "{":
                    key, i = _DECODER.raw_decode(text, i)
                    i = _SPACES.match(text, _SPACES.match(text, i).end() + 1).end()  # (after the colon)
                i = _SPACES.match(text, value(i, node.get(key), path + (key,))).end()
                n += 1
                if text[i] == ",":
                    i = _SPACES.match(text, i + 1).end()
            i += 1
        if node is not None:
            found[path] = (start, i)
        return i

    value(_SPACES.match(text).end(), tree, ())
    return found


def _shortened(rows, limit, width, ruler):
    """The first rows, with an ellipsis where the text had to be cut."""
    rows = rows[:limit]
    while rows[-1] and ruler.text(rows[-1] + "…")[0] > width:
        rows[-1] = rows[-1].rsplit(" ", 1)[0] if " " in rows[-1].strip() else rows[-1][:-1]
    rows[-1] = rows[-1].rstrip(" ,;:.") + "…"
    return rows


# --- what is learned from the whole game (once, when preparing the translation) --------------------------------------

Analysis = collections.namedtuple("Analysis", "settings files unreadable kept fonts plugins in_code typed",
                                  defaults=(0, None))


def analyse(folder, root, version, old=None):
    """Reads all the data of the game (only reads) and returns an Analysis:
    settings: widths of the messages, font, names to leave as they are... (kept in the game profile);
    files: [(path from 'folder', number of texts)] of the files with something to translate;
    unreadable: [(path, reason)]; kept: the names left in the original because the game looks them up;
    fonts: what is known of the font, for the log; plugins: how many texts are shown by the plugins; in_code: how
    many sentences are written in the scripts (XP, VX and VX Ace), which stay as they are; typed: the words that the
    player has to type (typed_words.profile_entry).
    old: the settings of the previous time: the way the lines are joined must not change, or the translations already
    made (saved by text) would no longer be found."""
    paths = data_files(root)
    system, files, unreadable, plugin_wrap = {}, [], [], False
    base = default_settings(version)
    for rel in paths:
        interruption.check()
        full = os.path.join(root, *rel.split("/"))
        try:
            f = RpgMakerFile(original_path(full), base, os.path.basename(full))
        except (OSError, RpgMakerError) as e:
            unreadable.append((_relative(full, folder), str(e)))
            continue
        files.append((full, f))
        if f.name == "system.json":
            system = f.data
        plugin_wrap |= "enablewordwrap" in f.text.lower()  # word wrap turned on and off by the commands of the events
        f.text = ""  # all the files are in memory together: without the text and the tiles, most of a map
        if isinstance(f.data, dict) and f.name != "system.json":
            f.data.pop("data", None)
    settings = default_settings(version, system)
    plugins = _plugins(root)
    settings.update(_message_plugins(plugins))
    if plugin_wrap and not settings["word_wrap"]:
        settings["word_wrap"] = "mixed"
    if settings["font_size"] != base["font_size"] and version == "MV":  # (the windows stay the same in pixels)
        settings["window"] = settings["widths"] = {k: round(w * base["font_size"] / settings["font_size"], 2)
                                                   for k, w in base["widths"].items()}
    settings["currency"] = system.get("currencyUnit") if _whole(system.get("currencyUnit")) else "G"
    settings["font"], widths, fonts = _font(folder, root, version, system)
    data, own = [f for _, f in files], rpgmaker_plugins.own_files(root, folder)
    kept = learn(files, settings, widths, old, system.get("gameTitle"), lambda names: code_names(
        names, data, root, plugins) | rpgmaker_plugins.names_in_files(root, folder, names, own) | names.intersection(
            rpgmaker_plugins.names_of_files(root, plugins, data)))
    settings["plugins"], extra = rpgmaker_plugins.analyse(root, folder, plugins, data, settings["keep"], own)
    output, shown = counted(folder, files + extra, settings)
    return Analysis(settings, output, unreadable, kept, fonts, shown, typed=to_type(data, system, extra))


def to_type(files, system, extra=()):
    """The words that the player has to type, for the game profile (see typed_words), or None. files: the RpgMakerFile
    of the game, with their final units; extra: [(path, file)] of the plugins, which only have texts."""
    words = typed_words.in_events(files, system)
    units = [u for f in [*files, *(f for _full, f in extra)] for u in f.units.values()] if words else []
    return typed_words.profile_entry(words, [u.text for u in units if u.kind in MESSAGES or u.kind == "help"],
                                     [u.text for u in units])


def learn(files, settings, widths, old, title, search):
    """Completes the settings with what the texts of the game say (the same for every version of the engine): actors,
    length of the lines, names that stay in the original (keep) or that are not to be translated (names). files:
    [(path, RpgMakerFile)]; search: the function that says which names the game looks up. Returns those names."""
    actors, said, candidates, boxes = {}, [], set(), set()
    for _full, f in files:
        if f.name == "actors.json":
            actors = {str(a["id"]): a["name"] for a in f.data if isinstance(a, dict) and _whole(a.get("name"))
                      and a["name"].strip() and "id" in a}
        for u in f.units.values():
            boxes |= {u.text} if u.kind == "box" else set()
            if u.kind in GUARDED:
                if u.kind != "choice" or u.text.strip().lower() not in _PLAIN_CHOICES:
                    candidates.add(u.text.strip())
            elif u.kind in MESSAGES or u.kind == "help":
                said.append(visible(u.text))
    settings["actors"], common = actors, game_names.common_words(said)
    settings["widths"], settings["join"], settings["help_rows"] = _sizes(
        [f for _, f in files], settings, Ruler(settings, widths))
    if old and old.get("join"):
        settings["join"] = old["join"]
    # the actors' names stay as they are; a name made of ordinary words ("Knight", "Old Harold") is translated
    proper = [n.strip() for n in actors.values() if not ideographic(n) and _has_words(n) and not _DIVIDER.match(n)
              and not any(w.lower() in common for w in re.findall(r"[^\W\d_]+", n))]
    kept = search(candidates)
    settings["names"] = list(dict.fromkeys(
        proper + ([title.strip()] if _whole(title) and _has_words(title) and not ideographic(title) else [])))
    settings["keep"] = sorted(kept | set(proper))
    common |= game_names.roles(said) if boxes else set()
    settings["boxes"] = sorted(n for n in boxes - kept - set(proper) if game_names.ordinary(visible(n), common))
    return sorted(kept - set(proper))


def counted(folder, files, settings):
    """([(path from 'folder', number of texts)] of the files with something to translate, texts of the plugins among
    them), with the final settings."""
    output, plugins = [], 0
    for full, f in files:
        f.read_units(settings)
        if f.units:
            output.append((_relative(full, folder), len(f.units)))
            plugins += sum(u.kind in ("plugin", "command") for u in f.units.values())
    return output, plugins


def open_file(path, settings, name):
    """The object that reads and rewrites the file 'name' (its path in the game): 'path' is that file or its backup."""
    place, name = name, name.rsplit("/", 1)[-1]
    if name.lower() == "plugins.js":
        return rpgmaker_plugins.PluginsFile(path, settings)
    if name.lower().endswith(RUBY_DATA):
        from . import adapter_rgss
        return adapter_rgss.open_file(path, settings, name)
    if ((settings or {}).get("plugins") or {}).get("files", {}).get(place.lower()):
        return rpgmaker_plugins.ExtraFile(path, settings, place)
    return RpgMakerFile(path, settings, name)


def _whole(value):
    """True for a string that can be saved in the profile (see _BROKEN)."""
    return isinstance(value, str) and not _BROKEN.search(value)


def _relative(path, folder):
    return os.path.relpath(path, folder).replace(os.sep, "/")


def _longest(values, broken, default, letter):
    """The longest line the game uses ('values'). A line wider than the engine's window counts only if there are
    others (a plugin with a wider window), and by more than a 'letter': otherwise they are lines that the author did
    not see cut at the edge. Much shorter than the window: only if the author broke several sentences there ('broken':
    the lines that go on in the next one), otherwise the texts are simply short."""
    ordered = sorted(values, reverse=True)
    several = ordered[max(2, len(ordered) // 300)] if len(ordered) >= 30 else 0
    longest = several if several > default + letter else min(ordered[0], default) if ordered else 0
    return longest if longest >= 0.75 * default or len(broken) >= 20 else 0.75 * default


def _sizes(files, settings, ruler):
    """({kind: longest line}, {kind: the same in characters}, rows of the descriptions)."""
    lines, broken = ({k: [] for k in MESSAGES + ("help",)} for _ in range(2))
    rows = collections.Counter()
    for f in files:
        for u in f.units.values():
            if u.kind in lines and u.groups is not None:
                lines[u.kind] += [x.rstrip() for x in u.lines if x.strip()]
                broken[u.kind] += [a.rstrip() for a, b in zip(u.lines, u.lines[1:]) if visible(b).strip()[:1].islower()
                                   or ideographic(a + b)]
                if u.kind == "help":
                    rows[len(u.lines)] += 1
    widths, join = {}, {}
    for kind, items in lines.items():
        default = settings["widths"][kind]
        if kind == "face":  # as wide as the messages without a face, less the picture
            default += widths["message"] - settings["widths"]["message"] if len(lines["message"]) >= 30 else 0
        widths[kind] = round(_longest([ruler.text(x)[0] for x in items],
                                      [ruler.text(x)[0] for x in broken[kind]], default, 0.5), 2)
        join[kind] = int(round(_longest(list(map(length, items)), list(map(length, broken[kind])), 2 * default, 1)))
    several = [n for n, times in rows.items() if times >= 3]
    return widths, join, max(several + [settings.get("help_rows") or HELP_ROWS])


def _message_plugins(plugins):
    """The settings that the plugins for the messages change (Yanfly's and VisuStella's Message Core): word_wrap "on"
    and help_wrap if they wrap messages and descriptions by themselves, the rows of the window, the font's size."""
    output = {}

    def number(value, low, high):
        return int(value) if value and value.isdigit() and low <= int(value) <= high else None
    for p in plugins:
        name, parameters = str(p.get("name")), p.get("parameters")
        if not p.get("status") or not isinstance(parameters, dict):
            continue
        if name == "YEP_MessageCore":  # ("Word Wrapping", "Description Wrap", "Default Rows", "Font Size")
            values = {k.replace(" ", "").lower(): str(v).strip().lower() for k, v in parameters.items()}
            output["word_wrap"] = "on" if values.get("wordwrapping") == "true" else ""
            output["help_wrap"] = values.get("descriptionwrap") == "true"
            output["message_rows"] = number(values.get("defaultrows"), 1, 20)
            output["font_size"] = number(values.get("fontsize"), 8, 100)
        elif name.startswith("VisuMZ_") and "MessageCore" in name:
            value = json.dumps(parameters).replace("\\", "")  # (the parameters are JSON inside JSON)
            on = {k: re.search(r'"%s:eval":\s*"true"' % k, value) is not None for k in ("MessageWindow", "HelpWindow")}
            output.update(word_wrap="on" if on["MessageWindow"] else "", help_wrap=on["HelpWindow"])
            m = re.search(r'"MessageRows:num":\s*"(\d+)"', value)
            output["message_rows"] = number(m.group(1), 1, 20) if m else None
    return {k: v for k, v in output.items() if v is not None}


_NOT_GAME_TEXTS = re.compile(r"read.?me|licen[sc]e|credits|changelog|requirements|copying|notice", re.I)
_FULL_STOP = re.compile("[.!?\u2026:\u3002\uff01\uff1f]")
ENOUGH_LEFT = 20  # sentences that stay in the original language, to tell the player


def is_sentence(text):
    """True for a line that looks like something to read: at least four words with a full stop, or ideograms."""
    return bool(text.count(" ") >= 3 and _FULL_STOP.search(text) and _has_words(text) or
                ideographic(text) and len(text) > 5)


def external_texts(root, known=()):
    """How many sentences there are in the files of plugin_tables. known: the paths of those that are translated."""
    sentences = set()
    for path in plugin_tables(root, known):
        with open(path, encoding="utf-8", errors="replace") as f:
            sentences.update(line for line in f.read().split("\n") if is_sentence(line))
    return len(sentences)


def plugin_tables(root, known=()):
    """The paths of the .csv, .tsv and .txt files that only a plugin of the game reads: those that the plugins, or their
    parameters, name (in the data folder, without the extension too), less the known ones."""
    code = None
    known = {os.path.normcase(os.path.abspath(p)) for p in known}
    for at, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in (
            "js", "node_modules", "locales", "img", "audio", "movies", "fonts", "icon", "save", "swiftshader"))
        for name in files:
            path = os.path.join(at, name)
            if not name.lower().endswith((".csv", ".tsv", ".txt")) or _NOT_GAME_TEXTS.search(name) or \
                    os.path.normcase(os.path.abspath(path)) in known or os.path.getsize(path) > 20_000_000:
                continue
            code = "\n".join(_plugin_code(root)).lower() if code is None else code
            name = name.lower()
            if name in code or os.path.basename(at).lower() == "data" and re.search(
                    r"[\"'`/\\]%s\\*[\"'`]" % re.escape(name.rpartition(".")[0]), code):
                yield path


def _plugins(root):
    """The list of js/plugins.js ([{name, status, description, parameters}]); empty if it cannot be read."""
    try:
        with open(original_path(os.path.join(root, "js", "plugins.js")), encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
        data = json.JSONDecoder(strict=False).raw_decode(text, text.index("[", text.index("$plugins")))[0]
    except (OSError, ValueError):
        return []
    return [p for p in data if isinstance(p, dict)]


def _font(folder, root, version, system):
    """(path of the game's main font from 'folder' or "", {character: width} or None, what is known, for the log)."""
    fonts = os.path.join(root, "fonts")
    name = None
    if version == "MZ":
        name = (system.get("advanced") or {}).get("mainFontFilename") if isinstance(system.get("advanced"), dict) \
            else None
    elif str(system.get("locale")).lower().startswith(("zh", "ko")):
        return "", None, None  # MV draws the Chinese and Korean games with a font of Windows
    else:
        try:
            with open(os.path.join(fonts, "gamefont.css"), encoding="utf-8", errors="replace") as f:
                m = re.search(r"font-family:\s*[\"']?GameFont\b.*?url\(\s*[\"']?([^\"')]+)", f.read(), re.S | re.I)
            name = m.group(1).split("?")[0] if m else None
        except OSError:
            pass
    path = os.path.normpath(os.path.join(fonts, name)) if isinstance(name, str) and name.strip() else None
    if not path or not os.path.isfile(path):
        return "", None, None
    widths = font_widths(path)
    return _relative(path, folder), widths, os.path.basename(path)


def font_widths(path):
    """{character: width} of the font's characters (.ttf, .otf, .woff), or None if it cannot be read."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return font_unity.ttf_advances(font_unity.unpack_woff(data) or data)


# --- names the plugins and the scripts look up -----------------------------------------------------------------------

_QUOTE = re.compile(r"\\*[\"'`]")
_SEPARATOR = re.compile(r"\s*(?:\\+n|[,;|:=/<>()\[\]{}\n])\s*")
_NOTE_TAG = re.compile(r"<([^<>]{1,200})>")
_NOTE_BLOCK = re.compile(r"<[^<>/][^<>]*>.*</[^<>]+>", re.S)  # from the first tag to the last closing one
MAX_WORDS = 6  # a name has at most these words, when looked for inside a command


def _pieces(text):
    """What is written between quotes in a piece of code. Everything between one quote and the next: which ones open
    and which ones close does not matter, one piece too many only leaves a name in the original. (A name with an
    apostrophe comes out in two pieces: see code_names.)"""
    return {p.strip() for p in _QUOTE.split(text)}


def _phrases(text):
    """The groups of words of a command or of a note, in lowercase ('Require Potion: 3' -> 'potion', ...)."""
    output = set()
    for part in _SEPARATOR.split(text):
        words = part.split()
        output.update(" ".join(words[i:j]).lower() for i in range(len(words))
                      for j in range(i + 1, min(len(words), i + MAX_WORDS) + 1))
    return output


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for v in value.values() if isinstance(value, dict) else value:
            yield from _strings(v)


def _plugin_code(root, plugins_js=True):
    """The code of the plugins, one file at a time; first the list with their parameters (plugins_js)."""
    code = [original_path(os.path.join(root, "js", "plugins.js"))] if plugins_js else []
    code += [os.path.join(d, n) for d, _, found_files in os.walk(os.path.join(root, "js", "plugins"))
             for n in found_files if n.lower().endswith(".js")]
    for path in code:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                yield f.read()
        except OSError:
            continue


def code_names(candidates, files, root, plugins, code=None):
    """The names (of the database, choices, speakers) that also appear in the game's code: between quotes in the
    plugins, in their parameters and in the scripts of the events, or in the plugin commands and in the notes.
    Something may look them up by name: they stay in the original. code: the sources, if they are not js/plugins."""
    found, commands = set(), []  # commands: the texts where a name may be without quotes
    lower = collections.defaultdict(set)
    for c in candidates:
        lower[c.lower()].add(c)
    # "Hero's Sword", written "Hero's Sword" or 'Hero\'s Sword' in the code: {name: (pieces, how to find it whole)}
    split = {c: ({p.strip() for p in _QUOTE.split(c)}, re.compile(r"\\*[\"'`]".join(map(re.escape, _QUOTE.split(c)))))
             for c in candidates if _QUOTE.search(c)}
    # names that _phrases would never give whole: "Potion (Large)", "Skill Book: Fire"
    odd = [c for c in candidates if _SEPARATOR.search(c) or len(c.split()) > MAX_WORDS]

    def exact(pieces):
        found.update(pieces & candidates)

    def quoted(text):
        pieces = _pieces(text)
        exact(pieces)
        found.update(c for c, (parts, whole) in split.items() if parts <= pieces and whole.search(text))

    def loose(text):  # the commands and the notes of many plugins ignore capitals
        commands.append(text)
        for p in _phrases(text) & lower.keys():
            found.update(lower[p])

    for text in _plugin_code(root) if code is None else code:
        quoted(text)
    for p in plugins:
        for text in _strings(p.get("parameters")):
            commands.append(text)
            for piece in _pieces(text):
                exact({piece} | {x.strip() for x in _SEPARATOR.split(piece)})
    for f in files:
        for code_, values in _code_texts(f.data):
            for text in values:
                quoted(text)
                if code_ in (356, 357):
                    exact({text.strip()})
                    loose(text)
                elif code_ == "note":
                    for tag in _NOTE_TAG.findall(text):
                        loose(tag)
                    # <Ingredients>, a name on each line, </Ingredients> (a long line is a description to read)
                    block = _NOTE_BLOCK.search(text) if "</" in text else None
                    for line in block.group().split("\n") if block else ():
                        if len(line.split()) <= MAX_WORDS + 2:
                            loose(line)
    spaced = " ".join("\n".join(commands).lower().split())
    found.update(c for c in odd if " ".join(c.lower().split()) in spaced)
    return found


def _code_texts(data, whole=False):
    """[(code or "note", [texts])] of the data that is code for the engine or the plugins. The comments of the events
    are notes too, with all their lines together: a tag may be closed some lines below. whole: the parameters of the
    commands as they are, not only their texts."""
    if isinstance(data, list):
        comment = []
        for v in data:
            code, values = _command(v)
            if code in (108, 408):
                comment += _strings(values)
                continue
            if comment:
                yield "note", ["\n".join(comment)]
                comment = []
            yield from _code_texts(v, whole)
        if comment:
            yield "note", ["\n".join(comment)]
    elif isinstance(data, dict):
        code, values = _command(data)
        if code is not None:
            if code in _CODE_COMMANDS:
                yield code, values if whole else list(_strings(values))
            return
        for k, v in data.items():
            if k in ("note", "formula") and isinstance(v, str):
                yield "note", [v]
            elif isinstance(v, (list, dict)):
                yield from _code_texts(v, whole)


from . import rpgmaker_plugins  # noqa: E402 (it uses what is above)
