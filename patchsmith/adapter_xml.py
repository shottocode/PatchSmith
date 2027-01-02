"""Language files in XML: one file, or one folder, for each language.

    <string id="menu.play">Play the game</string>      the text between the tags
    <entry key="menu.quit" value="Quit"/>              or in an attribute
    <menu.load>Load a <b>saved</b> game</menu.load>    the key can be the tag; the tags inside a text are codes
    <tip><![CDATA[Press "A" & jump]]></tip>

The file is read by Python's own XML parser, which says at which byte each element is; only the texts are written
again, and every other byte stays as it was (declaration, comments, order, spaces, line breaks, encoding). What was
written is read again before it goes into the game. Names, files, numbers and colors are left alone, and so are the
attributes of the first element, which often say the language (language="English"): the game looks them up.
A file that declares entities of its own is not read: a few lines of it can grow without end.
"""
import codecs
import collections
import os
import re
from xml.parsers import expat

from . import adapter_gamemaker, adapter_gettext, adapter_webjson
from .adapter_lines import LinesError, _is_text, for_the_game, without_the_wrong
from .text import _FILE, is_readable_text

MAX_SIZE = 16 * 1024 * 1024
MAX_DEPTH = 100
MAX_TEXT = 5000  # characters: more, with tags inside, is a part of the file and not a text (a translation: a bit less)
MAX_ROOTS = 500  # files without a language in their name whose first tag is looked at
_BOMS = ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"))
_DECLARED = re.compile(r"<\?xml[^>]*?\sencoding\s*=\s*[\"']([\w.-]+)[\"']")
_ATTRIBUTE = re.compile(rb"([^\s=>/]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_START = re.compile(rb"<[^\s/>]+(?:\s+[^\s=>/]+\s*=\s*(?:\"[^\"]*\"|'[^']*'))*\s*/?>")
_CDATA = re.compile(r"(\s*<!\[CDATA\[)(.*)(\]\]>\s*)", re.S)
_TAG = re.compile(r"(<[^<>]*>)")
_ENTITY = re.compile(r"&(?:#(\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|(amp|lt|gt|quot|apos));")
_NAMED = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}
_EDGE = re.compile(r"&#(?:9|10|13|32|160|[xX]0{0,4}(?:9|[aAdD]|20|[aA]0));")  # a space or a line break, as entity
_SPACES, _EDGES = re.compile(r"\s*"), re.compile(r"(?:\s|%s)*" % _EDGE.pattern)
_LAST_EDGE = re.compile(r"(?:\s|%s)\Z" % _EDGE.pattern)
_NOT_ALLOWED = re.compile("[\x00-\x08\x0b-\x1f\ufffe\uffff\ud800-\udfff]")
_KEYS = ("id", "key", "name")
_TEXT_ATTRIBUTES = {"text", "value", "string", "label", "title", "caption", "message", "content", "description", "desc",
                    "tooltip", "hint", "tip", "subtitle", "translation", "dialog", "dialogue", "body"}
# for the developers and the translators, and how a text is shown
_NOT_SHOWN = re.compile(r"(?:comments?|notes?|context|original|developer|(?:[a-z]*_?)?align(?:ment)?|anchor|style|"
                        r"layout|orientation|position|effect|animation|mode|state|size)$", re.I)
_TRUTH = re.compile(r"(?:true|false)$", re.I)  # (.NET writes them with a capital)
_JOINED = re.compile(r"[A-Za-z]*[a-z][A-Z][A-Za-z]*$")  # PlayButton: the name of something, in the code
# <doc><assembly>: the files that explain a .NET library, which come in many languages too
_DOCUMENTATION = {("doc", "assembly"), ("doc", "members")}
# the languages of two words (see adapter_gettext.language_code for the others)
_TWO_WORDS = {"brazilianportuguese": "pt-BR", "portuguesebrazil": "pt-BR", "portuguesebrazilian": "pt-BR",
              "brazilian": "pt-BR", "simplifiedchinese": "zh-CN", "chinesesimplified": "zh-CN", "schinese": "zh-CN",
              "traditionalchinese": "zh-TW", "chinesetraditional": "zh-TW", "tchinese": "zh-TW",
              "latinamericanspanish": "es-419", "spanishlatinamerica": "es-419", "latam": "es-419"}
_WORD = r"[A-Z][a-z]+"
# a folder for the languages: there even a file of one language alone is a language file
LANGUAGES_FOLDER = re.compile(r"(?:^|/)(?:lang(?:uage)?s?|locales?|locali[sz]ations?|translations?|i18n|l10n|texts?)/",
                              re.I)

# a text of the file, or a value that stays as it is (shown: False). kind: '' between two tags, 'tags' if it has some
# inside, 'cdata', or the quote around it; carriage: its lines end with \r\n
_Place = collections.namedtuple("_Place", "start end kind text carriage shown")


def language_code(word):
    """The language of the name of a folder or file: also the ones of two words."""
    return _TWO_WORDS.get(re.sub(r"[\W_]+", "", word).lower()) or adapter_gettext.language_code(word)


def _named(word):
    """The same, for the whole names only: in "NoEnemies" and "ItemList" there is no language."""
    return _TWO_WORDS.get(re.sub(r"[\W_]+", "", word).lower()) or adapter_gamemaker._code_of(word.lower())


def family(rel):
    """(path with {L} in place of the language, language as the game writes it), or None: en.xml, lang_en.xml,
    English/Dialogue.xml, English/EnglishVanilla.xml, EnglishVanilla.xml, DialogueEnglish.xml."""
    parts = rel.split("/")
    stem, extension = os.path.splitext(parts[-1])
    for i in range(len(parts) - 2, -1, -1):
        word = parts[i]
        if language_code(word):
            inside = re.compile(r"(?<![A-Za-z])(?i:%s)(?![a-z])" % r"[\s_-]*".join(
                re.escape(p) for p in re.split(r"[\s_-]+", word) if p))
            stem = inside.sub("{L}", stem, count=1)
            return "/".join(parts[:i] + ["{L}"] + parts[i + 1:-1] + [stem + extension]), word
    m = re.search(r"(?<=[._-])[a-z]{2,3}[_-][A-Z]{2}$", stem)
    if m and language_code(m[0]):  # (strings_pt-BR.xml: for the gettext catalogues "BR" alone is Breton)
        return "/".join(parts[:-1] + [stem[:m.start()] + "{L}" + extension]), m[0]
    pattern = adapter_gettext._pattern(rel)
    if pattern:
        return pattern
    for form in (r"^(%s%s)(?=[A-Z\d_. -]|$)" % (_WORD, _WORD), r"^(%s)(?=[A-Z\d_. -]|$)" % _WORD,
                 r"(?<=[a-z\d_. -])(%s%s)$" % (_WORD, _WORD), r"(?<=[a-z\d_. -])(%s)$" % _WORD):
        m = re.search(form, stem)
        if m and _named(m[1]):
            return "/".join(parts[:-1] + [stem[:m.start(1)] + "{L}" + stem[m.end(1):] + extension]), m[1]
    attached = adapter_gamemaker._attached(stem)
    return ("/".join(parts[:-1] + [attached[0] + "{L}" + extension]), stem[len(attached[0]):]) if attached else None


def root_language(path):
    """The language that the first tag of a file names (<infotexts language="English">), or None."""
    try:
        with open(path, "rb") as f:
            start = f.read(4096)
        codec = next((c for bom, c in _BOMS if start.startswith(bom)), "utf-8")
        m = re.search(r"<[A-Za-z_][^<>]*>", start.decode(codec, "ignore"))
    except OSError:
        return None
    for name, double, single in _ATTRIBUTE.findall(m[0].encode("utf-8", "ignore")) if m else ():
        if name.lower() in (b"language", b"lang", b"locale", b"culture", b"xml:lang"):
            word = (double or single).decode("utf-8").strip()
            return word if language_code(word) else None
    return None


def _unescape(raw):
    """The text of a piece of XML, or None if it has entities that are not among XML's own."""
    if "&" in _ENTITY.sub("", raw):
        return None
    try:
        text = _ENTITY.sub(lambda m: _NAMED[m[3]] if m[3] else chr(int(m[1]) if m[1] else int(m[2], 16)), raw)
    except (ValueError, OverflowError):
        return None
    return None if _NOT_ALLOWED.search(text.replace("\r", "")) else text


def _escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _edges(raw, entities):
    """Where a text starts and ends, without the spaces around it (entities: also those written as &#10;)."""
    first, last = (_EDGES if entities else _SPACES).match(raw).end(), len(raw)
    while first < last:
        m = _LAST_EDGE.search(raw, max(first, last - 12), last)
        if not m or not entities and len(m[0]) > 1:
            break
        last = m.start()
    return first, last


def _shown_in(tag, has_key, raw):
    """True if what is between these tags can be a text. Not in <font> or <type>, except a label (<Sound>Sound</Sound>)
    or a sentence with a key of its own; in <itemType>, only what reads like a text. Without a key, not the names of
    the code and the files with a space in their name either."""
    if not has_key and (_JOINED.match(raw.strip()) and raw.strip().lower() not in re.sub(r"[\W_]+", "", tag).lower()
                        or _file_with_spaces(raw.strip())):
        return False
    if tag.lower() in adapter_webjson.TECHNICAL_KEYS or _NOT_SHOWN.match(tag):
        return re.sub(r"[\W_]+", "", raw).lower() == re.sub(r"[\W_]+", "", tag).lower() or \
            has_key and adapter_webjson.is_sentence(raw)
    return is_readable_text(raw) if "." not in tag and adapter_webjson.technical_key(tag) else True


def _file_with_spaces(text):
    """True for "Portraits/Old man.png"."""
    return "\n" not in text and bool(_FILE.match(text.replace(" ", "_")))


def _outside(pieces):
    """True if there are words out of the tags: "<b>Press A</b>" for "Press <b>A</b>" would be another kind of text."""
    depth = 0
    for i, piece in enumerate(pieces):
        if i % 2:
            depth += -1 if piece.startswith("</") else 0 if piece.endswith("/>") else 1
        elif not depth and piece.strip():
            return True
    return False


class XMLFile:
    """The texts of an XML file, with the methods of adapter_lines.LinesFile."""
    mode, anomalies = "pairs", ()

    def __init__(self, data_bytes, written=False):
        if len(data_bytes) > MAX_SIZE and not written:  # (a translation can be longer than the original)
            raise LinesError("%s (%d MB: too large)" % ("XML", len(data_bytes) // (1024 * 1024)))
        self._bom, self._codec = next(((b, c) for b, c in _BOMS if data_bytes.startswith(b)), (b"", None))
        data = data_bytes[len(self._bom):]
        if not self._codec:
            self._codec = "utf-16-le" if data[1:2] == b"\0" else "utf-16-be" if data[:1] == b"\0" else "utf-8"
            declared = _DECLARED.match(data[:200].decode("latin-1"))
            if self._codec == "utf-8" and declared and not declared[1].lower().startswith("utf-16"):
                self._codec = declared[1]  # (.NET writes utf-16 also in the files that it saves in UTF-8)
        try:
            text = data.decode(self._codec)
            same = text.encode(self._codec) == data
            self._data = text.encode("utf-8")
        except (ValueError, LookupError) as e:  # (ValueError: also the name of an encoding, "cp-252")
            raise LinesError("the file is not valid XML: %s" % e) from e
        if not same:
            raise LinesError("the file structure would change: I'm not writing")
        self._places, self._found = {}, []  # {position: _Place}, and the positions in order
        self.references = 0  # texts of another language, for who translated the file (english="New game")
        self._stack, self._seen = [], {}
        parser = expat.ParserCreate("utf-8")
        self._parser = parser
        parser.StartElementHandler, parser.EndElementHandler = self._start, self._end
        parser.CharacterDataHandler, parser.EntityDeclHandler = self._characters, self._entity
        try:
            parser.Parse(self._data, True)
        except expat.ExpatError as e:
            raise LinesError("the file is not valid XML: %s" % e) from e
        finally:
            self._parser = self._stack = None  # (the parser and its handlers hold each other)
            parser.StartElementHandler = parser.EndElementHandler = None
            parser.CharacterDataHandler = parser.EntityDeclHandler = None
        self.units = [(p, self._places[p].text) for p in self._found if self._places[p].shown]

    # --- reading ---

    @staticmethod
    def _entity(*_):
        raise LinesError("this XML file is not a list of texts")

    def _start(self, tag, attributes):
        m = _START.match(self._data, self._parser.CurrentByteIndex)
        if not m or len(self._stack) >= MAX_DEPTH or \
                len(self._stack) == 1 and (self._stack[0][0], tag) in _DOCUMENTATION:
            raise LinesError("this XML file is not a list of texts")
        name = next((a for a in _KEYS if a in map(str.lower, attributes)), None)
        key = next((v for a, v in attributes.items() if a.lower() == name), None)
        place = (self._stack[-1][1] + "/" if len(self._stack) > 1 else "") + tag + ("" if key is None else "#" + key)
        # (counted also if it has no text: the translation of a sentence can leave its <b></b> empty)
        n = self._seen[place] = self._seen.get(place, 0) + 1
        before = len(self._found)
        if self._stack:
            self._attributes(place, n, name, attributes, m)
        # [tag, place, its number, if it has a key, where its content starts, if it has words of its own, what was found
        # before its attributes, and before its content, {tag inside it: its text}]
        self._stack.append([tag, place, n, key is not None, m.end(), False, before, len(self._found), {}])

    def _attributes(self, place, n, key_name, attributes, tag):
        for m in _ATTRIBUTE.finditer(self._data, tag.start(), tag.end()):
            name = m[1].decode("utf-8")
            low, value = name.lower(), attributes.get(name, "")
            shown = False
            if low != key_name and adapter_gamemaker._code_of(low):
                self.references += is_readable_text(value)
            elif low != key_name and not adapter_webjson.technical_key(name):
                shown = low in _TEXT_ATTRIBUTES or is_readable_text(value) and (
                    low == "name" or adapter_webjson.is_sentence(value) and not _NOT_SHOWN.match(low))
            group = 2 if m[2] is not None else 3
            if low not in _TEXT_ATTRIBUTES and _file_with_spaces(value):
                shown = False
            self._add("%s@%s" % (place, name), n, m.start(group), m.end(group), '"' if group == 2 else "'", shown)

    def _characters(self, text):
        if not self._stack[-1][5] and text.strip():
            self._stack[-1][5] = True

    def _end(self, _tag):
        tag, place, n, has_key, start, words, before, content, inside = self._stack.pop()
        name, value = (self._places.get(inside.get(x)) for x in ("name", "value"))
        if name and value and value.shown:  # <name>Play</name><value>Play now</value>: the name is the key
            self._places[inside["name"]] = name._replace(shown=False)
        if tag.lower() in ("key", "id") and not has_key and len(self._found) == content + 1:
            # <key><string>Play</string></key><value><string>Play now</string></value>: a dictionary of .NET
            self._places[self._found[content]] = self._places[self._found[content]]._replace(shown=False)
        if not words or not self._stack:
            return
        raw = self._data[start:self._parser.CurrentByteIndex].decode("utf-8")
        kind = "cdata" if "<![CDATA[" in raw else "tags" if _TAG.search(raw) else ""
        if len(raw.strip()) > MAX_TEXT and (kind == "tags" or kind and not _CDATA.fullmatch(raw)):
            return  # (a part of the file with some stray words: the texts inside it are good)
        for pos in self._found[content:]:
            del self._places[pos]
        del self._found[content:]
        for pos in self._found[before:]:  # (beside a text, the attributes say something about it)
            self._places[pos] = self._places[pos]._replace(shown=False)
        reference = bool(adapter_gamemaker._code_of(tag.lower()))
        self.references += reference
        self._add(place, n, start, self._parser.CurrentByteIndex, kind, not reference and _shown_in(tag, has_key, raw))
        self._stack[-1][8][tag.lower()] = self._found[-1]

    def _add(self, place, n, start, end, kind, shown):
        """Notes the text, or the value, that is between two bytes of the file (see _Place). n: which one it is of those
        in the same place."""
        raw = self._data[start:end].decode("utf-8")
        m = _CDATA.fullmatch(raw) if kind == "cdata" else None
        if m and "<![CDATA[" not in m[2]:
            start, raw = start + len(m[1].encode("utf-8")), m[2]
        first, last = _edges(raw, kind != "cdata")
        start, raw = start + len(raw[:first].encode("utf-8")), raw[first:last]
        if kind == "cdata":
            text = raw if m and "<![CDATA[" not in raw and "]]>" not in raw else None
        elif kind == "tags":
            pieces = _TAG.split(raw)
            texts = [_unescape(p) for p in pieces[::2]]
            text = None if "<!--" in raw or "<?" in raw or any(t is None or "<" in t or ">" in t for t in texts) else \
                "".join(t + tag for t, tag in zip(texts, pieces[1::2] + [""]))
        else:
            text = _unescape(re.sub(r"[\r\n\t]", " ", raw) if kind else raw)
        if text is None:  # (written in a way that is not read here: it stays as it is)
            text, shown = raw, False
        text = text.replace("\r\n", "\n")
        if _TRUTH.match(text) and text.lower() not in place.lower():
            shown = False  # (a text only if its key says so: <s id="answer_true">True</s>)
        pos = place if n == 1 else (place, n)
        while pos in self._places:  # (id="a@text" next to id="a" text="...")
            pos = pos, ""
        self._places[pos] = _Place(start, start + len(raw.encode("utf-8")), kind, text, "\r\n" in raw, bool(
            shown and text == text.strip() and not for_the_game(_TAG.sub("", text).strip())))
        self._found.append(pos)

    def texts(self):
        """[(position, text)]: position = the tags and the keys down to the text ("menu/string#play@value"); with a
        number, from the second one in the same place on."""
        return list(self.units)

    # --- writing ---

    def _raw(self, place, text):
        """A text as it is written in the file, or None if it cannot take the place of the original."""
        if not _is_text(text) or _NOT_ALLOWED.search(text) or text != text.strip():
            return None
        if place.kind in ('"', "'"):
            return _escape(text).replace(place.kind, "&quot;" if place.kind == '"' else "&apos;").replace(
                "\n", "&#10;").replace("\t", "&#9;")
        raw = _escape(text)
        if place.kind == "cdata":
            raw = text if self._fits(text) else raw  # (see _span)
        elif place.kind == "tags":
            pieces = _TAG.split(text)
            if sorted(pieces[1::2]) != sorted(_TAG.findall(place.text)) or not _outside(pieces):
                return None
            raw = "".join(p if i % 2 else _escape(p) for i, p in enumerate(pieces))
            try:
                expat.ParserCreate("utf-8").Parse("<a>%s</a>" % raw, True)
            except expat.ExpatError:  # (the tags are all there, but one closes before it opens)
                return None
            if len(raw) > MAX_TEXT - 200:
                return None
        return raw.replace("\n", "\r\n") if place.carriage else raw

    def _fits(self, text):
        """True if a CDATA section can have this text: a letter that is not in the encoding of the file cannot be
        written there, outside it is a number (&#1046;)."""
        try:
            text.encode(self._codec)
        except UnicodeEncodeError:
            return False
        return "]]>" not in text and "<![CDATA[" not in text

    def _span(self, place, text):
        """(start, end) of the bytes that a text replaces: also the marks of its CDATA section, if it does not fit."""
        if place.kind != "cdata" or self._fits(text):
            return place.start, place.end
        return self._data.rindex(b"<![CDATA[", 0, place.start), self._data.index(b"]]>", place.end) + 3

    def serialize(self, replacements):
        """Bytes of the file with the texts replaced {position: new text}."""
        data, rejected = self.serialize_robust(replacements)
        if rejected:
            raise LinesError("the file structure would change: I'm not writing")
        return data

    def serialize_robust(self, replacements):
        """(bytes, rejected positions): see adapter_lines.LinesFile."""
        new, rejected = {}, []  # {position: (text, as it is written)}
        for pos, text in replacements.items():
            if text != self._places[pos].text:
                raw = self._raw(self._places[pos], text)
                if raw is None:
                    rejected.append(pos)
                else:
                    new[pos] = text, raw
        data, wrong = without_the_wrong(self._write, new)
        return data, rejected + wrong

    def _write(self, new):
        expected, output, last = {p: self._places[p].text for p in self._found}, [], 0
        for pos in sorted(new, key=lambda p: self._places[p].start):
            expected[pos], raw = new[pos]
            start, end = self._span(self._places[pos], expected[pos])
            output += [self._data[last:start], raw.encode("utf-8")]
            last = end
        text = (b"".join(output) + self._data[last:]).decode("utf-8")
        data = self._bom + text.encode(self._codec, "xmlcharrefreplace")
        if new:
            written = XMLFile(data, written=True)
            if {p: written._places[p].text for p in written._found} != expected:
                raise LinesError("the file structure would change: I'm not writing")
        return data
