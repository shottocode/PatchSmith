"""The texts of a Ren'Py game that its developer did not mark for translation with _("...").

The engine looks for the translation of everything it draws, marked or not: a pair "old, new" is enough, and one whose
text is never drawn does no harm. So the code of the game stays as it is, and here are only looked for the texts that
it shows:
- given straight to the engine: renpy.notify("..."), renpy.input("..."), Confirm("..."), text ("a" if x else "b");
- kept in the data of the game: whole sentences, and the short ones (names of objects, titles...) only if something
  says that they are shown: a screen with that variable ("text quest.title"), the name of the variable or of the
  parameter ("title"), a sentence next to them (Item("Old rope", "A rope that has seen better days."));
- the characters' names made of ordinary words ("Mom", "Old Man") or in another alphabet; "Eileen" stays as it is.
What the code puts together while playing ("You have %d coins." % coins) is only counted.
The words that the game compares with what the player types (answers) are also found here: see typed_words.

Nothing is run: the code is divided into words, brackets and strings. It is also that of Python 2, and the lines of the
screens, which are not Python: that is why Python's own reader is not used.
"""
import ast
import collections
import re

from . import typed_words
from .names import foreign, ordinary
from .rpgmaker_plugins import is_sentence

# a Python string, written so that a missing quote is found right away (no repeated attempts)
PYTHON_STRING = re.compile(
    r"[uUbBrRfF]{0,2}(?:'''[^\\']*(?:(?:\\.|'(?!''))[^\\']*)*'''|\"\"\"[^\\\"]*(?:(?:\\.|\"(?!\"\"))[^\\\"]*)*\"\"\""
    r"|'[^\\'\n]*(?:\\.[^\\'\n]*)*'|\"[^\\\"\n]*(?:\\.[^\\\"\n]*)*\")", re.S)
_TOKEN = re.compile(r"(?P<space>(?:[ \t\r\f]|\\\n)+|#[^\n]*)|(?P<line>\n)|(?P<number>\d[\w.]*)|"
                    r"(?P<name>[^\W\d]\w*(?:\.[^\W\d]\w*)*)|(?P<op>[=!<>+*/%|&-]=|.)", re.S)

# the functions that show a text: {name: (position of the text, its name)}; None: any position, in lists too
_SHOW_WORDS = {"notify": (0, "message"), "Notify": (0, "message"), "input": (0, "prompt"), "Confirm": (0, "prompt"),
               "confirm": (0, "message"), "Text": (0, "text"), "text": (0, "text"), "textbutton": (0, "label"),
               "label": (0, "label"), "say": (1, "what"), "Tooltip": (0, "default"), "yesno_prompt": (1, "message"),
               "yesno_screen": (0, "message"), "narrator": (0, "what"), "centered": (0, "what"),
               "vcentered": (0, "what"), "extend": (0, "what"), "display_menu": None, "menu": None}
# functions whose texts are for the developer, or for the engine
_IGNORED_WORDS = set(
    "print open file load loadable Image Movie Frame Solid image Crop compile match search sub "
    "findall finditer split rsplit join strip lstrip rstrip startswith endswith find index count encode decode getattr "
    "setattr hasattr delattr register_channel register_statement play queue stop jump call has_label Jump Call Play "
    "Queue Stop OpenURL Language change_language music_start eval exec classify archive documentation pattern "
    "testcase style_prefix seen_label has_image get_screen hide_screen Hide getLogger import_module".split())
# ... but interface.error("The file can't be saved.") is for the player
_LOG = re.compile(
    r"^(?:(?:.*\.)?(?:log|logger|logging|console|renpy)\.)?(?:log|debug|info|warning|warn|error|write_log)$")
_IGNORED_STATEMENT_WORDS = {"raise", "assert", "import", "from", "print", "testcase", "play", "queue", "stop", "voice",
                            "jump", "image"}
_KEYWORDS = set("and or not in is if elif else for while return lambda yield print del with as assert raise import "
                "from pass break continue global nonlocal try except finally def class None True False".split())
_STRING_METHODS = {"strip", "title", "capitalize", "lower", "upper", "format", "replace", "split", "join", "copy"}
# what is done to a typed word before it is compared with the answer
_SAME_WORD = {"strip", "lstrip", "rstrip", "title", "capitalize", "lower", "upper", "casefold", "swapcase", "replace",
              "split"}
_MARKS = {"_", "__", "___", "_p", "__p"}  # the marked texts are read on their own (see adapter_renpy.marked_strings)
_CALLING_WORDS = {"Function"}  # Function(renpy.notify, "Saved"): the function and what it is given
_TYPED_WORDS = {"VariableInputValue", "ScreenVariableInputValue", "LocalVariableInputValue", "FieldInputValue",
                "DictInputValue"}  # the value of an input of a screen
_SET_WORDS = {"SetVariable", "SetScreenVariable", "SetLocalVariable", "SetField", "SetDict"}
# the last word of a variable or parameter that holds a text for the player
_TEXT_WORDS = set("title titles label labels caption captions text texts message messages msg desc description "
                  "descriptions tooltip tooltips hint hints prompt prompts subtitle heading header blurb summary "
                  "objective objectives goal goals dialogue dialog line lines quote quotes question questions answer "
                  "answers info note notes bio lore".split())
_NAME_WORDS = {"name", "names", "fullname", "nickname", "surname", "displayname"}
# variables of the engine and of the tools
_OWN = re.compile(r"(?:store\.)?(?:config|build|audio|renpy|style|preferences|_preferences|im|layout|theme)\.")

_CODE = re.compile(r"\brenpy\.\w+\(|\bself\.\w|[=!]=|\w\(\)|\blambda\b|</?\w+>|"
                   r"\\[dwsb]|\(\?[:P=!]|%\(\w+\)\w*[/\\]|^[\w.-]+/")
_NOT_A_LABEL = re.compile(r"_|://|^[#@$&]|^\S*[/\\=<>|]\S*$|^\S*[a-z][A-Z]\S*$|^\S*\.\S+$")
_WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")
_CODES = re.compile(r"\{\{|\[\[|\{[^{}]*\}|\[[^\[\]]*(?:\[[^\[\]]*\][^\[\]]*)*\]")
_FORMAT = re.compile(r"%(?:\([^)]*\))?[-+0# ]*\d*(?:\.\d+)?[sdifxXcr]|\{[^{}]*\}")

# a text found in the code. level: SHOWN, DATA, BUILT (put together while playing) or MARKED (by the developer); call:
# the function it is given to and its position; targets: the variables and parameters it ends up in, the nearest first;
# near: next to a sentence
Piece = collections.namedtuple("Piece", "text level call position targets near")
SHOWN, DATA, BUILT, MARKED = 1, 2, 3, 4


def plain(text):
    """A text without the codes of the engine."""
    return " ".join(_CODES.sub(" ", text).split())


def sentence(text):
    """True for a whole sentence: nothing in a game is looked up by one."""
    shown = plain(text)
    if _CODE.search(shown):
        return False
    return is_sentence(shown) or shown[:1].isupper() and " " in shown and shown[-1] in ".!?\u2026" and "_" not in shown


def label(text):
    """True if a short text may be one for the player: "Old rope", not "old_rope", "ropeItem" or "left"."""
    shown = plain(text)
    return 1 < len(shown) <= 80 and bool(_WORD.search(shown)) and not _CODE.search(shown) and \
        not _NOT_A_LABEL.search(shown) and (shown[0].isupper() or not shown[0].isalpha() and " " in shown)


def _value(string):
    """(text, letters before the quotes) of a Python string; the text is None if it can't be read."""
    prefix = string[:3].split(string[-1])[0].lower()
    if "b" in prefix:
        return None, prefix
    if "f" in prefix:
        string = string[len(prefix):]
    try:
        return ast.literal_eval(string), prefix
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None, prefix


# what cannot be at the start of a line inside brackets: one of those before was not closed (or not read as it should)
_STATEMENT = re.compile(r"[ \t]*(?:(?:def|class|return|import|raise|with|while|try|pass|break|continue|global|del)\b|"
                        r"(?:define|default|label|screen|init|image|style|transform)[ \t]+"
                        r"(?!(?:if|else|in|is|and|or|not|for)\b)\w)")
MAX_LOOP = 500  # pieces of code after the "in" of a for


def tokens(source):
    """[(kind, value, position after it)]: "text" (value: (text, True if it is one of the f"..." strings)), "name",
    "number", "op" and "line" (the end of a statement: those inside brackets are left out)."""
    output, pos, depth = [], 0, 0
    while pos < len(source):
        m = PYTHON_STRING.match(source, pos)
        if m:
            text, prefix = _value(m.group())
            pos = m.end()
            if output and output[-1][0] == "text" and output[-1][1][0] is not None and text is not None:
                before = output.pop()[1]  # "one " "two": a single text
                output.append(("text", (before[0] + text, before[1] or "f" in prefix), pos))
            else:
                output.append(("text", (text, "f" in prefix), pos))
            continue
        m = _TOKEN.match(source, pos)
        pos, kind, value = m.end(), m.lastgroup, m.group()
        if kind == "line" and depth and _STATEMENT.match(source, pos):
            depth = 0
        if kind == "space" or kind == "line" and depth:
            continue
        if kind == "op":
            depth = max(0, depth + (value in "([{") - (value in ")]}"))
        output.append((kind, value, pos))
    return output


def simple_expression(source, pos=0):
    """The expression of a screen that starts at pos ('quest.title', '("a" if x else "b")'): the engine ends it where
    the next property starts."""
    while source[pos:pos + 1] in (" ", "\t"):
        pos += 1
    end, depth, expecting = pos, 0, True
    for kind, value, after in tokens(source[pos:]):
        if not depth:
            joined = kind == "op" and value in ".([" if not expecting else kind != "op" or value in "([{-"
            if not joined:
                break
        expecting = kind == "op" and value in ".-" and not depth
        depth += (kind == "op" and value in ("(", "[", "{")) - (kind == "op" and value in (")", "]", "}"))
        end = pos + after
    return source[pos:end]


class _Frame:
    """An open bracket: what it belongs to, and the texts found in it. menu: it is inside a list of choices, where a
    text is followed by its value: [("Pay the full price.", "pay"), ...]."""

    def __init__(self, bracket, call, shown, ignored, targets, menu):
        self.bracket, self.call, self.shown, self.ignored, self.menu = bracket, call, shown, ignored, menu
        self.targets, self.position, self.key, self.first, self.pieces = targets, 0, None, None, []
        self.marked = None

    def given(self):
        """(function, position) of what is here now: Function(renpy.notify, "Saved!") is as renpy.notify("Saved!")."""
        if self.call in _CALLING_WORDS and self.position and self.first:
            return self.first, self.position - 1
        return self.call, self.position

    def shows(self):
        """True if what is here now ends up on the screen."""
        if self.shown:
            return not (self.menu and self.bracket == "(" and not self.call and self.position)
        call, position = self.given()
        where, name = _SHOW_WORDS.get(call) or (None, None)
        return name is not None and (self.key == name if self.key else position == where)


class Collector:
    """What the code of a game says: 'pieces' (see Piece), 'drawn' the variables that the screens show, 'inserted'
    those inside a text ("[title]"), 'flows' [(variable, those its value comes from)], 'parameters' {function:
    names}, 'typed' the variables written by the player (their name). For answers(), with the whole names of the
    variables ("quest.title") and the values as _operand gives them: 'given' {(variable, its value)}, 'compared'
    {(value, value)}; 'joined' the variables put together with a text ("Hello " + name)."""

    def __init__(self):
        self.pieces, self.drawn, self.inserted, self.flows, self.parameters = [], set(), set(), [], {}
        self.typed, self.given, self.compared, self.joined = set(), set(), set(), set()

    def extend(self, other):
        self.pieces += other.pieces
        self.drawn |= other.drawn
        self.inserted |= other.inserted
        self.typed |= other.typed
        self.given |= other.given
        self.compared |= other.compared
        self.joined |= other.joined
        self.flows += other.flows
        self.parameters.update(other.parameters)

    def screen(self, expression):
        """The expression a screen shows as a text."""
        found = tokens(expression)
        self._read(found, shown=True)
        self.drawn |= _variables(found)

    def loop(self, variable, expression):
        """for variable in expression."""
        self.flows.append((variable, _variables(tokens(expression))))

    def code(self, source, expression=False):
        """A piece of code, or a line of a screen. expression: only a value, without what it is for."""
        if "\"" in source or "'" in source or "=" in source or "for " in source or "def " in source or " in " in source:
            self._read(tokens(source), expression=expression)

    def _comparisons(self, found):
        """The values that a piece of code compares, and those it gives to a variable (see answers)."""
        if not any(kind == "op" and value in ("==", "!=", "=", "%", "+") or kind == "name" and value in ("in", "format")
                   or kind == "text" and value[1] for kind, value, _ in found):
            return
        start, value_of, previous = 0, True, ("line", "\n")
        joined = {}  # {where a statement, or its value, starts: where the last text put together in it ends}
        for i, (kind, value, _) in enumerate(found):
            if kind == "line":
                start, value_of = i + 1, True
            elif value == "=" and value_of:
                start, value_of = i, False
            elif kind == "text":
                first, last = i, i
                if previous[1] == "(" and [t[1] for t in found[i + 1:i + 2]] == [")"]:  # _("Hello ") + name
                    first, last = i - 1 - (i > 1 and found[i - 2][1] in _MARKS), i + 1
                following = [t[1] for t in found[last + 1:last + 3]]
                if (value[1] or following[:1] in (["+"], ["%"]) or following == [".", "format"]
                        or first and found[first - 1][1] == "+") and last >= joined.get(start, 0):
                    # (once: a statement can be a table with thousands of them)
                    joined[start] = _end(found, last)
                if value[1] and value[0]:
                    self.joined.update(n.split(".")[-1] for n in _IN_BRACES.findall(value[0]))
            # (after a name, a bracket is that of a call or of an index)
            if previous[0] != "text" and previous[1] not in (".", ")", "]") and not (
                    previous[0] == "name" and previous[1] not in _KEYWORDS and value in ("(", "[")):
                left, end = _operand(found, i)
                following = [t[1] for t in found[end:end + 2]] if left else ()
                if following[:1] == ["="] and left[0] == "name" and previous[1] in ("\n", "$", "define", "default"):
                    right, after = _operand(found, end + 1)
                    if right and (right[0] == "input" or after >= len(found) or found[after][0] == "line"):
                        self.given.add((left[1], right))
                elif following[:1] in (["=="], ["!="], ["in"]) or following == ["not", "in"]:
                    right, after = _operand(found, end + 1 + (following[0] == "not"))
                    if right and not left[0] == right[0] == "text":
                        self.compared.add((left, right))
            previous = (kind, value)
        for start, end in joined.items():
            self.joined |= _variables(found[start:end])

    def _read(self, found, shown=False, expression=False):
        self._comparisons(found)
        stack, start, function, kind_, previous = [], 0, None, "", ("line", "\n", 0)
        targets, statement = (), ""
        for i, token in enumerate(found):
            kind, value = token[0], token[1]
            following = found[i + 1][:2] if i + 1 < len(found) else ("line", "\n")
            frame = stack[-1] if stack else None
            if kind == "line":
                while stack:  # (a bracket never closed)
                    self._close(stack.pop())
                targets, statement, start, frame = (), "", i + 1, None
            elif kind == "name":
                if not stack and previous[0] == "line" or previous[:2] == ("op", "$"):
                    statement = value
                if value in ("def", "class") and following[0] == "name" or \
                        value in ("screen", "label") and statement == value and following[0] == "name":
                    self._definition(found, i, value, kind_)
                    function = following[1] if value == "def" else function
                    kind_ = following[1] if value == "class" else kind_
                elif value == "return" and function:
                    targets = (function,)
                    self.flows.append((function, _variables(found[i + 1:_end(found, i)])))
                elif value == "for" and not (stack and stack[-1].ignored):
                    k = next((k for k in range(i + 1, min(i + 30, len(found))) if found[k][1] == "in"), None)
                    if k:
                        sources = _variables(found[k + 1:_end(found, k, loop=True)])
                        self.flows += [(name, sources) for name in _variables(found[i + 1:k])]
            elif kind == "op":
                if value in ("(", "[", "{"):
                    stack.append(self._open(value, previous, frame, targets, shown, statement))
                elif value in (")", "]", "}") and stack:
                    self._close(stack.pop())
                    # _("You have %d coins") % coins: the engine is given the whole sentence, which it does not know
                    if frame.marked and following in (("op", "%"), ("op", "."), ("op", "+")):
                        self.pieces.append(Piece(frame.marked, BUILT, None, 0, (), False))
                elif value == "," and frame:
                    frame.position, frame.key = frame.position + 1, None
                elif value == "=" and frame and previous[0] == "name":
                    frame.key = previous[1]
                elif value in ("=", "+=") and not frame:
                    names = [t[1] for t in found[start:i] if t[0] == "name" and t[1] not in _KEYWORDS
                             and t[1] not in ("define", "default")]
                    if names and all(t[0] == "name" or t[0] == "op" and t[1] in "$,()" for t in found[start:i]):
                        targets = ("\0",) if _OWN.match(names[-1]) else tuple(n.split(".")[-1] for n in names)
                        sources = _variables(found[i + 1:_end(found, i)])
                        self.flows += [(t, sources) for t in targets if sources]
            elif kind == "text" and value[0]:
                self._text(value, previous, following, frame, targets, statement, shown, expression and len(found) == 1)
            if kind == "name" and frame and frame.position == 0 and frame.first is None:
                frame.first = value.split(".")[-1]
            previous = token
        while stack:
            self._close(stack.pop())

    def _definition(self, found, i, value, outer):
        """def name(self, title, text), screen name(title): the names of the parameters (of __init__: of the class)."""
        name, k = found[i + 1][1], i + 2
        if value == "class" or found[k:k + 1] and found[k][1] != "(":
            return
        names, depth = [], 0
        while k < len(found):
            kind, word = found[k][0], found[k][1]
            depth += (kind == "op" and word in ("(", "[", "{")) - (kind == "op" and word in (")", "]", "}"))
            if not depth:
                break
            if depth == 1 and kind == "name" and found[k - 1][1] in ("(", ","):
                names.append(word)
            k += 1
        self.parameters[outer if name == "__init__" and outer else name] = [n for n in names if n != "self"]

    def _open(self, bracket, previous, frame, targets, shown, statement):
        before = previous[1].split(".")[-1] if previous[0] == "name" and previous[1] not in _KEYWORDS else None
        call = before if bracket == "(" else None
        ignored = bool(frame and frame.ignored) or statement in _IGNORED_STATEMENT_WORDS and call not in _SHOW_WORDS \
            or targets == ("\0",)
        if bracket == "[" and (before or previous[1] in (")", "]")):  # names["Old Man"]: looked up, not shown
            ignored = True
        if call and (call in _IGNORED_WORDS or _LOG.match(previous[1])
                     or re.search(r"(?:Error|Exception|Warning)$", call)):
            ignored = True
        if call == "input":
            self.typed.update(t for t in targets if isinstance(t, str) and t != "\0")
        choices = call in _SHOW_WORDS and _SHOW_WORDS[call] is None
        inside = choices or not call and bool(frame.shows() if frame else shown)
        outer = frame.targets if frame else targets
        if frame and frame.key:
            outer = (frame.key.split(".")[-1],) + outer
        elif frame and frame.call:
            outer = ((frame.call, frame.position),) + outer
        return _Frame(bracket, call, inside, ignored, outer, choices or bool(frame and frame.menu and not call))

    def _close(self, frame):
        near = any(p.level != SHOWN and sentence(p.text) for p in frame.pieces)
        for p in frame.pieces:
            self.pieces.append(p._replace(near=near and len(frame.pieces) < 30))

    def _text(self, value, previous, following, frame, targets, statement, shown, alone):
        text, built = value
        if frame and frame.call in ("_", "_p"):
            frame.marked = text
        if frame and (frame.ignored or frame.call in _MARKS):
            if not frame.ignored and frame.call in ("_", "_p"):  # where it goes: a sentence may show it as a value
                self.pieces.append(Piece(text, MARKED, None, 0, frame.targets, False))
            return
        if not frame and (statement in _IGNORED_STATEMENT_WORDS or targets == ("\0",)):
            return
        if previous[1] in ("==", "!=", "in", "is") or following[1] in ("==", "!=", "in", "not") or \
                following == ("op", "[") or frame and frame.bracket == "{" and following[1] == ":" and \
                not sentence(text) and not label(text):
            return
        if not frame and not shown and not alone and \
                previous[1] not in ("=", "+=", "return", "else", "or", "and", "if", "+", ",", "%"):
            return  # a text on its own (the explanation of a function), or after a word of a screen
        level = SHOWN if (frame.shows() if frame else shown) else DATA
        call, position = frame.given() if frame else (None, 0)
        if call in _TYPED_WORDS:
            self.typed.add(text)
            owner = frame.first if call in ("FieldInputValue", "DictInputValue") else None
            self.given.add(("%s.%s" % (owner, text) if owner and owner != "store" else _whole_name(text),
                            ("input", None)))
            return
        if level == DATA and not sentence(text) and (call == "input" or frame and frame.menu and frame.bracket == "("):
            return  # the name proposed to the player; the value of a choice
        if call in _SET_WORDS:
            if not position:
                frame.first = text  # the name of the variable
                return
            targets = (frame.first,) if frame.first else ()
        elif frame:
            targets = frame.targets
            if frame.key:
                targets = (frame.key.split(".")[-1],) + targets
            elif call:
                targets = ((call, position),) + targets
        if following == ("op", "%") or following == ("op", ".") or built or "+" in (previous[1], following[1]):
            level = BUILT if level == SHOWN or sentence(_FORMAT.sub(" it ", text)) else 0
        if level:
            piece = Piece(text, level, call, position, targets, False)
            (frame.pieces if frame else self.pieces).append(piece)


def _whole_name(name):
    return name[6:] if name.startswith("store.") else name


_IN_BRACES = re.compile(r"\{\s*([^\W\d]\w*(?:\.\w+)*)")
MAX_OPERAND = 400  # pieces of code of a list of answers, or of what is given to an input


def _operand(found, i, inside=0):
    """((kind, value), position after it) of a value that can be one of the two sides of a comparison: ("text", (texts))
    for "lantern" and ["lantern", "lamp"], ("name", variable) also for name.strip().lower(), ("input", None) for what
    the player types; (None, i) for anything else."""
    limit, start = min(len(found), i + MAX_OPERAND), i

    def closed(k):
        """The position after the bracket that is opened at k, or None."""
        depth = 0
        for k in range(k, limit):
            if found[k][0] == "op":
                depth += (found[k][1] in ("(", "[", "{")) - (found[k][1] in (")", "]", "}"))
            if not depth or found[k][0] == "line":
                return k + 1 if not depth else None
        return None
    if i >= limit or inside > 3:
        return None, start
    kind, value = found[i][:2]
    called = [t[1] for t in found[i + 1:i + 2]] == ["("]
    if kind == "text" and value[0] is not None and not value[1]:
        output, i = ("text", (value[0],)), i + 1
    elif kind == "op" and value in ("(", "[", "{"):
        texts, i = [], i + 1
        while i < limit and (found[i][0] == "text" and found[i][1][0] is not None or found[i][1] == ","):
            texts += [found[i][1][0]] if found[i][0] == "text" else []
            i += 1
        if i >= limit or not texts and value != "(":
            return None, start
        output = ("text", tuple(texts))
        if not texts:  # (answer.lower())
            output, i = _operand(found, i, inside + 1)
        if not output or i >= limit or found[i][1] not in (")", "]", "}"):
            return None, start
        i += 1
    elif kind == "name" and called and value in ("str", "_", "renpy.input"):
        if value == "renpy.input":
            output, i = ("input", None), closed(i + 1)
        else:
            output, i = _operand(found, i + 2, inside + 1)
            i = i + 1 if output and i < limit and found[i][1] == ")" else None
        if not i:
            return None, start
    elif kind == "name" and value not in _KEYWORDS:
        parts = value.split(".")
        if called and len(parts) > 1 and parts[-1] in _SAME_WORD:
            del parts[-1]
            i = closed(i + 1)
        else:
            i = None if called else i + 1
        output = ("name", _whole_name(".".join(parts)))
        if not i:
            return None, start
    else:
        return None, start
    while i + 2 < limit and found[i][1] == "." and found[i + 1][1] in _SAME_WORD and found[i + 2][1] == "(":
        i = closed(i + 2)
        if not i:
            return None, start
    if i < limit and found[i][1] in (".", "[", "(", "+", "%"):
        return None, start
    return output, i


def _end(found, i, loop=False):
    """The position where a statement ends (loop: also at the ":" of a for)."""
    depth = 0
    for k in range(i + 1, min(len(found), i + MAX_LOOP) if loop else len(found)):
        if found[k][0] == "op":
            depth += (found[k][1] in ("(", "[", "{")) - (found[k][1] in (")", "]", "}"))
        if depth < 0 or found[k][0] == "line" or loop and not depth and found[k][1] in (":", "if"):
            return k
    return min(len(found), i + MAX_LOOP) if loop else len(found)


def _variables(found):
    """The variables in a piece of code, each one by its last name ("quest.title": title); not what is only looked at
    to choose ("a if here else b", names[here])."""
    output, skip, brackets = set(), False, []
    for i, (kind, value, _) in enumerate(found):
        if kind == "op" and value in ("(", "[", "{"):
            brackets.append(value == "[" and i and (found[i - 1][0] == "name" or found[i - 1][1] in (")", "]")))
        elif kind == "op" and value in (")", "]", "}"):
            del brackets[-1:]
        elif any(brackets):
            continue
        elif kind == "name" and value in ("if", "else"):
            skip = value == "if"
        elif kind == "name" and not skip and value not in _KEYWORDS:
            parts = [p for p in value.split(".") if p not in ("items", "values", "keys", "get", "self", "store")]
            if len(parts) > 1 and parts[-1] in _STRING_METHODS and found[i + 1:i + 2] and found[i + 1][1] == "(":
                del parts[-1]  # name.strip(): name
            if parts:
                output.add(parts[-1])
    return output - {"enumerate", "range", "sorted", "zip", "list", "len", "reversed", "random", "choice", "str", "int",
                     "_", "__", "min", "max", "renpy"}


def _words(name):
    return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+", name)]


def settle(code, characters, speaking, texts, common):
    """(texts to translate, variables whose value is translated, number of texts put together while playing) of a whole
    game. code: its Collector; characters: {variable: name} (see adapter_renpy.Texts); speaking: the names written on
    the spot ("Stranger" "Hello"); texts: what the game shows, to know the variables inside; common: the words in
    lowercase of its dialogues, and those for people without a name."""
    drawn, inserted = set(code.drawn), set(code.inserted)
    for t in texts:
        inserted |= inside(t)
    for group in (drawn, inserted):
        for _ in range(6):
            more = {s for name, sources in code.flows if name in group for s in sources} - group
            if not more:
                break
            group |= more
    named = {n[0].split(".")[-1] for n in characters.values() if isinstance(n, tuple) and len(n) == 1}
    output, translated, built = {}, set(), 0

    def names_of(piece):
        """The variables and parameters a text ends up in."""
        for t in piece.targets:
            if isinstance(t, tuple):
                known = code.parameters.get(t[0]) or []
                if t[1] < len(known):
                    yield known[t[1]]
            else:
                yield t

    for p in code.pieces:
        targets = list(names_of(p))
        if p.level == BUILT:
            built += 1
            continue
        if p.level == MARKED:
            translated.update(targets)
            continue
        shown = plain(p.text)
        if not any(c.isalpha() for c in shown):
            continue
        words = {w[-1] for w in map(_words, targets[:1]) if w}
        name = bool(words & _NAME_WORDS) or bool(named & set(targets))
        seen = p.level == SHOWN or p.call in characters and not p.position or bool(drawn & set(targets))
        if sentence(p.text):
            good = True
        elif foreign(shown):
            good = True
        elif not label(p.text):  # ("on" in text ("on" if sound else "off"), but not the name of a screen or style)
            good = p.level == SHOWN and not re.search(r"^\w*_\w*$", p.text)
        elif name or not seen and inserted & set(targets):  # (it may be a person: "Rose")
            good = ordinary(plain(p.text), common) or p.near and " " in shown
        else:
            good = seen or p.near or bool(words & _TEXT_WORDS)
        if good:
            output[p.text] = True
            translated.update(targets)
    for t in list(characters.values()) + list(speaking):
        if isinstance(t, str) and any(c.isalpha() for c in plain(t)) and ordinary(plain(t), common):
            output[t] = True
    for _ in range(6):  # what takes its value from them: context = intro("maid"), and then "[context]"
        more = {name for name, sources in code.flows if translated & set(sources)} - translated
        if not more:
            break
        translated |= more
    typed = set(code.typed)  # what the player wrote is not to be translated, even if an object has the same name
    for _ in range(3):
        typed |= {name for name, sources in code.flows if typed & set(sources)}
    return list(output), translated & inserted - typed, built


def answers(code, characters, speaking, texts, speakers=()):
    """(the words that the player has to type, the variables they are in) of a whole game: what the code compares with
    what the player typed. Not what is compared with their own name: a variable called so, or that the game shows.
    code, characters, speaking, texts: as for settle; speakers: the expressions of who says the dialogues."""
    typed = {name for name, value in code.given if value[0] == "input"}
    typed -= {name for name, value in code.given if value == ("name", "_return")}  # (also the choices of a screen)
    if not typed and not any(("input", None) in pair for pair in code.compared):
        return [], set()
    shown = code.drawn | code.inserted | code.joined
    for t in [*texts, *characters.values()]:
        if isinstance(t, tuple):  # (the name of a character, kept in a variable)
            shown.add(t[-1].split(".")[-1])
        elif isinstance(t, str) and ("[" in t or "%(" in t):
            shown.update(n.split(".")[-1] for n in _ANY_INSIDE.findall(t))
    for found in map(tokens, speakers):  # "[mc]" "Hello", Character(mc) "Hello"
        shown |= _variables(found)
        shown.update(n.split(".")[-1] for kind, value, _ in found if kind == "text" and value[0]
                     for n in _ANY_INSIDE.findall(value[0]))
    for name in {n for n, _ in code.given} | {n for n, _ in code.flows if isinstance(n, str)}:
        if name.split(".")[-1].lower().endswith(("name", "names")):
            shown.add(name.split(".")[-1])
    for _ in range(6):
        more = {s for name, sources in code.flows if name in shown for s in sources} - shown
        if not more:
            break
        shown |= more
    copies, values = [], collections.defaultdict(set)
    for name, (kind, value) in code.given:
        if kind == "name":
            copies.append((name, value))
        elif kind == "text":
            values[name].update(value)
    of_player = {n for n in typed if n.split(".")[-1] in shown}
    for group in (typed, of_player):
        for _ in range(4):
            group.update(name for name, source in copies if source in group)
    typed -= of_player
    names = {plain(n).casefold() for n in [*characters.values(), *speaking] if isinstance(n, str)}
    words, variables = {}, set()
    for pair in sorted(code.compared, key=repr):
        for (kind, name), (other, value) in (pair, pair[::-1]):
            if kind == "input" or kind == "name" and name in typed:
                if other == "name" and value not in typed:
                    variables.add(value.split(".")[-1])
                    value = sorted(values.get(value, ()))
                elif other != "text":
                    continue
                # (the word proposed in the input is there to be changed)
                words.update((w, True) for w in (typed_words.answer(t, names) for t in value
                                                 if t not in values.get(name, ())) if w)
    return list(words), variables if words else set()


_ANY_INSIDE = re.compile(r"(?:\[|%\()\s*([^\W\d]\w*(?:\.\w+)*)")
# "[name]", "[quest.title]", "[items[0].name]"; not those that already say how ("[name!u]", "[coins:03]")
_INSIDE = re.compile(r"(?<!\[)\[([^\W\d]\w*(?:\.[^\W\d]\w*|\[[^\[\]]*\])*)\]")


def _last_name(expression):
    return re.sub(r"\[[^\[\]]*\]", "", expression).split(".")[-1]


def inside(text):
    """The variables that a text shows, by their last name: "I found [item.name]" -> {"name"}."""
    return {_last_name(m) for m in _INSIDE.findall(text.replace("[[", "\0"))} if "[" in text else set()


def with_values(text, variables):
    """A text that also asks the engine for the translation of the variables in it: "[item.name]" -> "[item.name!t]"."""
    if "[" not in text:
        return text
    return _INSIDE.sub(lambda m: "[%s!t]" % m.group(1) if _last_name(m.group(1)) in variables else m.group(),
                       text.replace("[[", "\0\0")).replace("\0\0", "[[")
