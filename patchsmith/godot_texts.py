"""The texts of Godot games without translation tables: they are written in the scripts and in the scenes.

Godot looks up every text it is about to show in the tables of the current language, also when the game has none
(Label, Button, RichTextLabel... call tr() on their own text). So the game's files are only read, here, to know its
texts, and the script that PatchSmith puts next to the executable (SCRIPT_GD, installed by adapter_godot) answers when
the engine asks for one of them:
- a text written as it is in the game: its translation;
- a text composed while playing ("Pay %s to dig at %s?"): it is recognized from its fixed parts, and the variable
  ones are translated on their own, if they are texts of the game ("Mud Pit"), or stay as they are (numbers);
- the BBCode around a text ([center]...[/center]) is left out of the comparison;
- a text that nobody foresaw stays as it is and goes into SEEN, in the game's folder: the next "Analyze and translate"
  translates it too.
A game whose tables hold only a few of its texts (often those of a menu made by others: beside_tables) has both: the
script also answers for the keys of the tables, with the translation of their texts.
Since only what is shown is looked up, a word taken by mistake from the code (the name of an animation) changes
nothing in the game.
This is Godot 4; for what is different in Godot 3 see godot3, that has its own script.
"""
import json
import os
import re
import struct

from . import adapter_gamemaker, adapter_godot, adapter_ink, godot3, godot_dialogues, language
from .adapter_godot import SEEN, Encrypted, GodotError, _DAMAGED, _Reader, _uncompressed, _zstd

MAX_SEEN = 3000
WHOLE_GAME = 300  # from this many texts on, the tables are those of the whole game (see beside_tables)
BESIDE = 50  # with fewer texts than this next to them too: they are what is left from the development
MANY_OUTSIDE = 20  # sentences that are not in the tables of a whole game: from here on the player is told

# --- binary resources (.scn, .res) -----------------------------------------------------------------------------------
#
# core/io/resource_format_binary.cpp: strings, external and internal resources, then each internal one: type, number of
# properties, for each one name and value (a Variant). A scene is a PackedScene whose "_bundled" holds the names, the
# values and the nodes (scene/resources/packed_scene.cpp).

# types made only of numbers: how many "real" (4 bytes, 8 in the double precision builds) or 32 bit ones
_REALS = {10: 2, 11: 4, 12: 3, 13: 4, 14: 4, 15: 6, 16: 9, 17: 12, 18: 6, 50: 4, 52: 16}
_WORDS32 = {20: 4, 23: 1, 45: 2, 46: 4, 47: 3, 51: 4}
_EMPTY = {42, 43}  # Callable, Signal: nothing is written
_ARRAYS_REAL = {35: 3, 37: 2, 53: 4}  # packed arrays of vectors


class Name(str):
    """A StringName: the name of something in the code, not a text (unless it is in a text property)."""


class _Values(_Reader):
    """Reads any value of a resource; what is not a text, a number or a list becomes None."""

    def __init__(self, data, o, names, real, fmt=3):
        super().__init__(data, o)
        self.names, self.real, self.fmt, self.depth = names, real, fmt, 0

    def name_of(self):
        return self.name(self.names)

    def variant(self):
        self.depth += 1
        if self.depth > 100:
            raise GodotError(_DAMAGED)
        try:
            return self._variant()
        finally:
            self.depth -= 1

    def _variant(self):
        kind = self.u32()
        if kind in _REALS:
            self.take(_REALS[kind] * self.real)
        elif kind in _WORDS32:
            self.take(_WORDS32[kind] * 4)
        elif kind == 1 or kind in _EMPTY:
            return None
        elif kind in (2, 3):
            n = struct.unpack("<i", self.take(4))[0]
            return bool(n) if kind == 2 else n
        elif kind == 4:
            self.take(self.real)
        elif kind == 40:
            return struct.unpack("<q", self.take(8))[0]
        elif kind == 41:
            self.take(8)
        elif kind == 5:
            return self.read_string()
        elif kind == 44:
            return Name(self.read_string())
        elif kind == 22:  # NodePath: names and subnames
            count, sub = struct.unpack("<HH", self.take(4))
            for _ in range(count + (sub & 0x7FFF) + (self.fmt < 3)):  # (3.0 writes one more)
                self.name_of()
        elif kind == 24:  # another resource
            what = self.u32()
            if what == 1:
                self.read_string()
                self.read_string()
            elif what in (2, 3):
                self.u32()
            elif what:
                raise GodotError(_DAMAGED)
        elif kind == 26:
            return [(self.variant(), self.variant()) for _ in range(self._count())]
        elif kind == 30:
            return [self.variant() for _ in range(self._count())]
        elif kind == 31:
            n = self.u32()
            self.take(n + -n % 4)
        elif kind == 32:
            n = self._count()
            return struct.unpack("<%di" % n, self.take(4 * n))
        elif kind == 33:
            self.take(4 * self._count())
        elif kind == 34:
            return [self.read_string() for _ in range(self._count())]
        elif kind == 36:
            self.take(16 * self._count())
        elif kind in _ARRAYS_REAL:
            self.take(_ARRAYS_REAL[kind] * self.real * self._count())
        elif kind in (48, 49):
            self.take(8 * self._count())
        else:
            raise GodotError("unexpected type %d" % kind)
        return None

    def _count(self):
        n = self.u32() & 0x7FFFFFFF
        if n > len(self.d):
            raise GodotError(_DAMAGED)
        return n


def resources(data):
    """[(type, [(property, value)])] of all the resources written in a binary file of Godot."""
    if data[:4] == b"RSCC":
        data, start = _uncompressed(data), 0
    elif data[:4] == b"RSRC":
        start = 4
    else:
        raise GodotError("it's not a binary resource from Godot")
    r = _Reader(data, start)
    if r.u32():
        raise GodotError("big-endian resource: not supported")
    real64 = r.u32()
    r.take(4 * 2)
    fmt = r.u32()
    r.read_string()
    r.u64()
    flags = r.u32()
    r.u64()
    if flags & 8:
        r.read_string()
    r.take(4 * 11)
    names = [r.read_string() for _ in range(r.u32())]
    for _ in range(r.u32()):
        r.read_string()
        r.read_string()
        if flags & 2:
            r.u64()
    internal = [(r.read_string(), r.u64()) for _ in range(r.u32())]
    output = []
    for _path, position in internal:
        v = _Values(data, position, names, 8 if real64 or flags & 4 else 4, fmt)
        kind = v.read_string()
        output.append((kind, [(v.name_of(), v.variant()) for _ in range(v.u32())]))
    return output


def _scene_properties(bundled):
    """[(property, value)] of the nodes of a scene."""
    b = {k: v for k, v in bundled if isinstance(k, str)}
    names, values, nodes = b.get("names") or [], b.get("variants") or [], b.get("nodes") or ()
    output, i = [], 0
    for _ in range(b.get("node_count") or 0):
        count = nodes[i + 5]
        for k in range(count):
            name, value = nodes[i + 6 + 2 * k:i + 8 + 2 * k]
            output.append((names[name & 0x3FFFFFFF], values[value]))
        i += 6 + 2 * count
        i += 1 + nodes[i]  # groups
    return output


# --- scripts (.gd, .gdc) ----------------------------------------------------------------------------------------------
#
# Up to 4.2 the exported scripts are text; from 4.3 they are lists of tokens
# (modules/gdscript/gdscript_tokenizer_buffer.cpp). Both become [(kind, value)]: "text" (a string), "name" (&"..."),
# "id" (a word of the language or of the game), "op" (a sign) and "line" (end of a line, only in the text ones).

_TOKEN_TEXT = re.compile(r'''(?P<space>(?:[ \t\r]|\\\r?\n)+|\#[^\n]*)|(?P<line>\n)
    |(?P<string>(?P<prefix>[&^r]?)(?P<quote>"""|\'\'\'|"|\')(?P<body>(?:\\.|(?!(?P=quote)).)*)(?P=quote))
    |(?P<node>[$%](?=["A-Za-z_])(?:"[^"\n]*"|[\w/%]+)) |(?P<id>@?[^\W\d]\w*)|(?P<number>\d[\w.]*)
    |(?P<op>==|!=|<=|>=|&&|\|\||:=|->|\+=|-=|\*=|/=|%=|\*\*|<<|>>|\.\.|.)''', re.X | re.S)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v", "\n": ""}


def _unescape(text):
    def one(m):
        code = m.group(1)
        if code[0] in "uU" and len(code) > 1:
            return chr(int(code[1:], 16)) if int(code[1:], 16) < 0x110000 else ""
        return _ESCAPES.get(code, code)
    return re.sub(r"\\(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{6}|.)", one, text, flags=re.S)


def tokens_of_source(text):
    """The tokens of a script in text form."""
    output = []
    for m in _TOKEN_TEXT.finditer(text):
        kind = m.lastgroup if m.lastgroup != "string" else "string"
        if m.group("string") is not None:
            body, prefix = m.group("body"), m.group("prefix")
            output.append(("name" if prefix in ("&", "^") and prefix else "text",
                           body if prefix == "r" else _unescape(body)))
        elif kind == "node":
            # "%Name" is a node, but in '"%d" %count' the sign is the operator: there something comes before it
            before = output[-1] if output else ("line", "")
            if m.group()[0] == "%" and (before[0] in ("text", "id", "number") or before[1] in (")", "]")):
                output.append(("op", "%"))
                rest = m.group()[1:]
                output += tokens_of_source(rest)
            else:
                output.append(("name", m.group()))
        elif kind in ("id", "number", "op"):
            word = {"&&": "and", "||": "or"}.get(m.group(), m.group())
            output.append(("op" if word in ("and", "or", "if", "else") else kind, word))
        elif kind == "line":
            output.append(("line", ""))
    return output


# numbers of the tokens (enum Token::Type of gdscript_tokenizer.h) in 4.3 and 4.4
_SIGNS = {8: "==", 9: "!=", 10: "and", 11: "or", 13: "and", 14: "or", 22: "+", 23: "-", 24: "*", 26: "/", 27: "%",
          28: "=", 29: "+=", 40: "if", 42: "else", 43: "for", 61: "in", 73: "[", 74: "]", 75: "{", 76: "}", 77: "(",
          78: ")", 79: ",", 80: ";", 81: ".", 83: ":", 84: "$"}
_CALLS = {52: "assert", 64: "preload"}  # words of the language that are used like functions
_NEW_LINE = 87
_LITERAL, _IDENTIFIER, _ANNOTATION = 3, 2, 1


def _constant(r):
    """A value written by encode_variant (core/io/marshalls.cpp); only those that a script can contain."""
    header = r.u32()
    kind, wide = header & 0xFF, bool(header & 0x10000)
    if kind in (0, 24):
        if kind == 24:
            r.u64() if wide else r.u32()
        return None
    if kind == 1:
        return bool(r.u32())
    if kind == 2:
        return struct.unpack("<q", r.take(8))[0] if wide else struct.unpack("<i", r.take(4))[0]
    if kind == 3:
        r.take(8 if wide else 4)
        return None
    if kind == 4:
        return r.read_string(aligned=True)
    if kind == 21:
        return Name(r.read_string(aligned=True))
    if kind == 22:  # NodePath
        count = r.u32() & 0x7FFFFFFF
        sub = r.u32()
        r.u32()
        for _ in range(count + sub):
            r.read_string(aligned=True)
        return None
    raise GodotError("unexpected constant %d" % kind)


def tokens_of_binary(data, minor=0):
    """The tokens of a compiled script (.gdc). The signs that are not needed are "op" with an empty value. minor: for
    the scripts of Godot 3, its version (3.x)."""
    if data[:4] != b"GDSC":
        raise GodotError("it's not a script")
    try:
        version, size = struct.unpack("<2I", data[4:12])
        if version < 100:
            return godot3.binary_tokens(data, minor)
        return _binary_tokens(_zstd(data[12:]) if size else data[12:], version)
    except (struct.error, IndexError, UnicodeDecodeError):
        raise GodotError(_DAMAGED) from None


def _binary_tokens(body, version):
    """version: 100 (4.3, 4.4) or 101 (from 4.5: without an unused number at the start, and with one more sign)."""
    r = _Reader(body)
    start = [r.u32() for _ in range(5 if version <= 100 else 4)]
    identifiers, constants, lines, count = start[0], start[1], start[2], start[-1]
    if max(identifiers, constants, lines, count) > len(body):
        raise GodotError(_DAMAGED)
    words = []
    for _ in range(identifiers):
        raw = bytes(b ^ 0xB6 for b in r.take(4 * r.u32()))
        words.append(raw.decode("utf-32-le"))
    values = [_constant(r) for _ in range(constants)]
    r.take(lines * 16)  # lines and columns of the tokens
    output = []
    for _ in range(count):
        if r.o >= len(body):
            raise GodotError(_DAMAGED)
        code = struct.unpack("<I", r.take(8)[:4])[0] if body[r.o] & 0x80 else r.take(5)[0]
        kind, index = code & 0x7F, code >> 8
        if version > 100 and kind > 82:  # (after the new "...")
            kind -= 1
        if kind == _LITERAL:
            v = values[index]
            output.append(("name", v) if isinstance(v, Name) else ("text", v) if isinstance(v, str)
                          else ("number", ""))
        elif kind in (_IDENTIFIER, _ANNOTATION):
            output.append(("id", words[index]))
        elif kind in _CALLS:
            output.append(("id", _CALLS[kind]))
        elif kind == _NEW_LINE:
            output.append(("line", ""))
        else:
            output.append(("op", _SIGNS.get(kind, "")))
    if r.o != len(body):  # it was read in the wrong way
        raise GodotError(_DAMAGED)
    return output


# --- which strings are texts -----------------------------------------------------------------------------------------

# functions whose strings the player never sees
_HIDDEN_CALL_WORDS = set("""print prints printt printraw print_debug print_rich printerr push_error push_warning assert
    preload load exists open get_node get_node_or_null has_node find_child find_node find_children get_nodes_in_group
    get_first_node_in_group is_in_group add_to_group remove_from_group emit_signal connect disconnect is_connected
    has_signal has_method call call_deferred callv set_deferred set get get_meta set_meta has_meta get_indexed
    set_indexed tween_property play play_backwards queue has_animation get_animation travel start_animation
    get_bus_index set_bus is_action_pressed is_action_just_pressed is_action_just_released is_action get_axis
    get_vector get_action_strength action_press action_release set_shader_parameter get_shader_parameter
    get_singleton has_singleton get_setting set_setting set_value get_value has_section has_section_key
    change_scene_to_file is_class compile search begins_with ends_with trim_prefix trim_suffix get_slice split
    Callable StringName NodePath Color create_item_shape get_environment has_environment instantiate
    @export_range @export_group @export_subgroup @export_category @export_enum @export_file @export_dir @export_flags
    @export_node_path @icon @warning_ignore @rpc
    export yield funcref instance change_scene plus_file call_group load_interactive interpolate_property
    interpolate_method interpolate_callback interpolate_deferred_callback follow_property follow_method
    targeting_property set_shader_param get_shader_param get_color get_constant get_font get_icon get_stylebox
    has_font has_icon add_color_override add_constant_override add_font_override add_icon_override
    add_stylebox_override add_user_signal rpc rpc_id rpc_unreliable rset rset_id get_signal_connection_list
    base64_to_variant get_environment set_window_title""".split())
# (whatever is inside these is hidden too: print("Found %s" % describe("the key")))
_HIDDEN_ALL = {"print", "prints", "printt", "printraw", "print_debug", "print_rich", "printerr", "push_error",
               "push_warning", "assert"}
_END_OF_OPERAND = {"+", ",", ")", "]", "}", ":", ";", "=", "+=", "==", "!=", "and", "or", "if", "else", "for", "in",
                   ""}
_OPEN, _CLOSE = {"(": ")", "[": "]", "{": "}"}, {")", "]", "}"}

TAG = r"\[img[^\]]*\][^\[]*\[/img\]|\[/?[A-Za-z_][^\[\]]*\]"  # (an image has the path of a file inside)
EDGES = r"(?s)^((?:\s|%s)*)(.*?)((?:\s|%s)*)$" % (TAG, TAG)
_EDGES = re.compile(EDGES, re.A)
_NUMBER = r"[-+]?\d+(?:[.,]\d+)*"
# what changes while playing: %s, %d, %.1f (String % values) and {name} (String.format)
_VARIABLE = r"%[-+ 0*.\d]*[scdoxXfv]|\{[\w .]{1,40}\}"
_PIECES = re.compile("(%s)|(%s)|(%%%%)" % (TAG, _VARIABLE))
_LETTERS = re.compile(r"[^\W\d_]{2}|[\u0e00-\u0e7f\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
_CODE = re.compile(r"://|[;{}]\s*\n|^\s*(?:shader_type|func |extends |var |SELECT )|^[\w./\\-]*[/\\][\w./\\-]*$"
                   r"|^\.?[\w-]+\.[a-z][a-z0-9]{1,4}$|^#?[0-9a-fA-F]{6,}$")


def shown(text, sure=False):
    """True if a string is probably a text for the player. sure: it is in a property made for the texts."""
    plain = _PIECES.sub(" ", text).strip()
    if not _LETTERS.search(plain) or len(text) > 5000 or _CODE.search(re.sub(TAG, " ", text).strip()):
        return False
    if sure or any(ord(c) > 0x2FF and c.isalpha() for c in plain):  # another alphabet: not a word of the code
        return True
    words = plain.split()
    if len(words) > 1 or plain != text.strip() and re.search(r"\s", text.strip()):  # (also "%s of %s")
        return "_" not in plain or len(words) > 3
    word = plain.rstrip("!?.,:;)\"'\u2026").lstrip("(\"'\u00a1\u00bf+-")
    if not word or re.search(r"[_\d@/\\=<>|]", word):
        return False
    if plain[-1] in "!?:\u2026":
        return True
    return word.isupper() or word[0].isupper() and word[1:].replace("'", "").replace("-", "").islower()


def _operand(tokens, i):
    """(template, next position) of what is added to a string from position i: a text (also with its % values) or "%s"
    for anything else."""
    text, first = "%s", True
    while i < len(tokens):
        kind, value = tokens[i]
        if kind == "line" or kind == "op" and value in _END_OF_OPERAND:
            break
        if first and kind == "text" and (i + 1 >= len(tokens) or tokens[i + 1][1] in _END_OF_OPERAND | {"%"}
                                         or tokens[i + 1][0] == "line"):
            text = value if tokens[i + 1:i + 2] == [("op", "%")] else value.replace("%", "%%")
        first = False
        if kind == "op" and value in _OPEN:
            i = _closing(tokens, i)
        i += 1
    return text, i


def _closing(tokens, i):
    """The position of the bracket that closes the one at i."""
    depth = 0
    while i < len(tokens):
        if tokens[i][0] == "op":
            depth += (tokens[i][1] in _OPEN) - (tokens[i][1] in _CLOSE)
            if depth <= 0:
                break
        i += 1
    return i


def _operand_before(tokens, i):
    """The start of the operand that ends at i (before a "+")."""
    depth = 0
    while i >= 0:
        kind, value = tokens[i]
        if kind == "op":
            depth += (value in _CLOSE) - (value in _OPEN)
            if depth < 0 or not depth and value not in _OPEN and value in _END_OF_OPERAND:
                return i + 1
        elif kind == "line" and not depth:
            return i + 1
        i -= 1
    return 0


def script_texts(tokens):
    """The texts of a script, as templates: with %s, %d or {name} where something changes while playing, and "%s" also
    for what is added to a text with "+"."""
    clean, depth = [], 0
    for t in tokens:  # the ends of line inside brackets do not count
        if t[0] == "op":
            depth = max(0, depth + (t[1] in _OPEN) - (t[1] in _CLOSE))
        if t[0] != "line" or not depth:
            clean.append(t)
    tokens, output, stack, done = clean, [], [], set()
    for i, (kind, value) in enumerate(tokens):
        before = tokens[i - 1] if i else ("line", "")
        after = tokens[i + 1] if i + 1 < len(tokens) else ("line", "")
        if kind == "op" and value in _OPEN:
            stack.append((value, before[1] if before[0] == "id" else "",
                          before[0] in ("id", "text", "name") or before[1] in (")", "]")))
        elif kind == "op" and value in _CLOSE:
            if stack:
                stack.pop()
        if kind != "text" or i in done or before == ("op", "$"):  # ($"Name of a node")
            continue
        calls = [name for sign, name, _ in stack if sign == "("]
        if calls and calls[-1] in _HIDDEN_CALL_WORDS or _HIDDEN_ALL & set(calls):
            continue
        if stack and stack[-1][0] == "[" and stack[-1][2] and after == ("op", "]"):  # data["name"]
            continue
        if ("op", "+") not in (before, after) and not (after == ("op", "%")):
            output.append(value)
            continue
        # a sum: the whole of it is what the player sees
        start = i
        while start and tokens[start - 1] == ("op", "+"):
            start = _operand_before(tokens, start - 2)
        parts, k = [], start
        while True:
            done.update(j for j in range(k, _operand(tokens, k)[1]) if tokens[j][0] == "text" and _first(tokens, k, j))
            text, k = _operand(tokens, k)
            parts.append(text)
            if tokens[k:k + 1] != [("op", "+")]:
                break
            k += 1
        output.append("".join(parts))
    return output


def _first(tokens, start, i):
    """True if the text at i is the operand itself, not something inside its brackets."""
    return i == start


# what puts a text on the screen: properties and functions of the engine's controls
_SHOWING = {"text", "tooltip_text", "placeholder_text", "dialog_text", "title", "bbcode_text", "hint_tooltip",
            "window_title"}
_SHOWING_CALLS = {"set_text", "add_text", "append_text", "parse_bbcode", "add_item", "add_icon_item", "add_check_item",
                  "add_radio_check_item", "add_submenu_item", "add_separator", "set_item_text", "add_tab",
                  "set_tab_title", "set_title", "set_tooltip_text", "set_placeholder", "tr", "atr", "set_bbcode",
                  "append_bbcode", "set_tooltip"}
_NOT_VARIABLES = {"if", "else", "and", "or", "not", "in", "is", "as", "true", "false", "null", "self", "await", "super"}


def _variables(tokens, i, end):
    """The variables whose value is, or goes into, the expression from i to 'end' or to the end of the line."""
    output, depth, condition = set(), 0, False
    while i < min(end, len(tokens)):
        kind, value = tokens[i]
        after = tokens[i + 1:i + 3]
        if kind == "line" and not depth:
            break
        if kind == "op":
            depth += (value in _OPEN) - (value in _CLOSE)
        if value in ("if", "else") and kind != "text":  # "a if condition else b"
            condition = value == "if"
        elif kind == "id" and not condition and value not in _NOT_VARIABLES \
                and after[:1] not in ([("op", "(")], [("op", ".")]) \
                and not (after[:1] == [("op", "[")] and after[1:] and after[1][0] in ("text", "name")):
            output.add(value)
        i += 1
    return output


def shown_names(tokens):
    """The variables of a script whose value ends up on the screen: "label.text = item_name", "menu.add_item(option)"
    where "for option in options"... The values that scenes and resources give them are texts for the player."""
    names, goes = set(), []
    for i, (kind, value) in enumerate(tokens):
        if kind not in ("id", "op"):
            continue
        if value == "for":
            k = next((k for k in range(i + 1, min(i + 8, len(tokens))) if tokens[k][1] == "in"), None)
            if k and tokens[i + 1][0] == "id":
                goes.append((tokens[i + 1][1], _variables(tokens, k + 1, len(tokens))))
        elif kind == "op" and value in ("=", ":=", "+=") and i:
            k = i - 1  # the variable: "a =", "a :=" (two signs in the compiled scripts), "a: String ="
            if tokens[k] == ("op", ":"):
                k -= 1
            elif k > 1 and tokens[k - 1] == ("op", ":"):
                k -= 2
            found = _variables(tokens, i + 1, len(tokens))
            if tokens[k][1] in _SHOWING and k and tokens[k - 1] == ("op", "."):
                names |= found
            if tokens[k][0] == "id":
                goes.append((tokens[k][1], found))
        elif kind == "id" and value in _SHOWING_CALLS and tokens[i + 1:i + 2] == [("op", "(")]:
            names |= _variables(tokens, i + 2, _closing(tokens, i + 1))
    for _ in range(5):
        before = len(names)
        for target, sources in goes:
            if target in names:
                names |= sources
        if len(names) == before:
            break
    return names - _SHOWING


# --- the texts of a game ---------------------------------------------------------------------------------------------

# properties that hold a text for the player (Label, Button, windows, menus, tabs...)
_TEXT_PROPERTY = re.compile(r"(?:^|/|_)(?:text|title|caption|description|dialogue|tooltip)$|^(?:prefix|suffix)$")
_HIDDEN_PROPERTY = re.compile(r"^metadata/|(?:^|/|_)(?:path|code|group|bus|animation|autoplay|script|signal|"
                              r"action|locale|language|id|key|method|uid|shortcut)s?$|^(?:libraries|tracks/|states/|"
                              r"nodes/|parameters/|theme_|resource_|shader|current_)|(?:node|scene|file|bus|class|"
                              r"action|signal|method|font|anim|animation|group|track|bone|param|state|layer)_?names?$")
_CODE_WORD = re.compile(r"^\S*(?:_\w|[a-z][A-Z]|[A-Za-z:]\d)\S*$")
_DATA_FILES = (".json", ".csv", ".txt", ".dtl", ".dch", ".dialogue", ".yarn", ".ink")
MAX_FILE = 20_000_000


def _strings(value):
    """The strings inside a value of a resource (lists and dictionaries too; not the names)."""
    if isinstance(value, Name):
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for v in value:
            if isinstance(v, tuple) and len(v) == 2:  # a pair of a dictionary: the key is for the code
                if not isinstance(v[0], str) or not _HIDDEN_PROPERTY.search(v[0]) or v[0] == "name":
                    yield from _strings(v[1])
            else:
                yield from _strings(v)


def _json_strings(value):
    if isinstance(value, dict):
        for k, v in value.items():
            if not _HIDDEN_PROPERTY.search(k) or k == "name":
                yield from _json_strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _json_strings(v)
    elif isinstance(value, str):
        yield value


# "property = value" in the scenes and resources in text form; a value can go on for several lines
_TEXT_RESOURCE = re.compile(r'''^([\w/]+) = ((?:"(?:\\.|[^"\\])*"|[^"\n]|\n(?![\w/]+ = |\[))*)''', re.M | re.S)


def _text_resource(text):
    """[(property, [strings])] of a scene or resource in text form (.tscn, .tres)."""
    output = []
    for m in _TEXT_RESOURCE.finditer(text.replace("\r\n", "\n")):
        tokens = [t for t in tokens_of_source(m.group(2)) if t[0] != "line"] + [("line", "")]
        strings, key = [], ""
        for i, (kind, value) in enumerate(tokens[:-1]):
            if kind in ("text", "name") and tokens[i + 1] == ("op", ":"):
                key = value
            elif kind == "text" and (key == "name" or not _HIDDEN_PROPERTY.search(key)):
                strings.append(value)
        output.append((m.group(1), strings))
    return output


def _property_texts(prop, strings, names):
    """The strings of a property that are texts for the player. names: see shown_names."""
    if _TEXT_PROPERTY.search(prop):
        return [t for t in strings if shown(t, True)]
    if prop in names:
        return [t for t in strings if shown(t, True) and not _CODE_WORD.match(t)]
    return [] if _HIDDEN_PROPERTY.search(prop) else [t for t in strings if shown(t)]


def _file_texts(name, data, names=frozenset(), code=None):
    """The texts of a file of the package that is not a script, as templates. names: see shown_names; code: the
    language of the game."""
    low = name.lower()
    output = []
    if low.endswith((".scn", ".res")):
        for _kind, properties in resources(data):
            for prop, value in properties:
                pairs = _scene_properties(value) if prop == "_bundled" else [(prop, value)]
                for p, v in pairs:
                    output += _property_texts(p, _strings(v), names)
    elif low.endswith((".tscn", ".tres")):
        for p, strings in _text_resource(data.decode("utf-8", "replace")):
            output += _property_texts(p, strings, names)
    elif low.endswith(".json"):
        value = json.loads(data.decode("utf-8-sig"))
        output = godot_dialogues.story(value) if adapter_ink.is_story(value) else _json_strings(value)
        output = [t for t in output if shown(t)]
    else:
        text = data.decode("utf-8-sig", "replace")
        found = godot_dialogues.cells(text, code) if low.endswith(".csv") else None
        if low.endswith(".dtl"):
            output = [t for t in godot_dialogues.timeline(text) if shown(t, True)]
        elif low.endswith(".dch"):
            output = godot_dialogues.character(text)
        elif found is not None:
            output = [t for t in found if shown(t)]
        else:
            output = [r for r in map(str.strip, text.splitlines()) if " " in r and shown(r)]
    # in the files that are not scripts "%" and "{...}" are what they look like, except the ones used by the scripts
    return output


def _of_other_languages(pck, code):
    """The data files (dialogue/fr.json) that are the translation of another one in the language 'code'
    (dialogue/en.json), and their languages."""
    versions = {}
    for name in pck.file:
        if name.lower().endswith(_DATA_FILES) and adapter_gamemaker.path_language(name):
            versions.setdefault(adapter_gamemaker.family(name), {})[name] = adapter_gamemaker.path_language(name)
    return {n: c for v in versions.values() if any(language.same_language(c, code) for c in v.values())
            for n, c in v.items() if not language.same_language(c, code)}


def translated_beside(pck, code, dest_lang):
    """True if the game has data files in this language next to the same ones in the language 'code', or a table with a
    column for it."""
    if any(language.same_language(c, dest_lang) for c in _of_other_languages(pck, code).values()):
        return True
    for name in pck.file:
        if name.lower().endswith(".csv") and not name.lower().startswith("addons/") and \
                pck.file[name].size <= MAX_FILE:
            try:
                text = pck.read_file(name).decode("utf-8-sig", "replace")
            except (GodotError, ValueError, struct.error):
                continue
            if any(language.same_language(c, dest_lang) for c in godot_dialogues.languages(text)):
                return True
    return False


def texts_of(pck, log=None, code=None, stories=False):
    """The texts of the game, as templates, each one once; those of the add-ons only if they are in scenes. Files that
    can't be read are left out (GodotError if none can: encrypted scripts). code: the language of the game, to leave
    out the files that are a translation of it. stories: only the files made for the texts (see godot_dialogues)."""
    if any(n.lower().endswith(".gde") for n in pck.file):  # (Godot 3; in Godot 4 the file itself says it)
        raise Encrypted("the game's scripts are encrypted")
    texts, names, problem, read = {}, set(), None, 0
    others = _of_other_languages(pck, code) if code else ()
    # the scripts first: they say which properties of the scenes hold a text
    for name in sorted(pck.file, key=lambda n: (not n.lower().endswith((".gd", ".gdc")), n)):
        low = name.lower()
        if not low.endswith((".gd", ".gdc", ".scn", ".res", ".tscn", ".tres") + _DATA_FILES) \
                or pck.file[name].size > MAX_FILE or low.startswith("addons/") or "license" in low or name in others \
                or "credits" in low and low.endswith(".txt") or stories and not godot_dialogues.is_story(name):
            continue
        try:
            data = pck.read_file(name)
            if low.endswith((".gd", ".gdc")):
                tokens = tokens_of_binary(data, pck.minor) if low.endswith(".gdc") else \
                    tokens_of_source(data.decode("utf-8", "replace"))
                texts[name] = [t for t in script_texts(tokens) if shown(t)]
                names |= shown_names(tokens)
            else:
                texts[name] = _file_texts(name, data, names, code)
            read += 1
        except (GodotError, ValueError, struct.error, IndexError, TypeError, RecursionError) as e:
            problem = problem or (e if isinstance(e, GodotError) else GodotError("%s: %s" % (name, e)))
    if problem and not read:
        raise problem
    if problem and log:
        log("  ! Some files of the game can't be read (%s): their texts stay in the original language" % problem)
    return list(dict.fromkeys(t for name in sorted(texts) for t in texts[name]))


def line_ids(pck):
    """{ID: text} of the lines of Dialogue Manager that have one (see godot_dialogues)."""
    output = {}
    for name in sorted(filter(godot_dialogues.has_lines, pck.file)):
        try:
            data = pck.read_file(name)
            if name.lower().endswith(".tres"):
                values = [_dictionaries(m.group(2)) for m in _TEXT_RESOURCE.finditer(
                    data.decode("utf-8", "replace").replace("\r\n", "\n"))]
            else:
                values = [v for _kind, properties in resources(data) for _name, v in properties]
            for v in values:
                output.update(godot_dialogues.line_ids(v))
        except (GodotError, ValueError, struct.error, IndexError, TypeError, RecursionError):
            continue  # (its texts can't be read either: see texts_of)
    return output


def _dictionaries(source):
    """[{key: text}] of the dictionaries written in a value in text form: only the texts."""
    output, stack, key = [], [], None
    for kind, value in tokens_of_source(source):
        if kind == "op" and value == "{":
            stack.append({})
            key = None
        elif kind == "op" and value == "}" and stack:
            output.append(stack.pop())
        elif kind == "op" and value == ",":
            key = None
        elif kind in ("text", "name") and stack:
            if key is None:
                key = value
            else:
                stack[-1].setdefault(key, value)
                key = None
    return output


class Template:
    """A text of the game: 'source' is what is translated, with {0}, {1}... in place of the codes and of what changes
    while playing; 'pieces' [(kind, text)] with kind "fixed", "tag", "number" or "any"."""

    def __init__(self, text, seen=False):
        body = self.written = _EDGES.match(text).group(2)
        self.pieces = []
        if seen:  # a text seen while playing: its numbers may change
            parts = [("number" if i % 2 else "fixed", x) for i, x in enumerate(re.split("(%s)" % _NUMBER, body))]
            parts = [x for kind, t in parts for x in (_split(t, tags_only=True) if kind == "fixed" else [(kind, t)])]
        else:
            parts = _split(body)
        for kind, t in parts:
            if kind == "fixed" and self.pieces and self.pieces[-1][0] == "fixed":
                self.pieces[-1] = (kind, self.pieces[-1][1] + t)
            elif t:
                self.pieces.append((kind, t))
        self.source = "".join(t if kind == "fixed" else "{%d}" % i for kind, t, i in self._numbered())
        self.fixed = [t for kind, t in self.pieces if kind == "fixed"]

    def _numbered(self):
        n = 0
        for kind, t in self.pieces:
            yield kind, t, n
            n += kind != "fixed"

    @property
    def variable(self):
        return any(kind in ("number", "any") for kind, _ in self.pieces)

    @property
    def text(self):
        """The text as the game shows it (only without variable parts)."""
        return "".join(t for _, t in self.pieces)

    def filled(self, translated):
        """The translation with the codes back in place; the variable parts are {0}, {1}... in the order in which the
        expression finds them. None if one is missing or repeated."""
        codes = [(kind, t) for kind, t in self.pieces if kind != "fixed"]
        numbers, k = [], 0
        for kind, t in codes:
            numbers.append(t if kind == "tag" else "{%d}" % k)
            k += kind != "tag"
        found = re.findall(r"\{(\d+)\}", translated)
        if sorted(found) != sorted(str(i) for i in range(len(codes))):
            return None
        return re.sub(r"\{(\d+)\}", lambda m: numbers[int(m.group(1))], translated)

    def whole(self, translated):
        """The translation with everything back in place, also the variable parts as the game writes them ("%s",
        "{{name}}"). None if one is missing or repeated, or if the values, that go to the %s in order, would be
        exchanged."""
        codes = [t for kind, t in self.pieces if kind != "fixed"]
        parts = re.split(r"\{(\d+)\}", translated)
        found = [int(n) for n in parts[1::2]]
        in_order = [n for n in found if n < len(codes) and codes[n].startswith("%")]
        if sorted(found) != list(range(len(codes))) or in_order != sorted(in_order):
            return None
        if in_order:  # ("%d%%": a percent sign of the text)
            parts[::2] = [t.replace("%", "%%") for t in parts[::2]]
        parts[1::2] = [codes[n] for n in found]
        return "".join(parts)

    def expression(self):
        """The regular expression that recognizes the text while playing."""
        parts = {"number": "([-+]?\\d[\\d.,\u00a0 ]*|)", "any": "(.*?)"}
        return "(?s)^" + "".join(parts[kind] if kind in parts else _escaped(t) for kind, t in self.pieces) + "$"

    def weak(self):
        """Few fixed letters ("{0} of {1}"): it holds only if the variable parts are texts of the game or numbers."""
        return sum(c.isalpha() for t in self.fixed for c in t) < 5


def _escaped(text):
    return re.sub(r"([\\^$.|?*+()\[\]{}\-/])", r"\\\1", text)


def _split(text, tags_only=False):
    output, o = [], 0
    for m in _PIECES.finditer(text):
        if tags_only and not m.group(1):
            continue
        output.append(("fixed", text[o:m.start()]))
        if m.group(1):
            output.append(("tag", m.group()))
        elif m.group(2):
            output.append(("number" if m.group()[-1] in "dfoxX" else "any", m.group()))
        else:
            output.append(("fixed", "%"))
        o = m.end()
    return output + [("fixed", text[o:])]


def templates(texts, seen=()):
    """{source: Template} of the texts that have something to translate."""
    output = {}
    for text, from_game in [(t, False) for t in texts] + [(t, True) for t in seen]:
        t = Template(text, seen=from_game)
        if _LETTERS.search("".join(t.fixed)):
            output.setdefault(t.source, t)
    # "Lv. 3 / 10", written in a scene to try it, is already the "Lv. %d / %d" of a script
    rules = [re.compile(t.expression()) for t in output.values() if t.variable]
    return {s: t for s, t in output.items() if t.variable or not re.search(r"\d", s) or not any(
        m and not any(map(_LETTERS.search, m.groups())) for m in (r.search(t.text) for r in rules))}


def beside_tables(pck, names, tables, code=None):
    """(texts of a game that its tables with these names do not have (see templates), True if they are only those of
    its files of dialogues and data, number of sentences that stay out). Tables with a few of the texts are often those
    of a menu made by others: also the scenes and scripts are translated. Those of the whole game have them all: then
    the scenes have their keys, and texts written only to try them; but a story in files of its own is not that.
    tables: those of every language {language: names}; code: the language of the game."""
    from .rpgmaker_plugins import is_sentence

    def sentences(found):
        return sum(is_sentence(" ".join(t.fixed)) for t in found.values())
    in_tables = len(texts_of_tables(pck, names))
    found = outside_tables(templates(texts_of(pck, code=code)), pck, tables)
    many = sentences(found)
    if in_tables < WHOLE_GAME and (len(found) >= max(BESIDE, in_tables) or many >= max(BESIDE, in_tables // 2)):
        return found, False, 0
    stories = outside_tables(templates(texts_of(pck, code=code, stories=True)), pck, tables) if many >= BESIDE else {}
    if sentences(stories) >= BESIDE:
        return stories, True, many - sentences(stories)
    return {}, False, many


def texts_of_tables(pck, names):
    """The texts of the tables with these names; none if they are empty."""
    try:
        return adapter_godot.texts_of(pck, names)
    except adapter_godot.NoTexts:
        return []


def outside_tables(found, pck, tables, texts=()):
    """Without the templates that the tables {language: names} have, as a text (in any language: the scenes of a
    Japanese game can have the Japanese ones) or as a key; texts: other ones to leave out."""
    known = {_EDGES.match(t).group(2) for t in texts}
    for names in tables.values():
        try:
            known.update(_EDGES.match(t).group(2) for t in texts_of_tables(pck, names))
            known |= adapter_godot.keys_among(pck, names, [t.text for t in found.values()])
        except GodotError:  # (whoever translates that table says it)
            continue
    return {s: t for s, t in found.items() if t.text not in known}


def dictionary(found, translations, tables=(), ids=None):
    """(what the script needs {"exact": {text: translation}, "templates": [[expression, translation, fixed part,
    weak]]}, sources whose translation lost a code). tables: the texts of the game's tables, if it has those too; ids:
    see line_ids."""
    exact, rules, lost = {}, [], []
    for source, t in found.items():
        translated = translations.get(source)
        if not isinstance(translated, str) or not translated.strip():
            continue
        # (one that is the same in the two languages is there too: it is known, not to be noted as new, and what is
        # put into it while playing can have a translation: "{0}\nLv. {1}")
        new = t.filled(translated)
        if new is None:
            lost.append(source)
        elif t.variable:
            rules.append([t.expression(), new, max(t.fixed, key=len), t.weak()])
            # a script or a plugin that asks for it as it is written, and then puts in the values: tr("%d coins") % n
            whole = t.whole(translated)
            exact.setdefault(t.written, whole or t.written)  # (values exchanged: when a label shows it)
            done = Template(re.sub(r"\{\{.*?\}\}", "{x}", whole or ""))
            if done.variable and _LETTERS.search("".join(done.fixed)) and done.expression() != t.expression():
                # with its values it is already done
                rules.append([done.expression(), done.filled(done.source), max(done.fixed, key=len), done.weak()])
        else:
            exact[t.text] = new
    for name, text in (ids or {}).items():  # without a translation the text, or the player would read the ID
        before, body, after = _EDGES.match(text).group(1, 2, 3)
        t = Template(text)
        new = translations.get(t.source)
        new = t.whole(new) if isinstance(new, str) and new.strip() else None
        exact.setdefault(name, before + (new or body) + after)
    translated = {t: translations[t] for t in tables if isinstance(translations.get(t), str) and
                  translations[t].strip()}
    exact.update(translated)
    for new in translated.values():  # what a script takes from a table comes back when a label shows it: already done
        t = Template(new)
        exact.setdefault(new, new)
        if not _LETTERS.search("".join(t.fixed)):  # ("%d": it would recognize every text)
            continue
        if t.variable:
            rules.append([t.expression(), t.filled(t.source), max(t.fixed, key=len), t.weak()])
        else:
            exact.setdefault(t.text, t.text)
    rules.sort(key=lambda r: (r[3], -len(r[2])))  # the most certain first
    return {"edges": EDGES, "tags": TAG, "numbers": _NUMBER, "exact": exact, "templates": rules}, lost


def read_seen(folder):
    """The texts that the game showed and PatchSmith did not know, with 0 in place of their numbers."""
    try:
        with open(os.path.join(folder, SEEN), encoding="utf-8") as f:
            texts = json.load(f)
    except (OSError, ValueError, RecursionError):
        return []
    if not isinstance(texts, list):
        return []
    # (half of an emoji, in a text cut by the game, can't be written in any file)
    return [t for t in dict.fromkeys(t for t in texts[:MAX_SEEN] if isinstance(t, str))
            if not re.search("[\ud800-\udfff]", t) and shown(t, sure=True)]


def new_seen(folder, entry):
    """The texts seen while playing (read_seen) that are not in the profile yet (entry: profile["godot"])."""
    already = set(entry.get("seen") or [])
    return [t for t in read_seen(folder) if t not in already]


# --- the script next to the executable -------------------------------------------------------------------------------

SCRIPT_GD = '''extends Node
## Patchsmith: translation of this game (added by Patchsmith: "Restore originals" in Patchsmith removes it).
## The game has no translation tables: this script answers when the engine looks for the translation of a text that it
## is about to show. "exact": the texts as the game writes them; "templates": those composed while playing. The texts
## it does not know stay as they are and go into patchsmith-visti.json, for the next time. If the game also has a
## small table ("table_language"), it gives the text of its keys. Only uses what every Godot from 4.0 on has.

class Bridge extends Translation:
	var main: Node
	var originals: Array = []

	func _get_message(src_message: StringName, context: StringName) -> StringName:
		for i in originals.size():
			var original: Translation = originals[i]
			var source := String(original.get_message(src_message, context))
			if not source.is_empty():
				return StringName(main.translated(source))
		return StringName(main.translated(String(src_message)))

	func _get_plural_message(one: StringName, more: StringName, n: int, context: StringName) -> StringName:
		for i in originals.size():
			var original: Translation = originals[i]
			var source := String(original.get_plural_message(one, more, n, context))
			if not source.is_empty():
				return StringName(main.translated(source))
		return StringName(main.translated(String(one if n == 1 else more)))

const SEEN := "@SEEN@"
const MAX_SEEN := @MAX_SEEN@
const MAX_CACHE := 4000

var _exact := {}
var _upper := {}
var _templates: Array = []
var _cache := {}
var _seen := {}
var _changed := false
var _wait := 0.0
var _wait_labels := 0.0
var _edges := RegEx.new()
var _tags := RegEx.new()
var _new_lines := RegEx.new()
var _bridges: Array = []
var _originals: Array = []
var _shapes := {}
var _sorted: Array = []
var _labels := {}
var _typed := {}
var _growing := {}
var _given := {}
var _numbers := RegEx.new()
var _letters := RegEx.new()
var _lock := Mutex.new()

func _enter_tree() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	var f := FileAccess.open("res://patchsmith-traduzione.json", FileAccess.READ)
	if f == null:
		return
	var data = JSON.parse_string(f.get_as_text())
	if typeof(data) != TYPE_DICTIONARY:
		return
	_edges.compile(data.get("edges", ""))
	_tags.compile(data.get("tags", ""))
	_new_lines.compile("\\\\n")
	_numbers.compile(data.get("numbers", ""))
	# (two letters in a row; one is enough in Thai, Japanese, Chinese and Korean)
	_letters.compile("\\\\p{L}{2}|" +
		"[\\\\x{e00}-\\\\x{e7f}\\\\x{3040}-\\\\x{30ff}\\\\x{3400}-\\\\x{9fff}\\\\x{ac00}-\\\\x{d7af}]")
	_exact = data.get("exact", {})
	var title := String(ProjectSettings.get_setting("application/config/name", ""))
	if not _exact.has(title):  # (the title of the window stays as it is)
		_exact[title] = title
	for t in _exact:
		_upper[String(t).to_upper()] = _exact[t]
	_sorted = _exact.keys()
	_sorted.sort()
	for t in data.get("templates", []):
		var expression := RegEx.new()
		if expression.compile(t[0]) == OK:
			_templates.append([expression, t[1], t[2], t[3]])
	for t in _read_seen():
		if _look(String(t), 0)[1].size():
			_seen[t] = true
	var locales: Array = [TranslationServer.get_locale()]
	for l in data.get("languages", []):
		if not locales.has(l):
			locales.append(l)
	var originals: Array = []
	if data.has("table_language"):
		originals = _take_tables(data["table_language"])
	for l in locales:
		if data.has("table_language"):
			_take_tables(l)
		var bridge := Bridge.new()
		bridge.main = self
		bridge.originals = originals
		bridge.locale = l
		TranslationServer.add_translation(bridge)
		_bridges.append(bridge)
	get_tree().node_added.connect(_node_added)
	get_tree().node_removed.connect(_node_removed)

## The tables of the game for this language, that no longer answer: the bridges do it in their place.
func _take_tables(language: String) -> Array:
	var taken: Array = []
	var original := TranslationServer.get_translation_object(language)
	while original != null and not (original is Bridge) and not taken.has(original):
		if not taken.is_empty() and original.locale != taken[0].locale:
			break
		taken.append(original)
		TranslationServer.remove_translation(original)
		original = TranslationServer.get_translation_object(language)
	_originals.append_array(taken)
	return taken

func _ready() -> void:
	# (the texts prepared before this script starts)
	get_tree().root.propagate_notification.call_deferred(NOTIFICATION_TRANSLATION_CHANGED)

func _process(delta: float) -> void:
	_wait += delta
	_wait_labels += delta
	if _wait > 10.0:
		_wait = 0.0
		_save_seen()
	if _wait_labels > 0.15:
		_wait_labels = 0.0
		for id in _labels:
			_whole_text(id, _labels[id])

func _node_added(node: Node) -> void:
	if node is Label or node is RichTextLabel:
		_labels[node.get_instance_id()] = node

func _node_removed(node: Node) -> void:
	_labels.erase(node.get_instance_id())
	_typed.erase(node.get_instance_id())

## Many games write a dialogue one letter at a time, up to the length of their own text: a longer translation would
## stay cut. When the writing has stopped there, the rest appears too. Only once for each text: a game that compares
## the two numbers to go on can put its own back.
func _whole_text(id: int, label: Node) -> void:
	var letters: int = label.visible_characters
	if letters <= 0:
		_typed.erase(id)
		return
	var text: String = label.text
	var state = _typed.get(id)
	if state == null or state[0] != text:
		_typed[id] = [text, letters, false]
		return
	if state[1] == letters and not state[2]:
		var total: int = label.get_total_character_count()
		if letters < total and (letters == text.length() or letters == _tags.sub(text, "", true).length()):
			label.visible_characters = total
			state[2] = true
	state[1] = letters

func _exit_tree() -> void:
	for bridge in _bridges:
		TranslationServer.remove_translation(bridge)
	for original in _originals:
		TranslationServer.add_translation(original)
	_bridges.clear()
	_originals.clear()
	_save_seen()

func translated(text: String) -> String:
	_lock.lock()
	var output = _cache.get(text)
	if output == null:
		var r := _look(text, 0)
		output = r[0]
		# a text that grows one letter at a time: the beginning of its translation, and only the whole one is noted
		var steps := 1 + maxi(_growing.get(text.left(-1), 0), _growing.get(text.left(-2), 0))
		if steps == 3:
			for i in range(1, text.length()):
				_seen.erase(text.left(i))
		elif steps > 3:
			_seen.erase(text.left(-1))
			_seen.erase(text.left(-2))
		if not r[1].is_empty():
			if _growing.size() >= MAX_CACHE:
				_growing.clear()
			_growing[text] = steps
			if steps >= 3:
				output = _beginning(text)
		for unknown in r[1]:
			var shape := _numbers.sub(unknown, "0", true)
			if _seen.size() < MAX_SEEN and shape.length() < 2000:
				_seen[shape] = true
				_changed = true
		if _cache.size() >= MAX_CACHE:
			_cache.clear()
		_cache[text] = output
		if output != text:
			if _given.size() >= 4 * MAX_CACHE:
				_given.clear()
			_given[output] = true
	_lock.unlock()
	return output

## The beginning of the translation of the text that starts like this one.
func _beginning(text: String) -> String:
	var i := _sorted.bsearch(text)
	if i >= _sorted.size() or not String(_sorted[i]).begins_with(text):
		return text
	var whole := String(_exact[_sorted[i]])
	return whole.left(ceili(float(whole.length()) * text.length() / String(_sorted[i]).length()))

## [the text to show, the texts in it that are not known]
func _look(text: String, depth: int) -> Array:
	if _letters.search(text) == null:
		return [text, []]
	if _exact.has(text):
		return [_exact[text], []]
	if _given.has(text):  # (a translation that a script took with tr() and now shows: it is done)
		return [text, []]
	var m := _edges.search(text)
	if m == null:
		return [text, [text]]
	var before := m.get_string(1)
	var body := m.get_string(2)
	var after := m.get_string(3)
	if body.is_empty():
		return [text, []]
	if _exact.has(body):
		return [before + String(_exact[body]) + after, []]
	if _given.has(body):
		return [text, []]
	if depth < 6:
		var shape := _numbers.sub(body, "0", true)
		for t in ([_shapes[shape]] if _shapes.has(shape) else []) + _templates:  # (first the one of the last time)
			if body.contains(t[2]):
				var r := _filled(t, body, depth)
				if not r.is_empty():
					if _shapes.size() < MAX_CACHE:
						_shapes[shape] = t
					return [before + String(r[0]) + after, r[1]]
	if _upper.has(body):
		return [before + String(_upper[body]).to_upper() + after, []]
	if depth < 6:
		for parts in [_around(_new_lines, body), _around(_tags, body), _around(_numbers, body)]:
			if parts.size() < 2:
				continue
			var output := ""
			var unknown: Array = []
			var some := false
			for part in parts:
				var r := _look(part, depth + 1)
				output += String(r[0])
				unknown.append_array(r[1])
				some = some or r[0] != part
			# (lines are texts of their own; the pieces of a sentence are translated all or none)
			if unknown.is_empty() or (some and body.contains("\\n")):
				return [before + output + after, unknown]
	return [text, [body]]

func _filled(t: Array, body: String, depth: int) -> Array:
	var m: RegExMatch = t[0].search(body)
	if m == null:
		return []
	var values: Array = []
	var unknown: Array = []
	for i in range(1, m.get_group_count() + 1):
		var r := _look(m.get_string(i), depth + 1)
		if t[3] and not r[1].is_empty():
			return []
		values.append(r[0])
		if m.get_string(i).strip_edges().contains(" "):  # (one word alone is often a name written by the player)
			unknown.append_array(r[1])
	return [String(t[1]).format(values), unknown]

## the text cut into what the expression finds and what is around it
func _around(expression: RegEx, text: String) -> Array:
	var output: Array = []
	var start := 0
	for m in expression.search_all(text):
		if m.get_start() > start:
			output.append(text.substr(start, m.get_start() - start))
		output.append(m.get_string())
		start = m.get_end()
	if start < text.length():
		output.append(text.substr(start))
	return output

func _folder() -> String:
	return OS.get_executable_path().get_base_dir()

func _read_seen() -> Array:
	var f := FileAccess.open(_folder().path_join(SEEN), FileAccess.READ)
	if f == null:
		return []
	var texts = JSON.parse_string(f.get_as_text())
	return texts if typeof(texts) == TYPE_ARRAY else []

func _save_seen() -> void:
	if not _changed:
		return
	var f := FileAccess.open(_folder().path_join(SEEN), FileAccess.WRITE)
	if f != null:
		_lock.lock()
		f.store_string(JSON.stringify(_seen.keys(), "\\t"))
		_changed = false
		_lock.unlock()
'''.replace("@SEEN@", SEEN).replace("@MAX_SEEN@", str(MAX_SEEN))
