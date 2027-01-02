r"""Java's language files (ResourceBundle): one .properties file for each language, often with the original one without
a language in its name (interface.properties, interface_fr.properties).

    # comment, also with '!'
    menu.play=Play the game         also with ':' or spaces in place of '='
    tip.long=A long text that \
        goes on in the next line
    tip.key=Press {0}, it''s \u00e8 and \n

Only the texts are written again, the rest stays identical byte for byte. What they look like to the translator: a line
on its own, with its real letters. In the file: \uXXXX for what is not ASCII, which every version of Java reads, unless
its texts already have such letters in UTF-8. MessageFormat, which fills in {0}, wants its apostrophes doubled: each
file says whether it does (see _apostrophe).
"""
import re

from .adapter_lines import BOM, LinesError, _is_text, for_the_game, without_the_wrong

_NEWLINE = r"(?:\r\n|\r|\n)"
_SPACES = r"(?:[ \t\f]|\\%s)*" % _NEWLINE
_LINE = re.compile(r"[ \t\f]*(?:[#!][^\r\n]*|(?P<key>(?:\\(?:\r\n|[\s\S])|[^\\ \t\f\r\n=:])*)%s(?:[=:]%s)?"
                   r"(?P<value>(?:\\(?:\r\n|[\s\S])?|[^\\\r\n])*))%s?" % (_SPACES, _SPACES, _NEWLINE))
_ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|%s[ \t\f]*|([\s\S]?))" % _NEWLINE)
_ESCAPED = {"\n": "\\n", "\t": "\\t", "\r": "\\r", "\f": "\\f", "\\": "\\\\"}
_LETTER = {"n": "\n", "t": "\t", "r": "\r", "f": "\f"}
_ARGUMENT = re.compile(r"\{\d+[^{}]*\}")
# its forms are written inside the argument ({0,choice,1#one|1<more}), or a brace is shown as such ('{')
_LEFT_ALONE = re.compile(r"\{\d+\s*,\s*choice\b|'[{}]+'")


def _decode(raw):
    text = _ESCAPE.sub(lambda m: chr(int(m[1], 16)) if m[1] else _LETTER.get(m[2], m[2] or ""), raw)
    return text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")


def _entries(text):
    """[(key, start and end of its text, text)] in order."""
    found, pos = [], 0
    while pos < len(text):
        m = _LINE.match(text, pos)
        if m["key"] or m["value"]:
            found.append((_decode(m["key"]), m.start("value"), m.end("value"), _decode(m["value"])))
        pos = max(m.end(), pos + 1)
    return found


def _apostrophe(texts):
    """How these texts write the apostrophe: "''", "'", or None if they have none."""
    double = sum("''" in t for t in texts)
    single = sum("'" in t.replace("''", "") for t in texts)
    return None if not double and not single else "''" if double >= single else "'"


class PropertiesFile:
    """The texts of a .properties file, with the methods of adapter_lines.LinesFile."""
    mode, anomalies = "pairs", ()

    def __init__(self, data_bytes):
        if b"\0" in data_bytes:
            raise LinesError("the file is not UTF-8: %s" % repr(b"\0"))
        try:
            self.charset, text = "utf-8", data_bytes.decode("utf-8")
        except UnicodeDecodeError:  # (the older ones)
            self.charset, text = "latin-1", data_bytes.decode("latin-1")
        self.bom = text.startswith(BOM)
        self._text = text[len(BOM):] if self.bom else text
        self._entries = _entries(self._text)
        # (not in its comments, which Java does not read: an author's name there says nothing about the texts)
        self._only_ascii = self.charset == "latin-1" or all(
            self._text[start:end].isascii() for _, start, end, _ in self._entries)
        values = [v for *_, v in self._entries]
        plain = _apostrophe([v for v in values if not _ARGUMENT.search(v)]) or "'"
        # without an example, the sign that both MessageFormat and the other ways to fill in {0} show as it is
        filled = _apostrophe([v for v in values if _ARGUMENT.search(v)]) or ("''" if plain == "''" else "\u2019")
        self.units, self._places = [], {}
        for i, (key, _, _, value) in enumerate(self._entries):
            sign = filled if _ARGUMENT.search(value) else plain
            if _LEFT_ALONE.search(value) or "\ufffd" in value or \
                    sign == "''" and re.search(r"'[{}]", value.replace("''", "")):
                continue
            text = (value.replace("''", "'") if sign == "''" else value).strip()
            if not for_the_game(text):
                pos = ("key", key) if ("key", key) not in self._places else ("key", key, i)
                self._places[pos] = i, sign
                self.units.append((pos, text))

    def texts(self):
        """[(position, text)]: position = ('key', name of the text)."""
        return list(self.units)

    def _raw(self, value, before):
        """A text as it is written in the file; before: how the original was, for the signs that it escapes."""
        output = []
        for i, c in enumerate(value):
            if c in _ESCAPED:
                output.append(_ESCAPED[c])
            elif c == " " and i == 0 or c in "=:#!" and "\\" + c in before:
                output.append("\\" + c)
            elif c < " " or self._only_ascii and not c.isascii():
                units = c.encode("utf-16-be")
                output += ["\\u%02x%02x" % (units[k], units[k + 1]) for k in range(0, len(units), 2)]
            else:
                output.append(c)
        return "".join(output)

    def serialize(self, replacements):
        """Bytes of the file with the texts replaced {position: new text}; the other lines are as they were."""
        originals, new, expected = dict(self.units), {}, [(key, value) for key, _, _, value in self._entries]
        for pos, text in replacements.items():
            if text == originals[pos]:
                continue
            i, sign = self._places[pos]
            key, start, end, value = self._entries[i]
            inner = value.strip()
            at = value.index(inner)
            whole = value[:at] + text.replace("'", sign) + value[at + len(inner):]
            expected[i] = key, whole
            new[i] = self._raw(whole, self._text[start:end])
        output, last = [], 0
        for i in sorted(new):
            _, start, end, _ = self._entries[i]
            output += [self._text[last:start], new[i]]
            last = end
        text = "".join(output) + self._text[last:]
        if [(key, value) for key, _, _, value in _entries(text)] != expected:
            raise LinesError("the file structure would change: I'm not writing")
        return ((BOM if self.bom else "") + text).encode(self.charset)

    def serialize_robust(self, replacements):
        """(bytes, rejected positions): see adapter_lines.LinesFile."""
        good = {p: t for p, t in replacements.items()
                if _is_text(t) and t == t.strip() and not any(c < " " and c not in "\n\t\r" for c in t)}
        data, wrong = without_the_wrong(self.serialize, good)
        return data, [p for p in replacements if p not in good] + wrong
