"""Gettext catalogues (.po in text form, .mo compiled): reading, writing, plural forms.

The formats are those of the GNU gettext manual ("The Format of PO Files", "The Format of GNU MO Files", "Plural
forms"). A message has its original text (msgid), sometimes a context (msgctxt) and a plural (msgid_plural), and its
translation: one string or, with a plural, one for each plural form of the language. The message with the empty msgid
is the header: the character set, the language, the rule of the plural forms.
Used by adapter_gettext (catalogues in the game's folder) and by adapter_godot (those inside its data package).
"""
import gettext
import re
import struct

GENERATOR = "PatchSmith"  # in the header (X-Generator) of the catalogues written here: they are not the game's
_MAGIC = 0x950412DE


class GettextError(ValueError):
    """A catalogue that can't be read or written; the message says why."""


class Entry:
    """A message: strings is the list of its translations (one, or one for each plural form)."""
    __slots__ = ("context", "id", "plural", "strings", "fuzzy")

    def __init__(self, id_, strings, plural=None, context=None, fuzzy=False):
        self.id, self.strings, self.plural, self.context, self.fuzzy = id_, strings, plural, context, fuzzy

    @property
    def key(self):
        return self.context, self.id

    @property
    def translated(self):
        """True if the game shows it translated (an unfinished message, "fuzzy", stays in the original language)."""
        return bool(self.strings and self.strings[0]) and not self.fuzzy


class Catalogue:
    def __init__(self, entries, header, charset="utf-8"):
        self.entries, self.header, self.charset = entries, header, charset

    @property
    def ours(self):
        return self.header.get("X-Generator", "").startswith(GENERATOR)

    @property
    def language(self):
        """The language written in the header (Godot 3 calls it X-Language), or None."""
        return self.header.get("Language") or self.header.get("X-Language") or None


# --- reading ----------------------------------------------------------------------------------------------------------

def _header(text):
    output = {}
    for line in text.split("\n"):
        name, colon, value = line.partition(":")
        if colon:
            output.setdefault(name.strip(), value.strip())
    return output


def _charset(header):
    m = re.search(r"charset=([\w.:-]+)", header)
    name = m.group(1).lower() if m else ""
    try:
        "".encode(name)
    except LookupError:  # (missing, or left as in the model: "CHARSET")
        return "utf-8"
    return name or "utf-8"


def read_mo(data):
    """The Catalogue of a compiled file."""
    if len(data) < 28:
        raise GettextError("it isn't a compiled gettext file")
    order = {struct.pack("<I", _MAGIC): "<", struct.pack(">I", _MAGIC): ">"}.get(data[:4])
    if order is None:
        raise GettextError("it isn't a compiled gettext file")
    revision, count, ids, texts = struct.unpack_from(order + "4I", data, 4)
    if revision >> 16 > 1 or max(ids, texts) + 8 * count > len(data):
        raise GettextError("the compiled gettext file is damaged")

    def cut(table, i):
        size, start = struct.unpack_from(order + "2I", data, table + 8 * i)
        if start + size > len(data):
            raise GettextError("the compiled gettext file is damaged")
        return data[start:start + size]

    raw = [(cut(ids, i), cut(texts, i)) for i in range(count)]
    head = next((t for k, t in raw if not k), b"").decode("latin-1")
    charset = _charset(head)
    try:
        "".join(k.decode(charset) + t.decode(charset) for k, t in raw[:50])
    except UnicodeDecodeError:
        charset = "latin-1"
    entries, header = [], {}
    for key, text in raw:
        key, text = key.decode(charset, "replace"), text.decode(charset, "replace")
        if not key:
            header = _header(text)
            continue
        context, separator, key = key.rpartition("\x04")
        one, zero, more = key.partition("\0")
        entries.append(Entry(one, text.split("\0") if zero else [text], more if zero else None,
                             context if separator else None))
    return Catalogue(entries, header, charset)


_ESCAPE = re.compile(r"\\([0-7]{1,3}|x[0-9A-Fa-f]{1,2}|.)", re.S)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}
_PO_LINE = re.compile(r'(?:(msgctxt|msgid_plural|msgid|msgstr)(?:\[(\d+)\])?\s*)?"(.*)"$')


def _unescape(text):
    def one(m):
        code = m.group(1)
        if code[0] in "01234567":
            return chr(int(code, 8))
        if code[0] == "x" and len(code) > 1:
            return chr(int(code[1:], 16))
        return _ESCAPES.get(code, code)
    return _ESCAPE.sub(one, text) if "\\" in text else text


def read_po(data):
    """The Catalogue of a file in text form. The messages that are no longer used (#~) are left out."""
    m = re.search(rb"charset=([\w.:-]+)", data[:20000])
    charset = _charset(m.group().decode("ascii")) if m else "utf-8"
    if data[:3] == b"\xef\xbb\xbf":
        charset = "utf-8-sig"
    try:
        text = data.decode(charset)
    except UnicodeDecodeError:
        raise GettextError("the .po file is not in the character set that it declares (%s)" % charset) from None
    entries, header, fields, fuzzy, next_fuzzy, now = [], None, {}, False, False, None

    def close():
        nonlocal header, fields
        if "msgid" in fields:
            strings = [v for k, v in sorted((k, v) for k, v in fields.items() if isinstance(k, int))]
            if not fields["msgid"] and "msgctxt" not in fields:
                header = _header("".join(strings)) if header is None else header
            else:
                entries.append(Entry(fields["msgid"], strings or [""], fields.get("msgid_plural"),
                                     fields.get("msgctxt"), fuzzy))
        fields = {}

    for number, line in enumerate(text.replace("\r\n", "\n").replace("\r", "\n").split("\n"), 1):
        line = line.strip()
        if not line:
            continue
        if line[0] == "#":
            if line.startswith("#~"):  # (a message no longer used takes its "fuzzy" with it)
                next_fuzzy = False
            elif line.startswith("#,") and re.search(r"\bfuzzy\b", line):
                next_fuzzy = True
            continue
        m = _PO_LINE.match(line)
        if not m:
            raise GettextError("the .po file has an unexpected line (%d)" % number)
        word, form, value = m.groups()
        if word:
            if word == "msgctxt" or word == "msgid" and ("msgid" in fields or "msgctxt" not in fields):
                close()
                fuzzy, next_fuzzy = next_fuzzy, False
            now = int(form or 0) if word == "msgstr" else word
            fields[now] = _unescape(value)
        elif now in fields:
            fields[now] += _unescape(value)
        else:
            raise GettextError("the .po file has an unexpected line (%d)" % number)
    close()
    if not entries and header is None:
        raise GettextError("the .po file has no messages")
    return Catalogue(entries, header or {}, "utf-8" if charset == "utf-8-sig" else charset)


def read(data, name=""):
    """The Catalogue in the bytes of a file, compiled or not (known from its contents, not from the name)."""
    if data[:4] in (struct.pack("<I", _MAGIC), struct.pack(">I", _MAGIC)):
        return read_mo(data)
    if name.lower().endswith(".mo"):
        raise GettextError("it isn't a compiled gettext file")
    return read_po(data)


# --- writing ----------------------------------------------------------------------------------------------------------

def _header_text(header):
    return "".join("%s: %s\n" % (k, v) for k, v in header.items())


def write_mo(catalogue):
    """The bytes of the compiled file: little endian, messages in order (they are looked up by bisection), no hash
    table (it is optional)."""
    code, pairs = catalogue.charset, {b"": _header_text(catalogue.header).encode(catalogue.charset)}
    for e in catalogue.entries:
        if not e.translated:
            continue
        key = ("" if e.context is None else e.context + "\x04") + e.id + ("" if e.plural is None else "\0" + e.plural)
        pairs[key.encode(code)] = "\0".join(e.strings if e.plural is not None else e.strings[:1]).encode(code)
    # (in the order of the msgid alone: the plural, after the zero, does not count for who looks it up)
    pairs = sorted(pairs.items(), key=lambda p: p[0].split(b"\0", 1)[0])
    ids, start = 28, 28 + 16 * len(pairs)
    tables, body = [], []
    for column in (0, 1):
        for pair in pairs:
            tables.append(struct.pack("<2I", len(pair[column]), start))
            body.append(pair[column] + b"\0")
            start += len(pair[column]) + 1
    return struct.pack("<7I", _MAGIC, 0, len(pairs), ids, ids + 8 * len(pairs), 0, 28 + 16 * len(pairs)) + \
        b"".join(tables) + b"".join(body)


def _quoted(text):
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t").replace("\r", "\\r")
    lines = [r + "\\n" for r in text.split("\n")[:-1]] + [text.split("\n")[-1]]
    lines = [r for r in lines if r] or [""]
    return '"%s"' % lines[0] if len(lines) == 1 else '""\n' + "\n".join('"%s"' % r for r in lines)


def write_po(catalogue):
    """The bytes of the file in text form."""
    output = ["msgid " + _quoted("") + "\nmsgstr " + _quoted(_header_text(catalogue.header)) + "\n"]
    for e in catalogue.entries:
        if not e.translated:
            continue
        lines = [] if e.context is None else ["msgctxt " + _quoted(e.context)]
        lines.append("msgid " + _quoted(e.id))
        if e.plural is None:
            lines.append("msgstr " + _quoted(e.strings[0]))
        else:
            lines.append("msgid_plural " + _quoted(e.plural))
            lines += ["msgstr[%d] " % i + _quoted(s) for i, s in enumerate(e.strings)]
        output.append("\n".join(lines) + "\n")
    return "\n".join(output).encode(catalogue.charset)


def write(catalogue, compiled):
    """The bytes of the catalogue, checked by reading them back. GettextError if they are not the same messages."""
    data = write_mo(catalogue) if compiled else write_po(catalogue)
    again = read(data)

    def messages(c):
        return {(e.key, e.plural): e.strings if e.plural is not None else e.strings[:1]
                for e in c.entries if e.translated}
    if messages(again) != messages(catalogue) or again.header != {k: v.strip() for k, v in catalogue.header.items()}:
        raise GettextError("the catalogue that was written can't be read back")
    return data


# --- plural forms -----------------------------------------------------------------------------------------------------

_ONE_WORDS = "nplurals=1; plural=0;"
_TWO_WORDS = "nplurals=2; plural=(n != 1);"
_ZERO_WORDS = "nplurals=2; plural=(n > 1);"
_SLAVIC_WORDS = ("nplurals=3; plural=(n%10==1 && n%100!=11 ? 0 : "
                 "n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) ? 1 : 2);")
PLURAL_WORDS = {  # (from the table of the GNU gettext manual; the other languages have two forms: n != 1)
    **dict.fromkeys(("fr", "pt-BR", "tr"), _ZERO_WORDS), **dict.fromkeys(("ru", "uk"), _SLAVIC_WORDS),
    **dict.fromkeys(("ja", "ko", "zh-hans", "zh-hant", "th", "vi", "id"), _ONE_WORDS),
    "pl": "nplurals=3; plural=(n==1 ? 0 : n%10>=2 && n%10<=4 && (n%100<10 || n%100>=20) ? 1 : 2);",
    "cs": "nplurals=3; plural=(n==1) ? 0 : (n>=2 && n<=4) ? 1 : 2;",
    "ro": "nplurals=3; plural=(n==1 ? 0 : (n==0 || (n%100 > 0 && n%100 < 20)) ? 1 : 2);",
    "ar": "nplurals=6; plural=(n==0 ? 0 : n==1 ? 1 : n==2 ? 2 : n%100>=3 && n%100<=10 ? 3 : n%100>=11 ? 4 : 5);",
}


def plural_forms(dest_lang):
    """The rule of the plural forms of a language, as it is written in the header."""
    from . import language
    return PLURAL_WORDS.get(dest_lang) or PLURAL_WORDS.get(language.variety(dest_lang)) or \
        PLURAL_WORDS.get(language.comparison_key(dest_lang)) or _TWO_WORDS


def _forms(rule):
    """[the numbers, up to 200, that take each plural form]."""
    m = re.match(r"\s*nplurals\s*=\s*(\d+)\s*;\s*plural\s*=\s*(.*?);?\s*$", rule, re.S)
    choose, output = gettext.c2py(m.group(2)), [[] for _ in range(int(m.group(1)))]
    for n in range(200):
        output[int(choose(n))].append(n)
    return output


_NUMBER_CODE = re.compile(r"%(?:\(\w+\)|\d+\$)?[-+ 0#]*\d*(?:l|ll|z)?[diu]|%\d|\{[^{}]*\}")


def plural_strings(one, more, dest_lang):
    """The strings of a message with a plural: the translation of the singular where only one thing (or, if it says the
    number, also 21, 31...) takes that form, the translation of the plural in the others."""
    output = []
    for numbers in _forms(plural_forms(dest_lang)):
        singular = numbers == [1] or 1 in numbers and len(numbers) < 200 and \
            sorted(_NUMBER_CODE.findall(one)) == sorted(_NUMBER_CODE.findall(more))
        output.append(one if singular else more)
    return output
