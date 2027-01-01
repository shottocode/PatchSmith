"""The texts a web game shows, read from its JavaScript and its pages: also those it puts together while playing.

    el.textContent = "Coins: " + coins;            "Coins: {0}"
    log(`You bought the ${item} for ${price}.`);   "You bought the {0} for {1}."
    t("{0} hits left", hits);                      "{0} hits left"
    "You are " + (rich ? "rich" : "poor");         "You are rich", "You are poor"
    box.innerHTML = "<h2>Rules</h2><p>Draw</p>";   "Rules", "Draw"

None of these is on the screen as it is written in the code. A text with values goes to the translator whole, with {0},
{1}... in their place; the script in the page (injector.js) recognizes it while the game runs, by the expressions made
here (see rules), and puts the values in the translation. A text read by mistake does no harm: it never appears.
"""
import collections
import html as html_lib
import re

from . import adapter_webui as web

VALUE = "\0"  # in a text just read: what is known only while playing
MAX_TEXT = 600  # characters of a text that is not HTML
MAX_VARIANTS = 8  # of a text with words chosen on the spot; beyond it, they count as values
MAX_BRANCHES = 12  # expressions kept waiting, in a parenthesis, for the one that closes it

# --- the expressions of the JavaScript -----------------------------------------------------------------------------

_UI_FUNCTIONS = web._UI_FUNCTIONS | {"html", "append", "prepend", "insertAdjacentHTML", "createTextVNode"}
_UI_KEYS = web._UI_KEYS | {"children", "innerHTML", "textContent", "innerText"}
# names whose strings are never a text, when a value is put in them: style, names of files and of other things
_CODE_NAMES = {"className", "class", "id", "src", "href", "cssText", "style", "transform", "filter", "background",
               "font", "cursor", "type", "key", "d", "viewBox", "path", "url", "fontFamily", "animation", "transition",
               "border"}
_CONSOLE = {"log", "warn", "error", "info", "debug", "assert", "trace", "group"}
_ERROR = re.compile(r"[A-Z]\w*Error$|Error$")  # (showError("Not enough gold") is for the player)
_BEFORE_EXPRESSION = web._WORDS_BEFORE_REGEX | {"const", "let", "var", "extends", "default", "if", "while", "for"}
_CLOSED_BY = {")": "(", "]": "[", "}": "{"}

_START, _INSIDE, _DONE = range(3)  # an operand has to start, goes on (after "." or "*"), is complete


class _Level:
    """An open bracket: the operands of the expression being read in it, and what its strings are for."""
    __slots__ = ("opened", "use", "operands", "state", "context", "carried", "waiting", "sign")

    def __init__(self, opened, use=None, grouped=False):
        self.opened, self.use = opened, use  # use: "ui", "hidden" or "never" for the arguments of certain functions
        self.operands, self.state = [], _START
        self.context = self.carried = False  # see _context; carried: the one of "x = a ? ... : ..."
        self.waiting = [] if grouped else None  # [(sign before, operands, context)] of a parenthesis inside a text
        self.sign = None  # what comes before the expression: "?", ":"...


def _context(history, level):
    """What the text that starts here is for: True if it is certainly shown, None if it certainly is not, "never" for
    a message to who writes the game, "code" for a style or a name, False if it can't be told."""
    recent = [None] * (4 - len(history)) + list(history)
    if recent[3] == ("punct", "=") and recent[2] == ("punct", "+"):  # el.innerHTML += "..."
        recent = [None] + recent[:2] + recent[3:]
    name = recent[2][1] if recent[2] and recent[2][0] in ("word", "string") else None
    if recent[3] == ("punct", "=") and name:
        return True if recent[1] == ("punct", ".") and name in web._UI_PROPERTIES else \
            "code" if name in _CODE_NAMES else False
    if recent[3] == ("punct", ":") and name:
        return True if name in _UI_KEYS else "code" if name in _CODE_NAMES else False
    if level.use and recent[3] in (("punct", "("), ("punct", ","), ("punct", "[")):
        return {"ui": True, "hidden": None}.get(level.use, level.use)
    return False


def _use(history):
    """What the arguments of the function that is being called are for (see _Level.use)."""
    if not history or history[-1][0] != "word":
        return None
    word = history[-1][1]
    if _ERROR.match(word):
        return "never"
    if word in _CONSOLE and list(history)[-3:-1] == [("word", "console"), ("punct", ".")]:
        return "never"
    return None if word in _CONSOLE else web._bracket(word, _UI_FUNCTIONS)  # (log(...) may be the story of the game)


def expressions(code):
    """(text, use, lines) of the strings of a JavaScript source, with those joined by "+" or inside `...` put together
    and VALUE where something is known only while playing. use: see _context; lines: see _give."""
    found = []
    _read(code, found)
    return found


def _read(code, found, inside=None):
    """Reads an expression or a whole source. inside: list that receives the expressions of a `${...}`, whose strings
    may be a part of the text around them."""
    top = _Level(None)
    top.waiting = inside
    stack, history = [top], collections.deque(maxlen=4)
    for kind, i, j in web.tokens(code):
        level, c = stack[-1], code[i]
        if kind in ("string", "template"):
            if level.state != _START:  # a new line without ";", or a template with a function: html`<p>...</p>`
                _end(level, None, found)
            _begin(level, history)
            if kind == "string":
                value = code[i + 1:j - 1]
                level.operands.append(_decoded(value))
            else:
                value = None
                _template(code[i + 1:j - 1], level, found)
            level.state = _DONE
            history.append(("string", value))
            continue
        if kind != "punct":
            word = code[i:j]
            if kind == "word" and word in _BEFORE_EXPRESSION and history and history[-1] != ("punct", "."):
                _end(level, None, found)
            elif level.state == _INSIDE:
                level.state = _DONE
            else:
                if level.state == _DONE:
                    _end(level, None, found)
                _begin(level, history)
                level.operands.append(VALUE)
                level.state = _DONE
            history.append((kind, word) if kind == "word" else ("punct", "/") if kind == "regex" else (kind, None))
            continue
        if c in "([{":
            # a parenthesis that is a part of a text: ("You are " + (rich ? "rich" : "poor"))
            part, calls = level.state == _START, level.state == _DONE
            if part:
                _begin(level, history)
                level.operands.append(VALUE)
            elif c == "{":
                _end(level, None, found)
            use = _use(history) if c == "(" and calls else \
                "ui" if part and c == "[" and level.context is True else None  # (children: ["You have ", n])
            stack.append(_Level(c, use, grouped=part and c == "("))
            level.state = _DONE
        elif c in ")]}":
            _end(level, None, found)
            if len(stack) > 1:
                stack.pop()
                if level.opened != _CLOSED_BY[c]:  # code read wrongly: what was waiting is no longer a part of a text
                    _give(level.waiting or (), found)
                elif level.waiting:
                    choice = _choice(level.waiting, found)
                    if choice and stack[-1].operands:
                        stack[-1].operands[-1] = choice
        elif c == "+" and j == i + 1 or c in "-*%/^~." and j == i + 1:
            if level.state != _START:
                level.state = _START if c == "+" else _INSIDE
        elif j == i + 2 or c == "!" and code[j:j + 1] != "=" and level.state == _START:
            pass  # ++, --, !
        elif c == "?" and code[j:j + 1] == "." and not code[j + 1:j + 2].isdigit():
            continue  # a?.b: the "." comes next
        else:
            _end(level, c, found)
        history.append(("punct", code[i:j]))
    while stack:
        level = stack.pop()
        _end(level, None, found)
        if level.waiting and level is not top:
            _give(level.waiting, found)


def _begin(level, history):
    """A text or a value starts an expression: what it is for."""
    if not level.operands:
        level.context = _context(history, level) or level.carried


def _end(level, sign, found):
    """The expression being read ends here, before this sign."""
    if level.operands:
        item = (level.sign, level.operands, level.context)
        if level.waiting is None:
            _give([item], found)
        else:
            level.waiting.append(item)
            if len(level.waiting) > MAX_BRANCHES:
                _give(level.waiting, found)
                if level.opened:
                    level.waiting = None
                else:
                    level.waiting.clear()
    # "x.textContent = a ? 'Yes' : 'No'": also the two texts are for that
    if sign not in ("?", ":", "|", "&"):
        level.carried = False
    elif level.operands:
        level.carried = level.context
    level.operands, level.state, level.sign = [], _START, sign


def _give(items, found):
    """Adds to 'found' the texts of these expressions; with its lines, if the pieces of a text are its lines
    ("Arrows: move\\n" + "Space: jump"): a game on canvas draws them one by one."""
    for _, operands, context in items:
        if len(operands) == 1 and isinstance(operands[0], list):  # only a choice, not a part of a text
            for branch, use in operands[0]:
                _give([(None, branch, context if context is not False else use)], found)
        elif any(o != VALUE for o in operands):
            divided = len(operands) > 1 and any("\n" in (o[:1], o[-1:]) for o in operands)
            for text in _variants(operands):
                lines = [line for line in text.split("\n") if line.strip(VALUE + " \t")] if divided else ()
                found.append((text, context, lines if len(lines) > 1 else ()))


def _choice(items, found):
    """[(operands, context)] of the texts one of which is chosen (a ? "x" : b ? "y" : "z"), or None if what is in the
    parenthesis is something else. The other strings, as those of the condition, are given to 'found'."""
    signs = [sign for sign, _, _ in items]
    first = signs.index("?") if "?" in signs else len(items)
    if any(s not in ("?", ":") for s in signs[first:]) or signs.count("?") != signs.count(":") or first == len(items):
        _give(items, found)
        return None
    _give(items[:first], found)
    return [(operands, context) for k, (_, operands, context) in enumerate(items[first:], first)
            if signs[k + 1:k + 2] != ["?"]]


def _variants(operands):
    """The texts that an expression may give: more than one if some of its words are chosen on the spot."""
    output, same = [""], []  # same: the pieces that come next in all of them
    for o in operands:
        if isinstance(o, list):
            choices = list(dict.fromkeys(v for branch, _ in o for v in _variants(branch)))
            if 1 < len(choices) <= MAX_VARIANTS // len(output):
                output, same = [a + "".join(same) + c for a in output for c in choices], []
                continue
            o = choices[0] if len(choices) == 1 else VALUE
        same.append(o)
    return [a + "".join(same) for a in output]


def _decoded(piece):
    return web._decode(piece).replace(VALUE, " ")


def _template(body, level, found):
    """The pieces of a `...`, without the quotes, as operands of the expression in 'level'."""
    o, j, n = 0, 0, len(body)
    while j < n:
        if body[j] == "\\":
            j += 2
        elif body.startswith("${", j):
            if j > o:
                level.operands.append(_decoded(body[o:j]))
            start, depth, j = j + 2, 1, j + 2
            while j < n and depth:  # (the strings inside may have brackets of their own)
                e = body[j]
                if e in "\"'":
                    j = web._string_end(body, j)
                elif e == "`":
                    j = web._read_template(body, j)[0]
                else:
                    depth += (e == "{") - (e == "}")
                    j += 1
            inside = []
            _read(body[start:j - 1], found, inside)
            level.operands.append(_choice(inside, found) or VALUE)
            o = j
        else:
            j += 1
    if n > o:
        level.operands.append(_decoded(body[o:]))


# --- the texts in them ----------------------------------------------------------------------------------------------

_TAGS = ("a|abbr|article|aside|audio|b|big|blockquote|body|br|button|canvas|caption|center|cite|code|dd|del|details|"
         "dialog|div|dl|dt|em|fieldset|figcaption|figure|font|footer|foreignObject|form|g|h[1-6]|head|header|hr|html|i|"
         "iframe|img|input|ins|kbd|label|legend|li|link|main|mark|meta|meter|nav|ol|optgroup|option|output|p|path|pre|"
         "progress|q|s|samp|script|section|select|slot|small|source|span|strong|style|sub|summary|sup|svg|table|tbody|"
         "td|template|text|textarea|tfoot|th|thead|time|title|tr|tspan|u|ul|use|var|video|wbr|[a-z]+-[a-z-]+")
_HTML = re.compile(r"</?(?:%s)(?=[\s/>\0]|$)" % _TAGS, re.I)
_NOT_SHOWN = re.compile(r"<!--.*?(?:-->|$)|<(script|style)\b.*?(?:</\1\s*>|$)", re.S | re.I)
_NODE = re.compile(r"(?:^|>)([^<>]+)(?=<|$)")
# the values written inside a text: {0}, {name}, {{ count }}, %s, %1$d, %{name}
_FORMAT = re.compile(r"\{\{[^{}]*\}\}|[%$#]?\{[\w.$\[\] -]{0,40}\}|"
                     r"(?<![\d%])%(?:\d+\$)?[-+0#]*\d*(?:\.\d+)?[sdif](?![^\W\d_])")
# parts of a style or of an address, when a value is next to them: rotate(45deg), 12px, top: 3px
_STYLE = re.compile(r"[\w-]\(\0|\0(?:px|r?em|v[wh]|deg|turn|ms)\b|[\w-]:\0;|[?&]\w+=\0|\0 ?(?:solid|dashed|ease)\b")
# a line of a program kept in a string, as those for the graphics card
_PROGRAM = re.compile(r"^(?://|/\*|#(?:define|ifn?def|if|else|endif|extension|include|version)\b|"
                      r"(?:else )?if ?\(.*[){]$|for ?\(.*;|return \w+ [-+*/]|"
                      r"(?:return|float|int|bool|const|uniform|varying|precision) .*;$)|"
                      r"[=()].*;(?:\s*//.*)?$|"
                      r"\b(?:vec[234]|mat[234]|sampler2D|gl_\w+|void main)\b|"
                      r"^(?:float|int|bool|struct) \w+ ?(?:\(.*\))?$")
# a value inside a name or between marks: "img_" + n, n + "Hidden", "box|" + a + "|" + b
_GLUED = re.compile(r"[_|]\0|\0[_|]|^(?=\S+$).*(?:[A-Za-z]\0|\0[A-Za-z])")
_LETTERS = re.compile(r"[^\W\d_]")
_WORDS = re.compile(r"[^\W\d_]+(?:[/'\u2019 ][^\W\d_]+)*[!?.:\u2026]*$")


def nodes(html):
    """The texts and the visible attributes of a piece of HTML, also if it begins or ends halfway."""
    html = re.sub(r"<%(?:(?!<%).)*?%>", VALUE, _NOT_SHOWN.sub(" ", html), flags=re.S)
    for m in _NODE.finditer(html):
        yield html_lib.unescape(m.group(1))
    for a, b in web._HTML_ATTR.findall(html):
        yield html_lib.unescape(a or b)


def source(text, shown):
    """The text to translate, with {0}, {1}... in place of its values, or None if it is not one for the player.
    shown: True if it is certainly on the screen (see adapter_webui.is_shown_text)."""
    if "{" in text or "%" in text:
        text, n = _FORMAT.subn(VALUE, text)
        if n and VALUE in text:
            text = text.replace("%%", "%")
    text = re.sub(VALUE + "+", VALUE, web.normalize(text))
    if not shown and _PROGRAM.search(text):
        return None
    if VALUE not in text:
        shown = shown or text[-1:] in ("!", "?", "\u2026")  # SMASH!
        return text if (web.is_shown_text(text) if shown else web.is_ui_text(text)) else None
    fixed = web.normalize(text.replace(VALUE, " "))
    if not shown and (_STYLE.search(text) or _GLUED.search(text)):
        return None
    if not web.is_ui_text(re.sub(r"^[.,;:!?] ", "", fixed)):  # (". At {0}%, ...": it continues a sentence)
        # " coins", " visitors/min": nobody puts a space in the name of a thing
        beside = re.search(r"\s\0|\0\s", text) and len(_LETTERS.findall(fixed)) > 2 and _WORDS.match(fixed)
        if not beside and not (shown and web.is_shown_text(fixed)):
            return None
    parts = text.split(VALUE)
    return "".join(p + "{%d}" % k for k, p in enumerate(parts[:-1])) + parts[-1]


def in_code(code, ink=False):
    """(text to translate, how the code writes it) of a JavaScript source, in its order. Of a piece of HTML, every text
    in it, and nothing: the page shows it, no game draws it line by line. ink: "^" is before those of a story."""
    for text, use, lines in expressions(code):
        if ink and text[:1] == "^":
            text, use = text[1:], True
        if use == "never" or use == "code" and VALUE in text:
            continue
        if "<" in text and _HTML.search(text):
            for found in filter(None, (source(node, True) for node in nodes(text))):
                yield found, ""
        else:
            for piece in (text, *lines):
                found = source(piece, use is True) if len(piece) <= MAX_TEXT else None
                if found:
                    yield found, "" if lines and piece is text else piece.replace(VALUE, "0")


_SCRIPT = re.compile(r"<!--.*?(?:-->|$)|\0|<script\b([^>]*)>(.*?)(?:</script\s*>|$)", re.S | re.I)  # or a comment
_TYPE = re.compile(r"\btype\s*=\s*[\"']?([^\"'\s>]+)", re.I)


def in_page(content):
    """(the texts of the page, the JavaScript written in it). Also the models of text/template."""
    texts, code = [], []

    def script(m):
        if m.group(2) is None:
            return " "
        kind = (_TYPE.search(m.group(1)) or [None, ""])[1].lower()
        if kind in ("", "module") or kind.endswith(("javascript", "ecmascript", "babel", "jsx")):
            code.append(web.source(m.group(2).replace(VALUE, " ").encode("utf-8", "replace")))
        elif re.search(r"template|html|mustache|handlebars", kind):
            return "<div>%s</div>" % m.group(2).replace(VALUE, " ")
        return " "
    for node in nodes(_SCRIPT.sub(script, content)):
        if len(node) <= MAX_TEXT:
            texts.append(source(node, True))
    return [t for t in texts if t], "\n;\n".join(code)


# el.textContent.replace("Score: ", ""), button.innerText === "Pause": the game reads what the page shows
_READ_IN_PAGE = re.compile(r"\.(?:textContent|innerText|innerHTML|text\(\)|html\(\))(?:\.trim\(\))?\s*(?:[!=]==?|"
                           r"\.(?:replace|replaceAll|split|includes|indexOf|startsWith|endsWith)\()\s*(?=[\"'`])")


def read_in_page(code):
    """The texts that the game looks for in what the page shows, as regular expressions. In a translated text it would
    not find them: the score that it reads in "Score: 10" would become NaN, and "Pause" would never become "Resume"."""
    found = set()
    for m in _READ_IN_PAGE.finditer(code):
        text = _AROUND.sub("", web.normalize(_decoded(code[m.end() + 1:web._string_end(code, m.end()) - 1])))
        if WORD.search(text):
            found.add(r"(?<!\w)%s(?!\w)" % re.escape(text))
    return found


def is_read(text, read):
    """True for a text that has one of those of read_in_page and a value, or nothing else."""
    return any(re.search(x, text) and (has_values(text) or not WORD.search(re.sub(x, " ", text))) for x in read)


# --- recognizing them while the game runs -----------------------------------------------------------------------------

_NUMBERED = re.compile(r"\{(\d+)\}")
WORD = re.compile(r"[^\W\d_]{2,}")


def has_values(text):
    return bool(_NUMBERED.search(text))


def rules(dictionary):
    """(rules, pieces) for the script in the page, of the texts with values of a dictionary {text: translation}.
    rules: [[the parts around the values, translation, weakness]], the most precise first. The values of a text with few
    words are looked at before accepting it: weakness 2 (up to 4 letters, "{0} of {1}"): only numbers and texts of the
    game; 1 (one word, "Welcome, {0}!"): also names; 0: any. pieces: the fixed parts, for the pages where a value is in
    a tag of its own ("You have <b>5</b> coins"): {"You have": "Hai", "coins": "monete"}."""
    output, pieces = [], {}
    for text, translation in dictionary.items():
        order, parts = _NUMBERED.findall(text), _NUMBERED.split(text)[::2]
        given = _NUMBERED.findall(translation)
        if not order or len(set(order)) != len(order) or sorted(given) != sorted(order):
            continue
        letters, words = len(_LETTERS.findall("".join(parts))), len(WORD.findall(" ".join(parts)))
        place = {n: k for k, n in enumerate(order)}
        output.append([parts, _NUMBERED.sub(lambda m: "{%d}" % place[m.group(1)], translation),
                       2 if letters < 5 else 1 if words < 2 or letters < 8 else 0])
        if given == order:
            for a, b in zip(parts, _NUMBERED.split(translation)[::2]):
                a, b = web.normalize(a), web.normalize(b)
                if a != b and b and _LETTERS.search(b) and WORD.search(a) and a not in dictionary:
                    pieces.setdefault(a, b)
    output.sort(key=lambda r: (-sum(map(len, r[0])), r[0]))
    return output, pieces


# what the script finds between more texts on a line, and the signs and the numbers around one (see injector.js)
_CUT = re.compile("[.!?\u2026]\\s+|[\u3002\uff01\uff1f]|"
                  "\\s*[:,;|()\\[\\]/\u00b7\u2013\u2014\u2022\u3001\uff0c\uff1a]\\s*|\\s-\\s")
_AROUND = re.compile(r"^[\W\d_]+|(?:\s+x)?[\W\d_]+$")


def inside_translations(dictionary, others):
    """The texts of the dictionary that are also in the translations of the game's files, with signs or numbers around:
    "Come" in the Italian "Come?" (how?). There the script must not take them for English. others: [(text of a file,
    translation)]; a name that is the same in both is not one of these."""
    cores = {}
    for t in dictionary:
        cores.setdefault(_AROUND.sub("", t), set()).add(t)
    cores.pop("", None)

    def inside(text):
        found = set()
        for line in text.split("\n"):
            pieces = [_AROUND.sub("", p) for p in _CUT.split(line)]
            for group in ([_AROUND.sub("", line)], pieces, pieces[1:]):  # ("Ann: Hello!": the first may be a name)
                if all(p in cores for p in group if p):
                    found.update(p for p in group if p)
        return found
    return {t for text, translation in others if translation != text
            for core in inside(translation) - inside(text) for t in cores[core]}
