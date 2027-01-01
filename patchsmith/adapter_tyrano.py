"""Games made with TyranoScript (and with TyranoBuilder and TyranoStudio, which write it): the story is in scenario
files, data/scenario/*.ks, plain text with tags in square brackets.

    *start|The label of a point of the story          #akane:happy   (who speaks, and the face)
    [chara_new name="akane" jname="Akane" storage="chara/akane/normal.png"]
    Good morning, [emb exp="f.name"].[l][r]
    [glink text="Go out" target="*out" x=300 y=200]   @bg storage="room.jpg"   ; a comment

What is translated: the sentences, the names shown with them and the values of the tags that show a text (TEXTS, and the
macros of the game that pass a value on to one of them). Everything else stays as it is, byte by byte; the texts of the
[html] blocks and those in the code are for the script in the game's page (see Analysis.on_page and adapter_webui.py).

The saved games hold the position in the file as a number: the index of the piece (a tag, a stretch of text, a label)
among those the engine finds. So a translated file has the same pieces, one for one, on the same lines: a piece no
longer needed (the second half of a sentence cut in two by a line break, a "ruby" with the pronunciation) becomes a tag
that does nothing, [r cond="false"], and a word that would need one more goes into the tag next to it,
[emb exp="'Hi '+(f.x)"].

Written from the behaviour of the engine (2013-2024); no code of TyranoScript is used here.
"""
import collections
import html as html_lib
import json
import os
import posixpath
import re

from . import adapter_webui, web_texts
from .adapter_gamemaker import path_language
from .adapter_rpgmaker import font_widths
from .adapter_webjson import MARKER

# {tag: the parameters shown to the player}
TEXTS = {
    "ptext": ("text",), "mtext": ("text",), "glink": ("text",), "button": ("hint",), "clickable": ("hint",),
    "dialog": ("text", "label_ok", "label_cancel"), "dialog_config": ("gotitle",), "dialog_config_ok": ("text",),
    "dialog_config_ng": ("text",), "edit": ("placeholder",), "pushlog": ("text",), "savesnap": ("title",),
    "autosave": ("title",), "loading_log": ("preload", "save"), "chara_new": ("jname",), "chara_ptext": ("name",),
    "text": ("val",),
}
NAMES = {("chara_new", "jname"), ("chara_ptext", "name")}
# values that are not texts: no message, the engine's own one, the icon alone
_KEPT_WORDS = {"loading_log": ("none", "default", "notext")}
# tags that stay inside a sentence; any other one is a break, unless it has text before and after it on its line
_INLINE = {"emb", "font", "resetfont", "ruby", "mark", "endmark", "graph", "delay", "resetdelay", "nowait", "endnowait",
           "l", "r"}
_BREAKS = {"p", "cm", "er", "ct", "s", "jump", "call", "return", "link", "endlink", "iscript", "endscript", "html",
           "endhtml", "macro", "endmacro", "chara_ptext"} | set(TEXTS)
_FREE = {"emb", "graph", "l"}  # those that may change places in the translation (the others go in pairs)
# the words of the engine shown to the player (tyrano/lang.js); the others are errors for the developer
WORDS = ("go_title", "exit_game", "not_saved", "confirm_beforeunload", "save_file_violation_1", "save_file_violation_2",
         "save_file_violation_3", "double_start", "initialized_saved_data", "initializing_saved_data",
         "saved_data_is_corrupted", "save_does_not_work", "resume_game", "apply_web_patch", "apply_patch_complete")
NO_WORDS = '[r cond="false"]'  # the tag that shows nothing
KIND_WORDS = {"jname": "character name", "speaker": "character name", "name": "character name",
              "word": "message", "line": ""}  # what a text is, for the translator
_SPACE = "\t\v\f\r \u00a0\u1680\u2028\u2029\u202f\u205f\u3000\ufeff" + "".join(map(chr, range(0x2000, 0x200b)))
_INVISIBLE = "\u200b"  # not a space for the engine: it does not cut what is before it
_IDEOGRAPH = re.compile("[\u3001-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff01-\uffee]")
_END = re.compile("[.!?…:。．！？：♪♥♡★☆」』）】)\"”~～―—]$")
_PARAM = re.compile(r"""[ \t]*([^\s=]+)(?:[ ]*=[ ]*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`(?:[^`\\]|\\.)*`|"""
                    r"""[^ "'`][^ ]*)?)?""")
_CODE_STRING = re.compile(r"""(["'])((?:(?!\1)[^\\\n])+)\1""")
_ARGUMENT = re.compile(r"(?:%|&mp\.)(\w+)(?:\|.*)?$")  # a value received by a macro
_FILE_NAME = re.compile(r"\.\w{2,4}$")
_FILES = ("storage", "graphic", "file", "folder", "target")  # parameters with the name of a file, or of a label
_EXPRESSIONS = ("exp", "preexp", "cond")
_USED = re.compile(r"\bmp\.(\w+)|(?:^|[\s\"'(])%(\w+)")
_STORED = re.compile(r"(?<![\w.])([\w.]+)\s*=\s*mp\.(\w+)")
_TOKEN = re.compile(r"\{(\d+)\}")
# the languages written without spaces between the words
_UNSPACED = ("ja", "zh", "th", "lo", "km", "my")
WRAP = {"r": 16, "other": 40}  # letters of a line from which a [r] is taken for the author's own word wrap

# --- the texts that only the script in the page can translate (see Analysis.on_page) ---
_GAP = web_texts.VALUE  # a tag inside an [html] block: what it writes there is known only while playing
_NODE = re.compile(r"(?:^|>)([^<>]+)(?=<|$)")  # a text between two tags, or between one and the end
_ATTRIBUTE = re.compile(r"""\s(?:title|alt|placeholder|aria-label)\s*=\s*(?:"([^"<>]+)"|'([^'<>]+)')""", re.I)
_UNSEEN = re.compile(r"<!--.*?(?:-->|$)|<(script|style)\b.*?(?:</\1\s*>|$)", re.S | re.I)
_MARKUP = re.compile(r"</?[a-zA-Z][^<>]*>")
_LONGEST = 2000  # characters of a text that the script in the page looks up (see injector.js)
_SHOWING = adapter_webui._UI_FUNCTIONS | {"html"}  # (jQuery, which the engine uses)
_LIBRARY = re.compile(r"(?:^|/)(?:(?:jquery|pixi|phaser|live2d)[\w.-]*|three)\.js$|\.min\.js$|polyfill|/vendors?/",
                      re.I)
_LIBRARY_HEADER = re.compile(r"\s*/\*!|.*@(?:license|preserve)\b", re.S)
_FUNCTION = re.compile(r"\bfunction\b|=>")
_DIRECTIVE = re.compile(r"use strict$|.*\b(?:gl_|vec[234]\b)", re.S)  # (the second: the programs of the video card)
# a name between quotes, or the key of a list ({Akane: "akane.ogg"})
_NAMED = re.compile(r"""(?=(["'`])((?:(?!\1)[^\\\n]){1,60})\1)|[{,]\s*(\w+)\s*:""")

Param = collections.namedtuple("Param", "value start end quote")


class TyranoError(ValueError):
    """The file cannot be read, or the rewritten one does not match."""


class Element:
    """A piece of a scenario file, as the engine counts them: kind "text", "tag", "speaker", "label" or "code"."""
    __slots__ = ("line", "start", "end", "kind", "name", "params", "text")

    def __init__(self, line, start, end, kind, name="", params=None, text=""):
        self.line, self.start, self.end = line, start, end
        self.kind, self.name, self.params, self.text = kind, name, params or {}, text


# --- reading ---------------------------------------------------------------------------------------------------------

def _parameters(tag, at):
    """(name, {parameter: Param}) of a tag without its brackets; 'at': where it begins in the line."""
    m = re.match(r" *([^ ]*)", tag)
    name, p, params = m.group(1).strip(_SPACE), m.end(), {}
    while p < len(tag):
        m = _PARAM.match(tag, p)
        if not m or m.end() == p:
            break
        if m.group(2) is not None:
            raw = m.group(2)
            quote = raw[0] if raw[0] in "\"'`" else ""
            value = (raw[1:-1] if quote else raw).strip(_SPACE)
            params[m.group(1)] = Param(value, at + m.start(2), at + m.end(2), quote)
        p = m.end()
    return name, params


def _tag_end(line, p, quotes):
    """The index of the bracket that closes the tag opened in p, -1 if it is not closed. quotes: the brackets between
    quotes do not count (versions from 2022)."""
    depth, inside = 0, ""
    for i in range(p, len(line)):
        c = line[i]
        if inside:
            inside = "" if c == inside else inside
        elif quotes and depth and c in "\"'`":
            inside = c
        elif c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if not depth:
                return i
    return -1


def parse(lines, quotes=True):
    """The elements of a scenario file, in the order (and with the count) of the engine. The content of [html] is code
    too, with the name "html"."""
    found, comment, script, html = [], False, False, False
    for n, line in enumerate(lines):
        body = line.strip(_SPACE)
        at = line.find(body) if body else 0
        end = at + len(body)
        first = body[:1]
        if "endscript" in body:
            script = False
        if comment:
            comment = body != "*/"
        elif body == "/*":
            comment = True
        elif first in ("", ";"):
            pass
        elif first == "#" and not script:
            a = at + 1
            b = line.find(":", a, end)
            b = end if b < 0 else b
            name = line[a:b]
            a += len(name) - len(name.lstrip(_SPACE))
            found.append(Element(n, a, a + len(name.strip(_SPACE)), "speaker", text=name.strip(_SPACE)))
        elif first == "#" or first == "*":
            found.append(Element(n, at, end, "label" if first == "*" else "code", text=body))
        elif first == "@":
            name, params = _parameters(line[at + 1:end], at + 1)
            found.append(Element(n, at, end, "tag", name, params))
            script = script or name == "iscript"
            html = (html or name == "html") and name != "endhtml"
        else:
            p = at + 1 if first == "_" else at
            while p < end:
                q = end if script else line.find("[", p, end)
                q = end if q < 0 else q
                if q > p:
                    text = line[p:q]
                    if "\\" in text and "[" == line[q:q + 1]:  # (a bracket written as such: the line is left alone)
                        text, q = line[p:end], end
                    found.append(Element(n, p, q, "code" if script or html or "\\" in text else "text",
                                         "html" if html and not script else "", text=text))
                    p = q
                    continue
                q = _tag_end(line[:end], p, quotes)
                closed = q >= 0
                q = q if closed else end - 1
                name, params = _parameters(line[p + 1:q if closed else end], p + 1)
                found.append(Element(n, p, q + 1, "tag", name, params if closed else {}))
                script = script or name == "iscript"
                html = (html or name == "html") and name != "endhtml"
                p = q + 1
    return found


def _decode(data):
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    try:
        text = data[len(bom):].decode("utf-8")
    except UnicodeDecodeError as e:
        raise TyranoError("it is not text in UTF-8 (%s)" % e) from e
    if "\0" in text:
        raise TyranoError("it is not a text file")
    return bom, text


# --- the game --------------------------------------------------------------------------------------------------------

def roots(folder, depth=6):
    """The folders of the games made with TyranoScript inside 'folder': those with data/scenario and tyrano."""
    found, base = [], os.path.abspath(folder)
    for root, dirs, _ in os.walk(base):
        names = {d.lower(): d for d in dirs}
        if "tyrano" in names and "data" in names and os.path.isdir(os.path.join(root, names["data"], "scenario")):
            found.append(root)
        level = 0 if root == base else os.path.relpath(root, base).count(os.sep) + 1
        dirs[:] = sorted(d for d in dirs if d.lower() not in ("node_modules", "locales", ".git")
                         and level < depth)
    return found


def _scenarios(root):
    """The .ks files of a game (scenario, and the plugins in data/others), relative to 'root'."""
    found = []
    for at, dirs, files in os.walk(os.path.join(root, "data")):
        dirs.sort()
        found += [os.path.relpath(os.path.join(at, f), root).replace(os.sep, "/") for f in sorted(files)
                  if f.lower().endswith(".ks") and MARKER not in f]
    return found


def _read(path):
    from .adapter_rpgmaker import original_path
    try:
        with open(original_path(path), "rb") as f:
            return f.read()
    except OSError:
        return b""


def _is_shown(text, rule=adapter_webui.is_shown_text):
    """One of the rules of adapter_webui, which are for the short texts of a menu, for the long ones too."""
    start = text if len(text) <= 400 else text[:400].rsplit(" ", 1)[0].rstrip("(,=")
    return len(text) <= _LONGEST and rule(start)


def html_texts(markup):
    """The texts of a piece of a page: those between its tags, and those of the attributes that are shown."""
    markup = _UNSEEN.sub("<>", markup)
    found = _NODE.findall(markup) + [a or b for a, b in _ATTRIBUTE.findall(markup)]
    return [adapter_webui.normalize(html_lib.unescape(t)) for t in found]


def script_texts(code):
    """The texts of a script that may appear on the screen. Nothing says which ones do, and it may use them as names: so
    it stays as it is, and the script in the page translates those that the game shows."""
    found = []
    for text, shown in adapter_webui.js_literals(code, context=True, functions=_SHOWING):
        if shown is None or not 1 < len(text) <= 2 * _LONGEST or _DIRECTIVE.match(text):
            continue
        text = adapter_webui._decode(text)
        if _MARKUP.search(text):
            found += filter(_is_shown, html_texts(text))
            continue
        text = adapter_webui.normalize(text)
        if _is_shown(text, adapter_webui.is_shown_text if shown else adapter_webui.is_ui_text):
            found.append(text)
    return found


def _is_library(name, code):
    """True for a script that is not about this game: a library, or anything a program made shorter (not a long list of
    texts on one line, which has no functions)."""
    return bool(_LIBRARY.search(name) or _LIBRARY_HEADER.match(code[:2000]) or "define.amd" in code) or \
        len(code) > max(5000, 300 * (code.count("\n") + 1)) and 500 * len(_FUNCTION.findall(code)) > len(code)


def _scripts(root, read):
    """[(path, code)] of the scripts that the scenarios load: [loadjs], from data/others."""
    names = dict.fromkeys(posixpath.normpath("data/others/" + e.params["storage"].value.replace("\\", "/"))
                          for _, elements in read for e in elements
                          if e.kind == "tag" and e.name == "loadjs" and "storage" in e.params)
    found = [(n, _read(os.path.join(root, *n.split("/")))) for n in names
             if n.startswith("data/") and n.lower().endswith(".js")]
    return [(n, adapter_webui.source(data)) for n, data in found if 0 < len(data) <= adapter_webui.MAX_SIZE]


class Analysis:
    """What is known of a game before translating it. files: [(path from the root, number of texts)]; settings: for the
    game profile (see TyranoFile); unreadable: the scenario files that are not text; in_code: sentences written in the
    scripts, or given to a macro whose script uses them, which stay as they are; on_page: the texts for the script in
    the page, which are those, without the ones it can never find, and the others that are not in a sentence or in a
    tag (in the [html] blocks, in the .js files, kept in a variable by a macro); cuts: the game may break the lines
    inside a word; languages: those of the translations made by the authors."""
    def __init__(self, root):
        parser = _read(os.path.join(root, "tyrano", "plugins", "kag", "kag.parser.js"))
        config = _read(os.path.join(root, "data", "system", "Config.tjs")).decode("utf-8", "replace")
        options = {k: v.strip().strip("\"'") for k, v in re.findall(r"^;\s*([\w.]+)\s*=\s*([^;\r\n]*)", config, re.M)}
        # before 2022, and later on request, the engine deletes the spaces in the values of the tags (not the tabs)
        keeps = b"KeepSpaceInParameterValue" in parser and options.get("KeepSpaceInParameterValue") != "1"
        self.settings = {"quotes": b"start_quot" in parser or not parser, "tabs": not keeps, "names": [], "kept": [],
                         # shown: {name in the scripts: the one the player reads}; speakers: {macro: who speaks after}
                         # called: {macro: {parameter with the name of a character: "name" or "jname"}}
                         "macros": {}, "shown": {}, "speakers": {}, "called": {}}
        self.cuts = options.get("WordBreak") == "false" or options.get("defaultChEffect", "none") not in (
            "none", "fadeIn", "")
        lang = os.path.join(root, "data", "others", "lang")  # (version 6: translations made by the authors)
        self.languages = {c for c in map(path_language, os.listdir(lang) if os.path.isdir(lang) else ()) if c}
        self.files, self.unreadable, self.in_code = [], [], []
        self.scenarios = _scenarios(root)
        read, codes, self._in_scripts, self._files = [], [], {}, {}
        # {macro: its parameters used in an expression}, {(macro, parameter): variables that keep it}, {macro: its
        # parameters written by [emb]}, what [emb] writes: in the messages, so one letter at a time
        self._in_expressions, self._variables, self._written, self._embedded = {}, {}, {}, set()
        self._blocks, self._pages = [], []  # the code of each script and expression, the content of each [html]
        for rel in self.scenarios:
            try:
                text = _decode(_read(os.path.join(root, *rel.split("/"))))[1]
                read.append((rel, parse(text.split("\n"), self.settings["quotes"])))
            except Exception:  # noqa: BLE001 - not text, or written in a way nobody foresaw: the others go on
                self.unreadable.append(rel)
        for _, elements in read:
            self._look(elements, codes)
        for _ in range(3):  # (macros that call other macros)
            if not any([self._macros(elements) for _, elements in read]):
                break
        scripts = _scripts(root, read)
        strings = {m.group(2) for code in codes for m in _CODE_STRING.finditer(code)}
        tags = [e for _, elements in read for e in elements if e.kind == "tag"]
        jnames = {e.params["jname"].value for e in tags if "jname" in e.params}
        # a name that the scripts compare, or that another tag looks up, must stay the same everywhere
        keys = {e.params["name"].value for e in tags
                if e.name in ("voconfig", "fuki_chara") and "name" in e.params} - jnames
        keys |= {m.group(2) or m.group(3) for code in codes + self._pages + [code for _, code in scripts]
                 for m in _NAMED.finditer(code)}
        self.settings["kept"] = sorted((strings | keys) & (jnames | {
            e.text for _, elements in read for e in elements if e.kind == "speaker"} | {
            e.params[k].value for e in tags for k in self.settings["called"].get(e.name, ()) if k in e.params}))
        values = list(self._given(tags, self._in_scripts))
        strings |= set(values)
        values += self._given(tags, self._in_expressions)
        strings |= set(self._given(tags, {m: {k for k in names if k in self._written.get(m, ()) or
                                              self._variables.get((m, k), set()) & self._embedded}
                                          for m, names in self._in_expressions.items()}))
        self.in_code = sorted(s for s in strings if _IDEOGRAPH.search(s) and len(s) > 3 or s.count(" ") >= 3)
        ideographs = total = 0
        for rel, _ in read:
            path = os.path.join(root, *rel.split("/"))
            try:
                f = TyranoFile(path, self.settings, _read(path))
                f.said()
            except Exception:  # noqa: BLE001 - (as above)
                self.unreadable.append(rel)
                continue
            if f.texts():
                self.files.append((rel, len(f.texts())))
                ideographs += sum(bool(_IDEOGRAPH.search(t)) for _, t in f.texts())
                total += len(f.texts())
        nodes = {t: web_texts.source(t, True) if _GAP in t else t if _is_shown(t) else None
                 for page in self._pages for t in html_texts(page)}
        # (the plugins are often Japanese, whatever the language of the game: their messages would be of no use)
        in_scripts = [t for code in self._blocks + [c for n, c in scripts if not _is_library(n, c)]
                      for t in script_texts(code) if bool(_IDEOGRAPH.search(t)) == (2 * ideographs > total)]
        # who speaks, if a macro says it (#%who): the name is in a tag that may use it for more
        names = [_sets_speaker(e, self.settings["speakers"]) for e in tags if _ARGUMENT.match(
            self.settings["speakers"].get(e.name) or "")]
        self.on_page = list(dict.fromkeys(
            [s for s in self.in_code if not _MARKUP.search(s)] + [t for t in nodes.values() if t]
            + [t for t in values if _is_shown(t, adapter_webui.is_ui_text)] + in_scripts
            + [t for t in names if t and t[0] not in "&%" and adapter_webui.is_shown_text(t)]))
        words = os.path.join(root, "tyrano", "lang.js")
        if self.files and _read(words):
            try:
                count = len(TyranoFile(words, self.settings, _read(words)).texts())
            except TyranoError:
                count = 0
            if count:
                self.files.append(("tyrano/lang.js", count))

    def _given(self, tags, used):
        """The values given to the macros of the game in the parameters 'used' ({macro: names}), without those already
        translated in the tag and the names of files."""
        for e in tags:
            for k in sorted(used.get(e.name, set()).difference(shown_parameters(
                    e.name, self.settings["macros"]), self._files.get(e.name, ()))):
                if k in e.params and not _FILE_NAME.search(e.params[k].value) and e.params[k].value[:1] not in "&%":
                    yield e.params[k].value

    def _look(self, elements, codes):
        script, page = False, None  # page: the content of the [html] it is in
        for e in elements:
            if e.kind == "tag" and e.name in ("html", "endhtml"):
                self._pages += [page] if page else []
                page = "" if e.name == "html" else None
            elif page is not None and e.kind in ("tag", "code"):  # (the engine puts the lines one after the other)
                page += _GAP if e.kind == "tag" else e.text if e.name == "html" else ""
            elif e.kind == "tag" and e.name == "emb" and "exp" in e.params:
                self._embedded.add(e.params["exp"].value)
            if e.kind == "code" and e.name != "html":
                codes.append(e.text)
                if script:
                    self._blocks[-1] += "\n" + e.text
                else:
                    self._blocks.append(e.text)
            script = e.kind == "code" and e.name != "html"
            if e.kind == "tag":
                found = [p.value for k, p in e.params.items() if k in ("exp", "cond") or p.value.startswith("&")]
                codes += found
                self._blocks += found
                if e.name == "chara_new" and "name" in e.params and \
                        e.params["name"].value not in self.settings["names"]:
                    self.settings["names"].append(e.params["name"].value)
                if e.name == "chara_new" and {"name", "jname"} <= set(e.params):
                    self.settings["shown"][e.params["name"].value] = e.params["jname"].value

    def _macros(self, elements):
        """The macros of the game whose parameters end up in a text shown to the player, and only there."""
        macros, current, added = self.settings["macros"], None, False
        speakers, depth = {}, 0  # depth: how many [if] it is in, where who speaks is known only while playing
        shown, other, called, page = {}, {}, self.settings["called"], False
        for e in elements:
            page = (page or e.name == "html") and not (e.kind == "tag" and e.name == "endhtml")
            if e.kind == "tag" and e.name == "macro":
                current, depth = e.params["name"].value if "name" in e.params else None, 0
            elif e.kind == "tag" and e.name == "endmacro":
                current = None
            elif current and e.kind in ("speaker", "tag"):
                who = _sets_speaker(e, self.settings["speakers"])
                depth += (e.name == "if") - (e.name == "endif")
                if who is not None:
                    speakers[current] = "" if (depth or "cond" in e.params) and speakers.get(current) != who else who
            if current and e.kind == "tag" and e.name != "macro":
                if "*" in e.params:  # it receives all the parameters of the macro
                    shown.setdefault(current, set()).update(
                        k for k in shown_parameters(e.name, macros) if k not in e.params)
                for key, p in e.params.items():
                    m = _ARGUMENT.match(p.value)
                    if e.name == "emb" and key == "exp" and re.fullmatch(r"mp\.\w+", p.value):
                        shown.setdefault(current, set()).add(p.value[3:])
                        if not page:
                            self._written.setdefault(current, set()).add(p.value[3:])
                    elif m and key in shown_parameters(e.name, macros):
                        shown.setdefault(current, set()).add(m.group(1))
                        kind = key if (e.name, key) in NAMES else called.get(e.name, {}).get(key)
                        if kind and m.group(1) not in called.get(current, {}):
                            called.setdefault(current, {})[m.group(1)], added = kind, True
                    else:
                        used = {a or b for a, b in _USED.findall(p.value)}
                        other.setdefault(current, set()).update(used)
                        if key in _FILES:
                            self._files.setdefault(current, set()).update(used)
                        elif key in _EXPRESSIONS or key in self._in_expressions.get(e.name, ()):
                            known = self._in_expressions.setdefault(current, set())
                            added = added or not used <= known
                            known |= used
                            for name in used:  # (the variables that keep it here, or in the macro that receives it)
                                self._variables.setdefault((current, name), set()).update(
                                    {v for v, n in _STORED.findall(p.value) if n == name},
                                    self._variables.get((e.name, key), ()))
            elif current and e.kind == "code":
                used = {a or b for a, b in _USED.findall(e.text)}
                other.setdefault(current, set()).update(used)
                self._in_scripts.setdefault(current, set()).update(used)
        for macro, who in speakers.items():
            if self.settings["speakers"].get(macro) != who:
                self.settings["speakers"][macro], added = who, True
        for macro, names in shown.items():
            names = sorted(names - other.get(macro, set()) - set(macros.get(macro, ())))
            if names and macro not in TEXTS:
                macros[macro] = sorted(set(macros.get(macro, ())) | set(names))
                added = True
        return added


def lacking(root, letters):
    """{font file: which of the letters it lacks} for the fonts of the game itself (tyrano/css/font.css). The game shows
    those letters with another font of the computer, as any web page does."""
    folder, found = os.path.join(root, "tyrano", "css"), {}
    css = re.sub(r"/\*.*?\*/", "", _read(os.path.join(folder, "font.css")).decode("utf-8", "replace"), flags=re.S)
    for block in re.findall(r"@font-face\s*\{([^}]*)\}", css, re.I):
        for name in re.findall(r"url\(\s*[\"']?([^\"')?#]+\.(?:ttf|otf|woff))\b", block, re.I):
            widths = font_widths(os.path.normpath(os.path.join(folder, name)))
            if widths:
                missing = "".join(c for c in letters if c not in widths)
                if missing:
                    found[name.split("/")[-1]] = missing
                break
    return found


def _sets_speaker(e, macros):
    """The name in the scripts that an element gives to who speaks ("" for nobody); None if it says nothing about it.
    macros: those of the game that do it, with the name (see Analysis)."""
    if e.kind == "speaker":
        return e.text
    if e.kind == "label":
        return ""
    if e.kind != "tag":
        return None
    if e.name in ("macro", "endmacro"):
        return ""
    if e.name == "chara_ptext":  # (what the engine does with #Eileen)
        return e.params["name"].value if "name" in e.params else ""
    name = macros.get(e.name)
    received = _ARGUMENT.match(name or "")
    if not received:
        return name
    return e.params[received.group(1)].value if received.group(1) in e.params else ""


def shown_parameters(tag, macros):
    return TEXTS.get(tag) or macros.get(tag, ())


# --- a file ----------------------------------------------------------------------------------------------------------

class TyranoFile:
    """A scenario file, or tyrano/lang.js (the messages of the engine). settings: Analysis.settings."""
    def __init__(self, path, settings=None, data=None):
        if data is None:
            with open(path, "rb") as f:
                data = f.read()
        self.settings = dict(settings or {})
        self._names, self._kept = (set(self.settings.get(k, ())) for k in ("names", "kept"))
        self._bom, self._text = _decode(data)
        # (the backup of lang.js has a name of its own)
        self.words = os.path.basename(path).lower().startswith("lang.js")
        self._lines = self._text.split("\n")
        self._quotes = self.settings.get("quotes", True)
        self._elements = [] if self.words else parse(self._lines, self._quotes)
        self._units = self._find_words() if self.words else self._find()

    def texts(self):
        """[(position, text)]; {1}, {2}... are the tags inside a sentence."""
        return [(pos, u["text"]) for pos, u in self._units.items()]

    def said(self):
        """[(text, name)] of the sentences after the name of who speaks (#Eileen; see speakers.py)."""
        shown = {e.params["name"].value: e.params["jname"].value for e in self._elements
                 if e.kind == "tag" and e.name == "chara_new" and {"name", "jname"} <= set(e.params)}
        shown = dict(self.settings.get("shown") or {}, **shown)
        at = {u["at"][0]: u["text"] for u in self._units.values() if "tags" in u}
        output, speaker = [], None
        choices = []  # for each [if] it is in: who spoke before, and who may speak after it
        for i, e in enumerate(self._elements):
            who = _sets_speaker(e, self.settings.get("speakers") or {})
            if who is not None:  # (a value known only while playing: nobody)
                before, speaker = speaker, None if who[:1] in ("&", "%") else shown.get(who, who)
                speaker = None if "cond" in e.params and before != speaker else speaker
            elif e.kind == "tag" and e.name == "if":
                choices.append((speaker, [speaker]))
            elif e.kind == "tag" and e.name in ("elsif", "else", "endif") and choices:
                before, ends = choices[-1]
                ends.append(speaker)
                speaker = before
                if e.name == "else":
                    del ends[0]  # (one of the parts is always played)
                elif e.name == "endif":
                    choices.pop()
                    speaker = ends[0] if len(set(ends)) == 1 else None
            if i in at and speaker:
                output.append((at[i], speaker))
        return output

    @staticmethod
    def actors():
        return {}

    @staticmethod
    def key_of(pos):
        """What the text is, for the translator: "name", "choice"..., "" for the sentences."""
        return KIND_WORDS.get(pos[0], "label")

    # --- finding the texts

    def _find_words(self):
        units = {}
        for key in WORDS:
            m = re.search(r"""^[ \t]*["']?%s["']?\s*:\s*("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')""" % key,
                          self._text, re.M)
            if m and _has_letters(m.group(1)) and "\\" not in m.group(1):
                units[("word", key)] = {"text": m.group(1)[1:-1], "at": m.span(1)}
        return units

    def _translatable(self, text):
        return _has_letters(text) and not text.startswith(("&", "%")) and "\\" not in text and not _TOKEN.search(text)

    def _is_name(self, name, key):
        """True for a name shown as it is: not the internal name of a character, nor one the scripts compare."""
        return self._translatable(name) and name not in self._kept and (key == "jname" or name not in self._names)

    def _find(self):
        units, current = {}, []
        macros, called = self.settings.get("macros", {}), self.settings.get("called", {})
        elements = self._elements

        def _close():
            unit = self._sentence(current)
            if unit:
                units[("line", unit["at"][0])] = unit
            current.clear()

        for i, e in enumerate(elements):
            if e.kind == "text":
                if self._ended(current, i):
                    _close()
                current.append(i)
                continue
            if e.kind == "tag" and self._inside(i):
                if e.name == "emb" and self._ended(current, i):
                    _close()
                current.append(i)
            else:
                _close()
            if e.kind == "speaker" and self._is_name(e.text, "name"):
                units[("speaker", i)] = {"text": e.text, "at": [i], "param": None, "name": True}
            elif e.kind == "tag":  # (inside a sentence too: a macro of the game with a text of its own)
                for key in shown_parameters(e.name, macros):
                    p = e.params.get(key)
                    name = key if (e.name, key) in NAMES else called.get(e.name, {}).get(key)
                    if p and p.value not in _KEPT_WORDS.get(e.name, ()) and (
                            self._is_name(p.value, name) if name else self._translatable(p.value)):
                        units[(key, i)] = {"text": p.value, "at": [i], "param": key, "name": bool(name)}
        _close()
        return units

    def _inside(self, i):
        """True if the tag can be inside a sentence: one that changes how the text looks, or any other one with text
        before (not a complete sentence) and after it, on the same line."""
        e = self._elements[i]
        if e.name in _BREAKS or self._lines[e.line][e.start] == "@":
            return False
        if e.name in _INLINE:
            return True
        for step in (-1, 1):
            k = i + step
            while 0 <= k < len(self._elements) and self._elements[k].line == e.line and \
                    self._elements[k].kind == "tag" and self._elements[k].name not in _BREAKS:
                k += step
            if not (0 <= k < len(self._elements) and self._elements[k].line == e.line and
                    self._elements[k].kind == "text") or step < 0 and _END.search(self._elements[k].text.strip(_SPACE)):
                return False
        return True

    def _ended(self, current, i):
        """True if the sentence that is being read ends before the element i: there is a click, a line break or a new
        line after a text that ends like a sentence, or like the entry of a list."""
        last = next((k for k in reversed(current) if self._elements[k].kind == "text" or
                     self._elements[k].name == "emb"), None)
        if last is None:
            return False
        a, b = self._elements[last], self._elements[i]
        names = {self._elements[k].name for k in current if k > last}
        if a.line == b.line and not names & {"l", "r"}:
            return False
        text = a.text.strip(_SPACE) if a.kind == "text" else ""
        if _END.search(text) or {"l", "r"} <= names:
            return True
        if "r" not in names:
            return False
        length = sum(len(self._elements[k].text) for k in current if self._elements[k].line == a.line)
        return length < WRAP["r" if _IDEOGRAPH.search(text) else "other"]

    def _sentence(self, current):
        """The unit of the elements 'current' (tags without a meaning at the ends are left out), or None."""
        def _content(k):
            return self._elements[k].kind == "text" or self._elements[k].name == "emb"
        while current and not _content(current[0]):
            current.pop(0)
        while current and not _content(current[-1]):
            current.pop()
        if not any(self._elements[k].kind == "text" and _has_letters(self._elements[k].text) for k in current):
            return None
        text, tags, before, gap = "", [], None, False
        for k in current:
            e = self._elements[k]
            if e.kind == "tag":
                if e.name == "ruby" or (e.name == "r" and before is not None):
                    gap = gap or e.name == "r"
                    continue
                tags.append(k)
                text += "{%d}" % len(tags)
                continue
            piece = e.text
            if before is not None and before.line != e.line:
                piece = piece.lstrip(_SPACE)
            if before is not None and (gap or before.line != e.line) and not text.endswith("}") and \
                    not text[-1:].isspace() and not piece[:1].isspace() and \
                    not _IDEOGRAPH.search(text[-1:]) and not _IDEOGRAPH.search(piece[:1]):
                text += " "
            text += piece
            before, gap = e, False
        core = text.strip(_SPACE)
        if not core or any(_TOKEN.search(self._elements[k].text) for k in current if self._elements[k].kind == "text"):
            return None
        lead = text[:len(text) - len(text.lstrip(_SPACE))]
        return {"text": core, "at": list(current), "tags": tags, "lead": lead, "tail": text[len(lead) + len(core):]}

    # --- writing

    def serialize(self, replacements, dest="it"):
        """(bytes, {position: reason}) with the translations {position: text}; the reasons are those of the texts that
        cannot be written and stay as they are."""
        rejected = {}
        if self.words:
            text = self._text
            for pos, new in sorted(replacements.items(), key=lambda x: -self._units[x[0]]["at"][0]):
                a, b = self._units[pos]["at"]
                text = text[:a] + json.dumps(new.replace("\n", " "), ensure_ascii=False) + text[b:]
            return self._bom + text.encode("utf-8"), rejected
        spaced = dest.split("-")[0] not in _UNSPACED
        changed = {}  # {index of the element: ("text" or "tag", what is written in its place, name of the tag)}
        owners = {}  # {index of the element: positions of the translations written there}
        # (the sentences last: they may contain a tag with a text of its own, already translated. They are known by
        # their tags, not by the position: a macro of the game may have a parameter called "line")
        for pos, new in sorted(replacements.items(), key=lambda x: "tags" in self._units[x[0]]):
            unit = self._units[pos]
            try:
                pieces = self._write(unit, new, spaced, changed) if "tags" in unit else {
                    unit["at"][0]: self._write_value(unit, new, changed.get(unit["at"][0]))}
            except TyranoError as e:
                rejected[pos] = str(e)
                continue
            changed.update(pieces)
            for i in pieces:
                owners.setdefault(i, []).append(pos)
        if changed and spaced:
            self._whole_words(changed)
        while True:
            lines = self._rebuild(changed)
            wrong = self._differences(lines, changed)
            if not wrong:
                break
            if not wrong & set(changed):
                raise TyranoError("the file read back is different")
            refused = {pos for i in wrong for pos in owners.get(i, ())}
            refused |= {pos for p in refused for i in self._units[p]["at"] for pos in owners.get(i, ())}
            for pos in refused:
                rejected[pos] = "the game would misinterpret the file with this translation"
                for i in self._units[pos]["at"]:
                    changed.pop(i, None)
            changed = {i: c for i, c in changed.items() if i not in wrong}
        return self._bom + "\n".join(lines).encode("utf-8"), rejected

    @staticmethod
    def _clean(new, original):
        """The translation without the characters that mean something to the engine."""
        new = new.replace("\n", " ").strip(_SPACE)
        if "[" not in original and "]" not in original:
            new = new.replace("[", "(").replace("]", ")")
        for c in "\\<":
            if c in new and c not in original:
                raise TyranoError("the game uses the character %s for its own commands" % c)
        return new

    def _value(self, new, quote):
        """A value between quotes: no quote of the same kind inside, and the spaces the engine does not delete."""
        if quote == '"':
            new = re.sub(r'"(?=\w)', "“", new).replace('"', "”")
        elif quote == "'":
            new = new.replace("'", "’")
        elif quote in new:
            new = new.replace(quote, "’")
        return new.replace(" ", "\t") if self.settings.get("tabs") and quote != "`" else new

    def _write_value(self, unit, new, before=None):
        """The name, or the tag with the new value of a parameter. before: the same tag with another one written."""
        e = self._elements[unit["at"][0]]
        new = self._clean(new, unit["text"])
        if new[:1] in ("&", "%") or ("#" in new and "#" not in unit["text"] and not self._quotes):
            raise TyranoError("the game uses the character %s for its own commands" % new[:1])
        if unit["name"]:  # the same in chara_new and after a "#"
            new = self._value(re.sub("['`]", "’", new.replace(":", " ")), '"')
        if unit["param"] is None:
            return "speaker", new, ""
        raw = before[1] if before else self._raw(e)
        p = _parameters(raw[1:].rstrip("]") if raw[0] == "[" else raw[1:], 1)[1][unit["param"]]
        quote = p.quote or '"'
        new = self._value(new, quote)
        if e.name == "mtext":  # (it moves its letters one by one: an ordinary space would have no width)
            new = re.sub("[ \t]", "\u00a0", new)
        return "tag", raw[:p.start] + quote + new + quote + raw[p.end:], e.name

    def _raw(self, e):
        return self._lines[e.line][e.start:e.end]

    def _write(self, unit, new, spaced, changed):
        """{element: what goes in its place} for a sentence: as many pieces as there were, in the order of the
        translation; those left over become tags that do nothing. changed: the tags already written with a new text."""
        new = self._clean(new, unit["text"])
        parts = _TOKEN.split(new)
        numbers = [int(n) for n in parts[1::2]]
        tags = unit["tags"]
        if sorted(numbers) != list(range(1, len(tags) + 1)):
            raise TyranoError("the codes of the sentence are not all there")
        fixed = [n for n in numbers if self._elements[tags[n - 1]].name not in _FREE]
        if fixed != sorted(fixed):
            raise TyranoError("the codes of the sentence are in a different order")
        parts[0] = unit["lead"] + parts[0]
        parts[-1] += unit["tail"]
        if spaced and not parts[0][:1].isspace() and self._follows(unit["at"][0]):
            parts[0] = " " + parts[0]
        pieces = []
        for i, part in enumerate(parts):
            if i % 2:
                k = tags[int(part) - 1]
                e = self._elements[k]
                pieces.append(["tag", changed[k][1] if k in changed else self._raw(e), e.name, e])
            elif part:
                pieces.append(["text", part, "", None])
        while len(pieces) > len(unit["at"]):
            self._fold(pieces)
        # (at the beginning of a text the first versions of the engine take & and % for a variable)
        out = [(p[0], _INVISIBLE + p[1] if p[0] == "text" and p[1][0] in "&%" else p[1], p[2]) for p in pieces]
        out += [("tag", NO_WORDS, "r")] * (len(unit["at"]) - len(out))
        return dict(zip(unit["at"], out))

    def _fold(self, pieces):
        """One piece less: a text goes inside the [emb] next to it, as a part of its expression."""
        for i, piece in enumerate(pieces):
            if piece[0] == "text" and not piece[1].strip(_SPACE) and 0 < i < len(pieces) - 1:
                del pieces[i]
                return
        for i in sorted(range(len(pieces)), key=lambda k: len(pieces[k][1])):
            for j in (i + 1, i - 1) if pieces[i][0] == "text" else ():
                p = pieces[j][3].params.get("exp") if 0 <= j < len(pieces) and pieces[j][2] == "emb" else None
                if not p or p.value.startswith("&"):
                    continue
                e, raw = pieces[j][3], self._raw(pieces[j][3])
                before, quote, code, after = pieces[j][4] if len(pieces[j]) > 4 else (
                    raw[:p.start - e.start], p.quote or ("'" if '"' in p.value else '"'), p.value,
                    raw[p.end - e.start:])
                if quote in code or "#" in pieces[i][1] and not self._quotes:
                    continue
                inner = "'" if quote == '"' else '"'
                text = inner + self._value(self._value(pieces[i][1], inner), quote) + inner
                code = "%s+(%s)" % (text, code) if i < j else "(%s)+%s" % (code, text)
                pieces[j][1:] = [before + quote + code + quote + after, "emb", e, (before, quote, code, after)]
                del pieces[i]
                return
        raise TyranoError("the sentence would need one more piece than the original has")

    def _follows(self, i):
        """True if the sentence goes on, on the same row of the screen, after one written without spaces (Japanese):
        then a space is needed between the two."""
        for k in range(i - 1, -1, -1):
            e = self._elements[k]
            if e.kind == "text":
                return bool(_IDEOGRAPH.search(e.text.strip(_SPACE)[-1:]))
            if e.kind != "tag" or e.name not in _INLINE or e.name == "r":
                return False
            if e.name == "emb":
                return False
        return False

    def _whole_words(self, changed):
        """The effects that move the letters one by one (each in a block of its own) make the engine break the lines
        inside the words, which is no problem in Japanese: in their place the one that does not, "fadeIn"."""
        if not any(_IDEOGRAPH.search(u["text"]) for u in self._units.values()):
            return
        for i, e in enumerate(self._elements):
            p = e.params.get("effect") if e.kind == "tag" and e.name in ("font", "deffont") else None
            if p and i not in changed and p.value not in ("", "none", "fadeIn", "undefined") and \
                    p.value[:1] not in "&%":
                raw = self._raw(e)
                changed[i] = ("tag", raw[:p.start - e.start] + '"fadeIn"' + raw[p.end - e.start:], e.name)

    def _rebuild(self, changed):
        lines, by_line = list(self._lines), {}
        for i, e in enumerate(self._elements):
            by_line.setdefault(e.line, []).append(i)
        for n in {self._elements[i].line for i in changed}:
            line, at, new = self._lines[n], by_line[n], ""
            start, end = self._elements[at[0]].start, self._elements[at[-1]].end
            for i in at:
                e = self._elements[i]
                new += changed[i][1] if i in changed else line[e.start:e.end]
            before = line[:start]
            if self._elements[at[0]].kind == "text" or line[start] == "[":
                if new[:1] in _SPACE or new[0] in "_*#@;" or new.strip(_SPACE) == "/*":
                    before = before if before.endswith("_") else before + "_"
                if new[-1] in _SPACE:
                    new += _INVISIBLE
            lines[n] = before + new + line[end:]
        return lines

    def _differences(self, lines, changed):
        """The elements that the engine would no longer read as they should be."""
        new = parse(lines, self._quotes)
        if len(lines) != len(self._lines):
            raise TyranoError("the file read back is different")
        wrong, counts = set(), collections.Counter(e.line for e in new)
        by_line = {}
        for e in new:
            by_line.setdefault(e.line, []).append(e)
        used = collections.Counter()
        for i, e in enumerate(self._elements):
            k = used[e.line]
            used[e.line] += 1
            other = by_line.get(e.line, [])[k:k + 1]
            kind, raw, name = changed.get(i) or (e.kind, self._raw(e), e.name)
            if not other or other[0].kind != kind or other[0].name != name or \
                    lines[e.line][other[0].start:other[0].end].rstrip(_INVISIBLE) != raw.rstrip(_INVISIBLE):
                wrong.add(i)
        for i, e in enumerate(self._elements):
            if counts[e.line] != used[e.line]:
                wrong.add(i)
        return wrong


def _has_letters(text):
    return any(c.isalpha() for c in _TOKEN.sub("", re.sub(r"<[^<>]*>", "", text)))
