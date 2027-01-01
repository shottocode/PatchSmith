"""RPG Maker MV and MZ: the texts that the plugins show to the player.

- js/plugins.js: the values of the plugins' parameters (menu labels, messages, texts of the quests), also inside the
  JSON that the editor nests in the strings (structures, lists, notes);
- the plugin commands of MZ (357) with an argument that is a text, and a few of MV (356: MV_COMMANDS_WORDS);
- the JSON files that the plugins keep in data/ or in a folder of their own (quests, scenarios, one language's texts);
- what is written in the code of the plugins, translated only when the game draws it (code_texts).
Here are also the names of the database that the plugins look up in those files (names_in_files), or build the name of
a picture with (names_of_files): they stay in the original in the files, and are translated when the game draws them.

The same places also hold names of files, keys, pieces of code. What a value is comes first of all from the plugin's own
header (/*: @param, @command, @arg, @type, @text; /*~struct~X: ...): files, switches, numbers, choices of a list are
never texts. Of the free texts, only two are taken: a sentence, and a label whose parameter says that it is one ("Menu
Label", "Message Text"). A value that also appears between quotes in the code of the plugins, in a script or in a note,
or that is equal to a value left out, may be compared or looked up: it stays in the original. When in doubt, it stays.

What is found is kept in the game profile (profile["rpgmaker"]["plugins"], see analyse) as the places of the texts, so
the files can be read again without the headers. A place is a path; where a string contains JSON, the path goes on after
the step JSON_INSIDE.
"""
import collections
import json
import math
import os
import re
import types

from . import adapter_gamemaker, adapter_rpgmaker as rpg, adapter_webui, interruption, scan, web_names
from .adapter_webjson import MARKER, technical_key

JSON_INSIDE = "\0json"
SENTENCES, LABELS, ALL = 1, 2, 3  # what is taken in a place: whole sentences, labels too, or everything
MAX_EXTRA = 20 * 1024 * 1024  # a larger data file is not the work of an author
MAX_LEVELS = 12

# --- the words that say what a parameter is (..._WORDS: they are not messages of PatchSmith) -------------------------
_TEXT_TYPES_WORDS = {"", "string", "note", "multiline_string", "multiline", "text"}
_SUFFIXES_WORDS = {"str", "json", "struct", "arraystr", "arrayjson", "arraystruct"}  # VisuStella: "Name:str"
# a parameter with one of these words never holds a text...
_OTHER_WORDS = set(
    "file filename files image images img picture pictures pic bitmap sprite graphic graphics face faces font fonts "
    "fontface typeface sound sounds se bgm bgs me audio music voice movie video key keys keyboard id ids "
    "switch switches variable variables var color colors colour colours gradient eval code script js javascript "
    "formula function func method class classes css symbol symbols handler ext tag tags notetag notetags regexp regex "
    "pattern width height size x y z ox oy position pos align alignment anchor opacity blend scale rate speed duration "
    "frame frames frequency wait volume pitch pan icon icons iconindex url uri link path folder directory condition "
    "conditions animation motion easing ease plugin plugins identifier identifiers index number numbers num count max "
    "min order sort region tile terrain separator delimiter version author locale language languages charset encoding "
    "server host port email user password token secret api".split())
# ... and with one of these only if another word leaves no doubt ("Item Name" may be looked up, "Item Text" is shown)
_DOUBTFUL_WORDS = set(
    "button buttons mode type kind enable enabled disable disabled visible scene scenes map maps event events common "
    "actor actors item items weapon weapons armor armors skill skills state states enemy enemies troop troops "
    "format".split())
# a parameter with one of these words holds a label
_LABEL_WORDS = set(
    "name names label labels title titles caption captions text texts message messages msg description descriptions "
    "desc help vocab vocabulary term terms word words wording header headers heading greeting question prompt hint "
    "hints tooltip tooltips subtitle subtitles dialogue dialogues dialog quote quotes profile biography bio lore story "
    "summary objective objectives notice notification warning confirmation content contents body sentence".split())
# among them, those that are enough even for a word that could be a setting ("Yes", "Left")
_STRONG_WORDS = {"text", "texts", "label", "labels", "caption", "vocab", "vocabulary", "message", "messages", "msg",
                 "wording", "terms", "description", "help"}
_OUTER_WORDS = {"text", "texts", "label", "labels", "vocab", "vocabulary", "terms", "wording"}  # a structure of labels
# single words that are usually settings
_SETTINGS_WORDS = set(
    "true false on off yes no none null undefined nan auto default left right center centre middle top bottom up down "
    "normal horizontal vertical always never both all any ok cancel shift control ctrl alt tab escape esc enter space "
    "pageup pagedown home end insert delete linear bold italic solid dashed additive multiply screen black white red "
    "green blue yellow orange purple pink gray grey transparent serif sans-serif monospace arial verdana tahoma "
    "gamefont untitled map menu battle small medium large fixed absolute relative".split())
# plugin commands of MV whose argument is the text itself, up to an optional number at the end (DTextPicture, YEP Gab)
MV_COMMANDS_WORDS = {"d_text", "gabtext"}

_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[^\W\d_A-Za-z]+")
_LATIN_WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)?")
_CODE_LIKE = re.compile(
    r"\$(?:game|data)[A-Z]|\$[A-Za-z_]\w*[.(\[]|=>|[=!]==?|&&|\|\||\+\+|[\w\]]\(\)"
    r"|\b(?:this|Math|Window|Scene|Sprite|TextManager|Graphics)\.\w|\w\.\w+\(|\bfunction\b\s*\("
    r"|\b(?:var|let|const)\s+\w+\s*=|\breturn\b[^.!?]*;|\w\s*[-+*/]=\s*\w|;\s*$"
    r"|^\s*[\[{\"'].*[\]}\"']\s*$|^\s*//|</?(?:div|span|p|a|img|style|script|body|html)\b", re.S)
_NOT_A_WORD = re.compile(
    r"^[\w$-]+(?:\.[\w$-]+)+$"  # TextManager.item, menu.png, www.site.com
    r"|^(?:https?|file|data|mailto):|^[#@$&]\w|^(?:rgba?|hsla?)\(|^\S*[/\\]\S*$|^\S*_\S*$"
    r"|^[YMDHhmsdy:/.,\s-]+$|^[a-z][a-z0-9-]*$|^\S*[a-z][A-Z]\S*$|^\S*\d\S*$")
_SENTENCE_MARK = re.compile(r"[.!?\u2026\u3002\uff01\uff1f][\"'\u201d\u2019)\u300d\u300f]*\s*$")
_KANA = re.compile("[\u3041-\u3096]")
_HANGUL = re.compile("[\uac00-\ud7a3]")


def words_of(name):
    """The words of a parameter's name, in lowercase: "MenuLabel1:str" -> [menu, label]."""
    return [w.lower() for w in _WORD.findall(name.rsplit(":", 1)[0] if _suffix(name) else name)]


def _suffix(name):
    m = re.search(r":(\w+)$", name)
    return m.group(1).lower() if m else ""


def is_sentence(text):
    """True for a whole sentence, or more: nothing in a game is looked up by one."""
    plain = rpg.visible(text).strip()
    if rpg.ideographic(plain):
        return len(plain) >= 5 and bool(_SENTENCE_MARK.search(plain) or re.search("[\u3001\u3002]", plain)) or \
            len(plain) >= 12 and bool(_KANA.search(plain))
    words = _LATIN_WORD.findall(plain)
    if len(words) >= 2 and _HANGUL.search(plain):
        return len(plain) >= 8
    if len(words) < 3 or sum(c.isalpha() or c.isspace() for c in plain) < 0.7 * len(plain):
        return False
    mark = bool(_SENTENCE_MARK.search(plain))
    if len(words) < 5 and not mark:
        return False
    small = sum(w[0].islower() for w in words)  # ("Actor 1 Battler Name Of File" has none)
    return (mark or plain[0].isupper() or not plain[0].isalpha()) and (small >= 2 or mark and small)


def shown(text, level, strong=False):
    """True if a free text is for the player. level: SENTENCES, LABELS (the parameter says that it is a label) or ALL (a
    file of texts); strong: its name leaves no doubt (Text, Label, Message...)."""
    if level == ALL:
        return rpg._has_words(text) and not rpg._BROKEN.search(text) and adapter_gamemaker.localization_text(text)
    plain = rpg.visible(text).strip()
    if not rpg._has_words(text) or rpg._BROKEN.search(text) or _CODE_LIKE.search(plain) or len(text) > 20000:
        return False
    if is_sentence(text):
        return True
    if level != LABELS or _NOT_A_WORD.search(plain) or rpg._ABBREVIATION.match(plain):
        return False
    return strong or plain.lower() not in _SETTINGS_WORDS


# --- the header of a plugin ------------------------------------------------------------------------------------------

# what is said of a parameter: @type, its name with the @text, and whether the @desc says that something looks for it
Info = collections.namedtuple("Info", "type names key")
Header = collections.namedtuple("Header", "parameters commands structures")

_HEADER = re.compile(r"/\*(?::(?P<lang>\w*)|~struct~(?P<struct>\w+):?(?P<lang2>\w*))(?P<body>.*?)\*/", re.S)
_KEY_WORDS = re.compile(r"note ?tag|\bidentif|\bunique\b|\brefer|\binternal|\bused (?:by|for|in|with|as|to)\b|"
                        r"\bkeys?\b|\bplugin commands?\b|\bfile|\bscripts?\b|\beval|\bcode\b|"
                        r"\u8b58\u5225|\u30ad\u30fc|\u30bf\u30b0|"
                        r"\u30d7\u30e9\u30b0\u30a4\u30f3\u30b3\u30de\u30f3\u30c9", re.I)
_ANNOTATION = re.compile(r"^[ \t]*\*?[ \t]*@(\w+)[ \t]*(.*?)[ \t]*$", re.M)


def without_header(source):
    """The code of the plugin without its annotations, where every default value is written between quotes."""
    return _HEADER.sub("", source)


def header(source):
    """The Header of a plugin: {parameter: Info}, {command: {argument: Info}}, {structure: {field: Info}}. The blocks
    for the other languages of the editor (/*:ja) only add what is missing."""
    parameters, commands, structures = {}, {}, {}
    blocks = sorted(_HEADER.finditer(source), key=lambda m: bool(m.group("lang") or m.group("lang2")))
    for m in blocks:
        target = structures.setdefault(m.group("struct"), {}) if m.group("struct") else parameters
        current, group = None, target
        body = m.group("body").replace("\r", "")
        found = list(_ANNOTATION.finditer(body))
        for a, after in zip(found, found[1:] + [None]):
            word, value = a.group(1).lower(), a.group(2)
            if word == "desc":  # (it may go on in the next lines)
                value = body[a.start(2):after.start() if after else None]
            if word == "command" and not m.group("struct"):
                group, current = commands.setdefault(value, {}), None
            elif word in ("param", "arg"):
                if word == "param":
                    group = target
                current = group.setdefault(value, {})
            elif word == "help":
                current = None
            elif word in ("type", "text", "desc") and current is not None:
                current.setdefault(word, value)

    def infos(group):
        return {k: Info((v.get("type") or "").strip(), (k, v.get("text") or ""),
                        bool(_KEY_WORDS.search(v.get("desc") or ""))) for k, v in group.items()}
    return Header(infos(parameters), {c: infos(a) for c, a in commands.items()},
                  {s: infos(f) for s, f in structures.items()})


_STRUCT = re.compile(r"struct<\s*(\w+)\s*>", re.I)


def level_of(head, group, steps):
    """(SENTENCES, LABELS or 0, strong): what may be taken in a place. group: {name: Info} where the path starts; steps:
    the keys of the path, with None for an element of a list and JSON_INSIDE left out."""
    info, kind, outer = None, "", False
    for step in steps:
        if step is None:
            kind = kind[:-2] if kind.endswith("[]") else kind
            continue
        if info is not None:  # a field of a structure
            outer = outer or bool(_OUTER_WORDS.intersection(w for n in info.names for w in words_of(n)))
            m = _STRUCT.match(kind)
            group = head.structures.get(m.group(1), {}) if m else {}
        info = group.get(step) or Info("", (step, ""), False)
        kind = info.type
    if info is None:
        return 0, False
    suffix = _suffix(info.names[0])
    base = kind.lower().strip()
    if base not in _TEXT_TYPES_WORDS or suffix and suffix not in _SUFFIXES_WORDS:
        return 0, False
    words = {w for n in info.names if n for w in words_of(n)}
    strong = bool(words & _STRONG_WORDS)
    if words & _OTHER_WORDS or words & _DOUBTFUL_WORDS and not strong:
        return 0, False
    if (strong or not info.key) and words & _LABEL_WORDS or outer and base:
        return LABELS, strong or outer
    return SENTENCES, False


# --- JSON inside the strings -----------------------------------------------------------------------------------------

def _dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _inside(text):
    """What a string contains if it is JSON written by the editor (JSON.stringify), else None: read and written again it
    must be the same string, or a change could not be told from the rest."""
    if text[:1] not in ("[", "{", '"') or text[-1:] not in ("]", "}", '"') or len(text) < 2:
        return None
    try:
        value = json.loads(text)
        return value if not isinstance(value, (int, float)) and _dumps(value) == text else None
    except (ValueError, RecursionError):
        return None


def leaves(value, path=(), steps=(), levels=0):
    """[(path, steps, text)] of the strings of a value, also inside the JSON of its strings. steps: see level_of."""
    if levels > MAX_LEVELS:
        return
    if isinstance(value, str):
        inside = _inside(value)
        if inside is None:
            yield path, steps, value
        else:
            yield from leaves(inside, path + (JSON_INSIDE,), steps, levels + 1)
    elif isinstance(value, (list, dict)):
        for k, v in value.items() if isinstance(value, dict) else enumerate(value):
            yield from leaves(v, path + (k,), steps + (k if isinstance(value, dict) else None,), levels + 1)


def _with(value, path, new):
    """The value with 'new' at the end of the path."""
    if not path:
        return new
    if path[0] == JSON_INSIDE:
        return _dumps(_with(json.loads(value), path[1:], new))
    value = dict(value) if isinstance(value, dict) else list(value)
    value[path[0]] = _with(value[path[0]], path[1:], new)
    return value


def folded(data, values):
    """{path of a value of the file: new text}: the texts inside the JSON of a string become the new whole string."""
    output = {}
    for path, new in values.items():
        if JSON_INSIDE in path:
            i = path.index(JSON_INSIDE)
            real = path[:i]
            output[real] = _with(output[real] if real in output else rpg._at(data, real), path[i:], new)
        else:
            output[path] = new
    return output


def _place(steps):
    """The steps as a string, for the game profile."""
    return "/".join("[]" if s is None else str(s).replace("/", "|") for s in steps)


def hint(pos, kind):
    """For the translator: the name of the parameter or of the field."""
    names = [k for k in pos if isinstance(k, str) and k != JSON_INSIDE] if kind == "plugin" else ()
    return "plugin.%s" % (names[-1].rsplit(":", 1)[0] if names else "text")


# --- the units -------------------------------------------------------------------------------------------------------

def _unit(pos, text):
    lines = text.split("\n")
    if len(lines) == 1:
        return rpg.Unit(pos, "plugin", text, lines, None, "")
    # broken by hand to fit in a box of the plugin, of unknown width: the longest line says it
    groups = rpg.join_lines(lines, max([45] + [rpg.length(x) for x in lines]))
    return rpg.Unit(pos, "plugin", "\n".join(g.text for g in groups), lines, groups, "")


def _units(places, leave, value, pos, first=()):
    """The units of a value: the texts in the places chosen by analyse (or shown there by an update of the game)."""
    for path, steps, text in leaves(value, (), first):
        level = places.get(_place(steps))
        if level and text not in leave and shown(text, level % 10, level > 10):
            yield _unit(pos + path, text)


def command_units(settings, here, code, values):
    """The units of a plugin command ('here': the path of its parameters)."""
    leave = settings.get("leave") or ()
    if code == 356:
        parts = _mv_command(values)
        if parts and parts[1] not in leave:
            yield rpg.Unit(here + (0,), "command", parts[1], [parts[0]], None, parts[2])
        return
    if len(values) < 4 or not isinstance(values[3], dict):
        return
    places = ((settings.get("commands") or {}).get(str(values[0])) or {}).get(str(values[1]))
    if places:
        yield from _units(places, leave, values[3], here + (3,))


_MV_COMMAND = re.compile(r"(\S+\s+)(.*?\S)(\s+\d+)?\s*$")


def _mv_command(values):
    """(command, text, size at the end) of a command of MV that writes its argument on the screen, or None."""
    m = _MV_COMMAND.match(values[0]) if values and isinstance(values[0], str) else None
    if not m or m.group(1).strip().lower() not in MV_COMMANDS_WORDS or m.end() != len(values[0]):
        return None
    text = m.group(2)
    return (m.group(1), text, m.group(3) or "") if rpg._has_words(text) and not rpg._BROKEN.search(text) and \
        not _CODE_LIKE.search(rpg.visible(text)) else None


def command_shape(code, values):
    """What must stay the same in a plugin command when its text changes."""
    if code == 356:
        return str(values[0]).split(" ")[0] if values else None
    return [values[:3], sorted(values[3]) if len(values) > 3 and isinstance(values[3], dict) else values[3:]]


def arrange(unit, translated, ruler):
    """The translation as it goes in the file. A text broken by hand on several lines is broken again, not wider than
    the longest line it had, unless it would take many more lines."""
    if unit.kind == "command":
        return unit.lines[0] + " ".join(translated.split()) + unit.tail
    if unit.groups is None:
        return translated
    widest = max(ruler.text(x)[0] for x in unit.lines)
    paragraphs = translated.split("\n")
    for wider in (1.0, 1.1, 1.25):
        rows, scale = [], 1.0
        for g, text in zip(unit.groups, paragraphs):
            if g.hang is None:  # a line on its own: the author did not break it
                rows.append(g.first + text)
                scale = ruler.text(text, scale)[1]
                continue
            lines, scale = rpg.wrap(text.strip(), widest * wider, ruler, g.first, g.hang, scale)
            rows += lines
        if len(rows) <= math.ceil(1.34 * len(unit.lines)):
            break
    return "\n".join(rows)


class PluginsFile(rpg.RpgMakerFile):
    """js/plugins.js: the list of the plugins, between a line of code and a semicolon."""

    def __init__(self, path, settings=None):
        with open(path, "rb") as f:
            raw = f.read()
        self.name, self.settings = "plugins.js", settings or rpg.default_settings()
        self.bom = raw.startswith(b"\xef\xbb\xbf")
        try:
            text = raw[3 if self.bom else 0:].decode("utf-8")
            start = text.index("[", text.index("$plugins"))
            self.data, end = rpg._DECODER.raw_decode(text, start)
        except (ValueError, RecursionError) as e:
            raise rpg.RpgMakerError("not readable as the list of the plugins (%s)" % str(e)[:80]) from e
        if not isinstance(self.data, list):
            raise rpg.RpgMakerError("not in the form of the list of the plugins")
        self.before, self.text, self.after = text[:start], text[start:end], text[end:]
        self.ascii = text.isascii() and re.search(r"\\u[0-9a-fA-F]{4}", text) is not None
        self.read_units(self.settings)

    def _units(self):
        settings = self.settings.get("plugins") or {}
        for i, p in enumerate(self.data):
            places = (settings.get("parameters") or {}).get(str(p.get("name"))) if isinstance(p, dict) else None
            if places and p.get("status") and isinstance(p.get("parameters"), dict):
                yield from _units(places, settings.get("leave") or (), p["parameters"], (i, "parameters"))

    def _encoded(self, text):
        return super()._encoded(self.before + text + self.after)

    def _skeleton(self, value, key=None):
        return [dict(p, parameters=sorted(p.get("parameters") or ())) if isinstance(p, dict) else p for p in value]


class ExtraFile(rpg.RpgMakerFile):
    """A JSON file of a plugin: the texts in the places chosen by analyse, and the event commands if it has some."""

    def __init__(self, path, settings=None, name=None):
        self.place = (name or path).lower()  # (its path in the game)
        super().__init__(path, settings, name and name.rsplit("/", 1)[-1])

    def _shape(self):
        return isinstance(self.data, (list, dict))

    def _units(self):
        settings = self.settings.get("plugins") or {}
        places = (settings.get("files") or {}).get(self.place) or {}
        yield from _units(places, () if ALL in places.values() else settings.get("leave") or (), self.data, ())
        if places.get("[commands]"):
            for path, commands in _event_lists(self.data):
                yield from self._commands(path, commands)

    def _skeleton(self, value, key=None):
        return None  # (its form is not known: it is compared with _expected)


def _event_lists(value, path=(), levels=0):
    """[(path, list)] of the lists of event commands of a file (the scenarios of some plugins)."""
    if levels > MAX_LEVELS or not isinstance(value, (list, dict)):
        return
    if isinstance(value, list) and value and all(rpg._command(v)[0] is not None for v in value):
        yield path, value
        return
    for k, v in value.items() if isinstance(value, dict) else enumerate(value):
        yield from _event_lists(v, path + (k,), levels + 1)


# --- what is learned from the whole game -----------------------------------------------------------------------------

def _source(root, name):
    try:
        with open(os.path.join(root, "js", "plugins", *(name + ".js").split("/")), encoding="utf-8-sig",
                  errors="replace") as f:
            return f.read()
    except (OSError, ValueError):
        return ""


def analyse(root, folder, plugins, files, keep, own=None):
    """({"parameters": {plugin: {place: level}}, "commands": {plugin: {command: {place: level}}}, "files": {path from
    'folder': {place: level}}, "leave": [texts that stay]}, [(path, PluginsFile or ExtraFile)] of the files to add).
    plugins: the list of js/plugins.js; files: the RpgMakerFile of the game's data; keep: names that stay in the
    original; own: see own_files."""
    active = [p for p in plugins if p.get("status") and isinstance(p.get("parameters"), dict)]
    heads = {str(p.get("name")): None for p in active}
    for name in heads:
        interruption.check()
        heads[name] = header(_source(root, name))
    found, others = {}, set()  # {text: [(kind, ..., place, level)]}, the values that are not taken

    def look(value, group, head, where):
        for _path, steps, text in leaves(value):
            level, strong = level_of(head, group, steps) if group is not None else (0, False)
            if level and shown(text, level, strong):
                found.setdefault(text, []).append(where + (_place(steps), level + 10 * strong))
            else:
                others.add(text.strip().lower())

    for p in active:
        head = heads[str(p["name"])]
        look(p["parameters"], head.parameters if head.parameters else None, head, ("parameters", str(p["name"])))
    mv_texts = set()
    for f in files:
        for code, values in rpg._code_texts(f.data, True):
            if code == 357 and len(values) > 3 and isinstance(values[3], dict):
                head = heads.get(str(values[0]))
                group = head.commands.get(str(values[1])) if head else None
                look(values[3], group, head, ("commands", str(values[0]), str(values[1])))
            elif code == 356 and _mv_command(values):
                mv_texts.add(_mv_command(values)[1])
    extra = {}
    for place, full, data in own_files(root, folder) if own is None else own:
        in_it = _places(place, data, found, others)
        if in_it:
            extra[place.lower()] = (full, in_it)
    leave = _looked_up(set(found), files, root, others) | set(keep).intersection(found)
    places = {"parameters": {}, "commands": {}, "files": {rel: dict(p) for rel, (_, p) in extra.items() if p},
              "leave": sorted(leave)}
    for text, wheres in found.items():
        for where in wheres if text not in leave else ():
            target = places
            for step in where[:-2]:
                target = target.setdefault(step, {})
            target[where[-2]] = max(target.get(where[-2], 0), where[-1])
    if mv_texts:
        places["mv"] = len(mv_texts)
    output = []
    settings = dict(rpg.default_settings(), plugins=places)
    path = os.path.join(root, "js", "plugins.js")
    for full, kind, name in [(path, PluginsFile, None)] * bool(places["parameters"]) + [
            (extra[rel][0], ExtraFile, rel) for rel in places["files"]]:
        try:
            output.append((full, kind(rpg.original_path(full), settings, *([name] if name else []))))
        except (OSError, rpg.RpgMakerError):
            continue
    return (places if places["parameters"] or places["commands"] or places["files"] or mv_texts else {}), output


_COMPARED = re.compile(r"[=!]=$|\bcase$|\[$|\b(?:includes|indexOf|has|get)\($")


def _looked_up(texts, files, root, others):
    """Those of the texts that something may look up or compare: between quotes in the code of the plugins (except as
    the value used when the parameter is empty: || "Text"; a whole sentence only if it is really compared) or in the
    scripts of the events, in a plugin command or in a note, or equal to a value that is not taken."""
    used = {t for t in texts if t.strip().lower() in others}
    stripped = collections.defaultdict(set)
    for t in texts:
        stripped[t.strip()].add(t)
    labels = collections.defaultdict(set)
    for t in texts:
        if not is_sentence(t):
            labels[" ".join(t.lower().split())].add(t)

    def quoted(source, code):
        for piece in rpg._pieces(source) & stripped.keys():
            before = [source[max(0, m.start() - 12):m.start()].rstrip() for m in re.finditer(
                r"([\"'`])\s*" + re.escape(piece) + r"\s*\1", source)] if code else [""]
            if is_sentence(piece):
                if any(_COMPARED.search(b) for b in before):
                    used.update(stripped[piece])
            elif not all(b.endswith(("||", "??")) for b in before):
                used.update(stripped[piece])

    for source in rpg._plugin_code(root, plugins_js=False):
        interruption.check()
        quoted(without_header(source), True)
    for f in files:
        for code, values in rpg._code_texts(f.data):
            if code == 357 or code == 356 and _mv_command(values):
                continue
            for text in values:
                quoted(text, False)
                for tag in rpg._NOTE_TAG.findall(text) if code == "note" else [text] if code == 356 else ():
                    for phrase in rpg._phrases(tag) & labels.keys():
                        used.update(labels[phrase])
    return used


# --- the texts in the code of the plugins ----------------------------------------------------------------------------

# the names of the parameters, of the commands and of their choices, which the code of the plugin repeats
_NAMES_IN_HEADER = re.compile(
    r"^[ \t]*\*?[ \t]*@(?:param|arg|command|option|value|parent|text|type|base|order\w+)[ \t]+(.+?)[ \t]*$", re.M)
_DRAWING_WORDS = adapter_webui._UI_FUNCTIONS | {"drawText", "drawTextEx", "addCommand"}  # (of the engine's windows)
_SHADER = re.compile(r"[;{}=]\s*$|\bvec[234]\b|\bgl_|@|use strict")


def code_texts(root):
    """The texts in the code of the plugins that are turned on, which may appear on the screen. Nothing says which ones
    do, and the code may use them as names: so the code stays as it is, and they are translated only when the game
    draws them (see injector.js). One that is never drawn does no harm."""
    found = {}
    for name in dict.fromkeys(str(p.get("name")) for p in rpg._plugins(root) if p.get("status")):
        interruption.check()
        code = _source(root, name)
        names = {" ".join(n.lower().split()) for n in _NAMES_IN_HEADER.findall(code)}
        for text, drawn in adapter_webui.js_literals(code, context=True, functions=_DRAWING_WORDS):
            if drawn is None or not 1 < len(text) <= 600:
                continue
            text = adapter_webui.normalize(adapter_webui._decode(text))
            words = adapter_webui.normalize(rpg.visible(text))  # (without \\C[2] and the like)
            if _SHADER.search(text) or words in ("left", "center", "right") or not drawn and (
                    words.lower() in names or " " not in words and words.islower()):
                continue
            if adapter_webui.is_shown_text(words) if drawn else adapter_webui.is_ui_text(words):
                found.setdefault(text, None)
    return list(found)


# --- the plugins' own files ------------------------------------------------------------------------------------------

# the data of the engine, and the copies an author leaves next to them ("Map001 - Copy.json")
_ENGINE_FILES = re.compile(r"(?:map\d+|mapinfos|animations|tilesets|package|manifest|%s)(?![a-z])" % "|".join(
    n.rsplit(".", 1)[0] for n in rpg.FILES), re.I)
_NOT_TEXTS = {"js", "img", "audio", "fonts", "movies", "icon", "effects", "save", "node_modules", "css", "libs"}


def own_files(root, folder):
    """[(path from 'folder', path, data)] of the JSON files of the plugins, as they originally were."""
    families = adapter_gamemaker.language_json_files(folder)  # (the ones in several languages: see auto._json_entries)
    output = []
    for base, dirs, names in os.walk(root):
        rel = os.path.relpath(base, root)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (
            rel == "." and d.lower() in _NOT_TEXTS or d.lower() == "node_modules")) if rel.count(os.sep) < 4 else []
        for name in sorted(names):
            lower = name.lower()
            if not lower.endswith(".json") or MARKER in name or _ENGINE_FILES.match(name):
                continue
            full = os.path.join(base, name)
            place = rpg._relative(full, folder)
            if place in families:
                continue
            interruption.check()
            try:
                if os.path.getsize(full) > MAX_EXTRA:
                    continue
                with open(rpg.original_path(full), "rb") as f:
                    data = json.loads(f.read().decode("utf-8-sig"), strict=False)
            except (OSError, ValueError, RecursionError):
                continue
            output.append((place, full, data))
    return output


def _one_language(rel, data, texts):
    """True for a file that only has the texts of a language (Texts_en.json: {"key": "text"})."""
    return bool(adapter_gamemaker.path_language(rel)) and scan._sections_only(data) and \
        sum(map(is_sentence, texts)) >= 3 and \
        2 * sum(map(adapter_gamemaker.localization_text, texts)) >= len(texts)


def _places(rel, data, found, others):
    """{place: level} of the texts of a file, noting its values in 'found' and 'others'."""
    by_place = {}
    for _path, steps, text in leaves(data):
        by_place.setdefault(_place(steps), []).append(text)
        others.update(s.strip().lower() for s in steps if s)
    texts = [t for values in by_place.values() for t in values]
    if _one_language(rel, data, texts):
        return {p: ALL for p, values in by_place.items() if any(shown(t, ALL) for t in values)}
    if any(True for _ in _event_lists(data)):  # a scenario: its other values are the names of its parts
        return {"[commands]": 1}
    output, labels = {}, {}
    for place, values in by_place.items():
        values = [t for t in values if t.strip()]
        key = place.replace("[]", "").rstrip("/").rsplit("/", 1)[-1]
        words = set(words_of(key))
        sentences = sum(is_sentence(t) and shown(t, SENTENCES) for t in values)
        if technical_key(key) or words & _OTHER_WORDS:
            pass
        elif sentences and 2 * sentences >= len(values):
            output[place] = LABELS if words & _LABEL_WORDS else SENTENCES
        elif words & _LABEL_WORDS:
            labels[place] = LABELS
    output.update(labels if output else {})  # (titles are taken only next to texts that are surely such)
    for place, values in by_place.items():
        for t in values:
            level = output.get(place)
            if level and shown(t, level):
                found.setdefault(t, []).append(("files", rel.lower(), place, level))
            else:
                others.add(t.strip().lower())
    return output


# --- the names of the database that the plugins look up ---------------------------------------------------------------

# the folders whose files are opened by a field of the data; in the others of the engine, a field may have the name too
_ENGINE_FOLDERS = {"img/" + n for n in (
    "system", "tilesets", "animations", "characters", "sv_actors", "battlebacks1", "battlebacks2", "parallaxes",
    "titles1", "titles2")}
_FIELD_FOLDERS = {"img/enemies", "img/sv_enemies", "img/faces", "audio/bgm", "audio/bgs", "audio/me", "audio/se"}
_ENGINE_FACES = re.compile(r"(?:sf_)?(?:actor|evil|monster|nature|people)\d*$", re.I)
_OPENS_FILES = re.compile(r"\b(?:ImageManager|AudioManager|loadBitmap|showPicture)\b|\bBitmap\.load|\bVideo\.|"
                          r"\bnew (?:Image|Audio)\b|\b(?:img|audio|movies)/")
_READS_NAMES = re.compile(r"\bname\b|[a-z]Name\b")


def names_in_files(root, folder, candidates, own):
    """Those of the names (of items, enemies, places...) that the plugins' own data files mention: a recipe, what a
    quest asks for. own: see own_files; then the tables and the lists (.csv, .tsv, .txt) that the plugins read."""
    finder, scenes = web_names.Finder(candidates), []

    def opened(node):
        if isinstance(node, str):
            inside = _inside(node)
            return node if inside is None else opened(inside)
        if isinstance(node, list) and node and all(rpg._command(v)[0] is not None for v in node):
            scenes.append(types.SimpleNamespace(data=node))  # its messages and its choices are texts
            return None
        return node

    tables = list(rpg.plugin_tables(root))
    texts = web_names.translations([place for place, _, _ in own] + [rpg._relative(p, folder) for p in tables])
    for place, _full, data in own:
        interruption.check()
        if not (place in texts and scan._sections_only(data)) and \
                not _one_language(place, data, [text for _, _, text in leaves(data)]):
            try:
                finder.data(data, opened)
            except RecursionError:  # (nobody wrote it by hand)
                continue
    for path in tables:
        if rpg._relative(path, folder) not in texts:
            finder.table(web_names.table_text(rpg.original_path(path), path) or "")
    return finder.found | rpg.code_names(finder.candidates, scenes, root, [], ())


def _files_in_data(files):
    """The names of the files that the data of the engine open: faces, pictures of the enemies, sounds."""
    found = set()

    def visit(node):
        if isinstance(node, dict):
            code, values = rpg._command(node)
            if code == 101 and values and isinstance(values[0], str):
                found.add(values[0])
            sound = "volume" in node and "pitch" in node
            for k, v in node.items():
                if isinstance(v, str) and (k.endswith("Name") and k != "displayName" or sound and k == "name"):
                    found.add(v.rsplit("/", 1)[-1])
        for v in node.values() if isinstance(node, dict) else node:
            if isinstance(v, (list, dict)):
                visit(v)

    for f in files:
        visit(f.data)
    return found


def names_of_files(root, plugins, files):
    """Those of the names that a plugin may open a picture, a sound or a movie with: 'img/pictures/' + name + '.png'.
    Only if a plugin that is turned on, or a script of the events, opens files and reads names."""
    active = (without_header(_source(root, str(p.get("name")))) for p in plugins if p.get("status"))
    scripts = ("\n".join(text for code, values in rpg._code_texts(f.data) if code in (355, 655) for text in values)
               for f in files)
    if not any(_OPENS_FILES.search(code) and _READS_NAMES.search(code) for group in (active, scripts)
               for code in group):
        return set()
    names, used = [], None
    for path in web_names.media(root):
        at, name = "/".join(path.lower().split("/")[:-1][:2]), web_names.stem(path)
        if at in _ENGINE_FOLDERS:
            continue
        if at in _FIELD_FOLDERS:
            used = _files_in_data(files) if used is None else used
            if name in used or _ENGINE_FACES.match(name):
                continue
        names.append((name, at not in _FIELD_FOLDERS or at == "img/faces"))
    fields = collections.defaultdict(set)
    for f in files:
        for u in f.units.values():
            if u.kind in rpg.GUARDED and (u.kind != "choice" or web_names.several(u.text)):
                fields[f.name if f.name in f.database else u.pos[0] if u.kind == "type" else "", u.kind].add(
                    u.text.strip())
    return web_names.of_files(fields, names, strict=not os.path.isfile(os.path.join(root, "index.html")))
