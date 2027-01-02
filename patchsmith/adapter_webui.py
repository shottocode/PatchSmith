"""web-ui adapter: translates the interface texts of web games (Electron / NW.js / HTML5).

Menu texts are often written inside the (minified) JavaScript code. Changing that code is risky,
because the same string can also act as an identifier. So this adapter does NOT touch the game's
code:
  1. it statically extracts the readable strings from the .js/.html files of the web folder (one-word buttons
     too, PLAY, OK, quit, when they are certainly visible: HTML text, el.textContent = "...", fillText...);
  2. after the translation it generates patchsmith-traduzione.js, with the dictionary {English: Italian};
  3. it adds to index.html a single <script> tag that, while the game runs, replaces the DISPLAYED
     texts (text nodes, title/placeholder/aria-label/alt, text drawn on canvas) that exactly
     match a dictionary entry.
A string extracted by mistake does no harm: it is replaced only if it appears on screen.

The dictionary also has the texts of the stories written in ink that are inside the JavaScript (see adapter_ink.py) and
those of a Construct game: its data.json (names the game looks up, never changed) and its events (scripts/c3runtime.js).
"""
import codecs
import collections
import itertools
import json
import os
import re
import shutil
import subprocess
import urllib.parse

from . import adapter_ink
from .adapter_webjson import MARKER
from .text import _CJK, is_readable_text

BACKUP_SUFFIX = ".patchsmith-originale"  # must match project.BACKUP_SUFFIX

SCRIPT_NAME = "patchsmith-traduzione.js"
TAG = '<script src="%s" data-patchsmith="1"></script>' % SCRIPT_NAME
EXCLUDED_FOLDERS = {"node_modules", ".git", "__pycache__", "__macosx"}
MAX_SIZE = 10 * 1024 * 1024
MAX_BUNDLE = 300 * 1024 * 1024  # read only to take out the pictures and the sounds written inside
MAX_REGEX = 400  # beyond this length a "regex" is almost certainly a misread division

_WORDS_BEFORE_REGEX = {"return", "typeof", "case", "do", "else", "in", "of", "void", "yield", "await",
                          "throw", "delete", "instanceof", "new"}
_CONDITION_WORDS = {"if", "while", "for", "with"}


# --- reading the strings from the JavaScript ----------------------------------------------

def _string_end(code, i):
    """code[i] is ' or ". Index right after the closing quote (or the end of the line)."""
    q, j, n = code[i], i + 1, len(code)
    while j < n and code[j] != q and code[j] != "\n":
        j += 2 if code[j] == "\\" else 1
    return j + 1


def _read_template(code, i):
    """code[i] is `. Returns (index after the closing backtick, fixed text pieces)."""
    n, j, pieces, piece = len(code), i + 1, [], []
    while j < n:
        d = code[j]
        if d == "\\":
            piece.append(code[j:j + 2])
            j += 2
        elif d == "`":
            j += 1
            break
        elif d == "$" and j + 1 < n and code[j + 1] == "{":
            if piece:
                pieces.append("".join(piece))
                piece = []
            j, depth = j + 2, 1
            while j < n and depth:
                e = code[j]
                if e == "{":
                    depth += 1
                    j += 1
                elif e == "}":
                    depth -= 1
                    j += 1
                elif e in "\"'":
                    j = _string_end(code, j)
                elif e == "`":
                    j, inner_parts = _read_template(code, j)
                    pieces.extend(inner_parts)
                else:
                    j += 1
        else:
            piece.append(d)
            j += 1
    if piece:
        pieces.append("".join(piece))
    return j, pieces


def _regex_end(code, i):
    """code[i] is / at the start of a regex. Index after the flags, or None if it does not look like a regex."""
    j, n, class_ = i + 1, len(code), False
    limit = min(n, i + MAX_REGEX)
    while j < limit:
        c = code[j]
        if c == "\n":
            return None
        if c == "\\":
            j += 2
            continue
        if c == "[":
            class_ = True
        elif c == "]":
            class_ = False
        elif c == "/" and not class_:
            j += 1
            while j < n and code[j].isalpha():
                j += 1
            return j
        j += 1
    return None


# Contexts in which a JavaScript string is certainly a text shown to the player (see js_literals):
# assigned to one of these properties (el.textContent = "PLAY"), argument of one of these functions
# (ctx.fillText("OK", x, y), this.add.text(10, 20, "QUIT")) or value of one of these keys ({label: "Back"}).
_UI_PROPERTIES = {"textContent", "innerText", "innerHTML", "nodeValue", "value", "placeholder", "title", "alt", "label",
                 "text", "caption", "tooltip"}
_UI_FUNCTIONS = {"fillText", "strokeText", "alert", "confirm", "prompt", "createTextNode", "setText", "text", "Text",
                "BitmapText", "addText"}
_UI_KEYS = {"text", "label", "title", "caption", "tooltip", "placeholder", "message", "hint", "buttonText"}
# functions whose strings are for who writes the game, or names of things: nobody sees them
_HIDDEN_WORDS = {
    "log", "warn", "error", "info", "debug", "assert", "Error", "TypeError", "RangeError", "ReferenceError",
    "SyntaxError", "require", "parameters", "registerCommand", "getElementById", "querySelector", "querySelectorAll",
    "createElement", "getContext", "addEventListener", "removeEventListener", "getAttribute", "setAttribute", "hasOwnProperty",
    "defineProperty", "getItem", "setItem", "removeItem", "indexOf", "includes", "startsWith", "endsWith", "split",
    "loadFont", "loadScript"}


def _ui_context(history, brackets):
    """True if the string that follows the tokens 'history' (the last three: (type, value)) is an interface text."""
    recent = [None] * (3 - len(history)) + list(history)
    if recent[2] == ("punct", "=") and recent[0] == ("punct", ".") and recent[1] and recent[1][0] == "word" \
            and recent[1][1] in _UI_PROPERTIES:
        return True
    if recent[2] == ("punct", ":") and recent[1] and recent[1][0] in ("word", "string") \
            and recent[1][1] in _UI_KEYS:
        return True
    return bool(brackets) and brackets[-1] == "ui" and recent[2] in (("punct", "("), ("punct", ","))


_KEY_OR_COMPARED = re.compile(r"\s*(?:(:)|[!=]==?)")


def _hidden_context(history, brackets, code, end):
    """True if the string that follows the tokens 'history', and ends at 'end', is surely a name or a message for who
    writes the game: an argument of certain functions, the name of a property, something compared."""
    recent = [None] * (3 - len(history)) + list(history)
    if recent[2] == ("punct", "[") and recent[1] and (recent[1][0] == "word" or recent[1][1] in (")", "]")):
        return True
    if recent[2] == ("word", "case") or recent[2] == ("punct", "=") and recent[1] and recent[1][0] == "punct" \
            and recent[1][1] in ("=", "!"):
        return True
    after = _KEY_OR_COMPARED.match(code, end)
    if after and (not after.group(1) or recent[2] in (("punct", "{"), ("punct", ","))):
        return True
    return bool(brackets) and brackets[-1] == "hidden" and recent[2] in (("punct", "("), ("punct", ","))


def tokens(code):
    """(kind, start, end) of every token of a JavaScript source (minified too); kind: "string" ('..' or ".."),
    "template" (`..`), "regex", "word", "number" or "punct" (one character, or ++ and --). Comments are left out.

    Small token reader: quotes inside a regex or a comment do not confuse it. A "/" is a regex only where an expression
    can start (after operators, '(', ',', words like return/typeof, the ')' of if/while/for), otherwise it is a division.
    """
    i, n = 0, len(code)
    regex_allowed = True  # True if an expression can start at this point
    last = ""  # last significant character
    word_before = None  # last word read, if it is the last token
    conditions = []  # for each '(': True if it is the one of if/while/for
    while i < n:
        c = code[i]
        if c.isspace():
            i += 1
            continue
        if c in "\"'":
            kind, j, regex_allowed = "string", _string_end(code, i), False
        elif c == "`":
            kind, j, regex_allowed = "template", _read_template(code, i)[0], False
        elif c == "/":
            after = code[i + 1] if i + 1 < n else ""
            if after in ("/", "*"):  # a comment
                j = code.find("\n" if after == "/" else "*/", i + (after == "*") * 2)
                i = n if j < 0 else j + (after == "*") * 2
                continue
            j = _regex_end(code, i) if regex_allowed else None
            kind, regex_allowed = ("regex", False) if j else ("punct", True)
            j = j or i + 1
        elif c.isalpha() or c in "_$" or ord(c) > 127:
            j = i + 1
            while j < n and (code[j].isalnum() or code[j] in "_$" or ord(code[j]) > 127):
                j += 1
            kind, regex_allowed = "word", code[i:j] in _WORDS_BEFORE_REGEX and last != "."
        elif c.isdigit():
            j = i + 1
            while j < n and (code[j].isalnum() or code[j] in "._"):
                j += 1
            kind, regex_allowed = "number", False
        elif c in "+-" and i + 1 < n and code[i + 1] == c:
            kind, j = "punct", i + 2  # ++/--: after a value (postfix) a division follows, otherwise nothing changes
        else:
            kind, j, regex_allowed = "punct", i + 1, True  # operators, '.', ',', ';', ':', '{', '}', ...
            if c == "(":
                conditions.append(last == "a" and word_before in _CONDITION_WORDS)
            elif c == ")":
                regex_allowed = conditions.pop() if conditions else False
            elif c == "]":
                regex_allowed = False
        yield kind, i, j
        last = {"word": "a", "number": "0"}.get(kind, c)
        word_before = code[i:j] if kind == "word" else None
        i = j


def _bracket(word, functions=_UI_FUNCTIONS):
    """What the '(' after this word opens: "ui" for the functions that show their strings, "hidden" for those whose
    strings nobody sees, or None."""
    return "ui" if word in functions else "hidden" if word in _HIDDEN_WORDS else None


_PARSE, _CLOSED = "JSON.parse(", re.compile(r"\s*\)")


def imported_json(code, i, j):
    """The data in the string code[i:j] if it is all that JSON.parse receives, or None: the programs that pack a game
    (webpack, Vite) write like this a .json that its code imports."""
    if code[max(0, i - len(_PARSE)):i] != _PARSE or not _CLOSED.match(code, j) or \
            code[i] == "`" and re.search(r"(?<!\\)\$\{", code[i:j]):
        return None
    try:
        data = json.loads(_decode(code[i + 1:j - 1]))
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, (dict, list)) else None


def json_sources(code):
    """The texts of the .json files written inside a JavaScript source (see imported_json)."""
    at = code.find(_PARSE)
    while at >= 0:
        i = at + len(_PARSE)
        j = i + 1 if code[i:i + 1] not in ("'", '"', "`") else \
            _read_template(code, i)[0] if code[i] == "`" else _string_end(code, i)
        if imported_json(code, i, j) is not None:
            yield _decode(code[i + 1:j - 1])
        at = code.find(_PARSE, j)


def _json_literals(data):
    """(string, interface) of the data of an imported .json, as js_literals gives them for an object in the code."""
    waiting = [(data, False)]
    while waiting:
        node, interface = waiting.pop()
        if isinstance(node, str):
            yield json.dumps(node, ensure_ascii=False)[1:-1], interface
        elif isinstance(node, list):
            waiting += [(x, False) for x in reversed(node)]
        elif isinstance(node, dict):
            for key, value in reversed(node.items()):
                waiting += [(value, key in _UI_KEYS), (key, None)]


def js_literals(code, context=False, functions=_UI_FUNCTIONS):
    """String literals of a JavaScript source, one by one (see web_texts for the texts put together from them).

    context=True: pairs (string, interface), with interface True if the string is certainly a shown text
    (see _ui_context), None if it certainly is not (see _hidden_context). functions: those that show their strings.
    """
    brackets = []  # for each '(': see _bracket
    history = collections.deque(maxlen=3)  # the last three tokens: (type, value)
    for kind, i, j in tokens(code):
        value = code[i:j] if kind in ("word", "punct") else None
        if kind in ("string", "template"):
            data = imported_json(code, i, j)
            if data is not None:
                yield from _json_literals(data) if context else (s for s, _ in _json_literals(data))
                history.append(("string", None))
                continue
            pieces = [code[i + 1:j - 1]] if kind == "string" else _read_template(code, i)[1]
            if context:
                ui = _ui_context(history, brackets) or (None if _hidden_context(history, brackets, code, j) else False)
                yield from ((p, ui) for p in pieces)
            else:
                yield from pieces
            history.append(("string", pieces[0] if kind == "string" else None))
            continue
        if value == "(":
            brackets.append(_bracket(history[-1][1], functions) if history and history[-1][0] == "word" else None)
        elif value == ")" and brackets:
            brackets.pop()
        history.append(("punct", "/") if kind == "regex" else (kind, value))


# --- text filters -----------------------------------------------------------------------------

_ESCAPE = re.compile(r"\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|.)", re.S)
_SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
_CODE = re.compile(
    r"=>|&&|\|\||===|!==|\bthis\.|[{}]|;\S|</|/>|\d+px\b|\bvar\(--|^[.#:@\[]|https?:|^NG0\d"
    r"|\\|<[a-zA-Z]|=\"|^[),=]|[(,=]$"
    r"|\bfunction\s*[\w$]*\s*\(|\bnew [A-Z][\w$]*\(|\breturn\s*[;)}]"
)
# Only the key names that are never interface words. Words like Delete, Enter, Space,
# Home stay translatable: when they appear as a KEY (inside <kbd> or an element with class
# "key") the injector leaves them untranslated, based on the context.
_KEY_NAMES = {
    "escape", "esc", "shift", "ctrl", "alt", "altgr", "meta", "backspace", "pageup", "pagedown",
    "arrowup", "arrowdown", "arrowleft", "arrowright", "capslock", "numlock", "printscreen",
    "contextmenu", "spacebar", "cmd", "fn",
} | {"f%d" % k for k in range(1, 25)}
_FONT = {
    "segoe ui", "roboto", "roboto mono", "arial", "helvetica", "helvetica neue", "times new roman",
    "courier new", "consolas", "georgia", "verdana", "tahoma", "trebuchet ms", "sans-serif", "serif",
    "monospace", "system-ui", "open sans", "noto sans", "lucida console", "menlo", "monaco",
    "comic sans ms", "impact", "ui-monospace", "sf mono", "cascadia code", "fira code", "inter",
    "segoe ui emoji", "apple color emoji", "noto color emoji",
}
_LANGUAGE = re.compile(r"^[a-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})+$")  # en-US, zh-Hans-CN
_HEADER = re.compile(r"^(?:X-[\w-]+|[A-Z][a-z]+(?:-[A-Z][a-z]+)+)$")  # Content-Type, X-Request-URL
_CAMEL = re.compile(r"(?:^|\s)[a-z]+[A-Z]\w*")  # xMidYMid meet, onClick handler


def _decode(s):
    def _sub(m):
        e = m.group(1)
        if e.startswith("u{"):
            return chr(int(e[2:-1], 16))
        if e[0] in "ux" and len(e) > 1:
            return chr(int(e[1:], 16))
        return _SIMPLE_ESCAPES.get(e, e)

    return paired(_ESCAPE.sub(_sub, s))


def paired(text):
    """\\uD83C\\uDF89 -> a single character (emoji); unpaired surrogates -> U+FFFD (rejected later)."""
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def normalize(s):
    return re.sub(r"\s+", " ", s.strip())


def is_ui_text(s):
    """String that looks like text for the player and not code, CSS, technical names or errors."""
    t = normalize(s)
    if not is_readable_text(t) or len(t) > 400 or "\ufffd" in t:
        return False
    if _CODE.search(t):
        return False
    low = t.lower()
    if low in _KEY_NAMES or low in _FONT or _LANGUAGE.match(t) or _HEADER.match(t):
        return False
    letters = sum(c.isalpha() for c in t)
    # in Japanese/Chinese/Korean each character is a syllable or a word: threshold not applicable
    if letters < len(t) * 0.5 and not _CJK.search(t):
        return False
    words = t.split()
    if len(words) == 1 and re.search(r"[A-Z]{2,}[a-z]", t):  # class names: SVGElement, IDBIndex
        return False
    if len(words) > 1 and _CAMEL.search(t):  # identifiers among the words
        return False
    # CSS classes, selectors, event lists: all lowercase with - _ : . /
    if all(p.islower() or not any(c.isalpha() for c in p) for p in words) and any(
        re.search(r"[-_:./]", p) for p in words
    ):
        return False
    return True


# a single word of at least 2 letters (also with an apostrophe or hyphen: Co-op), with a final mark (Quit?)
_UI_WORD = re.compile(r"^[^\W\d_]{2,}(?:['\u2019\-][^\W\d_]+)*[!?.:\u2026]?$")


def is_shown_text(s):
    """Like is_ui_text, for the texts the game certainly shows (visible HTML text and attributes, JavaScript strings
    in interface contexts: see _ui_context): a single word of at least 2 letters also counts, in any case (PLAY, OK,
    quit), which in JSON data would too often be an identifier. Code, CSS, camelCase, snake_case, numbers, key names
    and font names stay out. A word picked by mistake does no harm: it is replaced only if it appears on screen."""
    t = normalize(s)
    if is_ui_text(t):
        return True
    if len(t) > 40 or "�" in t or not _UI_WORD.match(t) or re.search(r"[a-z][A-Z]", t):
        return False
    low = t.lower()
    return low not in _KEY_NAMES and low not in _FONT and not _LANGUAGE.match(t)


# --- extraction -------------------------------------------------------------------------------

# Even 1-2 characters: in Japanese/Chinese/Korean many menu entries are like that (設定, はい, 시작).
# In the Latin alphabet a single word of at least 2 letters counts (OK, PLAY: see is_shown_text).
_HTML_TEXT = re.compile(r">([^<>]{1,400})<")
_HTML_ATTR = re.compile(r"""\b(?:title|alt|placeholder|aria-label)\s*=\s*(?:"([^"]{1,400})"|'([^']{1,400})')""", re.I)


_CHARSET = re.compile(rb"""charset\s*=\s*["']?([\w-]+)""", re.I)


def decode_html(data):
    """(text, encoding) of a page: UTF-8 (with or without BOM), declared charset or latin-1. encode_html gives back the
    same bytes: to read its texts see Reader."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8"), ("utf-8", True)
    try:
        return data.decode("utf-8"), ("utf-8", False)
    except UnicodeDecodeError:
        pass
    m = _CHARSET.search(data, 0, 4096)
    if m:
        try:
            name = m.group(1).decode("ascii")
            text = data.decode(name)
            # (some characters can be written in two ways; a page that says it is UTF-16 is read all the same)
            if text.encode(name) == data and TAG.encode(name) == TAG.encode("ascii"):
                return text, (name, False)
        except (LookupError, UnicodeError):
            pass
    return data.decode("latin-1"), ("latin-1", False)  # latin-1 reads and writes back any byte


def encode_html(text, encoding):
    name, bom = encoding
    data = text.encode(name)
    return (b"\xef\xbb\xbf" + data) if bom else data


def web_files(root):
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in EXCLUDED_FOLDERS)
        for f in sorted(files):
            if MARKER in f:  # files created by us (backup, info, script)
                continue
            if re.search(r"polyfill|vendor|zone\.js", f, re.I):  # third-party libraries: no game texts
                continue
            if f.lower().endswith((".js", ".mjs", ".html", ".htm")):
                yield os.path.join(folder, f)


_BASE64 = re.compile(rb"[A-Za-z0-9+/]{1000,}={0,2}")


def read(path):
    """The bytes of a web file, or None if it is too large. Over MAX_SIZE, without the pictures, sounds and fonts
    written inside it as base64: they are almost all the weight of the large ones."""
    size = os.path.getsize(path)
    if size > MAX_BUNDLE:
        return None
    with open(path, "rb") as f:
        data = f.read()
    if size > MAX_SIZE:
        data = _BASE64.sub(b"", data)
    return data if len(data) <= MAX_SIZE else None


def source(data, charsets=()):
    """The text of a JavaScript file, with the line ends that JavaScript itself reads in a string: only "\\n".
    charsets: those that the browser may read it with, if it is not UTF-8 (see Reader)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        codecs_ = dict.fromkeys([*filter(None, map(_codec, dict.fromkeys(charsets))), "utf-8"])
        text = min((data.decode(c, "replace") for c in codecs_), key=lambda t: t.count("\ufffd"))
    return text.replace("\r\n", "\n").replace("\r", "\n")


# the encodings of the old pages: for some the browsers use a larger one, with the same name
_ENCODINGS = re.compile(r"(?:cp\d|iso8859|iso2022_jp$|shift_jis|euc_|gb|big5|koi8|tis|ascii$|utf-8$)")
_IN_BROWSERS = {"shift_jis": "cp932", "gb2312": "gb18030", "gbk": "gb18030", "euc_kr": "cp949", "big5": "big5hkscs",
                "iso8859-1": "cp1252", "ascii": "cp1252", "iso8859-9": "cp1254"}


def _codec(charset):
    """The name that Python gives to the encoding of a page, or None."""
    charset = charset.lower()
    try:
        name = codecs.lookup({"x-sjis": "sjis", "windows-31j": "sjis", "x-gbk": "gbk"}.get(charset, charset)).name
    except (LookupError, ValueError):
        return None
    return _IN_BROWSERS.get(name, name) if _ENCODINGS.match(name) else None


_SCRIPT_TAG = re.compile(r"<script\b([^>]*)>", re.I)
_TAG_ATTRIBUTE = re.compile(r"""\b(src|charset)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.I)


class Reader:
    """Reads the pages and the scripts of a game (see web_files) as the browser does: a script that is not UTF-8 is in
    the encoding that its tag declares, or in that of the page that loads it."""

    def __init__(self, root):
        self.root = root
        self._declared = None  # {script: its charsets}, and for "" those of all the pages

    def text(self, path, data):
        if path.lower().endswith((".html", ".htm")):
            text, (name, _) = decode_html(data)
            declared = self._of_page(data)
            return source(data, declared) if declared and name.lower() != "utf-8" else text
        try:
            data.decode("utf-8")
            return source(data)
        except UnicodeDecodeError:
            if self._declared is None:
                self._read_pages()
            return source(data, self._declared.get(_same(path)) or self._declared[""])

    @staticmethod
    def _of_page(data):
        m = _CHARSET.search(data, 0, 4096)
        return [m.group(1).decode("ascii", "replace")] if m else []

    def _read_pages(self):
        self._declared = {"": []}
        for path in web_files(self.root):
            if not path.lower().endswith((".html", ".htm")):
                continue
            try:
                data = read(path)
            except OSError:
                continue
            page = self._of_page(data or b"")
            self._declared[""] += page
            for tag in _SCRIPT_TAG.findall((data or b"").decode("latin-1")):
                given = {k.lower(): a or b or c for k, a, b, c in _TAG_ATTRIBUTE.findall(tag)}
                src = urllib.parse.unquote(re.split(r"[?#]", given.get("src", ""))[0])
                if src:
                    self._declared.setdefault(_same(os.path.join(os.path.dirname(path), src)), []).extend(
                        filter(None, [given.get("charset"), *page]))


def _same(path):
    return os.path.normcase(os.path.abspath(path))


LOST_TEXTS = 3  # the strings of a script with letters that cannot be read, before saying it


def _unread(data, text):
    """True if the script is in an encoding that nothing declares, so that some of its texts are lost."""
    return text.count("\ufffd") > data.count("\ufffd".encode()) and \
        sum("\ufffd" in s for s in js_literals(text)) >= LOST_TEXTS


# --- the texts of a Construct game (2 and 3) ---
# data.json is {"project": [name, first layout, plugins, object types, families, layouts, event sheets, sounds...]}.
# An object placed in a layout is [[x, y, z, width, height...], type, number, variables, behaviors, properties, ...]:
# the properties of the objects that show a text (Text, Sprite Font, Text Input) start with it, those of a button have
# it after a number. Everything else is names. The texts written by the events are in scripts/c3runtime.js, in a list of
# functions, after the code of the engine (whose messages the player never sees); in the older exports, in the event
# sheets of data.json ([2, "text"]).
_EVENTS = re.compile(r"self\.C3_ExpressionFuncs\s*=\s*\[")
_ENGINE_FILES = {"scripts/" + n for n in (
    "main.js", "c3main.js", "dispatchworker.js", "jobworker.js", "offlineclient.js", "supportcheck.js",
    "modernjscheck.js", "register-sw.js", "objreftable.js", "proptable.js")} | {
        "workermain.js", "sw.js", "offlineclient.js", "register-sw.js", "c2runtime.js", "data.js"}


def _construct_project(root):
    """The project data of a Construct game with this root, or None."""
    from .scan import engine_data
    for name in ("data.json", "data.js"):  # (.js: JSON all the same, in the exports of Construct 2)
        try:
            with open(os.path.join(root, name), encoding="utf-8-sig") as f:
                data = json.load(f)
        except (OSError, ValueError, RecursionError):
            continue
        if engine_data(data) == "Construct":
            return data["project"]
    return None


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _sentence(text):
    """True for a text that cannot be a name of the project: at least three words, or two with a final mark."""
    words = len(text.split())
    return is_ui_text(text) and (words >= 3 or words == 2 and text.rstrip()[-1:] in ".!?\u2026")


def _picture_font(properties):
    """True for the properties of a Sprite Font: they have all the characters of the picture it draws them from."""
    return any(isinstance(x, str) and len(x) >= 20 and len(set(x)) > 0.9 * len(x) for x in properties[1:6])


def construct_texts(project, pictures=None):
    """The texts of the project data of a Construct game, in the order of the game. pictures: list that receives those
    drawn with the pictures of the letters, which the script in the page never sees."""
    names, found = set(), []  # names: of the objects, their animations and behaviors, layouts, event sheets, sounds

    def name(node, depth):
        if isinstance(node, list) and node:
            if isinstance(node[0], str):
                names.add(node[0])
            for x in node if depth else ():
                name(x, depth - 1)

    def visit(node, events):
        if isinstance(node, str):
            if node not in names and _sentence(node):  # a variable, or a text of the events
                found.append(node)
            return
        if not isinstance(node, list):
            return
        if events and len(node) == 2 and node[0] == 2 and isinstance(node[1], str):
            if node[1] not in names and is_ui_text(node[1]):
                found.append(node[1])
            return
        properties = node[5] if not events and len(node) > 5 and isinstance(node[0], list) and len(node[0]) > 4 and \
            all(map(_number, node[0][:5])) else None
        if isinstance(properties, list) and properties:
            strings = [isinstance(x, str) for x in properties[:3]] + [False]
            shown = properties[:strings.index(False)] if strings[0] else \
                properties[1:3] if _number(properties[0]) and strings[1:3] == [True, True] else []
            shown = [t for t in shown if is_shown_text(t)]
            if not _picture_font(properties):
                found.extend(shown)
            elif pictures is not None:
                pictures.extend(shown)
            node = node[1:5] + node[6:]
        elif not events and len(node) > 1 and isinstance(node[0], str) and _number(node[1]):
            node = node[1:]  # a layout or a layer, with its name
        for x in node:
            visit(x, events)

    for n, part in enumerate(project):
        name(part, 9 if n == 3 else 1)
    parts = [p if isinstance(p, list) else [] for p in project[5:7]]
    visit(parts[0], False)
    if len(parts) > 1:
        visit(parts[1], True)
    return found


# --- the texts a game draws one line at a time ---
# Phaser, PixiJS and Construct draw each line of a text by itself: the script in the page, which knows whole texts,
# finds only those of one line. Phaser and PixiJS wrap a long one only where the game asks for it.
_DRAWING = re.compile(r"\b(?:add|make)\.(?:text|bitmapText|dynamicBitmapText|rexBBCodeText)\("
                      r"|\bnew\s+(?:PIXI|Phaser\.GameObjects)\.(?:Text|BitmapText|HTMLText)\(")
_WRAPPING = re.compile(r"\bwordWrap\s*:\s*(?:\{|true\b|!0)|\.(?:setWordWrapWidth|setMaxWidth)\(\s*\d")
_LIBRARY = re.compile(r"(?:^|/)(?:phaser|pixi)[\w.-]*\.js$", re.I)
_ENDED = re.compile(r"[.!?\u2026]['\"\u201d\u2019)*]*$")
# the messages of the libraries inside the game's code
_LIBRARY_WORDS = re.compile(
    r"\w[._#(:]\w|[`{}<>=]|\b(?:webgl|texture|shader|canvas|browser|functions?|methods?|class|parameters?|arguments?|"
    r"constructor|constructing|deprecated|documentation|polyfill|modules?|promises?|undefined|null|api|gpu|library|"
    r"properties|property|callback|json|javascript|runtime|event|instance)\b", re.I)
LONG_TEXT, LONG_TEXTS = 50, 3  # characters, and how many of these texts before saying it
MAX_BESIDE = 5  # other texts of a game drawn with pictures of the letters: with more, they are worth translating
# the function with which many games on canvas divide a sentence: split(" "), measureText and fillText, which may be
# where it is called. The libraries have some of their own, in every game made with them.
_SPLIT = re.compile(r"""\.split\((?:" "|' '|/(?: |\\s)\+?/g?)\)""")
_FUNCTION = re.compile(r"(?:\bfunction\s+([\w$]+)|([\w$]+)\s*[=:]\s*(?:async\b\s*)?(?:function\b\s*[\w$]*)?|"
                       r"([\w$]+))\s*\([^(){}]*\)\s*(?:=>\s*)?$")
_NOT_FUNCTIONS = _CONDITION_WORDS | {"switch", "catch"}
_OF_LIBRARIES = {"basicWordWrap", "advancedWordWrap", "runWordWrap", "wordWrap"}  # Phaser, PixiJS
MAX_FUNCTION, MAX_WRAPPING = 4000, 50  # characters of a function; functions looked at in a file


def _function_around(code, i):
    """(name, source) of the innermost function around this position, or None. Braces inside the strings count too."""
    depth = 0
    for j in range(i - 1, max(0, i - MAX_FUNCTION), -1):
        if code[j] == "}":
            depth += 1
        elif code[j] == "{" and depth:
            depth -= 1
        elif code[j] == "{":
            m = _FUNCTION.search(code, max(0, j - 200), j)
            name = m and (m.group(1) or m.group(2) or m.group(3))
            if not m or name in _NOT_FUNCTIONS:
                continue
            for end in range(j, min(len(code), j + MAX_FUNCTION)):
                depth += (code[end] == "{") - (code[end] == "}")
                if not depth:
                    return name, code[j:end]
            return None
    return None


def _wraps_on_canvas(code):
    """True if the game itself divides its sentences in lines and draws them on a canvas."""
    if "measureText" not in code or "fillText" not in code:
        return False
    before, names = None, set(_OF_LIBRARIES)  # before: what the code does before every fillText
    for m in _SPLIT.finditer(code):
        name, body = _function_around(code, m.start()) or ("", "")
        if "measureText" not in body or "justify" in body:  # (Phaser, where it draws a justified text)
            continue
        if "fillText" in body:
            return True
        if name in names or len(names) > MAX_WRAPPING:
            continue
        names.add(name)
        if before is None:
            before = [code[max(0, f.start() - 600):f.start()] for f in re.finditer(r"\.fillText\(", code)]
        called = re.compile(r"(?<![\w$])(?<!function )%s\([^;{}]{0,200}\)(?!\s*\{).{0,300}\Z" % re.escape(name), re.S)
        if any(name + "(" in b and called.search(b) for b in before):
            return True
    return False


# The data of a GDevelop game: {"objects": [{"name", "type"...}], "layouts": [{"objects", "instances": [{"name",
# "customSize"...}]}]}. A text whose size was changed in a scene goes on a new line where its width ends; so does one
# for which an event says it.
_GDEVELOP = re.compile(r"\bgdjs\.projectData\s*=\s*")
_GDEVELOP_EVENT = re.compile(r"Objects\d+\[\w+\]\.setWrapping\(true\)")


def _wraps_in_gdevelop(code):
    if "gdjs." not in code:
        return False
    m = _GDEVELOP.search(code)
    try:
        nodes = [json.JSONDecoder().raw_decode(code, m.end())[0]] if m else []
    except (ValueError, RecursionError):
        nodes = []
    texts, resized = set(), set()
    while nodes:
        node = nodes.pop()
        if isinstance(node, dict):
            if isinstance(node.get("name"), str):
                if node.get("type") == "TextObject::Text":
                    texts.add(node["name"])
                elif node.get("customSize") is True:
                    resized.add(node["name"])
            nodes.extend(node.values())
        elif isinstance(node, list):
            nodes.extend(node)
    return bool(texts & resized or _GDEVELOP_EVENT.search(code))


# --- the texts drawn with pictures of the letters ---
# Phaser: add.bitmapText(x, y, font, text), new BitmapText(scene, x, y, font, text), make.bitmapText({text: ...});
# PixiJS: new BitmapText(text, style), new BitmapText({text: ...}). The script in the page never sees them.
_PICTURES = re.compile(r"\b(?:add|make)\.(?:b|dynamicB)itmapText\(|\b(new)\s+(?:[\w$]+\.)*(?:Dynamic)?BitmapText\(")


def _arguments(code, i):
    """[(start, end)] of the arguments of a call whose "(" is just before i; [] if they are too long."""
    found, start, depth, piece = [], i, 0, code[i:i + MAX_FUNCTION]
    for kind, a, b in tokens(piece):
        c = piece[a] if kind == "punct" else ""
        if c and c in ")]}" and not depth:
            return found + [(start, i + a)]
        depth += (c in "([{") - (c in ")]}") if c else 0
        if c == "," and not depth:
            found.append((start, i + a))
            start = i + b
    return []


def _without_pictures(code, letters):
    """The code without what the functions that draw with pictures of the letters receive: their texts go into 'letters'
    (and the name of a font is not a text)."""
    from . import web_texts
    output, done, missed = [], 0, 0
    for m in _PICTURES.finditer(code):
        arguments = _arguments(code, m.end())
        missed += not arguments
        if missed > MAX_WRAPPING:  # (it is not the code of a game)
            break
        first = code[slice(*arguments[0])].strip()[:1] if arguments else ""
        n = 0 if first == "{" or m.group(1) and first and first in "\"'`" else 4 if m.group(1) else 3
        if len(arguments) <= n or m.start() < done:
            continue
        letters += [text for text, _ in web_texts.in_code("x.text=" + code[slice(*arguments[n])])]
        output += [code[done:arguments[0][0]], " "]
        done = arguments[-1][1]
    return "".join(output) + code[done:] if output else code


def _long(text):
    """True for a sentence of the game that is almost certainly drawn on more than one line, if the game wraps it."""
    return ("\n" in text.strip() or len(text) > LONG_TEXT) and bool(_ENDED.search(text.strip())) and \
        not _LIBRARY_WORDS.search(text)


def _drawn_by_lines(texts, wrapped):
    """True if enough of these long texts are drawn line by line; not wrapped: only those that the author divided."""
    return sum(wrapped or "\n" in t.strip() for t in texts) >= LONG_TEXTS


_OUTSIDE = re.compile(r"<(title|noscript)\b[^>]*>(.*?)</\1", re.S | re.I)  # not in the page that the player sees


def extract_texts(root, log=None, report=None):
    """Ordered list, without duplicates, of the interface texts found in the .js/.html files of the root. With 'log':
    the files skipped because they are too large. report: dictionary that receives what the script in the page cannot
    translate: "large" (the files not read), "drawn" (True if the game draws long sentences line by line), "letters"
    (the texts drawn with the pictures of the letters), "files" (the scripts in an unknown encoding) and "nothing" (True
    if they are almost all drawn with pictures, or if there is no text but the title)."""
    from . import web_texts  # (it reads the code with the functions above)
    found, large, long, letters, drawing, wrapping, read_back = {}, [], set(), [], False, False, set()
    construct, unseen = _construct_project(root), set()
    reader, unread = Reader(root), []
    for path in web_files(root):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        if construct and rel.lower() in _ENGINE_FILES:
            continue
        try:
            is_page = path.lower().endswith((".html", ".htm"))
            if is_page:
                # the html must be read from the original: our tag must not end up among the texts
                original = path + BACKUP_SUFFIX
                data = read(original if os.path.exists(original) else path)
                if data is None:
                    large.append("%s (%d MB)" % (rel, os.path.getsize(path) // (1024 * 1024)))
                    continue
                # visible text and attributes: single words too (PLAY, OK); then the code written in the page
                html = reader.text(path, data)
                texts, content = web_texts.in_page(html)
                found.update(dict.fromkeys(texts))
                unseen |= {normalize(t) for m in _OUTSIDE.finditer(html) for t in web_texts.nodes(m.group(2))}
            else:
                data = read(path)
                if data is None:
                    large.append("%s (%d MB)" % (rel, os.path.getsize(path) // (1024 * 1024)))
                    continue
                content = reader.text(path, data)
                if "\ufffd" in content and _unread(data, content):
                    unread.append(rel)
        except OSError:
            continue
        if not _LIBRARY.search(rel):
            drawing = drawing or bool(_DRAWING.search(content))
            wrapping = wrapping or bool(_WRAPPING.search(content))
            if _wraps_on_canvas(content) or _wraps_in_gdevelop(content):
                drawing = wrapping = True
            content = _without_pictures(content, letters)
        if construct:
            events = _EVENTS.search(content)
            content = content[events.start():] if events else content
        read_back |= web_texts.read_in_page(content)
        others, ink = [], adapter_ink.written_in(content)
        if ink:
            stories, content = adapter_ink.stories(content, _string_end, _decode)
            for story in stories:
                for _, t in adapter_ink.texts(story, whole=True):
                    found.setdefault(normalize(t), None)
                    if _long(t):
                        long.add(t)
                others += [(normalize(t), t) for t in adapter_ink.other_texts(story) if is_ui_text(t)]
        # ("^" before a text: a story that could not be read as a whole)
        for text, written in itertools.chain(others, web_texts.in_code(content, ink=bool(ink))):
            found.setdefault(text, None)
            if not _LIBRARY.search(rel) and _long(written):
                long.add(written)
    for g in construct_texts(construct, letters) if construct else ():
        found.setdefault(normalize(g), None)
        if _long(g):
            long.add(g)
    kept = {t for t in found if web_texts.is_read(t, read_back)}
    if report is not None:
        letters = letters if len(set(letters)) > 1 else []
        report.update(large=large, letters=letters, files=unread,
                      nothing=not (large or unread) and len(set(found) - kept - unseen) <= min(
                          MAX_BESIDE, len(set(letters)) // 10),
                      drawn=(drawing or construct is not None) and _drawn_by_lines(long, construct or wrapping))
    if log and large:
        log("  ! %d web game files too large, not read for the menus (over %d MB): %s" % (
            len(large), MAX_SIZE // (1024 * 1024), ", ".join(large[:3])))
    if log and kept:
        log("  Texts that stay in the original because the game reads them back from the screen: %d (e.g. %s)" % (
            len(kept), ", ".join([t for t in found if t in kept][:3])))
    return [t for t in found if t not in kept]


# --- writing --------------------------------------------------------------------------------

def generate_script(dictionary, construct=False, rpgmaker=False, only_whole=()):
    """The script with the dictionary. construct, rpgmaker: for a game made with them (see injector.js). only_whole: the
    entries that are translated only when nothing is around them (see web_texts.inside_translations)."""
    template_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "injector.js")
    with open(template_path, encoding="utf-8") as f:
        model = f.read()
    from . import web_texts
    entries = {normalize(k): v for k, v in dictionary.items() if v and normalize(k) != v}
    rules, pieces = web_texts.rules({k: v for k, v in entries.items() if web_texts.has_values(k)})
    # ensure_ascii: the dictionary becomes a safe JavaScript literal (no raw U+2028)
    if construct:
        model = model.replace("/*__CONSTRUCT__*/false", "true")
    if rpgmaker:
        model = model.replace("/*__RPGMAKER__*/false", "true")
    whole = {normalize(t): 1 for t in only_whole}
    for mark, data in (("/*__RULES__*/[]", rules), ("/*__PIECES__*/{}", pieces), ("/*__ONLY_WHOLE__*/{}", whole),
                       ("/*__DICTIONARY__*/{}", entries)):
        model = model.replace(mark, json.dumps(data, ensure_ascii=True, sort_keys=True))
    return model


def made_with_construct(root):
    return _construct_project(root) is not None


def _mask(html):
    """Copy of the page with comments and script/style content covered by spaces (same positions)."""
    def _spaces(m):
        return " " * len(m.group(0))

    html = re.sub(r"<!--.*?-->", _spaces, html, flags=re.S)
    return re.sub(r"(<(script|style)\b[^>]*>).*?(</\2\s*>)",
                  lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1)) - len(m.group(3))) + m.group(3),
                  html, flags=re.S | re.I)


def insert_tag(html):
    """Adds the tag right after <head> (before <base> and the other scripts).

    It never puts it inside a comment or before <!DOCTYPE> (the page would end up in quirks mode).
    """
    if SCRIPT_NAME in html:
        return html
    masked = _mask(html)
    for model in (r"<head\b[^>]*>", r"<html\b[^>]*>", r"<!doctype\b[^>]*>"):
        m = re.search(model, masked, re.I)
        if m:
            return html[:m.end()] + "\n" + TAG + html[m.end():]
    m = re.match(r"(?:\s|<!--.*?-->)*", html, re.S)
    return html[:m.end()] + TAG + "\n" + html[m.end():]


def check_script(path):
    """Syntax check with Node.js, if installed. None if the check is not possible."""
    node = shutil.which("node")
    if not node:
        return None
    try:
        r = subprocess.run([node, "--check", path], capture_output=True, timeout=60)  # only the outcome counts
    except (OSError, subprocess.SubprocessError):
        return None
    return r.returncode == 0
