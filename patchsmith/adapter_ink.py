"""Stories written in ink (inkle), compiled for the game: {"inkVersion": 21, "root": [...]}, in a .json file or inside
the JavaScript of a web game (Inky's export: var storyContent = {...}).

The format is described in ink's own documentation (ink_JSON_runtime_format.md). What matters here:
  - a text is a string that starts with "^" ("^Hello"); every other string is a command or a line break;
  - a container is a list; its last element is null or an object with other containers, by name;
  - between "ev" and "/ev" the story calculates: a string there ("str", "^text", "/str") is compared, kept in a
    variable, given to the game... or it is the text of a choice, if a choice point ({"*": path, "flg": n}) follows.
    Only the texts of the choices, and those written out at once ("out"), are read by the player;
  - the tags ("#", "^text", "/#", or {"#": "text"} in the older versions) are for the game: a mood, a picture, a sound.
The "^" and the spaces around a text are not part of it: they never reach the translator and stay where they are. The
same for the name of who speaks ("Lisa: Hello"), when the story writes it before many lines: the game may cut it off
and look for the picture of that name.
"""
import collections
import json
import re

from .adapter_gamemaker import localization_text

_START = re.compile(r"""\{\s*(?P<quote>\\?["']?)inkVersion(?P=quote)\s*:""")
_COMMAND = re.compile(r"^\s*(?:>>>|@|::|/[a-z])")  # lines that are orders for the game: ">>> music calm", "@bg room"
_SPEAKER = re.compile(r"([^\W\d_][\w '.\-]{0,30}):\s+(?=\S)")
SPEAKER_LINES = 3  # a name before fewer lines may be a word of the sentence ("Note: the door is locked")
MAX_TEXT = 2000  # (the longest text the script of the web games replaces: see injector.js)


def is_story(data):
    """True if the data of a JSON file are a story compiled by ink."""
    return isinstance(data, dict) and isinstance(data.get("inkVersion"), int) and isinstance(data.get("root"), list)


def _is_text(text):
    return localization_text(text) and not _COMMAND.match(text) and len(text) <= MAX_TEXT


def _walk(items, path, shown, hidden):
    """Reads a container: 'shown' receives the (position, string) that the player reads, 'hidden' the others."""
    # opened: the calculations ("ev", with their strings) and the strings ("str", with their texts) not yet closed
    opened, tag, last = [], False, len(items) - 1

    def target(depth=None):
        """Where a text goes: into the string it is part of, among the hidden ones, or on the screen."""
        above = opened[:depth]
        if tag or above and above[-1][0] == "ev":
            return hidden
        return above[-1][1] if above else shown

    for i, v in enumerate(items):
        after = items[i + 1] if i < last else None
        if isinstance(v, list):
            _walk(v, path + (i,), target(), hidden)
        elif isinstance(v, dict) and i == last:
            for name, content in v.items():
                if isinstance(content, list):
                    _walk(content, path + (i, name), target(), hidden)
        elif not isinstance(v, str):
            continue
        elif v[:1] == "^":
            target().append((path + (i,), v))
        elif v in ("#", "/#"):
            tag = v == "#"
        elif v == "ev":
            opened.append(("ev", []))
        elif v == "str" and opened and opened[-1][0] == "ev":
            opened.append(("str", []))
        elif v == "/str" and opened and opened[-1][0] == "str":
            string = opened.pop()[1]
            if after == "out":  # written out at once
                target(len(opened) - 1).extend(string)
            else:
                opened[-1][1].append(string)
        elif v == "/ev" and opened and opened[-1][0] == "ev":
            strings = opened.pop()[1]
            # a choice point takes its texts first (what is outside the square brackets, what is inside), then the
            # strings of its condition
            flags = after.get("flg") if isinstance(after, dict) and "*" in after else 0
            texts = bool(flags & 2) + bool(flags & 4) if isinstance(flags, int) else 0
            for n, string in enumerate(strings):
                (target() if n < texts else hidden).extend(string)
    for kind, rest in opened:  # (never closed: not in the stories written by ink)
        hidden.extend(rest if kind == "str" else [x for string in rest for x in string])


def texts(data, whole=False):
    """[(position, text)] of what the player reads, without the "^" and the spaces around it. whole: with the name of
    who speaks, for a game that shows the line as it is."""
    shown = []
    _walk(data["root"], ("root",), shown, [])
    shown = [(p, v[1:].strip()) for p, v in shown]
    names = collections.Counter(m.group(1) for m in (_SPEAKER.match(t) for _, t in shown) if m)
    found = []
    for p, t in shown:
        m = None if whole else _SPEAKER.match(t)
        if m and names[m.group(1)] >= SPEAKER_LINES:
            t = t[m.end():]
        if _is_text(t):
            found.append((p, t))
    return found


def other_texts(data):
    """The strings of the calculations: some may be shown later by the game (the name kept in a variable)."""
    hidden = []
    _walk(data["root"], ("root",), [], hidden)
    return [t for t in dict.fromkeys(v[1:].strip() for _, v in hidden) if _is_text(t)]


def put_back(original, text, translated):
    """The string of the story ("^Lisa: Hello ") with the translation in the place of its text ("Hello")."""
    start = original.rindex(text)
    return original[:start] + translated.strip() + original[start + len(text):]


def stories(code, string_end, decode):
    """([stories inside a JavaScript source], the source without them). string_end, decode: how the strings of
    JavaScript are read (see adapter_webui)."""
    found, pieces, last = [], [], 0
    for m in _START.finditer(code):
        if m.start() < last:
            continue
        quote = code[m.start() - 1:m.start()]
        try:
            if quote and quote in "\"'":  # JSON.parse('{"inkVersion": ...}')
                end = string_end(code, m.start() - 1)
                data = json.loads(decode(code[m.start():end - 1]))
            else:
                data, end = json.JSONDecoder().raw_decode(code, m.start())
        except (ValueError, RecursionError):
            continue
        if is_story(data):
            found.append(data)
            pieces.append(code[last:m.start()])
            last = end - 1 if quote and quote in "\"'" else end  # (an empty string stays, with both its quotes)
    return found, "".join(pieces) + code[last:]


def written_in(code):
    """True if the source has a story that stories() may not have been able to read."""
    return bool(_START.search(code))
