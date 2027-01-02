"""Godot 3 games (adapter_godot, godot_texts, godot3), and gettext catalogues (.po, .mo) in the packages of Godot.

Usage: python -I test/test_godot3.py <test_folder_that_does_not_exist>
- packages of 3.0-3.6, in a .pck or embedded in the executable; tables Translation and PHashTranslation;
- compiled scripts of 3.0 (format 12) and of the others (13), scenes, encrypted scripts refused;
- the scripts for the game: only what Godot 3.0 has, and run here by a small imitation of the engine: the tables with
  the translations, the texts composed while playing (with and without Translation._get_message), RichTextLabel;
- flow with the fake translator: Analyze and translate, Reapply, check after playing, a game that was updated, Restore
  originals; games with .po files whose messages are the texts, or names;
- no real game or engine is needed.
"""
import ast
import base64
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_godot as godot  # noqa: E402  (its fake packages and scenes)
import test_godot_texts as plain  # noqa: E402
from patchsmith import adapter_godot, auto as automatic, checks, godot3, godot_texts, project  # noqa: E402

OUTCOMES = []


def check(name, condition):
    OUTCOMES.append((name, bool(condition)))
    print(("OK    " if condition else "ERROR ") + "  " + name)


# --- fake games -------------------------------------------------------------------------------------------------------

def package(files, engine=(3, 5, 3), executable=None, moved=0):
    """The bytes of a .pck of Godot 3, or of the executable with the package embedded: positions from the start of the
    file on disk, files without flags. moved: how wrong the positions are."""
    before = executable or b""
    start = before + b"\0" * (-len(before) % 8)
    paths = {n: godot._pad((n if "://" in n else "res://" + n).encode(), 4) for n in files}
    at = len(start) + 84 + 4 + sum(4 + len(p) + 32 for p in paths.values())
    entries, contents = b"", b""
    at += -at % 16
    for name in sorted(files):
        entries += struct.pack("<I", len(paths[name])) + paths[name] + struct.pack(
            "<QQ", at + moved + len(contents), len(files[name])) + godot.hashlib.md5(files[name]).digest()
        contents += godot._pad(files[name])
    output = start + b"GDPC" + struct.pack("<4I", 1, *engine) + b"\0" * 64 + struct.pack("<I", len(files)) + entries
    output += b"\0" * (-len(output) % 16) + contents
    if executable:
        output += struct.pack("<Q", len(output) - len(start)) + b"GDPC"
    return output


def resource(kind, properties, fmt=3):
    """A binary resource of Godot 3."""
    names = list(properties)
    head = struct.pack("<5I", 0, 0, 3, 5, fmt) + godot._s(kind) + struct.pack("<Q", 0) + b"\0" * 56
    head += struct.pack("<I", len(names)) + b"".join(godot._s(n) for n in names) + struct.pack("<I", 0)
    internal = godot._s("local://1")
    body = godot._s(kind) + struct.pack("<I", len(names)) + b"".join(
        struct.pack("<I", i) + godot._variant(properties[n]) for i, n in enumerate(names))
    return b"RSRC" + head + struct.pack("<I", 1) + internal + struct.pack(
        "<Q", 4 + len(head) + 4 + len(internal) + 8) + body


def hashed(groups, local="en"):
    """A PHashTranslation: groups [[text, ...]], one for each bucket (an empty one between them)."""
    strings, buckets, table = b"", [], []
    for g, texts in enumerate(groups):
        table += [len(buckets), -1]
        buckets += [len(texts), g]
        for i, t in enumerate(texts):
            whole = t.encode("utf-8") + b"\0"
            data = b"\x01\xff" + bytes([len(t[3:].encode()) - 1]) + t[3:].encode() if t.startswith("the") else whole
            buckets += [100 * g + i, len(strings), len(data), len(whole)]
            strings += data
    return resource("PHashTranslation", {"locale": local, "hash_table": table, "bucket_table": buckets,
                                         "strings": strings})


def settings(values):
    """project.binary of Godot 3: the lists of texts have another number."""
    return godot.settings(values).replace(struct.pack("<I", 34), struct.pack("<I", 23))


def compiled(source, version=13):
    """A .gdc of Godot 3 from the tokens of the source."""
    signs = {12: godot3._TOKEN_WORDS_12, 13: godot3._TOKEN_WORDS_13}[version]
    functions = godot3._FUNCTION_WORDS[-1 if version == 13 else 0][1].split()
    words, constants, tokens, count = [], [], b"", 0

    def index(items, x):
        if x not in items:
            items.append(x)
        return items.index(x)

    def add(number):
        nonlocal tokens, count
        tokens += struct.pack("<I", number | 0x80) if number > 0x7F else bytes([number])
        count += 1

    for kind, value in godot_texts.tokens_of_source(source):
        if kind == "name" and value[0] in "$%":
            add(signs.index("$"))
            kind, value = "text" if '"' in value else "id", value[1:].strip('"')
        if kind == "text":
            add(signs.index("constant") | index(constants, value) << 8)
        elif kind == "number":
            add(signs.index("constant") | index(constants, None) << 8)
        elif kind == "id" and value in functions:
            add(signs.index("function") | functions.index(value) << 8)
        elif kind == "id" and value not in signs:
            add(signs.index("id") | index(words, value) << 8)
        else:
            add(signs.index("line" if kind == "line" else value) if kind == "line" or value in signs else 9)
    body = struct.pack("<4I", len(words), len(constants), 2, count)
    for w in words:
        raw = godot._pad(w.encode() + b"\0", 4)
        body += struct.pack("<I", len(raw)) + bytes(b ^ 0xB6 for b in raw)
    for c in constants:
        if c is None:  # a number (64 bits)
            body += struct.pack("<Iq", 0x10002, 7)
        else:
            body += struct.pack("<II", 4, len(c.encode())) + godot._pad(c.encode(), 4)
    return b"GDSC" + struct.pack("<I", version) + body + b"\0" * 16 + tokens


def read_json(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return json.load(f)


SCRIPT = r'''extends Control
export(String, "Option One", "Option Two") var kind = "some_kind"
export var title_text = "Welcome back"
onready var label = $"Main Panel/Label"
const Hero = preload("res://Hero Scene.tscn")
var npc_name = "Old Miner"
func _ready():
	label.text = "Start game"
	$Hint.bbcode_text = "[b]Dig[/b] deeper"
	$Hint.append_bbcode("one more line")
	$Tip.hint_tooltip = "opens the shop"
	label.text = "Pay %s to dig at %s?" % [cost, place]
	yield(get_tree().create_timer(1.0), "timeout")
	tween.interpolate_property(label, "Some Property", 0, 1, 2)
	get_node("Some Node/Other Node").connect("pressed", self, "_on_Button Pressed")
	print("Debug message here")
	assert(ok, "Never seen by anyone")
	printerr("Some error text")
	match kind:
		"some_kind":
			show_message("The lamp is on!")
'''
EXPECTED = {"Welcome back", "Old Miner", "Start game", "Dig{0} deeper", "one more line", "opens the shop",
            "Pay {0} to dig at {1}?", "The lamp is on!"}
SCENE = {"_bundled": {"names": plain.Strings(["text", "hint_tooltip", "bbcode_text", "node"]), "variants": (
    "Options", "opens the museum", "[center]Fee: 5 G[/center]"), "node_count": 1, "version": 2,
    "nodes": [-1, -1, 0, 0, -1, 3, 0, 0, 1, 1, 2, 2, 0]}}


# --- a small imitation of Godot 3, to run the scripts -----------------------------------------------------------------
#
# The script becomes Python: "var" and "func" are replaced, the literals become objects with the names of Godot. The
# methods are only those that Godot 3.0 has (core/variant_call.cpp and the _bind_methods of the classes).

class String(str):
    length, to_upper, to_lower, begins_with = str.__len__, str.upper, str.lower, str.startswith

    def __add__(self, other):
        return String(str.__add__(self, other))

    def __radd__(self, other):
        return String(str(other) + str(self))

    def left(self, n):
        assert n >= 0, "Godot 3 does not count from the end"
        return self[:n]

    def __getitem__(self, i):
        return String(str.__getitem__(self, i))

    def substr(self, start, n):
        return self[start:start + n]

    def empty(self):
        return not self

    def replace(self, a, b):
        return String(str.replace(self, a, b))

    def to_upper(self):
        return String(str.upper(self))

    def strip_edges(self):
        return String(self.strip())

    def plus_file(self, name):
        return self + "/" + name

    def get_base_dir(self):
        return self[:str.rindex(self, "/")]


class Array(list):
    size, push_back = list.__len__, list.append

    def has(self, x):
        return x in self

    def empty(self):
        return not self

    def pop_front(self):
        return self.pop(0)

    def bsearch(self, x):
        import bisect
        return bisect.bisect_left(self, x)


class Dictionary(dict):
    size = dict.__len__

    def has(self, x):
        return x in self

    def empty(self):
        return not self

    def erase(self, x):
        return self.pop(x, None) is not None

    def keys(self):
        return Array(dict.keys(self))


def _godot(value):
    """A value of JSON as Godot has it (the numbers are all real ones)."""
    if isinstance(value, dict):
        return Dictionary({String(k): _godot(v) for k, v in value.items()})
    if isinstance(value, list):
        return Array(map(_godot, value))
    return String(value) if isinstance(value, str) else float(value) if type(value) is int else value


class Object:
    @classmethod
    def new(cls):
        return cls()

    def get_instance_id(self):
        return id(self)

    def get(self, name):
        return getattr(self, name, None)

    def set(self, name, value):
        setattr(self, name, value)


class Translation(Object):
    asks = False  # from 3.4 on: Translation._get_message

    def __init__(self):
        self.locale, self.messages = "en", {}

    def add_message(self, key, text):
        self.messages[key] = text

    def erase_message(self, key):
        del self.messages[key]

    def get_message_list(self):
        return Array(self.messages)

    def get_message(self, key):
        if Translation.asks and hasattr(self, "_get_message"):
            return self._get_message(String(key))
        return String(self.messages.get(key, ""))


class PHashTranslation(Translation):
    def __init__(self, properties=None):
        super().__init__()
        if properties:
            self.locale = properties["locale"]
            self.hash_table = Array(properties["hash_table"])
            self.bucket_table = Array(properties["bucket_table"])
            self.strings = Bytes(properties["strings"])

    def get_message(self, key):  # (the key: number of its group, number in it)
        if isinstance(key, str):
            return ""
        at = self.bucket_table[self.hash_table[key[0] * 2] + 2 + 4 * key[1]:][:4]
        assert at[0] == 100 * key[0] + key[1]
        data = self.strings[at[1]:at[1] + at[2]]
        return (data if at[2] == at[3] else adapter_godot._smaz(data)).split(b"\0")[0].decode()


class Bytes(bytes):
    size = bytes.__len__


class RegExMatch(Object):
    def __init__(self, m):
        self.get_string = lambda i=0: String(m.group(i) or "")
        self.get_start, self.get_end, self.get_group_count = m.start, m.end, lambda: m.re.groups


class RegEx(Object):
    def compile(self, pattern):
        pattern = re.sub(r"\\x\{(\w+)\}", lambda m: "\\u%04x" % int(m.group(1), 16), pattern)
        self.rule = re.compile(pattern, re.A)
        return 0

    def search(self, text):
        m = self.rule.search(text)
        return RegExMatch(m) if m else None

    def search_all(self, text):
        return Array(map(RegExMatch, self.rule.finditer(text)))

    def sub(self, text, new, everywhere):
        return String(self.rule.sub(new, text, 0 if everywhere else 1))


class Font(Object):
    pass


class DynamicFontData(Object):
    font_path = ""


class DynamicFont(Font):
    def __init__(self):
        self.fallbacks = []

    def add_fallback(self, data):
        self.fallbacks.append(data.font_path)


class Node(Object):
    def __init__(self, *children):
        self.children = Array(children)

    def get_children(self):
        return self.children


class Control(Node):
    def __init__(self, font=None):
        super().__init__()
        self.fonts = {"font": font} if font else {}

    def has_font(self, name):
        return name in self.fonts

    def get_font(self, name):
        return self.fonts[name]


class Label(Control):
    def __init__(self, text="", font=None):
        super().__init__(font)
        self.text, self.visible_characters, self.server = String(text), -1, None

    def notification(self, _what):
        pass

    def shown(self):
        return self.server.translate(self.text)

    def get_total_character_count(self):  # (without the spaces, as in Godot 3)
        return len(re.sub(r"\s", "", self.shown()))


class Button(Label):
    pass


class RichTextLabel(Control):
    def __init__(self, text="", bbcode=False):
        super().__init__()
        self.bbcode_enabled, self.items, self.source, self.visible_characters = bbcode, "", String(""), -1
        self.links = Array()
        if bbcode:
            self.bbcode_text = String(text)
        else:
            self.text = String(text)

    @property
    def text(self):
        return String(self.items)

    @text.setter
    def text(self, value):
        self.items = str(value)

    @property
    def bbcode_text(self):
        return self.source

    @bbcode_text.setter
    def bbcode_text(self, value):
        self.source, self.items = String(value), re.sub(godot_texts.TAG, "", value)

    def append_bbcode(self, value):  # (Godot 3 does not add it to bbcode_text)
        self.items += re.sub(godot_texts.TAG, "", value)

    def get_signal_connection_list(self, _name):
        return self.links

    def get_total_character_count(self):
        return len(self.items)


class Engine3:
    """What the script sees: the files next to the executable, the tables of the game, the nodes on the screen."""

    def __init__(self, folder, script, minor, tables=(), nodes=(), locale="en"):
        self.folder, self.translations, self.signals, self.nodes = folder, [], {}, Node(*nodes)
        self.resources, self.locale, self.minor = dict(tables), locale, minor
        self.translations += self.resources.values()
        Translation.asks = minor >= 4
        for n in nodes:
            n.server = self
        engine = self

        class File(Object):
            READ, WRITE = 1, 2

            def open(self, path, mode):
                self.path, self.mode, self.text = engine.path(path), mode, ""
                return 0 if mode == 2 or os.path.exists(self.path) else 7

            def get_as_text(self):
                with open(self.path, encoding="utf-8") as f:
                    return String(f.read())

            def store_string(self, text):
                self.text += text

            def close(self):
                if self.mode == 2:
                    with open(self.path, "w", encoding="utf-8") as f:
                        f.write(self.text)

            def file_exists(self, path):
                return path.endswith("/segoeui.ttf")

        class Names:
            def __init__(self, **values):
                self.__dict__.update(values)

        def variant(data):
            data = base64.b64decode(data)
            kind, count = struct.unpack("<2I", data[:8])
            assert len(data) % 4 == 0 and kind in (20, 21)
            return Bytes(data[8:8 + count]) if kind == 20 else Array(struct.unpack("<%di" % count, data[8:]))

        tree = Names(connect=lambda name, _object, method: self.signals.update({name: method}),
                     root=self.nodes)
        self.nodes.propagate_notification = lambda _what: None
        version = Dictionary(major=3, minor=minor, patch=0)  # (3.0 has no "hex")
        self.names = {
            "String": String, "Array": Array, "Dictionary": Dictionary, "File": File, "RegEx": RegEx, "Node": Node,
            "Translation": Translation, "PHashTranslation": PHashTranslation, "DynamicFont": DynamicFont, "OK": 0,
            "DynamicFontData": DynamicFontData, "Control": Control, "Label": Label, "Button": Button,
            "RichTextLabel": RichTextLabel, "Mutex": lambda: None, "TYPE_DICTIONARY": 18, "TYPE_ARRAY": 19,
            "NOTIFICATION_TRANSLATION_CHANGED": 30, "PAUSE_MODE_PROCESS": 2, "load": self.resources.get,
            "parse_json": lambda text: _godot(json.loads(text)), "to_json": json.dumps, "get_tree": lambda: tree,
            "typeof": lambda x: {Dictionary: 18, Array: 19}.get(type(x), 0), "str": String,
            "ceil": lambda x: float(-(-x // 1)), "has_method": lambda name: minor > 0, "call": lambda *a: None,
            "Marshalls": Names(base64_to_variant=variant), "Engine": Names(get_version_info=lambda: version),
            "TranslationServer": Names(add_translation=self.translations.append, get_locale=lambda: self.locale,
                                       remove_translation=self.translations.remove),
            "OS": Names(get_environment=lambda name: String("C:\\Windows"),
                        get_executable_path=lambda: String(folder.replace("\\", "/") + "/game.exe")),
            "ProjectSettings": Names(has_setting=lambda name: True, get_setting=lambda name: String("Drill"))}
        self.names["Mutex"] = type("Mutex", (Object,), {"lock": lambda s: None, "unlock": lambda s: None})
        exec(compile(as_python(script), "script", "exec"), self.names)
        this = Node()
        this.translated = lambda text: self.names["translated"](text)
        this._tables = self.names["_tables"]
        self.names["self"] = this
        self.names["_init"]()
        self.names["_ready"]()

    def path(self, name):
        return os.path.join(self.folder, name.split("://", 1)[1]) if name.startswith("res://") else str(name)

    def frames(self, seconds=0.2):
        for _ in range(3):
            self.names["_process"](seconds / 3)

    def translate(self, text):
        """TranslationServer::translate."""
        for table in self.translations:
            if table.locale[:2] == self.locale[:2]:
                r = table.get_message(text)
                if r:
                    return r
        return text


class _Literals(ast.NodeTransformer):
    """Texts, lists and dictionaries become those of Godot; "is" the question about the class of an object."""

    def __init__(self, members=()):
        self.members = members

    def _call(self, name, *values):
        return ast.Call(ast.Name(name, ast.Load()), list(values), [])

    def visit_Constant(self, n):
        return self._call("String", n) if isinstance(n.value, str) else n

    def visit_List(self, n):
        return self._call("Array", self.generic_visit(n))

    def visit_Dict(self, n):
        return self._call("Dictionary", self.generic_visit(n))

    def visit_Compare(self, n):
        self.generic_visit(n)
        return self._call("isinstance", n.left, n.comparators[0]) if isinstance(n.ops[0], ast.Is) else n

    def visit_Name(self, n):  # (the variables of an inner class)
        return ast.Attribute(ast.Name("self", ast.Load()), n.id, n.ctx) if n.id in self.members else n


def as_python(script):
    lines, members = [], []
    for r in script.split("\n"):
        code = re.sub(r"^(\t*)(?:var|const) ", r"\1", r)
        if code != r and not r.startswith("\t"):
            members.append(re.match(r"\w+", code).group())
        code = re.sub(r"^class (\w+) extends (\w+):", r"class \1(\2):", code)
        code = re.sub(r"^\tfunc (\w+)\(", r"\tdef \1(self, ", code)
        code = re.sub(r"^func ", "def ", code)
        for a, b in (("true", "True"), ("false", "False"), ("null", "None")):
            code = re.sub(r"\b%s\b" % a, b, code) if "#" not in code else code
        code = re.sub(r"([!=])= None", lambda m: "not in (None,)" if m.group(1) == "!" else "in (None,)", code)
        lines.append("" if code.startswith("extends ") else code)
        if code.startswith("def "):
            lines.append("\tglobal " + ", ".join(m for m in members))
    tree = ast.parse("\n".join(lines))
    for n in tree.body:
        inner = [t.id for x in n.body if isinstance(x, ast.Assign) for t in x.targets] if isinstance(n, ast.ClassDef) \
            else []
        for i, x in enumerate(n.body if inner else []):
            if isinstance(x, ast.FunctionDef):
                n.body[i] = _Literals(inner).visit(x)
    return ast.fix_missing_locations(_Literals().visit(tree))


# --- checks -----------------------------------------------------------------------------------------------------------

def check_packages(base):
    files = {"project.binary": settings({"locale/translations": ["res://ui.en.translation"]}),
             "ui.en.translation": hashed([["Play", "Quit"]]), "empty.txt": b"", "data/a.json": b'{"a": 1}' * 9}
    for engine in ((3, 0, 6), (3, 2, 3), (3, 6, 0)):
        name = "%d.%d.%d" % engine
        for where, data in (("separate .pck", {"drill.exe": godot.executable(), "drill.pck": package(files, engine)}),
                            ("embedded", {"drill.exe": package(files, engine, godot.executable())})):
            folder = godot.write(os.path.join(base, "%s %s" % (name, where)), data)
            pck = adapter_godot.find_pck(folder)
            check("package of Godot %s, %s: every file has its contents, and the settings are read" % (name, where),
                  pck and pck.version() == name and {n: pck.read_file(n) for n in pck.file} == files
                  and pck.settings() == {"locale/translations": ["res://ui.en.translation"]}
                  and adapter_godot.tables(pck) == {"en": ["ui.en.translation"]})
    for name, data, words in (("cut", package(files)[:250], "incomplete or damaged"),
                              ("contents moved", package(files, moved=-16), "not where its list says"),
                              ("Godot 2", package(files, (2, 1, 5)), "made with Godot 2")):
        said = godot.error(adapter_godot.Pck, os.path.join(godot.write(base, {"refused.pck": data}), "refused.pck"))
        check("refused, %s: %s" % (name, said), said and words in said)


def check_tables():
    texts = [["the drill is ready", "Play"], ["Perch\u00e9?"]]
    check("PHashTranslation: the texts, also compressed with smaz",
          adapter_godot.table_texts(hashed(texts, "pt_BR")) == ("pt_BR", sum(texts, [])))
    data = resource("Translation", {"locale": "en", "messages": plain.Strings(["PLAY", "Play", "QUIT", "Quit"])})
    check("Translation: the texts, not the keys", adapter_godot.table_texts(data) == ("en", ["Play", "Quit"]))
    _kind, properties = adapter_godot.read_resource(hashed(texts))
    buckets, strings = godot3.translated_table(properties, {"Play": "Gioca \u2665", "the drill is ready": "Pronto"})
    new = dict(properties, bucket_table=buckets, strings=strings)
    check("a PHashTranslation translated: same keys, new texts, the unknown ones as they were",
          adapter_godot._optimized_texts(new) == ["Pronto", "Gioca \u2665", "Perch\u00e9?"]
          and new["bucket_table"][2::4][:1] == [0] and new["hash_table"] == properties["hash_table"])


def check_compiled():
    for name, tokens in [("text form", godot_texts.tokens_of_source(SCRIPT))] + [
            ("format %d" % v, godot_texts.tokens_of_binary(compiled(SCRIPT, v), m)) for v, m in ((12, 0), (13, 5))]:
        found = set(godot_texts.templates([t for t in godot_texts.script_texts(tokens) if godot_texts.shown(t)]))
        check("script, %s: its texts, and only those (missing %s, too many %s)" % (
            name, sorted(EXPECTED - found), sorted(found - EXPECTED)), found == EXPECTED)
    data = compiled(SCRIPT)
    check("compiled script cut at any point, or of an unknown format: the reason", all(
        godot.error(godot_texts.tokens_of_binary, data[:n]) for n in range(4, len(data) - 1, 9))
        and "doesn't know" in godot.error(godot_texts.tokens_of_binary, data[:4] + b"\x20" + data[5:]))
    path = godot.Raw if hasattr(godot, "Raw") else plain.Raw
    old = resource("PackedScene", {"path": path(struct.pack("<IHHII", 22, 1, 0x8000, 0, 0)), **SCENE}, fmt=2)
    for name, data in (("3.1 and later", resource("PackedScene", SCENE)), ("3.0", old)):
        found = godot_texts._file_texts("a.scn", data)
        check("compiled scene of %s (%s)" % (name, found), set(found) == {
            "Options", "opens the museum", "[center]Fee: 5 G[/center]"})
    text = b'[gd_scene format=2]\n\n[node name="A" type="Label"]\ntext = "Main menu"\nlist = PoolStringArray( ' \
           b'"It works", "Really?" )\n'
    found = godot_texts._file_texts("a.tscn", text)
    check("scene in text form (%s)" % found, found == ["Main menu", "It works", "Really?"])


# what Godot 3.0 has, among what the scripts call
API = set("""new open close get_as_text store_string file_exists get_environment replace append has_font get_font
    get_instance_id add_fallback get_children size get set base64_to_variant get_message_list get_message add_message
    erase_message add_translation remove_translation get_locale has_setting get_setting get_version_info compile search
    search_all sub get_string get_start get_end get_group_count keys sort bsearch has empty erase clear pop_front
    connect propagate_notification notification to_upper substr length begins_with left find strip_edges plus_file
    get_base_dir get_executable_path get_signal_connection_list get_total_character_count lock unlock
    translated""".split())


def check_script_words():
    for name, script in (("with tables", godot3.SCRIPT_TABLES), ("without tables", godot3.script_texts())):
        code = "\n".join(r.split("##")[0].split("# (")[0] for r in script.split("\n"))
        called = set(re.findall(r"\.(\w+)\(", re.sub(r'"[^"\n]*"', '""', code)))
        check("script for a game %s: only what Godot 3.0 has (%s), no types, tabs only" % (name, sorted(called - API)),
              called <= API and not re.search(r"^ |:=|->|\) as |\bvar \w+\s*:|\bfunc \w+\([^)]*:|@", code, re.M))


def check_engine_tables(base):
    """The script of a game with tables, run: the tables of the language and the ones added."""
    folder = os.path.join(base, "tables")
    files = {"ui.en.translation": hashed([["the drill is ready", "Play"], ["Quit"]]),
             "story.en.translation": resource("Translation", {"messages": plain.Strings(["ONCE", "Once upon a time"])}),
             "more.po": b'msgid ""\nmsgstr "Language: en\\n"\n\nmsgid "Save"\nmsgstr ""\n'}
    godot.write(folder, {"drill.exe": godot.executable(), "drill.pck": package(files)})
    pck = adapter_godot.find_pck(folder)
    names = adapter_godot.tables(pck)["en"]
    texts = adapter_godot.texts_of(pck, names)
    check("the tables and the .po file of the same language (%s)" % texts, sorted(texts) == [
        "Once upon a time", "Play", "Quit", "Save", "the drill is ready"])
    adapter_godot.install(folder, "en", {t: "[\u00e8 \U0001f600] " + t for t in texts}, "it", lambda *a: None,
                          present=["en"], pck=pck, names=names)
    with open(os.path.join(folder, adapter_godot.SCRIPT), encoding="utf-8") as f:
        script = f.read()

    def tables():
        story, more = Translation(), Translation()
        story.messages, more.messages = {"ONCE": "Once upon a time"}, {"Save": ""}
        first = PHashTranslation(adapter_godot.read_resource(files["ui.en.translation"])[1])
        return {"res://ui.en.translation": first, "res://story.en.translation": story, "res://more.po": more}

    for minor in (0, 5):
        font = DynamicFont()
        for locale in ("en_US", "it_IT"):
            game = Engine3(folder, script, minor, tables(), [Label("x", font), Label("y", font)], locale)
            shown = [t.get_message((0, 1)) for t in game.translations if isinstance(t, PHashTranslation)
                     and t.locale[:2] == locale[:2]] + [game.translate("ONCE"), game.translate("Save")]
            check("Godot 3.%d, language %s: the texts appear translated (%s)" % (minor, locale, ascii(shown)),
                  shown == ["[\u00e8 \U0001f600] " + t for t in ("Play", "Once upon a time", "Save")])
        check("Godot 3.%d: the game's font gets the letters it lacks, once for each start" % minor,
              font.fallbacks == ["C:/Windows/Fonts/segoeui.ttf"] * 2)
    updated = tables()
    updated["res://ui.en.translation"].strings = Bytes(b"another table")
    game = Engine3(folder, script, 5, updated)
    check("a table that changed with an update of the game stays as it is",
          updated["res://ui.en.translation"].strings == b"another table"
          and game.translate("ONCE") == "[\u00e8 \U0001f600] Once upon a time")


def check_engine_texts(base):
    """The script of a game without tables, run."""
    folder = os.path.join(base, "texts")
    os.makedirs(folder)
    found = godot_texts.templates(["Start game", "Pay %s to dig at %s?", "Mud Pit", "[b]Dig[/b] deeper", "Welcome back",
                                   "Good morning everyone, welcome to the museum", "Old Miner", "Level %d"])
    translations = {"Start game": "Inizia", "Pay {0} to dig at {1}?": "A {1} si scava per {0}?",
                    "Mud Pit": "Fossa", "Dig{0} deeper": "Scava{0} di pi\u00f9", "Welcome back": "Bentornato",
                    "Good morning everyone, welcome to the museum": "Buongiorno a tutti e benvenuti nel nostro museo",
                    "Old Miner": "Vecchio minatore", "Level {0}": "Livello {0}"}
    contents, lost = godot_texts.dictionary(found, translations)
    contents["fonts"] = godot3.fonts_for("it")
    adapter_godot.install_texts(folder, godot3.script_texts(), contents, ["en", "it"], len(translations),
                                log=lambda *a: None)
    with open(os.path.join(folder, adapter_godot.SCRIPT), encoding="utf-8") as f:
        script = f.read()
    for minor in (0, 3, 4, 6):
        label, button, rich, simple = Label("Start game"), Button("Welcome back"), RichTextLabel(
            "[b]Dig[/b] deeper", bbcode=True), RichTextLabel("Old Miner")
        game = Engine3(folder, script, minor, nodes=[label, button, rich, simple])
        game.frames()
        shown = [label.shown(), button.shown(), rich.bbcode_text, rich.items, simple.text]
        check("Godot 3.%d: the texts of the game (%s)" % (minor, ascii(shown)), not lost and shown == [
            "Inizia", "Bentornato", "[b]Scava[/b] di pi\u00f9", "Scava di pi\u00f9", "Vecchio minatore"])
        label.text = String("Pay 30 G to dig at Mud Pit?")
        late = Label("  Level 12")
        late.server = game
        game.names["_node_added"](late)
        game.frames()
        shown = [label.shown(), late.shown()]
        check("Godot 3.%d: texts composed while playing (%s)" % (minor, ascii(shown)),
              shown == ["A Fossa si scava per 30 G?", "  Livello 12"])
        rich.bbcode_text = rich.bbcode_text + "\nStart game"
        simple.text = "Something never seen"
        game.frames()
        check("Godot 3.%d: a line added to a text already translated (%s)" % (minor, ascii(rich.items)),
              rich.items == "Scava di pi\u00f9\nInizia" and simple.text == "Something never seen")
        rich.bbcode_text = "Start game"
        rich.append_bbcode(" now")
        simple.links = Array([1])
        simple.text = "Old Miner"
        game.frames()
        check("Godot 3.%d: what the script would lose stays as the game wrote it (%s)" % (minor, rich.items),
              rich.items == "Start game now" and simple.text == "Old Miner")
        # a dialogue written one letter at a time, with the length of the original
        said = "Good morning everyone, welcome to the museum"
        label.text, label.visible_characters = String(said), len(said) - 7
        game.frames()
        half = label.visible_characters
        label.visible_characters = len(said.replace(" ", ""))
        game.frames()
        game.frames()
        check("Godot 3.%d: a dialogue does not stay cut (%d, %d)" % (minor, half, label.visible_characters),
              half == len(said) - 7 and label.visible_characters == len(re.sub(r"\s", "", label.shown()))
              and "benvenuti" in label.shown())
        # a text that grows: only the whole one is noted, and the known one has the beginning of its translation
        for n in range(1, len("Never written")):
            label.text = String("Never written"[:n + 1])
            game.frames()
        for n in range(1, 30):
            button.text = String(said[:n])
            game.frames()
            button.shown()  # (the engine asks each time)
        check("Godot 3.%d: a text written one letter at a time (%s)" % (minor, ascii(button.shown())),
              translations[said].startswith(button.shown()) and len(button.shown()) > 20)
        game.names["_node_removed"](label)
        game.names["_exit_tree"]()
        seen = read_json(folder, adapter_godot.SEEN)
        check("Godot 3.%d: the unknown texts are noted for the next time (%s)" % (minor, seen),
              "Never written" in seen and "Something never seen" in seen and "Never writ" not in seen
              and not any(t in seen for t in ("Drill", "Start game", "Level 0")) and not game.translations)
        os.remove(os.path.join(folder, adapter_godot.SEEN))


def check_small_table(base):
    """A game with a small table, of a menu made by others, and its story in the scripts."""
    story = ["The old keeper number %d is waiting for you at the harbour" % i for i in range(60)]
    menu = Translation()
    for key, text in (("PLAY", "Play now"), ("COINS", "You have %d coins")):
        menu.add_message(key, text)
    script = "extends Node\nfunc _ready():\n" + "".join('\tshow_message("%s")\n' % s for s in story)
    for name, data, table, keys in (
            ("texts", resource("Translation", {"messages": plain.Strings(
                ["PLAY", "Play now", "COINS", "You have %d coins"])}), menu, ("PLAY", "COINS")),
            ("hashes", hashed([["Play now"], ["You have %d coins"]]), None, ((0, 0), (1, 0)))):
        files = {"project.binary": settings({"locale/translations": ["res://addons/menu/ui.en.translation"]}),
                 "addons/menu/ui.en.translation": data, "main.gdc": compiled(script)}
        folder = godot.write(os.path.join(base, name), {"drill.exe": godot.executable(), "drill.pck": package(files)})
        before, lines = godot.fingerprints(folder), []
        path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
        e, contents = outcome["outcome"], read_json(folder, adapter_godot.DICTIONARY)
        check("Godot 3, a small table (%s) next to the texts of the scripts: both (%s, %d texts)" % (
            name, e.code, e.translated_items), completed and e.code == "OK" and e.translated_items == len(story) + 2
            and "as usual" in e.reason and contents["exact"][story[7]] == "[it] " + story[7]
            and contents["exact"]["Play now"] == "[it] Play now")
        with open(os.path.join(folder, adapter_godot.SCRIPT), encoding="utf-8") as f:
            script_there = f.read()
        shown = {}
        for minor in (0, 3, 5):
            for local in ("en_US", "it"):
                if table is None:
                    kind, properties = adapter_godot.read_resource(data)
                    there = PHashTranslation(dict(properties, locale="en"))
                else:
                    there = Translation()
                    there.messages = dict(menu.messages)
                there.locale = "en"
                game = Engine3(folder, script_there, minor, {"res://addons/menu/ui.en.translation": there},
                               locale=local)
                shown[minor, local] = [game.translate(k) for k in keys + (story[7],)]
                if table is not None:  # (whichever table the engine asks first)
                    game.translations.reverse()
                    shown[minor, local, "reversed"] = [game.translate(k) for k in keys + (story[7],)]
        check("Godot 3: the texts of the table and those of the scripts appear translated (%s)" % shown[0, "it"],
              all(x == ["[it] Play now", "[it] You have %d coins", "[it] " + story[7]] for x in shown.values()))
        automatic.restore(folder, lines.append, outcome={})
        check("Godot 3, small table: Restore originals", godot.fingerprints(folder) == before)


def check_flow(base):
    """A game without tables and one with them, from Analyze to Restore originals."""
    def drill(folder, script=SCRIPT):
        files = {"project.binary": settings({"application/config/name": "Drill"}), "main.gdc": compiled(script),
                 "main.gd.remap": b'[remap]\npath="res://main.gdc"\n', "main.scn": resource("PackedScene", SCENE)}
        return godot.write(folder, {"drill.exe": package(files, executable=godot.executable())})

    def problems(path):
        return checks.check(path, log=lines.append, translator="fake", events=[])

    def asked(folder, language):
        return [p.code for p in automatic.preflight_checks(folder, "fake", "translate", "auto", language)
                if p.code == "WRITING"]

    lines = []
    folder = drill(os.path.join(base, "Arabic"))
    result = automatic.analyze_and_translate(folder, "auto", "ar", "fake", lines.append)[2]["outcome"]
    check("Godot 3 can't write Arabic: asked before, and said at the end",
          asked(folder, "ar") == asked(folder, "he") == asked(folder, "hi") == ["WRITING"] and not asked(folder, "ja")
          and "one letter at a time" in result.extra.get("writing", ""))
    folder = drill(os.path.join(base, "Drill"))
    before = godot.fingerprints(folder)
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    e, data = outcome["outcome"], read_json(folder, adapter_godot.DICTIONARY)
    with open(os.path.join(folder, adapter_godot.SCRIPT), encoding="utf-8") as f:
        script = f.read()
    check("Godot 3 without tables, Analyze and translate (%s, %d texts)" % (e.code, e.translated_items),
          completed and e.code == "OK" and data["exact"]["Start game"] == "[it] Start game" and data["fonts"]
          and script == godot3.script_texts() and "@" not in script)
    check("check after playing: nothing to say if nothing happened", problems(path) == [])
    with open(os.path.join(folder, adapter_godot.SEEN), "w", encoding="utf-8") as f:
        json.dump(["A text from the server"], f)
    done = problems(path)
    check("check after playing: the new texts are translated (%s)" % [(p.code, p.state) for p in done],
          [(p.code, p.state) for p in done] == [("SENTENCES_TO_REDO", "fixed")] and
          "A text from the server" in read_json(folder, adapter_godot.DICTIONARY)["exact"])
    drill(folder, SCRIPT + '\n\tshow_message("A brand new sentence")\n')
    done = problems(path)
    check("a game that was updated: said, then only the new text is translated (%s)" % [p.code for p in done],
          [p.code for p in done] == ["UPDATED"]
          and automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)[1]
          and "A brand new sentence" in read_json(folder, adapter_godot.DICTIONARY)["exact"] and problems(path) == [])
    drill(folder)
    automatic.reapply(folder, lines.append, test=True, outcome={})
    automatic.restore(folder, lines.append, outcome={})
    left = godot.fingerprints(folder)
    left.pop(adapter_godot.SEEN, None)
    check("Restore originals: folder identical to before", left == before)

    files = {"project.binary": settings({"locale/translations": ["res://ui.en.translation"]}),
             "ui.en.translation": hashed([["Play the game", "Quit"]]),
             "ui.de.translation": hashed([["Spielen", "Ende"]], "de")}
    folder = godot.write(os.path.join(base, "Tables"), {"drill.exe": godot.executable(), "drill.pck": package(files)})
    before = godot.fingerprints(folder)
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    e, data = outcome["outcome"], read_json(folder, adapter_godot.DICTIONARY)
    check("Godot 3 with tables, Analyze and translate (%s: %s)" % (e.code, e.reason),
          completed and e.code == "OK" and "keep the English (en) language" in e.reason and data["additions"] == ["it"]
          and len(data["tables"]) == 1 and data["texts"] == {"Play the game": "[it] Play the game", "Quit": "[it] Quit"}
          and problems(path) == [])
    os.remove(os.path.join(folder, adapter_godot.OVERRIDE))
    automatic.reapply(folder, lines.append, test=True, outcome={})
    check("Reapply puts back what is missing", not adapter_godot.missing_files(folder) and problems(path) == [])
    updated = {"ui.en.translation": hashed([["Play the game", "A level that was not there before"]])}
    godot.write(folder, {"drill.pck": package(dict(files, **updated))})
    check("tables that changed with an update: said (%s)" % [p.code for p in problems(path)],
          [p.code for p in problems(path)] == ["UPDATED"])
    godot.write(folder, {"drill.pck": package(files)})
    automatic.restore(folder, lines.append, outcome={})
    check("with tables, Restore originals: folder identical to before", godot.fingerprints(folder) == before)

    locked = {"project.binary": settings({}), "main.gde": b"GDEC" + bytes(range(200)), "main.scn":
              resource("PackedScene", SCENE)}
    folder = godot.write(os.path.join(base, "Locked"), {"drill.exe": godot.executable(), "drill.pck": package(locked)})
    before = godot.fingerprints(folder)
    path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
    check("encrypted scripts: nothing is done, and the player reads why (%s)" % outcome["outcome"].reason,
          path is None and not completed and "does not bypass" in outcome["outcome"].reason
          and godot.fingerprints(folder) == before)


PO = ('msgid ""\nmsgstr ""\n"Language: %s\\n"\n"Content-Type: text/plain; charset=UTF-8\\n"\n'
      '"Plural-Forms: nplurals=2; plural=(n != 1);\\n"\n\n')


def check_catalogues(base):
    """Gettext catalogues in the package."""
    german = PO % "de" + 'msgid "Play the game"\nmsgstr "Spielen"\n\nmsgctxt "menu"\nmsgid "Quit now"\nmsgstr "Ende"\n'
    plural = german + '\nmsgid "%d coin"\nmsgid_plural "%d coins"\nmsgstr[0] "%d Taler"\nmsgstr[1] "%d Taler"\n'
    keys = PO % "en" + 'msgid "MENU_PLAY"\nmsgstr "Play the game"\n\nmsgid "MENU_QUIT"\nmsgstr "Quit now"\n'
    for name, make, engine, text in (("3.5", package, (3, 5, 3), german), ("4.4", godot.package, (4, 4, 1), plural)):
        folder = godot.write(os.path.join(base, "messages " + name), {
            "drill.exe": godot.executable(), "drill.pck": make({"text/de.po": text.encode()}, engine)})
        before, lines = godot.fingerprints(folder), []
        path, completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lines.append)
        e = outcome["outcome"]
        data = read_json(folder, adapter_godot.DICTIONARY) if completed else {}
        expected = {"Play the game", "Quit now"} | ({"%d coin", "%d coins"} if engine[0] == 4 else set())
        check("Godot %s, .po files translated from the texts themselves (%s: %s)" % (name, e.code, e.reason),
              completed and e.code == "OK" and set(data["texts"]) == expected and data["sources"] is True
              and data["additions"] == ["it"] and data["language"] == "en")
        if engine[0] == 3:
            with open(os.path.join(folder, adapter_godot.SCRIPT), encoding="utf-8") as f:
                script = f.read()
            shown = [Engine3(folder, script, minor, locale=c).translate("Quit now") for minor in (0, 5) for c in (
                "en_US", "it")]
            check("Godot 3: the messages appear translated (%s)" % shown, set(shown) == {"[it] Quit now"})
        automatic.reapply(folder, lines.append, test=True, outcome={})
        check("Godot %s: Reapply, check and Restore originals" % name,
              data == read_json(folder, adapter_godot.DICTIONARY)
              and checks.check(path, log=lines.append, translator="fake", events=[]) == []
              and (automatic.restore(folder, lines.append, outcome={}), godot.fingerprints(folder))[1] == before)
    for name, files, code, words in (
            ("keys, with the English file", {"en.po": keys, "de.po": keys.replace("Language: en", "Language: de")},
             "OK", "keep the English"),
            ("keys, without it", {"de.po": keys.replace("Language: en", "Language: de")}, "NOT_SUPPORTED",
             "original language"),
            ("already in Italian", {"en.po": keys, "x/it.po": keys.replace("Language: en", "Language: it")}, "OFFICIAL",
             "Italian"),
            ("one of them damaged", {"fr.po": b"\xff\xfe\0broken", "de.po": german}, "OK", "keep the English"),
            ("the English one damaged", {"en.po": b"\xff\xfe\0broken", "de.po": keys.replace("Language: en", "Language: de")},
             "NOT_SUPPORTED", "en.po")):
        data = {n: t if isinstance(t, bytes) else t.encode() for n, t in files.items()}
        folder = godot.write(os.path.join(base, name), {"drill.exe": godot.executable(),
                                                        "drill.pck": godot.package(data, (4, 2, 2))})
        _path, _completed, outcome = automatic.analyze_and_translate(folder, "auto", "it", "fake", lambda *a: None)
        e = outcome["outcome"]
        check("Godot 4, .po files, %s (%s: %s)" % (name, e.code, e.reason), e.code == code and words in e.reason)


def main(base):
    base = os.path.abspath(base)
    os.makedirs(base)
    project.DATA_ROOT = os.path.join(base, "data_folder")
    automatic.PROFILES_FOLDER = os.path.join(project.DATA_ROOT, "profiles")
    check_packages(os.path.join(base, "packages"))
    check_tables()
    check_compiled()
    check_script_words()
    check_engine_tables(base)
    check_engine_texts(base)
    check_small_table(os.path.join(base, "small"))
    check_flow(os.path.join(base, "flow"))
    check_catalogues(os.path.join(base, "catalogues"))
    failed = [n for n, ok in OUTCOMES if not ok]
    print("\nRESULT: %d/%d checks passed" % (len(OUTCOMES) - len(failed), len(OUTCOMES)))
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
