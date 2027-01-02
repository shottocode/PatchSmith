"""The code inside GameMaker's data.win: which of its texts the player reads (standard library only).

In the games compiled for GameMaker's virtual machine (VM) the texts written in the code are in the STRG chunk with all
the other strings: names of variables, functions and assets, keys of the saves, file names... Changing one of those
breaks the game, so PatchSmith follows every text through the code (CODE chunk) and only translates those that end up
on the screen.

A translated text is written after the end of the last chunk, and only its place in the STRG list is changed to point
there: nothing else moves, and whoever points straight to the old string still finds it (see write).

How the code is written (versions 15, 16 and 17 of the bytecode: GameMaker Studio 1.4 and all of GameMaker 2):
- an instruction is 4 bytes, little endian: 16 bits of value, a byte with two types (4 bits each), the operation; some
  are followed by 4 or 8 more bytes (a number, the number of a string, a variable, a function);
- a text of the code is "push" with type string: the number after it is the position of the text in the STRG list. The
  names in the other chunks point straight to the string instead;
- each variable (VARI) and function (FUNC) has the address of the first instruction that uses it; there, the bytes after
  the instruction say how far the next one is, and in the last one they hold the position of the name in STRG;
- the values pass through a stack, where each type takes its own number of bytes.

Everything read here is checked while reading: the instructions must fill each piece of code exactly and each chain must
end with the name of its variable or function. If something does not match, the game was made by a GameMaker that this
reader does not know, and its texts are not touched.
"""
import collections
import re
import struct

from . import language
from .gamemaker import GameMakerError, pieces, read_string, yyc_compiled

VERSIONS = (15, 16, 17)

CONV, ADD, CMP, POP, PUSH_SHORT, DUP, CALL_VALUE, RET, EXIT, POPZ, JUMP, JUMP_TRUE, JUMP_FALSE, WITH, WITH_END, CALL, \
    BREAK = 0x07, 0x0C, 0x15, 0x45, 0x84, 0x86, 0x99, 0x9C, 0x9D, 0x9E, 0xB6, 0xB7, 0xB8, 0xBA, 0xBB, 0xD9, 0xFF
PUSHES = (0xC0, 0xC1, 0xC2, 0xC3)
NEG, NOT = 0x11, 0x12
_OPERATIONS = set(range(0x07, 0x16)) | {POP, PUSH_SHORT, DUP, CALL_VALUE, RET, EXIT, POPZ, JUMP, JUMP_TRUE, JUMP_FALSE,
                                       WITH, WITH_END, CALL, BREAK} | set(PUSHES)
DOUBLE, FLOAT, INT, LONG, BOOL, VARIABLE, STRING, SHORT = 0, 1, 2, 3, 4, 5, 6, 15
_BYTES = {DOUBLE: 8, FLOAT: 4, INT: 4, LONG: 8, BOOL: 4, VARIABLE: 16, STRING: 4, SHORT: 4}  # on the stack
_LOCAL, _ARGUMENT, _STACKED = -7, -15, -9  # instances: a local variable, the arguments, "the one on the stack"
_NEXT = 0x07FFFFFF  # distance to the next use of the same variable or function


class UnknownCode(GameMakerError):
    """The code is not as this reader expects: better not to touch anything."""


Entry = collections.namedtuple("Entry", "name start length offset")  # a piece of code: an event, a script, a function


def _size(word):
    """Bytes of an instruction, with what follows it."""
    op, kind = word >> 24, (word >> 16) & 15
    if op in PUSHES:
        return {DOUBLE: 12, LONG: 12, SHORT: 4}.get(kind, 8)
    if op == POP:
        return 4 if kind == SHORT else 8
    if op == CALL:
        return 8
    if op == BREAK:
        return 8 if kind == INT else 4
    return 4


class Code:
    """The code of a data.win, read and checked. UnknownCode if something is not as expected."""

    def __init__(self, data):
        self.data = data
        self.table = pieces(data)
        for name in ("GEN8", "CODE", "VARI", "FUNC", "STRG"):
            if name not in self.table:
                raise UnknownCode("the %s chunk is missing" % name)
        self.version = data[self.table["GEN8"][0] + 1]
        if self.version not in VERSIONS:
            raise UnknownCode("version %d of GameMaker's code" % self.version)
        try:
            # in GameMaker Studio 1 a "#" in a text is a new line
            self.studio1 = self._u32(self.table["GEN8"][0] + 44) < 2
            self._read_strings()
            self._read_entries()
            self._read_instructions()
            self.names = {}  # address of the instruction: name of its variable or function
            self._read_variables()
            self._read_functions()
            self._read_scripts()
        except (struct.error, IndexError):
            raise UnknownCode("the code is not where it should be") from None

    def _u32(self, p):
        return struct.unpack_from("<I", self.data, p)[0]

    def _list(self, name):
        """The pointers of a list chunk."""
        start, size = self.table[name]
        count = self._u32(start)
        if 4 + 4 * count > size:
            raise UnknownCode("the %s chunk has a wrong length" % name)
        return struct.unpack_from("<%dI" % count, self.data, start + 4)

    def _read_strings(self):
        self.string_pointers = self._list("STRG")
        self.strings = [read_string(self.data, p + 4) for p in self.string_pointers]

    def _read_entries(self):
        start, size = self.table["CODE"]
        self.entries = []
        for p in self._list("CODE"):
            name, length, _, _, shift, offset = struct.unpack_from("<IIHHiI", self.data, p)
            where = p + 12 + shift
            if not (start <= where and where + length <= start + size) or length % 4 or offset > length:
                raise UnknownCode("a piece of code is outside its chunk")
            self.entries.append(Entry(read_string(self.data, name), where, length, offset))

    def _read_instructions(self):
        self.blocks = {}  # start: (length, [address of each instruction])
        self.word = {}  # address: instruction
        for e in self.entries:
            if e.start in self.blocks:
                continue
            words = struct.unpack_from("<%dI" % (e.length // 4), self.data, e.start)
            addresses, i = [], 0
            while i < len(words):
                w = words[i]
                if w >> 24 not in _OPERATIONS:
                    raise UnknownCode("operation %d of the code" % (w >> 24))
                addresses.append(e.start + 4 * i)
                self.word[e.start + 4 * i] = w
                i += _size(w) // 4
            if i != len(words):
                raise UnknownCode("the instructions do not fill the code of %s" % e.name)
            self.blocks[e.start] = (e.length, addresses)
        for e in self.entries:
            if e.length and e.offset < e.length and e.start + e.offset not in self.word:
                raise UnknownCode("a function starts in the middle of an instruction")

    def _follow(self, name, uses, address):
        """Gives the name to all the instructions of a chain; True if at the end there is the name itself."""
        last = None
        for _ in range(uses):
            if address not in self.word or _size(self.word[address]) != 8 or address in self.names:
                return False
            self.names[address] = name
            last = self._u32(address + 4)
            address += last & _NEXT
        # (the highest bits say what kind of variable or function it is)
        return last is None or (last & 0xFFFFFF) < len(self.strings) and self.strings[last & 0xFFFFFF] in (
            name, "gml_Script_" + name, "gml_GlobalScript_" + name)

    def _read_variables(self):
        start, size = self.table["VARI"]
        for p in range(start + 12, start + size - 19, 20):
            name, _, _, uses, first = struct.unpack_from("<IiiiI", self.data, p)
            if uses > 0 and not self._follow(read_string(self.data, name), uses, first):
                raise UnknownCode("the uses of the variable %s do not match" % read_string(self.data, name))

    def _read_functions(self):
        start, size = self.table["FUNC"]
        count = self._u32(start)
        if 4 + 12 * count > size:
            raise UnknownCode("the FUNC chunk has a wrong length")
        self.functions = []
        shift = None  # from GameMaker 2.3 the address is the one after the instruction
        for k in range(count):
            name, uses, first = struct.unpack_from("<III", self.data, start + 4 + 12 * k)
            name = read_string(self.data, name)
            self.functions.append(name)
            if not uses or uses == 0xFFFFFFFF:
                continue
            if shift is None:
                shift = 0 if first in self.word else 4
            if not self._follow(name, uses, first - shift):
                raise UnknownCode("the uses of the function %s do not match" % name)

    def _read_scripts(self):
        """The pieces of code of the scripts by their number: up to GameMaker 2.2 the code calls them like that too."""
        self.scripts = []
        if "SCPT" not in self.table:
            return
        for p in self._list("SCPT"):
            name, code = struct.unpack_from("<II", self.data, p)
            self.scripts.append(self.entries[code & 0x7FFFFFFF].name if code & 0x7FFFFFFF < len(self.entries) else
                                read_string(self.data, name))

    def used_as_names(self):
        """The texts that are also names of variables, functions, assets..."""
        return names_in(self.data, [self._u32(p) for p in self._list("CODE")])


def names_in(data, others=()):
    """The strings of a data.win that its other chunks point to: names of variables, functions, assets... others: more
    pointers to names."""
    table, strings = pieces(data), _addresses(data)
    found = strings.intersection(others)
    for name in table:
        if name not in _WITHOUT_NAMES:
            found |= _pointed(data, strings, table[name])
    return {read_string(data, p) for p in found}


_WITHOUT_NAMES = ("STRG", "TXTR", "AUDO", "CODE")
_ROOMS = ("ROOM", "SEQN")


def _addresses(data):
    """Where the strings of a data.win are, as the other chunks point to them."""
    start = pieces(data)["STRG"][0]
    return {p + 4 for p in struct.unpack_from("<%dI" % struct.unpack_from("<I", data, start)[0], data, start + 4)}


def _pointed(data, strings, piece):
    """Those of the strings that a chunk (its start and its size) points to."""
    start, size = piece
    return strings.intersection(struct.unpack_from("<%dI" % (size // 4), data, (start + 3) // 4 * 4))


def placed_in_rooms(data):
    """The sentences that only the rooms and the sequences of a data.win point to: from GameMaker 2024 a text can be
    placed there without any code. They are only counted: the names of layers and objects, which point to their strings
    in the same way, are not sentences."""
    table, strings = pieces(data), _addresses(data)
    found = {p for name in _ROOMS if name in table for p in _pointed(data, strings, table[name])
             if sentence(read_string(data, p))}
    for name in table if found else ():
        if name not in _WITHOUT_NAMES + _ROOMS:
            found -= _pointed(data, strings, table[name])
    return {read_string(data, p) for p in found}


# --- what the functions of GameMaker do with the texts they receive ---------------------------------------------------

# (function: the argument that is drawn or shown). string_width and the like measure what is about to be drawn.
# (scribble: the library that many games use to draw their texts; it is not followed inside)
_SHOWN = [(re.compile(r"(scribble|string_(width|height)_scribble(_ext)?)$"), 0),
          (re.compile(r"draw_text(_\w+)?$"), 2), (re.compile(r"string_(width|height)(_ext)?$"), 0),
          (re.compile(r"(show_message|show_question|get_string|get_integer|get_login)(_async)?$"), 0),
          (re.compile(r"layer_text_text$"), 1), (re.compile(r"layer_text_create$"), 4)]
# the result is made of the arguments given here (None: all of them). True: changed or cut
_CHANGED = {
    "string_upper": (0,), "string_lower": (0,), "string_copy": (0,), "string_char_at": (0,), "string_delete": (0,),
    "string_insert": (0, 1), "string_replace": (0, 2), "string_replace_all": (0, 2), "string_repeat": (0,),
    "string_trim": (0,), "string_trim_start": (0,), "string_trim_end": (0,), "string_concat": None,
    "string_concat_ext": (0,), "string_join": None, "string_join_ext": (0, 1), "string_split": (0,),
    "string_split_ext": (0,), "string_ext": (0, 1), "string_format": (0,), "string_letters": (0,),
    "string_digits": (0,), "string_lettersdigits": (0,), "@@string@@": None}
_SAME = {
    "string": None, "string_hash_to_newline": (0,), "choose": None, "@@NewGMLArray@@": None, "array_create": (1,),
    "array_get": (0,), "array_concat": None, "array_first": (0,), "array_last": (0,), "array_pop": (0,),
    "array_shift": (0,), "array_shuffle": (0,), "array_reverse": (0,), "array_unique": (0,), "method": (1,),
    "ds_list_find_value": (0,), "ds_map_find_value": (0,), "ds_grid_get": (0,), "ds_queue_dequeue": (0,),
    "ds_queue_head": (0,), "ds_queue_tail": (0,), "ds_stack_pop": (0,), "ds_stack_top": (0,),
    "ds_priority_find_min": (0,), "ds_priority_find_max": (0,), "ds_priority_delete_min": (0,),
    "ds_priority_delete_max": (0,), "ds_map_find_first": (0,), "ds_map_find_next": (0,), "is_undefined": (),
    "@@try_hook@@": (), "variable_clone": (0,), "script_get_name": (), "@@array_get@@": (0,)}
# the values from this argument on go into the list, array or map of the first one
_PUT = {"array_push": 1, "array_insert": 2, "array_set": 2, "array_set_post": 2, "array_set_pre": 2, "array_copy": 2,
        "ds_list_add": 1, "ds_list_insert": 2, "ds_list_set": 2, "ds_list_replace": 2, "ds_queue_enqueue": 1,
        "ds_stack_push": 1, "ds_priority_add": 1, "ds_grid_set": 3, "ds_grid_add": 3, "ds_map_add": 2, "ds_map_set": 2,
        "ds_map_replace": 2, "ds_map_set_post": 2, "ds_map_set_pre": 2, "ds_grid_clear": 1, "ds_grid_set_region": 5,
        "ds_list_copy": 1, "ds_map_copy": 1, "ds_grid_copy": 1, "ds_queue_copy": 1, "ds_stack_copy": 1,
        "ds_priority_copy": 1}
# they call the function of the second argument with the elements of the first one
_FOR_EACH = {"array_foreach", "array_map", "array_filter", "array_any", "array_all", "array_find_index"}
_FIELDS = re.compile(r"(variable_(struct|instance)_|struct_)(get|set|exists|remove)\w*$")
_GLOBAL_FIELDS = re.compile(r"variable_global_(get|set|exists)$")
# they look for the first text inside the second one
_SEARCH = {"string_pos", "string_last_pos", "string_count", "string_pos_ext", "string_last_pos_ext"}
# nothing happens to the texts given to these: numbers, checks, messages for the developer
_HARMLESS = re.compile(
    r"(show_debug_\w+|show_error|string_length|string_byte_length|string_byte_at|string_ord_at|"
    r"is_\w+|typeof|instanceof|array_(length|height|delete|resize|sort)\w*|exception_\w+|"
    r"clipboard_set_text|"
    r"ds_\w+_(size|create|destroy|clear|empty|delete|width|height|shuffle|sort|resize)|json_encode|"
    r"json_stringify|draw_(?!text)\w+|gpu_\w+|surface_(?!save)\w+|camera_\w+|view_\w+|window_\w+|display_\w+|mouse_\w+|"
    r"device_\w+|gamepad_\w+|math_\w+|matrix_\w+|vertex_\w+|part_\w+|physics_\w+|path_\w+|mp_\w+|motion_\w+|move_\w+|"
    r"place_\w+|position_\w+|collision_\w+|point_\w+|rectangle_\w+|lengthdir_\w+|distance_\w+|angle_\w+|color_\w+|"
    r"colour_\w+|make_colou?r\w*|merge_colou?r|audio_(?!create)\w+|random\w*|irandom\w*|randomi[sz]e|abs|sign|"
    r"floor|ceil|round|frac|"
    r"sqrt|sqr|power|exp|ln|log\w*|sin|cos|tan|arc\w+|dsin|dcos|dtan|darc\w+|degtorad|radtodeg|min|max|mean|"
    r"median|clamp|lerp|dot_\w+|instance_(exists|number|destroy|find|nearest|furthest|place|position|change|"
    r"activate|deactivate)\w*|room_goto\w*|room_restart|event_\w+|game_end|game_restart|date_\w+|"
    r"current_\w+|keyboard_(check|clear|key|set_map|unset_map)\w*|effect_\w+|sprite_get_\w+|font_get_\w+|"
    r"@@(Global|This|Other|throw|finish_catch|finish_finally|try_unhook|SetStatic|CopyStatic|NullObject)@@|"
    r"timeline_\w+|time_source_(?!create)\w+|call_later|call_cancel|alarm_\w+|sleep|bool)$")

MARKER, _SOUGHT = "looked for in other texts", "\0"  # (_SOUGHT: and the word)
SHOWN, DIRECT, HASH, CHANGED = "shown", "direct", "hash", 1
_NOT_A_REASON = {SHOWN, DIRECT, HASH}


class Analysis:
    """Follows the texts of the code. 'where': {position in STRG: a set of what happens to that text}, where what
    happens is SHOWN, DIRECT (given as it is to a function that shows it), HASH (its "#" are new lines) or the reason
    why it must not change."""

    def __init__(self, code):
        self.code = code
        self.literals = collections.Counter()  # {position in STRG: how many times the code uses it}
        self.edges = collections.defaultdict(set)  # {node: {(node, changed)}}: where the values go
        self.ends = collections.defaultdict(set)  # {node: {what happens there}}
        self.changed_ends = collections.defaultdict(set)  # the same, for a text that arrives there changed or cut
        self.filled = set()  # lists and arrays that receive values
        self.calls = []  # calls of a function held in a variable
        self.direct = set()
        self.markers = set()  # texts looked for inside other texts, e.g. a placeholder
        self.not_followed = []
        self.by_name = {e.name: e for e in code.entries}
        self._counted = set()  # addresses of the instructions whose text was seen
        for e in code.entries:
            self._entry(e)
        for start, (_, addresses) in code.blocks.items():
            self._leave(addresses, "code not reached")  # e.g. what the game does after an error
        self._resolve_calls()
        self._share_lists()
        self._propagate()

    # Every value on the stack is (bytes, where it comes from, its number if known). Where it comes from: a set of
    # (node, changed), with nodes ("text", position in STRG), ("name", variable), ("argument", code, number),
    # ("result", code or function), ("function", name). A variable is known only by its name, whatever object it
    # belongs to: two with the same name are taken for one, which can only lead to leaving a text as it is.

    def _entry(self, e):
        length, addresses = self.code.blocks[e.start]
        if not length or e.offset >= length:
            return
        end, begin = e.start + length, e.start + e.offset
        states, queue, rounds = {begin: ()}, [begin], 0
        try:
            while queue:
                rounds += 1
                if rounds > 200000:
                    raise UnknownCode("too long")
                p = queue.pop()
                stack = list(states[p])
                while p < end:
                    word = self.code.word.get(p)
                    if word is None:
                        raise UnknownCode("jump in the middle of an instruction")
                    after = p + _size(word)
                    targets = self._step(e, p, word, stack)
                    if targets is None:
                        p = after
                        if p in states:  # the start of a piece already seen: joined below
                            targets = [p]
                        else:
                            continue
                    for t in targets:
                        if not e.start <= t <= end:
                            raise UnknownCode("jump outside the code")
                        if t < end and self._join(states, t, stack):
                            queue.append(t)
                    break
        except (UnknownCode, IndexError):
            self.not_followed.append(e.name)
            self._leave(addresses, "code not understood", True)

    def _leave(self, addresses, reason, everything=False):
        """The texts of these instructions (only those not seen, or everything) stay as they are."""
        for a in addresses:
            w = self.code.word[a]
            if w >> 24 in PUSHES and (w >> 16) & 15 == STRING and (everything or a not in self._counted):
                i = self.code._u32(a + 4)
                self._count(a, i)
                self.ends["text", i].add(reason)

    @staticmethod
    def _join(states, target, stack):
        """Adds the stack to the ones that arrive at an instruction. True if that one must be followed (again)."""
        old = states.get(target)
        if old is None:
            states[target] = tuple(stack)
            return True
        if len(old) != len(stack):
            raise UnknownCode("the stack is not the same")
        new = []
        for a, b in zip(old, stack):
            if a[0] != b[0]:
                raise UnknownCode("the stack is not the same")
            new.append((a[0], a[1] | b[1], a[2] if a[2] == b[2] else None))
        if tuple(new) == old:
            return False
        states[target] = tuple(new)
        return True

    @staticmethod
    def _take(stack, size):
        """The values that fill the bytes at the top of the stack (from the lowest)."""
        output = []
        while size > 0:
            value = stack.pop()
            output.append(value)
            size -= value[0]
        if size:
            raise UnknownCode("a value on the stack was cut")
        return output[::-1]

    def _pop(self, stack, kind=None):
        value = stack.pop()
        if kind is not None and value[0] != _BYTES.get(kind, 4):
            raise UnknownCode("a value of another type")
        return value

    def _instance(self, stack):
        """Takes the instance from the stack; from GameMaker 2.3 it may be a value below it."""
        value = self._pop(stack)
        if value[0] == 4 and value[2] == _STACKED:
            value = self._pop(stack, VARIABLE)
        return value

    def _node(self, e, name, instance, index=None):
        if instance == _LOCAL:
            return "local", e.name, name
        m = re.match(r"argument(\d+)$", name)
        if m:
            return "argument", e.name, int(m.group(1))
        if name == "argument":
            return "argument", e.name, index
        return "name", name

    def _step(self, e, p, word, stack):
        """Carries out an instruction. None: goes on to the next one; otherwise the list of those that may follow."""
        op, kind, second = word >> 24, (word >> 16) & 15, (word >> 20) & 15
        low = word & 0xFFFF
        short = low - 0x10000 if low & 0x8000 else low
        nothing = frozenset()
        if op == PUSH_SHORT or (op in PUSHES and kind == SHORT):
            stack.append((4, nothing, short))
        elif op in PUSHES:
            extra = self.code._u32(p + 4)
            if kind == STRING:
                if extra >= len(self.code.strings):
                    raise UnknownCode("a text that does not exist")
                self._count(p, extra)
                stack.append((4, frozenset({(("text", extra), 0)}), None))
            elif kind == VARIABLE:
                stack.append(self._read_variable(e, p, short, extra >> 24 & 0xF8, stack))
            elif kind == INT:
                name = self.code.names.get(p)
                stack.append((4, frozenset({(("function", name), 0)}) if name else nothing,
                              None if name else struct.unpack("<i", struct.pack("<I", extra))[0]))
            else:
                stack.append((_BYTES.get(kind, 4), nothing, None))
        elif op == CONV:
            value = self._pop(stack, kind)
            stack.append((_BYTES.get(second, 4), value[1], value[2]))
        elif op in (NEG, NOT):
            value = self._pop(stack, kind)
            stack.append((value[0], nothing, None))
        elif 0x08 <= op <= CMP:
            b, a = self._pop(stack, kind), self._pop(stack, second)
            if op == CMP:
                if low >> 8 in (3, 4):
                    self._compared(a, b)
                stack.append((4, nothing, None))
            else:
                sources = frozenset((n, CHANGED) for n, _ in a[1] | b[1]) if op == ADD else nothing
                widest = VARIABLE if VARIABLE in (kind, second) else STRING if STRING in (kind, second) else \
                    DOUBLE if DOUBLE in (kind, second) else LONG if LONG in (kind, second) else INT
                stack.append((_BYTES[widest], sources, None))
        elif op == POP:
            self._write_variable(e, p, short, kind, second, stack)
        elif op == DUP:
            self._duplicate(kind, low, stack)
        elif op == POPZ:
            self._pop(stack, kind)
        elif op == RET:
            self._flow(self._pop(stack, kind), ("result", e.name))
            return []
        elif op == EXIT:
            return []
        elif op == CALL:
            arguments = [self._pop(stack, VARIABLE) for _ in range(low)]
            name = self.code.names.get(p)
            if name is None:
                raise UnknownCode("a function without a name")
            stack.append((16, self._call(e, p, name, arguments), None))
        elif op == CALL_VALUE:
            function = self._pop(stack, VARIABLE)
            self._pop(stack, VARIABLE)
            arguments = [self._pop(stack, VARIABLE) for _ in range(low)]
            result = ("result", p)
            self.calls.append((function[1], arguments, result))
            stack.append((16, frozenset({(result, 0)}), None))
        elif op in (JUMP, JUMP_TRUE, JUMP_FALSE, WITH, WITH_END):
            return self._jump(p, op, word, stack)
        elif op == BREAK:
            self._special(short, stack)
        else:
            raise UnknownCode("operation %d" % op)
        return None

    def _count(self, p, i):
        if p not in self._counted:
            self._counted.add(p)
            self.literals[i] += 1

    def _jump(self, p, op, word, stack):
        distance = word & 0x7FFFFF
        if distance & 0x400000:
            distance -= 0x800000
        target, after = p + 4 * distance, p + 4
        if op == JUMP:
            return [target]
        if op == WITH:
            self._instance(stack)
            return [target, after]
        if op == WITH_END:
            if word & 0xFFFFFF == 0xF00000:  # leaving a "with" before its end
                return [after]
            return [target, after]
        self._pop(stack, BOOL)
        return [target, after]

    def _read_variable(self, e, p, instance, how, stack):
        name = self.code.names.get(p)
        if name is None:
            raise UnknownCode("a variable without a name")
        index = None
        if how in (0x00, 0x10, 0x90):
            index = self._pop(stack, INT)[2]
            instance = self._instance(stack)[2]
        elif how == 0x80:
            instance = self._instance(stack)[2]
        return 16, frozenset({(self._node(e, name, instance, index), 0)}), None

    def _write_variable(self, e, p, instance, kind, second, stack):
        if kind == SHORT:  # it swaps the values at the top of the stack
            top = self._take(stack, 16)
            below = self._take(stack, 4 * instance - 16 if instance > 4 else 16)
            stack.extend(top + below)
            return
        name = self.code.names.get(p)
        if name is None:
            raise UnknownCode("a variable without a name")
        how = self.code._u32(p + 4) >> 24 & 0xF8
        value = self._pop(stack, second) if kind == INT or how in (0xA0, 0xE0) else None
        index = None
        if how == 0x00:
            index = self._pop(stack, INT)[2]
            instance = self._instance(stack)[2]
        elif how == 0x80:
            instance = self._instance(stack)[2]
        if value is None:
            value = self._pop(stack, second)
        self._flow(value, self._node(e, name, instance, index))

    def _duplicate(self, kind, low, stack):
        size = _BYTES.get(kind, 4)
        below = low >> 8
        if below:  # the values at the top go under the ones before them
            top = self._take(stack, (low & 0xFF) * 4)
            under = self._take(stack, (below & 0x7F) // 8 * 4)
            stack.extend(top + under)
            return
        values = self._take(stack, (low + 1) * size)
        stack.extend(values + values)

    def _special(self, number, stack):
        if number == -2:  # element of an array
            self._pop(stack, INT)
            array = self._pop(stack, VARIABLE)
            stack.append((16, array[1], None))
        elif number == -3:  # value into an array
            self._pop(stack, INT)
            array = self._pop(stack, VARIABLE)
            self._put(self._pop(stack, VARIABLE), array)
        elif number == -4:  # array inside an array
            self._pop(stack, INT)
            array = self._pop(stack, VARIABLE)
            stack.append((16, array[1], None))
        elif number == -5:
            self._pop(stack, INT)
        elif number in (-6, -10):
            stack.append((4, frozenset(), None))
        elif number == -11:  # an asset
            stack.append((16, frozenset(), None))
        elif number not in (-1, -7, -8, -9):
            raise UnknownCode("special operation %d" % number)

    # --- where the values go ---

    def _flow(self, value, node, changed=0):
        for source, c in value[1]:
            self.edges[source].add((node, c or changed))

    def _put(self, value, container):
        for node, _ in container[1]:
            if node[0] != "text":
                self._flow(value, node)
                self.filled.add(node)

    def _end(self, value, what):
        for node, changed in value[1]:
            (self.changed_ends if changed else self.ends)[node].add(what)

    def _both_ends(self, value, what):
        for node, _ in value[1]:
            self.ends[node].add(what)
            self.changed_ends[node].add(what)

    def _compared(self, a, b):
        """a == b. A text written there is a key. A value compared with it can hold any other text, as it is; not if it
        was changed before (string_lower(name) == "bob"), nor if it is compared with another value."""
        for x, y in ((a, b), (b, a)):
            texts = [n for n, _ in x[1] if n[0] == "text"]
            others = [n for n, _ in x[1] if n[0] not in ("text", "function")]
            for n in texts:
                if self.code.strings[n[1]]:
                    self.ends[n].add("compared")
            if any(len(self.code.strings[n[1]]) > 2 for n in texts):
                for n, changed in y[1]:
                    self.changed_ends[n].add("compared")
                    if changed:
                        self.ends[n].add("compared")
            if others:
                self._both_ends(y, "compared")

    def _call(self, e, p, name, arguments):
        """What a function does with its arguments; returns where its result comes from."""
        nothing = frozenset()
        code = name if name in self.by_name else "gml_Script_" + name
        name = name[len("gml_Script_"):] if name.startswith("gml_Script_") else name
        if code in self.by_name and "scribble" not in name:
            for i, a in enumerate(arguments):
                self._flow(a, ("argument", code, i))
            return frozenset({(("result", code), 0)})
        for pattern, i in _SHOWN:
            if pattern.match(name):
                for k, a in enumerate(arguments):
                    if k == i:
                        self._both_ends(a, SHOWN)
                        self.direct.update(n[1] for n, _ in a[1] if n[0] == "text")
                return nothing
        if name in _CHANGED or name in _SAME:
            wanted = _CHANGED.get(name, ()) if name in _CHANGED else _SAME[name]
            changed = CHANGED if name in _CHANGED or name == "string" and len(arguments) > 1 else 0
            output = set()
            if name == "string_hash_to_newline" and arguments:
                self._both_ends(arguments[0], HASH)
            for i, a in enumerate(arguments):
                if wanted is None or i in wanted:
                    output |= {(n, c or changed) for n, c in a[1]}
                elif name.startswith(("string_replace", "string_split")) and i == 1:
                    self._marker(a, arguments[0])
                elif name == "ds_map_find_value" or name == "ds_map_find_next":
                    self._both_ends(a, "key")
            return frozenset(output)
        if name in _PUT and arguments:
            for i, a in enumerate(arguments[1:], 1):
                if i >= _PUT[name]:
                    self._put(a, arguments[0])
                elif name.startswith("ds_map"):
                    self._both_ends(a, "key")
            return nothing
        if name in _SEARCH and len(arguments) > 1:
            self._marker(arguments[0], arguments[1])
            words = {self.code.strings[n[1]] for n, _ in arguments[0][1] if n[0] == "text"}
            if any(readable(w) and not _SIGNS.intersection(w) for w in words):  # string_pos("Boss", name): like a ==
                self._both_ends(arguments[1], "compared")
            return nothing
        if name in _FOR_EACH and len(arguments) > 1:
            result = ("result", p)
            self.calls.append((arguments[1][1], arguments[:1], result))
            return frozenset({(result, 0)}) if name == "array_map" else arguments[0][1] if name == "array_filter" \
                else nothing
        if _FIELDS.match(name) or _GLOBAL_FIELDS.match(name):
            return self._field(name, arguments)
        if name == "@@NewGMLObject@@" and arguments:
            result = ("result", p)
            self.calls.append((arguments[0][1], arguments[1:], result))
            return nothing
        if name == "script_execute_ext" and len(arguments) > 1:  # the arguments are in an array
            result = ("result", p)
            self.calls.append((arguments[0][1], [None] + arguments[1:2], result))
            return frozenset({(result, 0)})
        if name == "script_execute" and arguments:
            function, result = arguments[0], ("result", p)
            if function[2] is not None and 0 <= function[2] < len(self.code.scripts):
                function = (16, frozenset({(("function", self.code.scripts[function[2]]), 0)}), None)
            self.calls.append((function[1], arguments[1:], result))
            return frozenset({(result, 0)})
        if not _HARMLESS.match(name):
            for a in arguments:
                self._both_ends(a, "given to " + name)
        return nothing

    def _marker(self, value, where):
        """A text looked for inside others (where)."""
        self._both_ends(value, MARKER)
        found = {n[1] for n, _ in value[1] if n[0] == "text"}
        self.markers |= found
        for i in found:
            if not _SIGNS.intersection(self.code.strings[i]):
                self._both_ends(where, _SOUGHT + self.code.strings[i])

    def _field(self, name, arguments):
        """Variables read and written by their name: struct[$ "name"], variable_global_get("name")..."""
        k = 0 if _GLOBAL_FIELDS.match(name) else 1
        if len(arguments) <= k:
            return frozenset()
        self._both_ends(arguments[k], "key")
        nodes = {(("name", self.code.strings[n[1]]), 0) for n, _ in arguments[k][1] if n[0] == "text"}
        if k:
            nodes |= {x for x in arguments[0][1] if x[0][0] != "text"}
        if "_set" in name and len(arguments) > k + 1:
            self._put(arguments[k + 1], (16, nodes, None))
            return frozenset()
        return frozenset(nodes)

    # --- the whole game ---

    def _resolve_calls(self):
        """Calls of a function kept in a variable: the functions that can be there receive the arguments."""
        for _ in range(4):
            before = sum(map(len, self.edges.values()))
            back = collections.defaultdict(list)
            for a, targets in self.edges.items():
                for b, _ in targets:
                    back[b].append(a)
            useful = {n for sources, _, _ in self.calls for n, _ in sources}  # what can lead to one of the calls
            queue = list(useful)
            while queue:
                for n in back.get(queue.pop(), ()):
                    if n not in useful:
                        useful.add(n)
                        queue.append(n)
            nodes = sorted((n for n in useful if n[0] == "function"), key=lambda n: str(n[1]))
            held = {n: 1 << i for i, n in enumerate(nodes)}  # {node: one bit for each function that can be there}
            queue = collections.deque(held)
            waiting = set(queue)
            while queue:
                node = queue.popleft()
                waiting.discard(node)
                here = held[node]
                for n, _ in self.edges.get(node, ()):
                    if n in useful and here & ~held.get(n, 0):
                        held[n] = held.get(n, 0) | here
                        if n not in waiting:
                            waiting.add(n)
                            queue.append(n)
            for sources, arguments, result in self.calls:
                every = 0
                for n, _ in sources:
                    every |= held.get(n, 0)
                functions = [n[1] for n, bit in zip(nodes, bin(every)[:1:-1]) if bit == "1"]
                for f in functions:
                    code = f if f in self.by_name else "gml_Script_" + str(f)
                    if code in self.by_name:
                        if arguments[:1] == [None]:
                            self._flow(arguments[1], ("argument", code, "all"))
                        else:
                            for i, a in enumerate(arguments):
                                self._flow(a, ("argument", code, i))
                        self.edges["result", code].add((result, 0))
            if sum(map(len, self.edges.values())) == before:
                break

    def _share_lists(self):
        """A list given to a function that fills it is the same list outside: the values also go back."""
        queue = list(self.filled)
        sources = collections.defaultdict(set)
        for a, targets in self.edges.items():
            for b, _ in targets:
                sources[b].add(a)
        while queue:
            node = queue.pop()
            for a in sources.get(node, ()):
                if a[0] in ("argument", "name", "local", "result", "met") and (a, 0) not in self.edges[node]:
                    self.edges[node].add((a, 0))
                    if a not in self.filled:
                        self.filled.add(a)
                        queue.append(a)
        # argument[i] with an unknown i can be any of them
        numbered = collections.defaultdict(set)
        nodes = set(self.edges) | {n for t in self.edges.values() for n, _ in t}
        for n in nodes:
            if n[0] == "argument" and n[2] not in (None, "all"):
                numbered[n[1]].add(n)
        for code, some in numbered.items():
            for n in some:
                self.edges[n].add((("argument", code, None), 0))
                self.edges["argument", code, "all"].add((n, 0))
        for code in {n[1] for n in nodes if n[0] == "argument"}:
            self.edges["argument", code, "all"].add((("argument", code, None), 0))

    def _propagate(self):
        """Brings what happens at the end of every path back to the texts at its start."""
        back = collections.defaultdict(set)  # {(node, changed): {(node before, changed there)}}
        for a, targets in self.edges.items():
            for b, c in targets:
                back[b, 0].add((a, 0)) if not c else back[b, 1].add((a, 0))
                back[b, 1].add((a, 1))
        unread = set(self.not_followed)
        for node in list(back) if unread else ():
            if node[0][0] == "argument" and node[0][1] in unread:
                self._both_ends((16, {(node[0], 0)}, None), "code not understood")
        what = collections.defaultdict(set)
        for ends, changed in ((self.ends, 0), (self.changed_ends, 1)):
            by_end = collections.defaultdict(set)
            for node, happens in ends.items():
                for h in happens:
                    by_end[h].add((node, changed))
            for h, start in by_end.items():
                what[h] |= start
        self.where = {i: set() for i in self.literals}
        self.sought = collections.defaultdict(set)  # {position: the words that the game looks for in that text}
        for h, start in what.items():
            seen, queue = set(start), list(start)
            while queue:
                for s in back.get(queue.pop(), ()):
                    if s not in seen:
                        seen.add(s)
                        queue.append(s)
            for node, _ in seen:
                if node[0] == "text" and node[1] in self.where:
                    if h.startswith(_SOUGHT):
                        self.sought[node[1]].add(h[len(_SOUGHT):])
                    else:
                        self.where[node[1]].add(h)
        for i in self.direct:
            self.where[i].add(DIRECT)


# --- choice of the texts ----------------------------------------------------------------------------------------------

_IDENTIFIER = re.compile(r"^[A-Za-z]\w*$")
_FILE = re.compile(r"[\\/]\w|\.\w{2,4}$|^\w+://|^#[0-9A-Fa-f]{6}$|^[\w.-]+@[\w.-]+$")
_WORD = re.compile(r"[^\W\d_]{2,}")
_STOP = re.compile("[.!?\u2026\u3002\uff01\uff1f\u061f]")
_IDEOGRAPHIC = re.compile("[\u3040-\u30ff\u3400-\u9fff]")  # kana and ideograms
_LOWERCASE = re.compile(r"[a-z]{2,}$")
_KEYBOARD = re.compile(r"(enter|space(bar)?|shift|ctrl|alt|esc|escape|tab|backspace|caps(lock)?|insert|del|"
                       r"page(up|down)|num(pad|lock)|wasd|[lrm]mb)$")


def readable(text):
    """True if the text has something to translate: at least one word."""
    return bool(_WORD.search(text))


def label(text):
    """True for a text that looks written for the player: words, or one with a capital letter; not an identifier."""
    s = text.strip()
    if not readable(s) or _FILE.search(s) or "_" in s:
        return False
    if _IDENTIFIER.match(s):  # "Play", "PLAY"; not "play", "btnPlay", "Slot1"
        return s[0].isupper() and (s[1:].islower() or s.isupper()) and s.isalpha()
    return True


def lone_word(text):
    """True for a single lowercase word, as in the menus written all in lowercase ("continue", "quit"): not "btnQuit",
    "slot1" or "x", nor what is written on a key."""
    s = text.strip()
    return bool(_LOWERCASE.match(s)) and not _KEYBOARD.match(s)


def sentence(text):
    """True if it is clearly a sentence: at least four words, and one of the signs or capitals of a sentence. Japanese
    and Chinese have no spaces and no capitals, Korean, Arabic and others no capitals and longer words."""
    s = text.strip()
    if not _STOP.search(s) or _FILE.search(s) or re.search(r"[{};=<>|]|\w_\w|\(\)", s):
        return False
    words, capitals = len(_WORD.findall(s)), any(c.lower() != c.upper() for c in s)
    return words >= 4 and (s[0].isupper() or s[0] in "\"'\u00ab\u201c\u00bf\u00a1*([") or \
        words >= 3 and not capitals and len(s) >= 8 or len(_IDEOGRAPHIC.findall(s)) >= 6


_SIGNS = set("#$%&*+/<=>@[\\]^_`{|}~")
_LANGUAGES = set(language.NAMES.values()) | language.ENDONYMS
_HASH = re.compile(r"(?<!\\)#")
_ORDINARY = re.compile(r"[^\W\d_][^\W\d_A-Z]*(?:[ '-][^\W\d_][^\W\d_A-Z]*)*$")  # "it", "Battle Barge"; not "PLAYER"
NAME, NO_WORDS, UNSURE, OTHER_LANGUAGE = "also a name in the game", "no words", "not sure that it is shown", \
    "in another language"
# fewer texts that the game shows and also uses to work are not worth telling: they can be messages for the developer
MIN_DRAWN = 3


class CodeTexts:
    """The texts of the code of a data.win that can be translated: 'units' [(position in STRG, text)] and 'kept'
    {position: why it stays as it is}. GameMakerError if the game is not compiled for the virtual machine, UnknownCode
    if its code can't be read with certainty."""

    def __init__(self, data):
        if yyc_compiled(data):
            raise GameMakerError("the game's code is in its executable (YYC)")
        code = Code(data)
        self.data = data
        self._choose(code, Analysis(code), code.used_as_names(), placed_in_rooms(data))

    def _choose(self, code, analysis, names, placed=()):
        """names: the texts that the game also uses as names; placed: those that are in its rooms."""
        self.strings = code.strings
        self.not_followed = analysis.not_followed
        reasons, shown = collections.defaultdict(set), collections.defaultdict(set)
        for i, happens in analysis.where.items():  # the same text can be there twice: the reasons hold for both
            reasons[code.strings[i]] |= happens - _NOT_A_REASON
            shown[code.strings[i]] |= happens & _NOT_A_REASON
        good, self.kept = [], {}
        for i in sorted(analysis.literals):
            text = code.strings[i]
            if not readable(text):
                self.kept[i] = NO_WORDS
            elif text in names:
                self.kept[i] = NAME
            elif reasons[text]:
                self.kept[i] = min(reasons[text])
            elif DIRECT in shown[text] or sentence(text) or (
                    SHOWN in shown[text] and (label(text) or lone_word(text))):
                good.append(i)
            else:
                self.kept[i] = UNSURE
        self.source = language.detect([code.strings[i] for i in good])[0]
        letters = collections.Counter(tuple(language.own_letters(code.strings[i])) for i in good)
        self._also = {own[0] for own, n in letters.items() if len(own) == 1 and n >= 3}  # the languages surely there
        self._neither = sum(n for own, n in letters.items() if len(own) > 1) >= 2  # Belarusian: not Russian, nor...
        self.drawn = {i for i in self.kept if SHOWN in shown[code.strings[i]]}  # surely shown, and still kept
        self.placed = sorted(t for t in placed if not self._other_language(t))
        self.units, self._hashes = [], set()
        for i in good:
            text = code.strings[i]
            if self._other_language(text):
                self.kept[i] = OTHER_LANGUAGE
                continue
            if (code.studio1 or HASH in shown[text]) and "\n" not in text and _HASH.search(text):
                self._hashes.add(i)  # the "#" are its new lines
                text = _HASH.sub("\n", text)
            self.units.append((i, text))
        # what the code looks for in the texts: the words it replaces, and the signs it treats in a special way
        # (an ordinary word like "it", only if it is in one of the texts where the game surely looks for it)
        inside = "\n".join(t for _, t in self.units)
        sought = {m for i, t in self.units for m in analysis.sought.get(i, ())
                  if re.search(r"(?<![^\W\d_])%s(?![^\W\d_])" % re.escape(m), t)}
        direct = {code.strings[i] for i in analysis.markers}
        looked_for = direct | {code.strings[i] for i, w in analysis.where.items() if MARKER in w}
        self.codes = sorted(m for m in looked_for if len(m) > 1 and m == m.strip() and m in inside
                            and (m in sought or _SIGNS.intersection(m) or m in direct and not _ORDINARY.match(m)))
        self.signs = _SIGNS & (looked_for | {code.strings[i] for i, w in analysis.where.items() if "compared" in w})

    def _other_language(self, text):
        """True for a sentence that is surely not in the language of most of the others, or a text in another alphabet
        (a game with more languages written in its code). In the same alphabet, if it has the letters of the other
        language, or the code surely has that language too: a label of ideograms is also Japanese."""
        found, how = language.detect([text])
        found, source = found.split("-")[0], self.source.split("-")[0]
        if found == source:
            return False
        if {found, source} in ({"ja", "zh"}, {"ru", "uk"}):
            own = language.own_letters(text)
            return not self._neither and (own == [found] if own else found in self._also)
        return "characters" in how or "ideograms" in how or "alphabet" in how or "high" in how and sentence(text)

    def texts(self):
        return self.units

    def _doubtful(self):
        """The texts that may be shown, or not."""
        return [self.strings[i] for i, why in self.kept.items() if why not in (NO_WORDS, NAME, OTHER_LANGUAGE)
                and (sentence(self.strings[i]) or why == UNSURE and label(self.strings[i]))
                and not self._other_language(self.strings[i])]

    def _seen(self):
        """The texts that the player surely sees in the original language: those drawn that the game also uses to work
        (not the names of the languages, the pieces of a path, or a lowercase word that is also a name in the game) and
        those placed in the rooms."""
        drawn = {self.strings[i] for i in self.drawn if self.kept[i] not in (NO_WORDS, OTHER_LANGUAGE) and (
            label(self.strings[i]) or self.kept[i] == "compared" and lone_word(self.strings[i]))}
        return sorted(t for t in drawn if not t.endswith(("/", "\\")) and t.strip() not in _LANGUAGES
                      and not self._other_language(t)) + self.placed

    def uncertain(self):
        """The texts that the player may see and stay in the original language."""
        return list(dict.fromkeys(self._doubtful() + self._seen()))

    def some_stay(self):
        """True if the player must be told that some texts stay in the original language."""
        return bool(self._doubtful()) or len(set(self._seen())) >= MIN_DRAWN

    def languages(self):
        """{language: how many sentences written in the code are surely in it}."""
        output = collections.Counter()
        for i in set(self.kept) | {i for i, _ in self.units}:
            if sentence(self.strings[i]):
                found, how = language.detect([self.strings[i]])
                base = found.split("-")[0]
                output[found] += "medium" not in how and "unknown" not in how and "unrecognized" not in how and (
                    base not in ("zh", "ru", "uk") or language.own_letters(self.strings[i]) == [base])
        return output

    def ready(self, i, translated):
        """(the translation as the game has it, "") or (None, the signs of the game that are not as many as before)."""
        original = self.strings[i]
        if i in self._hashes:
            translated = translated.replace("\n", "#")
        wrong = "".join(sorted(c for c in self.signs | {"\0"} | ({"#"} if i in self._hashes else set())
                               if translated.count(c) != original.count(c)))
        return (None, wrong) if wrong else (translated, "")

    def serialize(self, replacements):
        """The data.win with the translations {position in STRG: text}, checked. GameMakerError if it does not match."""
        data = write(self.data, replacements)
        verify(self.data, data, replacements)
        return data


def write(data, replacements):
    """The data.win where the strings at these positions of the STRG list are others: they are added at the end of the
    file, inside the last chunk, and only the numbers that say where they are and how long the chunk is change."""
    if not replacements:
        return bytes(data)
    table = pieces(data)
    start, _ = table["STRG"]
    last_start, last_size = max(table.values())
    if last_start + last_size != len(data):
        raise GameMakerError("there is something else after the end of the data")
    count = struct.unpack_from("<I", data, start)[0]
    output, places = bytearray(data), {}
    for i in sorted(replacements):
        if not 0 <= i < count:
            raise GameMakerError("a string that does not exist")
        text = replacements[i].encode("utf-8")
        if text not in places:
            output += b"\0" * (-len(output) % 4)
            places[text] = len(output)
            output += struct.pack("<I", len(text)) + text + b"\0"
        struct.pack_into("<I", output, start + 4 + 4 * i, places[text])
    output += b"\0" * (-len(output) % 16)
    if len(output) >= 2 ** 31:
        raise GameMakerError("the file would be too large")
    struct.pack_into("<I", output, last_start - 4, len(output) - last_start)
    struct.pack_into("<I", output, 4, len(output) - 8)
    return bytes(output)


def verify(before, after, replacements):
    """Checks a data.win just written against the original one: every byte that was there is the same, except the places
    of the translated strings and the two lengths, and the list of the strings reads back as expected."""
    old, new = pieces(before), pieces(after)
    if list(old) != list(new) or any(old[n][0] != new[n][0] for n in old):
        raise GameMakerError("the chunks do not match")
    start, _ = old["STRG"]
    count = struct.unpack_from("<I", before, start)[0]
    restored = bytearray(after[:len(before)])
    for p in [4, max(old.values())[0] - 4] + [start + 4 + 4 * i for i in replacements]:
        restored[p:p + 4] = before[p:p + 4]
    if restored != before:
        raise GameMakerError("something else changed")
    was = struct.unpack_from("<%dI" % count, before, start + 4)
    now = struct.unpack_from("<%dI" % count, after, start + 4)
    for i in range(count):
        if i in replacements:
            if read_string(after, now[i] + 4) != replacements[i]:
                raise GameMakerError("a translated string does not read back")
        elif was[i] != now[i]:
            raise GameMakerError("another string changed")


def sentences(path):
    """The sentences among the strings of a data.win whose code can't be read: how much text there is, more or less."""
    with open(path, "rb") as f:
        data = f.read()
    start = pieces(data)["STRG"][0]
    strings = (read_string(data, p + 4) for p in struct.unpack_from(
        "<%dI" % struct.unpack_from("<I", data, start)[0], data, start + 4))
    return {t for t in strings if sentence(t)}


def read(path):
    with open(path, "rb") as f:
        return CodeTexts(f.read())
