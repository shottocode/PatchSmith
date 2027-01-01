"""Godot 3 (3.0-3.6): what is different from Godot 4 for adapter_godot and godot_texts.

- the compiled scripts (.gdc): lists of tokens in another form;
- the tables of texts: the script next to the executable changes them in memory, one by one, when the game starts. The
  engine has the same objects in its hands, so with the original language chosen in the game the texts are translated.
  In a PHashTranslation the keys are only known as hashes: its texts are replaced as a whole, prepared here;
- a game without tables: up to 3.3 the engine does not ask a script for a translation, it only looks into its tables:
  the texts written as they are in the game go there from the start, those composed while playing when a label shows
  them. RichTextLabel, that in Godot 3 never looks for a translation, is translated by the script too;
- the fonts: Godot 3 does not look for the missing letters in those of Windows, so the script adds one.
The scripts only use what every Godot from 3.0 on has (GDScript without types).
"""
import base64
import struct

from . import language
from .adapter_godot import GodotError, _DAMAGED, _Reader

MAJOR = 3

# --- compiled scripts (.gdc) ------------------------------------------------------------------------------------------
#
# modules/gdscript/gdscript_tokenizer.cpp (GDScriptTokenizerBuffer): "GDSC", version, number of names, of constants, of
# lines and of tokens; the names (each byte xor 0xB6), the constants (core/io/marshalls.cpp), line and position of the
# tokens (8 bytes each), the tokens: 1 byte, or 4 with the highest bit, with the number of a name or of a constant from
# the second byte on. Version 12 is 3.0, version 13 all the others.

# (by number; "_": the signs and the words that are not needed)
_TOKEN_WORDS_12 = """_ id constant _ type function in == != _ _ _ _ and or _ + - * / % _ _ = += _ _ _ _ _ _ _ _
    _ _ _ _ _ if _ else for _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ export _ _ _ _ preload assert yield _ _ _ _ _ _ [ ]
    { } ( ) , ; . _ : $ line""".split()
_TOKEN_WORDS_13 = """_ id constant _ type function in == != _ _ _ _ and or _ + - * / % _ _ = += _ _ _ _ _ _ _ _
    _ _ _ _ _ if _ else for _ _ _ _ _ _ _ _ _ _ _ _ _ _ export _ _ _ _ _ _ preload assert yield _ _ _ _ _ _ _ _
    _ _ [ ] { } ( ) , ; . _ : $ _ line""".split()
# the functions of the language, by number, in the versions that have others (gdscript_functions.cpp, get_func_name)
_MATHS_WORDS_30 = """sin cos tan sinh cosh tanh asin acos atan atan2 sqrt fmod fposmod floor ceil round abs sign
    pow log exp is_nan is_inf ease decimals stepify lerp inverse_lerp range_lerp dectime randomize randi randf
    rand_range seed rand_seed deg2rad rad2deg linear2db db2linear polar2cartesian cartesian2polar wrapi wrapf
    max min clamp nearest_po2"""
_MATHS_WORDS_32 = """sin cos tan sinh cosh tanh asin acos atan atan2 sqrt fmod fposmod posmod floor ceil round
    abs sign pow log exp is_nan is_inf is_equal_approx is_zero_approx ease decimals step_decimals stepify lerp
    lerp_angle inverse_lerp range_lerp smoothstep move_toward dectime randomize randi randf rand_range seed
    rand_seed deg2rad rad2deg linear2db db2linear polar2cartesian cartesian2polar wrapi wrapf max min clamp
    nearest_po2"""
_REST_WORDS = """weakref funcref convert typeof type_exists char %sstr print printt prints printerr printraw
    %svar2str str2var var2bytes bytes2var range load inst2dict dict2inst validate_json parse_json to_json hash
    Color8 ColorN print_stack %sinstance_from_id len %s"""
_LATER_WORDS = "print_debug push_error push_warning "
_FUNCTION_WORDS = (  # (first minor version that has it, names)
    (0, _MATHS_WORDS_30 + " " + _REST_WORDS % ("", "", "", "")),
    (1, _MATHS_WORDS_30 + " " + _REST_WORDS % ("", _LATER_WORDS, "get_stack ", "is_instance_valid")),
    (2, _MATHS_WORDS_32 + " " + _REST_WORDS % ("ord ", _LATER_WORDS, "get_stack ", "is_instance_valid")),
    (5, _MATHS_WORDS_32 + " " + _REST_WORDS % ("ord ", _LATER_WORDS, "get_stack ", "is_instance_valid deep_equal")))


def binary_tokens(data, minor):
    """The tokens of a compiled script, as in godot_texts: [(kind, value)]. minor: the version of the engine (3.x)."""
    r = _Reader(data, 4)
    version, names, constants, lines, count = [r.u32() for _ in range(5)]
    signs = {12: _TOKEN_WORDS_12, 13: _TOKEN_WORDS_13}.get(version)
    if signs is None:
        raise GodotError("its scripts are in a format (%d) that PatchSmith doesn't know" % version)
    if max(names, constants, lines, count) > len(data):
        raise GodotError(_DAMAGED)
    functions = [listed for first, listed in _FUNCTION_WORDS if minor >= first][-1].split()
    words = [bytes(b ^ 0xB6 for b in r.take(r.u32())).split(b"\0", 1)[0].decode("utf-8", "replace")
             for _ in range(names)]
    values = [_constant(r) for _ in range(constants)]
    r.take(lines * 8)
    output = []
    for _ in range(count):
        code = r.take(1)[0]
        if code & 0x80:
            r.o -= 1
            code = r.u32() & ~0x80
        kind, index = code & 0xFF, code >> 8
        sign = signs[kind] if kind < len(signs) else "_"
        if sign == "constant":
            output.append(("text", values[index]) if isinstance(values[index], str) else ("number", ""))
        elif sign == "id":
            output.append(("id", words[index]))
        elif sign == "function":  # (one that is not in the list is a name anyway)
            output.append(("id", functions[index] if index < len(functions) else "function"))
        elif sign in ("type", "export", "preload", "assert", "yield"):  # (words that are used like functions)
            output.append(("id", sign))
        elif sign == "line":
            output.append(("line", ""))
        else:
            output.append(("op", "" if sign == "_" else sign))
    return output


def _constant(r):
    """A value written by encode_variant of Godot 3: a text, or None for what is not one."""
    header = r.u32()
    kind, wide = header & 0xFF, bool(header & 0x10000)
    if kind == 4:
        return r.read_string(aligned=True)
    sizes = {0: 0, 1: 4, 2: 8 if wide else 4, 3: 8 if wide else 4, 5: 8, 6: 16, 7: 12, 8: 24, 9: 16, 10: 16, 11: 24,
             12: 36, 13: 48, 14: 16, 16: 0, 17: 8 if wide else 4}
    if kind == 15:  # NodePath: names, subnames, flags
        count = r.u32()
        if count & 0x80000000:
            sub, flags = r.u32(), r.u32()
            count = (count & 0x7FFFFFFF) + sub + (1 if flags & 2 else 0)  # (an older form ends with a property)
            for _ in range(count):
                r.read_string(aligned=True)
        else:
            r.take(count + -count % 4)
    elif kind in sizes:
        r.take(sizes[kind])
    else:
        raise GodotError("unexpected constant %d" % kind)
    return None


# --- tables of texts --------------------------------------------------------------------------------------------------

def _encoded(kind, data, count):
    """A list of bytes (20) or of integers (21) as the script reads it (Marshalls.base64_to_variant)."""
    return base64.b64encode(struct.pack("<2I", kind, count) + data + b"\0" * (-len(data) % 4)).decode("ascii")


def translated_table(properties, translations):
    """(bucket_table, strings) of a PHashTranslation with the texts translated, not compressed: the keys, that are only
    known as hashes, and the hash_table stay the same."""
    from .adapter_godot import _optimized_texts
    texts = iter(_optimized_texts(properties))
    buckets, strings = list(properties.get("bucket_table") or []), bytearray()
    for b in properties.get("hash_table") or []:
        if b == -1:
            continue
        for j in range(buckets[b]):
            text = next(texts)
            data = translations.get(text, text).encode("utf-8") + b"\0"
            at = b + 3 + 4 * j
            buckets[at:at + 3] = [len(strings), len(data), len(data)]
            strings += data
    return buckets, bytes(strings)


def table_contents(pck, names, translations):
    """What the script needs to change the tables: "tables" [[path, how many numbers and bytes the game's table has,
    the new ones]] for the PHashTranslation, "files" [path] for the others, whose messages it can read by itself."""
    from .adapter_godot import read_resource
    tables, files = [], []
    for name in names:
        data = pck.read_file(name)
        kind, properties = read_resource(data) if data[:4] in (b"RSRC", b"RSCC") else ("Translation", {})
        if kind == "Translation":
            files.append("res://" + name)
            continue
        buckets, strings = translated_table(properties, translations)
        tables.append(["res://" + name, len(properties.get("bucket_table") or []),
                       len(properties.get("strings") or b""),
                       _encoded(21, struct.pack("<%di" % len(buckets), *buckets), len(buckets)),
                       _encoded(20, strings, len(strings))])
    return {"tables": tables, "files": files}


def fonts_for(dest_lang):
    """The fonts of Windows with the letters of the language, from the best one (see adapter_renpy.other_font)."""
    from .adapter_renpy import ALPHABET_WORDS, _LATIN_WORDS
    return list(ALPHABET_WORDS.get(language.comparison_key(dest_lang), _LATIN_WORDS)[2])


# --- the scripts next to the executable -------------------------------------------------------------------------------

SCRIPT_COMMON = r'''
var _fonts = []
var _done_fonts = {}

func _read(path):
	var f = File.new()
	if f.open(path, File.READ) != OK:
		return null
	var data = parse_json(f.get_as_text())
	f.close()
	return data

## The first of these fonts of Windows that is there: it draws the letters that the game's fonts lack.
func _open_fonts(names):
	var folder = OS.get_environment("SystemRoot").replace("\\", "/") + "/Fonts/"
	for file in names:
		if File.new().file_exists(folder + file):
			var font = DynamicFontData.new()
			font.font_path = folder + file
			_fonts.append(font)
			return

func _more_letters(control):
	for which in ["font", "normal_font", "bold_font", "italics_font", "bold_italics_font", "mono_font"]:
		if not control.has_font(which):
			continue
		var font = control.get_font(which)
		if font is DynamicFont and not _done_fonts.has(font.get_instance_id()):
			_done_fonts[font.get_instance_id()] = font
			for other in _fonts:
				font.add_fallback(other)

func _add_all(node):
	_node_added(node)
	for child in node.get_children():
		_add_all(child)
'''

SCRIPT_CHANGE = r'''
var _tables = []

## Changes in memory the tables of the game. texts: {text: translation}; additions: other languages that get them too.
func _change_tables(data, texts, additions):
	for t in data["tables"]:
		var table = load(t[0])
		# (one that an update of the game changed is not the one that was translated: it stays as it is)
		if table == null or table.get("bucket_table") == null or table.get("bucket_table").size() != int(t[1]) \
				or table.get("strings").size() != int(t[2]):
			continue
		table.set("bucket_table", Marshalls.base64_to_variant(t[3]))
		table.set("strings", Marshalls.base64_to_variant(t[4]))
		_tables.append(table)
		for l in additions:
			var copy = PHashTranslation.new()
			for property in ["hash_table", "bucket_table", "strings"]:
				copy.set(property, table.get(property))
			_add(copy, l)
	for path in data["files"]:
		var table = load(path)
		if table == null:
			continue
		for key in table.get_message_list():
			var text = table.get_message(key)
			if text == "":
				text = key
			if texts.has(text):
				table.add_message(key, texts[text])
		_tables.append(table)
		for l in additions:
			var copy = Translation.new()
			for key in table.get_message_list():
				copy.add_message(key, table.get_message(key))
			_add(copy, l)

func _add(table, language):
	table.locale = language
	TranslationServer.add_translation(table)
	_tables.append(table)
'''

SCRIPT_TABLES = r'''extends Node
## Patchsmith: translation of this game (added by Patchsmith: "Restore originals" in Patchsmith removes it).
## Changes in memory the tables of texts of the language given in patchsmith-traduzione.json ("language", usually "en"):
## with that language chosen in the game the texts appear translated. Also adds the languages in "additions".
## Only uses what every Godot from 3.0 on has.
''' + SCRIPT_COMMON + SCRIPT_CHANGE + r'''
func _init():
	# (here, before the first scene is prepared)
	var data = _read("res://patchsmith-traduzione.json")
	if typeof(data) != TYPE_DICTIONARY:
		return
	_open_fonts(data["fonts"])
	var texts = data["texts"]
	_change_tables(data, texts, data["additions"])
	if data["sources"]:  # (the messages are the texts themselves: the original language has no table)
		for l in [data["language"]] + data["additions"]:
			var table = Translation.new()
			for text in texts:
				table.add_message(text, texts[text])
			_add(table, l)

func _ready():
	get_tree().connect("node_added", self, "_node_added")
	_add_all(get_tree().root)
	# (the texts of the scenes that the game prepared before this script)
	get_tree().root.propagate_notification(NOTIFICATION_TRANSLATION_CHANGED)

func _node_added(node):
	if node is Control:
		_more_letters(node)
'''


def script_texts():
    """The script of a game without tables: the same behaviour as godot_texts.SCRIPT_GD."""
    from .adapter_godot import SEEN
    from .godot_texts import MAX_SEEN
    return SCRIPT_TEXTS.replace("@SEEN@", SEEN).replace("@MAX_SEEN@", str(MAX_SEEN))


SCRIPT_TEXTS = r'''extends Node
## Patchsmith: translation of this game (added by Patchsmith: "Restore originals" in Patchsmith removes it).
## The game has no translation tables: this script answers when the engine looks for the translation of a text that it
## is about to show. "exact": the texts as the game writes them; "templates": those composed while playing. The texts
## it does not know stay as they are and go into patchsmith-visti.json, for the next time.
## Before Godot 3.4 the engine does not ask: the texts go into its tables, the composed ones when a label shows them.
## If the game also has a small table ("tables", "files"), it is changed in memory.
## Only uses what every Godot from 3.0 on has.

class Bridge extends Translation:
	var main = null

	func _get_message(src_message):
		for table in main._tables:
			var text = table.get_message(src_message)
			if text != "":
				return text
		return main.translated(src_message)

const SEEN = "@SEEN@"
const MAX_SEEN = @MAX_SEEN@
const MAX_CACHE = 4000
const MAX_COMPOSED = 2000
''' + SCRIPT_COMMON + SCRIPT_CHANGE + r'''
var _exact = {}
var _upper = {}
var _templates = []
var _cache = {}
var _seen = {}
var _changed = false
var _asks = false
var _wait = 0.0
var _wait_labels = 0.0
var _edges = RegEx.new()
var _tags = RegEx.new()
var _new_lines = RegEx.new()
var _numbers = RegEx.new()
var _letters = RegEx.new()
var _spaces = RegEx.new()
var _bridges = []
var _shapes = {}
var _sorted = []
var _labels = {}
var _rich = {}
var _typed = {}
var _growing = {}
var _given = {}
var _composed = {}
var _composed_list = []
var _lock = Mutex.new()

func _init():
	pause_mode = PAUSE_MODE_PROCESS
	var data = _read("res://patchsmith-traduzione.json")
	if typeof(data) != TYPE_DICTIONARY:
		return
	_open_fonts(data["fonts"])
	_asks = Engine.get_version_info()["minor"] >= 4
	_edges.compile(data["edges"])
	_tags.compile(data["tags"])
	_numbers.compile(data["numbers"])
	_new_lines.compile("\\n")
	_spaces.compile("\\s+")
	# (two letters in a row; one is enough in Thai, Japanese, Chinese and Korean)
	_letters.compile("[A-Za-z\\x{c0}-\\x{24f}\\x{370}-\\x{6ff}\\x{900}-\\x{97f}\\x{1e00}-\\x{1fff}]{2}|" +
		"[\\x{e00}-\\x{e7f}\\x{3040}-\\x{30ff}\\x{3400}-\\x{9fff}\\x{ac00}-\\x{d7af}]")
	_exact = data["exact"]
	if ProjectSettings.has_setting("application/config/name"):
		var title = str(ProjectSettings.get_setting("application/config/name"))
		if not _exact.has(title):  # (the title of the window stays as it is)
			_exact[title] = title
	for t in _exact:
		_upper[t.to_upper()] = _exact[t]
	_sorted = _exact.keys()
	_sorted.sort()
	for t in data["templates"]:
		var expression = RegEx.new()
		if expression.compile(t[0]) == OK:
			_templates.append([expression, t[1], t[2], t[3]])
	var seen = _read(_folder().plus_file(SEEN))
	if typeof(seen) == TYPE_ARRAY:
		for t in seen:
			if _look(str(t), 0)[1].size():
				_seen[str(t)] = true
	var locales = [TranslationServer.get_locale()]
	for l in data["languages"]:
		if not locales.has(l):
			locales.append(l)
	if data.has("tables"):
		_change_tables(data, _exact, locales)
	for l in locales:
		var bridge = Bridge.new()
		bridge.main = self
		bridge.locale = l
		if not _asks:
			for t in _exact:
				bridge.add_message(t, _exact[t])
		TranslationServer.add_translation(bridge)
		_bridges.append(bridge)

func _ready():
	if has_method("set_process_priority"):  # (from 3.1: after the scripts of the game, before the frame is drawn)
		call("set_process_priority", 1000000)
	get_tree().connect("node_added", self, "_node_added")
	get_tree().connect("node_removed", self, "_node_removed")
	_add_all(get_tree().root)
	# (the texts prepared before this script starts)
	get_tree().root.propagate_notification(NOTIFICATION_TRANSLATION_CHANGED)

func _process(delta):
	# (.keys(): the game can add or remove labels when one changes)
	for id in _rich.keys():
		if _rich.has(id):
			_rich_text(_rich[id])
	if not _asks:
		for id in _labels.keys():
			if _labels.has(id):
				_composed_text(_labels[id])
	_wait += delta
	_wait_labels += delta
	if _wait > 10.0:
		_wait = 0.0
		_save_seen()
	if _wait_labels > 0.15:
		_wait_labels = 0.0
		for id in _labels:
			if _labels[id][0] is Label:
				_whole_text(id, _labels[id][0], _labels[id][0].text)
		for id in _rich:
			_whole_text(id, _rich[id][0], _rich[id][1])

func _node_added(node):
	if not (node is Control):
		return
	_more_letters(node)
	if node is RichTextLabel:
		if not _rich.has(node.get_instance_id()):
			_rich[node.get_instance_id()] = [node, "", ""]
	elif node is Label or node is Button:
		if not _labels.has(node.get_instance_id()):
			_labels[node.get_instance_id()] = [node, ""]

func _node_removed(node):
	_labels.erase(node.get_instance_id())
	_rich.erase(node.get_instance_id())
	_typed.erase(node.get_instance_id())

## Godot before 3.4: a text composed while playing goes into the tables when a label has it, then the label looks again.
func _composed_text(state):
	var text = state[0].text
	if text == state[1]:
		return
	state[1] = text
	if _exact.has(text) or _composed.has(text):
		return
	var output = translated(text)
	if output == text:
		return
	if _composed_list.size() >= MAX_COMPOSED:
		var old = _composed_list[0]
		_composed_list.pop_front()
		_composed.erase(old)
		for bridge in _bridges:
			bridge.erase_message(old)
	for bridge in _bridges:
		bridge.add_message(text, output)
	_composed[text] = true
	_composed_list.append(text)
	state[0].notification(NOTIFICATION_TRANSLATION_CHANGED)

## RichTextLabel does not look for a translation: its text is replaced. state: the label, the text that the game gave
## it, the text that is there now.
func _rich_text(state):
	var label = state[0]
	var rich = label.bbcode_enabled
	var now = label.bbcode_text if rich else label.text
	if now == state[2] or now.empty():
		return
	var source = now
	if state[1] != state[2] and not state[2].empty() and now.begins_with(state[2]):  # (the game added something)
		source = state[1] + now.substr(state[2].length(), now.length() - state[2].length())
	var output = translated(source)
	if output != now and _can_replace(label, rich, now):
		if rich:
			label.bbcode_text = output
		else:
			label.text = output
	state[1] = source
	state[2] = label.bbcode_text if rich else label.text

## False if the label has something that its text does not say (parts added with append_bbcode, links): it would be
## lost.
func _can_replace(label, rich, now):
	if rich:
		return _spaces.sub(_tags.sub(now, "", true), "", true) == _spaces.sub(label.text, "", true)
	return label.get_signal_connection_list("meta_clicked").empty()

## Many games write a dialogue one letter at a time, up to the length of their own text: a longer translation would
## stay cut. When the writing has stopped there, the rest appears too. Only once for each text: a game that compares
## the two numbers to go on can put its own back.
func _whole_text(id, label, text):
	var letters = label.visible_characters
	if letters <= 0:
		_typed.erase(id)
		return
	if not _typed.has(id) or _typed[id][0] != text:
		_typed[id] = [text, letters, false]
		return
	var state = _typed[id]
	if state[1] == letters and not state[2]:
		var total = label.get_total_character_count()
		var plain = _tags.sub(text, "", true)
		# (the labels of Godot 3 do not count the spaces)
		if letters < total and (letters == text.length() or letters == plain.length()
				or letters == _spaces.sub(plain, "", true).length()):
			label.visible_characters = total
			state[2] = true
	state[1] = letters

func _exit_tree():
	for bridge in _bridges:
		TranslationServer.remove_translation(bridge)
	_bridges.clear()
	_save_seen()

func translated(text):
	_lock.lock()
	var output = text
	if _cache.has(text):
		output = _cache[text]
	else:
		var r = _look(text, 0)
		output = r[0]
		# a text that grows one letter at a time: the beginning of its translation, and only the whole one is noted
		var steps = 1 + int(max(_steps(text, 1), _steps(text, 2)))
		if steps == 3:
			for i in range(1, text.length()):
				_seen.erase(text.left(i))
		elif steps > 3:
			_seen.erase(text.left(text.length() - 1))
			_seen.erase(text.left(text.length() - 2))
		if not r[1].empty():
			if _growing.size() >= MAX_CACHE:
				_growing.clear()
			_growing[text] = steps
			if steps >= 3:
				output = _beginning(text)
		for unknown in r[1]:
			var shape = _numbers.sub(unknown, "0", true)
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

## How many times this text has already grown, if it did, without its last letters.
func _steps(text, letters):
	if text.length() <= letters:
		return 0
	var before = text.left(text.length() - letters)
	return _growing[before] if _growing.has(before) else 0

## The beginning of the translation of the text that starts like this one.
func _beginning(text):
	var i = _sorted.bsearch(text)
	if i >= _sorted.size() or not _sorted[i].begins_with(text):
		return text
	var whole = _exact[_sorted[i]]
	return whole.left(int(ceil(float(whole.length()) * text.length() / _sorted[i].length())))

## [the text to show, the texts in it that are not known]
func _look(text, depth):
	if _letters.search(text) == null:
		return [text, []]
	if _exact.has(text):
		return [_exact[text], []]
	if _given.has(text):  # (a translation that a script took with tr() and now shows: it is done)
		return [text, []]
	var m = _edges.search(text)
	if m == null:
		return [text, [text]]
	var before = m.get_string(1)
	var body = m.get_string(2)
	var after = m.get_string(3)
	if body.empty():
		return [text, []]
	if _exact.has(body):
		return [before + _exact[body] + after, []]
	if _given.has(body):
		return [text, []]
	if depth < 6:
		var shape = _numbers.sub(body, "0", true)
		for list in [[_shapes[shape]] if _shapes.has(shape) else [], _templates]:  # (first the one of the last time)
			for t in list:
				if body.find(t[2]) >= 0:
					var r = _filled(t, body, depth)
					if not r.empty():
						if _shapes.size() < MAX_CACHE:
							_shapes[shape] = t
						return [before + r[0] + after, r[1]]
	if _upper.has(body):
		return [before + _upper[body].to_upper() + after, []]
	if depth < 6:
		for expression in [_new_lines, _tags, _numbers]:
			var parts = _around(expression, body)
			if parts.size() < 2:
				continue
			var output = ""
			var unknown = []
			var some = false
			for part in parts:
				var r = _look(part, depth + 1)
				output += r[0]
				unknown += r[1]
				some = some or r[0] != part
			# (lines are texts of their own; the pieces of a sentence are translated all or none)
			if unknown.empty() or (some and body.find("\n") >= 0):
				return [before + output + after, unknown]
	return [text, [body]]

func _filled(t, body, depth):
	var m = t[0].search(body)
	if m == null:
		return []
	var output = t[1]
	var unknown = []
	for i in range(1, m.get_group_count() + 1):
		var value = m.get_string(i)
		var r = _look(value, depth + 1)
		if t[3] and not r[1].empty():
			return []
		output = output.replace("{" + str(i - 1) + "}", r[0])
		if value.strip_edges().find(" ") >= 0:  # (one word alone is often a name written by the player)
			unknown += r[1]
	return [output, unknown]

## the text cut into what the expression finds and what is around it
func _around(expression, text):
	var output = []
	var start = 0
	for m in expression.search_all(text):
		if m.get_start() > start:
			output.append(text.substr(start, m.get_start() - start))
		output.append(m.get_string())
		start = m.get_end()
	if start < text.length():
		output.append(text.substr(start, text.length() - start))
	return output

func _folder():
	return OS.get_executable_path().get_base_dir()

func _save_seen():
	if not _changed:
		return
	var f = File.new()
	if f.open(_folder().plus_file(SEEN), File.WRITE) == OK:
		_lock.lock()
		f.store_string(to_json(_seen.keys()))
		_changed = false
		_lock.unlock()
		f.close()
'''
