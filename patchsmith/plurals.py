"""Texts with more than one form, among which the game chooses while playing (by a number, by who is speaking):

- Unity Localization (smart strings): "You have {0:plural:an apple|{} apples}", "{0:choose(1|2):one|two}", "{0:yes|no}";
- Unreal: "{Count}|plural(one=apple,other=apples)", "{Who}|gender(he,she)";
- games made with web technologies (ICU): "{n, plural, one {# apple} other {# apples}}", "{who, select, ...}".

The forms are to be translated, what is around them is not: with "plurale" instead of "plural", or with a bar less, the
game shows an error or nothing. text.protect takes these parts (see syntax) out of the text before it goes to the
translator, and text.restore_placeholders accepts the translation only if it has the same ones in the same order."""
import collections
import re

# start, end: the place in the text; depth: 1 opens a group, 0 goes to its next form, -1 closes it, None is a code: the
# # of ICU (the number), or a tag with a group inside (<color={0:plural:green|red}>)
Mark = collections.namedtuple("Mark", "start end depth")

_SMART = re.compile(r"(?<!\{)\{(?!\{)[\w.\[\]?\-]{0,60}(?:\(\))?:"
                    r"((?:plural|p|choose|c|conditional|cond|list|l|isnull|ismatch)(?:\([^()\n]*\))?:)?")
_CONDITION = re.compile(r"(?:[&/]?[<>=!]{1,2}-?\d+(?:\.\d+)?)+\?")  # {0:cond:>=10?many|few}
_ICU = re.compile(r"\{\s*[\w.]+\s*,\s*(plural|selectordinal|select)\s*,\s*(?:offset:\s*\d+\s*)?")
_ICU_FORM = re.compile(r"(?:=\d+|[\w\-]+)\s*\{")
_UNREAL = re.compile(r"(?<=\})\|(?:plural|ordinal|gender)\(")
_UNREAL_KEY = re.compile(r"\s*(?:zero|one|two|few|many|other)\s*=\s*")
_SPACES = re.compile(r"\s*")
_ANY = re.compile(r"\{[^{}]*?[:,]|\}\|[a-z]+\(")
_BRACES = r"\{(?:[^{}\n]|\{[^{}\n]*\})*\}"
_TAG = re.compile(r"<[A-Za-z](?:[^<>{}\n]|%s)*>|\[[A-Za-z_]\w*=(?:[^\[\]{}\n]|%s)*\]" % (_BRACES, _BRACES))
_TOKEN = r"\[\s*\[\s*(\d+)\s*\]\s*\]"
MAX_TEXT = 10_000  # characters: more is not a text with plurals
MAX_GROUP = 3000  # the same, of a group
MAX_DEPTH = 6  # a group inside the other
_EDGE = re.compile(r"[\s,]*")  # the spaces at the ends of a form: they stay (", and " between the items of a list)


class Syntax(str):
    """A part that is not to be translated, with its depth (see Mark)."""
    depth = 0


def syntax(text, depth=0):
    """[Mark] of a text, in order; empty if it has only one form, or if it is not written as it should. depth: of the
    group it is inside."""
    if depth > MAX_DEPTH or len(text) > MAX_TEXT or not _ANY.search(text):
        return []
    marks, pos = [], 0
    while pos < len(text):
        found = None
        if text[pos] == "{":
            found = _icu(text, pos, depth) or _smart(text, pos, depth)
        elif text[pos] == "|":
            found = _unreal(text, pos, depth)
        elif text[pos] in "<[":
            m = _TAG.match(text, pos)
            if m and syntax(text[pos + 1:m.end()], depth + 1):
                found = [Mark(pos, m.end(), None)]
        if found:
            marks += found
            pos = found[-1].end
        else:
            pos += 1
    return marks


def parts(text):
    """The parts that are not to be translated, as Syntax."""
    return [syntax_part(text, m) for m in syntax(text)]


def syntax_part(text, mark):
    part = Syntax(text[mark.start:mark.end])
    part.depth = mark.depth
    return part


def same(original, translated):
    """True if the translation has the same parts as the original, in the same order (the codes: in any)."""
    return _signature(parts(original)) == _signature(parts(translated))


def _signature(found):
    return [str(p) for p in found if p.depth is not None], sorted(str(p) for p in found if p.depth is None)


def put_back(text, placeholders):
    """The text without the spaces that the translator added next to the parts of a group ("{0:plural: una mela |")."""
    def depth(m):
        i = int(m.group(1))
        return getattr(placeholders[i], "depth", None) if i < len(placeholders) else None
    text = re.sub(_TOKEN + r"\s+", lambda m: m.group().rstrip() if depth(m) in (1, 0) else m.group(), text)
    return re.sub(r"\s+" + _TOKEN, lambda m: m.group().lstrip() if depth(m) in (0, -1) else m.group(), text)


def kept(placeholders, order, text):
    """True if the translation still has the groups of the original. order: that of its codes (see in_place)."""
    groups = [p for p in placeholders if isinstance(p, Syntax)]
    return not groups or in_place(placeholders, order) and _signature(groups) == _signature(parts(text))


def in_place(placeholders, order):
    """True if the codes of a translation, in this order, leave the groups as they were: the parts of a group one after
    the other, and each of the other codes in its form. placeholders: those of the original, in order."""
    def places(numbers):
        output, open_groups, last = {}, 0, None
        for i in numbers:
            depth = getattr(placeholders[i], "depth", None)
            if depth is None:
                output[i] = last if open_groups else None
                continue
            output[i] = last
            open_groups += depth
            last = i if open_groups else None
        return output
    return [i for i in order if getattr(placeholders[i], "depth", None) is not None] == \
        [i for i, p in enumerate(placeholders) if getattr(p, "depth", None) is not None] and \
        places(order) == places(range(len(placeholders)))


def _forms(text, start, separators, closing):
    """([(start, end)] of the forms that begin at 'start' and are divided by the separators, where they end); None if
    there is no 'closing' character. A group inside a form is a part of it."""
    output, depth, pos, limit = [], 0, start, min(len(text), start + MAX_GROUP)
    while pos < limit:
        c = text[pos]
        if depth == 0 and c == closing:
            return output + [(start, pos)], pos
        if depth == 0 and c in separators:
            output.append((start, pos))
            start = pos + 1
        elif c == "{" or c == "(" and closing == ")":
            depth += 1
        elif c == "}" or c == ")" and closing == ")":
            depth -= 1
            if depth < 0:
                return None
        pos += 1
    return None


def _marks(text, begin, forms, end, key, level):
    """The marks of a group from 'begin' to 'end' with these forms. key: what may be at the start of a form; level: how
    many groups it is inside."""
    output, last, depth = [], begin, 1
    for start, stop in forms:
        m = key.match(text, start, stop) if key else None
        start = _EDGE.match(text, m.end() if m else start, stop).end()
        output.append(Mark(last, start, depth))
        last = start + len(text[start:stop].rstrip())
        output += _inside(text, start, last, level)
        depth = 0
    return output + [Mark(last, end, -1)]


def _inside(text, start, end, level):
    """The groups inside a form."""
    return [Mark(start + m.start, start + m.end, m.depth) for m in syntax(text[start:end], level + 1)]


def _smart(text, pos, level):
    m = _SMART.match(text, pos)
    found = _forms(text, m.end(), "|", "}") if m else None
    if not found or len(found[0]) < 2:
        return None
    return _marks(text, pos, found[0], found[1] + 1, _CONDITION, level)


def _unreal(text, pos, level):
    m = _UNREAL.match(text, pos)
    found = _forms(text, m.end(), ",", ")") if m else None
    return _marks(text, pos, found[0], found[1] + 1, _UNREAL_KEY, level) if found else None


def _icu(text, pos, level):
    m = _ICU.match(text, pos)
    if not m:
        return None
    forms, at = [], m.end()
    while True:  # first where they are, or a text written badly would be read again and again
        form = _ICU_FORM.match(text, at)
        if not form:
            break
        found = _forms(text, form.end(), "", "}")
        if not found:
            return None
        forms += found[0]
        at = _SPACES.match(text, found[1] + 1).end()
    if not forms or text[at:at + 1] != "}":
        return None
    output, last, depth = [], pos, 1
    for start, stop in forms:
        start = _EDGE.match(text, start, stop).end()
        output.append(Mark(last, start, depth))
        last, depth = start + len(text[start:stop].rstrip()), 0
        inner = _inside(text, start, last, level)
        if m.group(1) != "select" and not inner:
            inner = [Mark(start + n.start(), start + n.end(), None) for n in re.finditer("#", text[start:last])]
        output += inner
    return output + [Mark(last, at + 1, -1)]
