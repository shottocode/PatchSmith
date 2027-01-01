"""One JSON file with the texts of all the languages of a game:

    {"en": {"play": "Play"}, "it": {"play": "Gioca"}}          a section for each language, also inside "translations"
    {"play": {"en": "Play", "it": "Gioca"}}                     a field for each language in each entry
    [{"id": "play", "text_en": "Play", "text_it": "Gioca"}]     the same in a list, or after the name of the field

Only the texts of the original language are translated: the others are the game's own translations, never touched.
Some codes are also ordinary words ("it", "no", "id"): a file counts only if the languages are at least two, with texts
of the same shape, and if the texts are really in those languages, where there are enough of them to tell.
"""
import collections
import functools
import re

from . import adapter_gamemaker, adapter_gettext, language
from .adapter_webjson import leaves, technical_key
from .text import is_readable_text

SAME_KEYS = 0.6  # two sections are the same texts in two languages if they have at least this share of keys in common
SURE = 10  # with fewer texts than these, the texts themselves have to show their language
MUCH_SMALLER = 0.8  # an English with fewer texts than this share of the fullest language may not be the original
FULL = 0.5  # a language is in the game if it has at least half of the texts of the original (as in the CSV tables)
# codes that are also words or names of fields: alone they say nothing
_WORDS = {"it", "no", "id", "he", "hi", "da", "el"}
_KNOWN = {c.split("-")[0] for c in language.NAMES}
_NAMES = {n.casefold() for n in language.ENDONYMS} | {n.casefold() for n in language.NAMES.values()}
NATIVE = {n.casefold(): c for n, c in {
    **{n: c for c, n in language.ENDONYM.items()}, "中文": "zh", "Tiếng Việt": "vi", "Bahasa Indonesia": "id",
    "العربية": "ar", "עברית": "he", "हिन्दी": "hi", "ไทย": "th", "ภาษาไทย": "th"}.items()}
# text_en, name-it, textEN, nameIt
_WITH_NAME = re.compile(r"(.*?[^\W_])"
                        r"(?:[_\-. ]([A-Za-z]{2,3}(?:[-_][A-Za-z]{2,4})?|[a-z]{5,12})|(?<=[a-z])([A-Z][A-Za-z]))")
_LANGUAGE_KEY = re.compile(r"[^\W\d_]+(?:[-_ (]+(?:[A-Za-z]{2}|\d{3}|[Hh]an[st]|[Ll]atn|[Cc]yrl|[A-Za-z]{5,})\)?)*")
# languages that single sentences do not tell apart with certainty
_ALIKE = ({"da", "no", "sv"}, {"pt", "es"}, {"ru", "uk"}, {"zh", "ja"}, {"cs", "pl"})
_OWN_LETTERS = {"ru", "uk", "el", "ar", "he", "th", "hi", "ko", "ja", "zh"}  # never written with the Latin ones
_NAME_OF_THE_CODE = re.compile(r"[a-z][\w.\-/:]*|[\w\-/:]*[_\d/:][\w.\-/:]*")  # menu_quit, door1


@functools.lru_cache(maxsize=100_000)
def code_of(key):
    """The language of a key ("en", "pt_BR", "ita", "English", "Français"), or None."""
    word = key.strip()
    if not 2 <= len(word) <= 40 or not _LANGUAGE_KEY.fullmatch(word):
        return NATIVE.get(word.casefold())
    return NATIVE.get(word.casefold()) or adapter_gettext.language_code(word) or \
        adapter_gamemaker._short_code(word.lower()) or adapter_gamemaker._code_of(word.lower())


def _certain(key):
    """True if the key cannot be anything but a language."""
    word = key.strip().lower()
    return code_of(key).split("-")[0].lower() in _KNOWN and (len(word) > 2 or word not in _WORDS)


@functools.lru_cache(maxsize=100_000)
def _divided(key):
    """(name, language) of the key of a field: ("", "en") for "en", ("text", "en") for "text_en"; or None."""
    if code_of(key):
        return "", code_of(key)
    m = _WITH_NAME.fullmatch(key)
    code = code_of((m.group(2) or m.group(3).lower())) if m else None
    return (m.group(1), code) if code and code.split("-")[0].lower() in _KNOWN else None


def _inner(value):
    return {p for p, _, _ in leaves(value)}


def _sections(node):
    """{key: language, or None for the same texts under another name} of the sections of a dictionary that are the
    same texts in several languages, or {}."""
    codes = {k: code_of(k) for k, v in node.items() if isinstance(v, (dict, list)) and isinstance(k, str)}
    named = [k for k, c in codes.items() if c]
    if len(named) < 2 or not any(_certain(k) for k in named):
        return {}
    inner = {k: _inner(node[k]) for k in codes}
    fullest = max(named, key=lambda k: len(inner[k]))
    same = {k: c for k, c in codes.items() if len(inner[k] & inner[fullest]) >= SAME_KEYS * len(inner[k])
            and (c or len(inner[k]) >= SAME_KEYS * len(inner[fullest]))}
    filled = [k for k, c in same.items() if c and inner[k]]
    return same if len({same[k] for k in filled}) > 1 and any(_certain(k) for k in filled) else {}


def _fields(node):
    """{key: (name, language)} of the texts of an entry that are the same one in several languages, or {}."""
    by_name = {}
    for k, v in node.items():
        if isinstance(v, str):
            name, code = _divided(k) or (k, None)
            by_name.setdefault(name, {})[k] = (name, code)  # ("name" next to "name_it": the text without a language)
    output = {}
    for keys in by_name.values():
        named = [k for k, (_, code) in keys.items() if code]
        values = [node[k].strip().casefold() for k in named if node[k].strip()]
        if len({keys[k][1] for k in named}) < 2 - any(not c for _, c in keys.values()) or \
                not any(keys[k][1] != "id" if keys[k][0] else _certain(k) for k in named) or \
                values and 2 * sum(v in _NAMES for v in values) >= len(values):  # the entries of a language menu
            continue
        output.update(keys)
    return output


class Found:
    """The texts in several languages of a JSON file: texts = {language: {position: text}}, the position being the same
    for a text and its translations; the language "" is that of the texts without one ("name" next to "name_it")."""

    def __init__(self, data):
        self.texts, self.patterns = {}, {}  # patterns: {language or None: {pattern: [texts]}}
        self.unnamed = None  # the language of the texts without one (see languages)
        self.entries = 0  # entries with a field for each language
        self.plain = True  # only {key: text} sections and texts: no lists of objects, whose values may be names
        self._visit(data, (), "")

    def _note(self, code, where, pattern, value):
        self.patterns.setdefault(code, {}).setdefault(pattern, []).append(value)
        if code is not None:
            self.texts.setdefault(code, {})
            if adapter_gamemaker.localization_text(value):
                self.texts[code][where] = value

    def _visit(self, node, path, pattern):
        if isinstance(node, list):
            for i, v in enumerate(node):
                self._visit(v, path + (i,), pattern + "[]")
            return
        if not isinstance(node, dict):
            return
        sections, fields = _sections(node), _fields(node)
        self.entries += bool(fields)
        for k, v in node.items():
            inside = (pattern + "." + k) if pattern else k
            if k in sections:
                self.texts.setdefault(sections[k] or None, {})
                try:
                    collections.deque(adapter_gamemaker._values(v), 0)
                except ValueError:
                    self.plain = False
                for p, below, value in leaves(v):
                    self._note(sections[k], path + p, inside + ("" if below[:2] == "[]" else ".") + below, value)
            elif k in fields:
                name, code = fields[k]
                self._note(code or "", path + (name,), inside, v)
            elif fields and isinstance(v, str):  # the same for all the languages: a key, a note
                self._note(None, None, inside, v)
            else:
                self._visit(v, path + (k,), inside)
        self.texts.pop(None, None)


def _sure_of(texts, code):
    """True if the texts are in this language, False if they are in another one, None if it cannot be told."""
    base = code.split("-")[0].lower()
    if base not in _KNOWN:
        return None
    alike = {base}.union(*[group for group in _ALIKE if base in group])
    if base in _OWN_LETTERS and len(texts) >= 3 and language.detect(texts)[0].split("-")[0] not in alike:
        return False  # (the units of the "russian" army: "Heavy Tank")
    votes = collections.Counter(language.of_sentence(t) for t in texts[:600])
    del votes[None]
    total, right = sum(votes.values()), sum(n for c, n in votes.items() if c.split("-")[0] in alike)
    if total >= 3 and right < 0.3 * total:
        return False
    if right and right >= 0.5 * total:
        return True
    words = " ".join(texts).split()
    found, reason = language.detect(texts) if len(words) >= SURE else (None, "")
    return True if found and found.split("-")[0] in alike and "high" in reason else None


def _is_a_word(texts, original):
    """True if a field called "id" (or "it", "no"...) is not a language: its values are names for the game, next to real
    texts, or are written in the same language as those."""
    def names(values):
        return sum(bool(_NAME_OF_THE_CODE.fullmatch(v)) for v in values) / len(values)

    def words(values):
        return {w for v in values for w in re.findall(r"[^\W\d_]{3,}", v.lower())}
    theirs, ours = words(texts.values()), words(original.values())
    return not texts or names(list(texts.values())) > 0.3 + names(list(original.values())) or \
        len(theirs & ours) > 0.3 * len(theirs) or \
        2 * sum(v.casefold() == original.get(p, "").casefold() for p, v in texts.items()) > len(texts)


def languages(files, known=False):
    """{language: {position: text}} of the files (Found) judged together: a short one alone may have too few texts. {}
    if they are not languages. known: the files next to them, made in the same way, are. The texts equal to those of the
    original are not counted: a language still to be translated is a copy of it."""
    texts = {}
    for n, f in enumerate(files):
        for code, values in f.texts.items():
            texts.setdefault(code, {}).update({(n,) + p: t for p, t in values.items()})
    if texts.get(""):
        code = language.detect(list(texts[""].values()))[0]
        texts.setdefault(code, {}).update(texts.pop(""))
        for f in files:
            f.unnamed = code
    texts.pop("", None)
    certain = [c for c in texts if c not in _WORDS and texts[c] and c.split("-")[0] in _KNOWN]
    if not certain:
        return {}
    first = max(certain, key=lambda c: (len(texts[c]), c.startswith("en")))
    if first != "en" and len(texts.get("en", ())) >= MUCH_SMALLER * len(texts[first]):
        first = "en"
    output, sure = {first: texts[first]}, {}
    for code, values in texts.items():
        if code == first or any(f.entries for f in files) and code in _WORDS and _is_a_word(values, texts[first]):
            continue
        output[code] = {p: t for p, t in values.items() if t != texts[first].get(p)}
    for code, values in list(output.items()):
        sure[code] = _sure_of(list(values.values()), code)
        # ("question" and "question_no" are two texts in the same language)
        if sure[code] is False or sure[code] is None and code in _WORDS - {"it"} and any(f.entries for f in files):
            del output[code]
    filled = [c for c, values in output.items() if values]
    together = max([len(texts[first].keys() & output[c].keys()) for c in filled if c != first], default=0)
    enough = known or together >= SURE or sum(f.entries for f in files) >= 3 or \
        any(sure[c] for c in filled if c.split("-")[0] != "en")
    # short names do not tell their language: without an English next to them they can be the cities of some countries
    if not known and "en" not in {c.split("-")[0] for c in filled} and not any(
            sure[c] or language.same_language(language.detect(list(output[c].values()))[0], c) for c in filled):
        return {}
    return output if first in output and len(filled) > 1 and enough else {}


def original_language(counts, origin="auto", dest_lang=None):
    """The language to translate from among {language: number of texts}: the chosen one; with "auto" English, unless it
    has much less than the others, otherwise the first of the full ones (never the one to translate into). None if the
    chosen one is not there."""
    base = (origin or "auto").split("-")[0].lower()
    if base != "auto":
        return max((c for c in counts if c.split("-")[0].lower() == base and counts[c]), key=counts.get, default=None)
    others = {c: n for c, n in counts.items() if n and not (dest_lang and language.same_language(c, dest_lang))}
    counts = others or counts
    full = [c for c, n in counts.items() if n and n >= MUCH_SMALLER * max(counts.values())]
    return next((c for c in full if c.split("-")[0].lower() == "en"), full[0] if full else None)


def patterns(found, code):
    """The patterns (see adapter_webjson.leaves) of the texts of a language, never those of another one. Without the
    values that are the same in every language and do not look like texts ("type": "choice")."""
    chosen, others = {}, set()
    for c, by_pattern in found.patterns.items():
        if c is not None and language.same_language(c or found.unnamed or "", code):
            for p, values in by_pattern.items():
                chosen.setdefault(p, []).extend(values)
        else:
            others.update(by_pattern)
    everywhere = collections.Counter(t for values in found.texts.values() for t in set(values.values()))
    filled = sum(1 for values in found.texts.values() if values)

    def has_text(values):
        return any(adapter_gamemaker.localization_text(v) and (is_readable_text(v) or everywhere[v] < max(2, filled))
                   for v in values)
    return sorted(p for p, values in chosen.items()
                  if p not in others and (found.plain or not technical_key(p)) and has_text(values))
