"""Adapting the characters of a translation to the ones the game's fonts can draw.

Many engines have "baked" fonts with a fixed set of characters: in XNA a missing character makes
the game crash, in GameMaker it simply does not appear. Before a translation is written,
every character the font lacks is replaced with the best one available:
  - Italian: ì -> í, ò -> ó (acute accent, if the font has it), otherwise an apostrophe (e', perche');
  - typographic quotes and ellipses -> plain ones; tab -> space; invisible characters -> removed;
  - German: ä -> ae, ö -> oe, ü -> ue; Spanish: ¿ and ¡ removed;
  - other languages: the letter without the accent, or the plain letters in its place (ł -> l, ß -> ss).
If there is no way to make the text drawable, the sentence is left untranslated.
"""
import re
import unicodedata

ASCII = frozenset(chr(c) for c in range(32, 127))  # the characters of the default fonts

# Italian: first the acute accent (similar), then the apostrophe (as typed on a typewriter)
_ACUTE_IT = {"\u00ec": "\u00ed", "\u00f2": "\u00f3", "\u00f9": "\u00fa",
             "\u00cc": "\u00cd", "\u00d2": "\u00d3", "\u00d9": "\u00da"}  # grave i o u -> acute
_APOSTROPHE_IT = {"à": "a'", "è": "e'", "é": "e'", "ì": "i'", "í": "i'", "ò": "o'", "ó": "o'", "ù": "u'", "ú": "u'",
                 "À": "A'", "È": "E'", "É": "E'", "Ì": "I'", "Ò": "O'", "Ù": "U'"}
PUNCTUATION = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00ab": '"', "\u00bb": '"',
                 "\u2026": "...", "\u2013": "-", "\u2014": "-", "\u00a0": " ",
                 "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2212": "-",  # typographic dashes and minus signs
                 "\t": " ",  # in XNA the tab is an ordinary character: if the font lacks it, crash
                 "\u200b": "", "\u2060": "", "\ufeff": "",  # invisible: removed
                 "\u00bf": "", "\u00a1": ""}  # Spanish: the sentence still has its closing sign


_FALLBACKS = {"[": "(", "]": ")", '"': "'", "“": "'", "”": "'", "«": "'", "»": "'", "„": "'", ";": ","}
# the accented letters a language usually uses (to tell which ones the game's fonts lack)
TYPICAL_LETTERS = {"it": "àèéìòùÈ", "fr": "àâçéèêëîïôùûœ", "de": "äöüßÄÖÜ", "es": "áéíóúñüÁÉÍÓÚÑ¿¡",
                   "pt": "àáâãçéêíóôõúÁÉÍÓÚ", "pl": "ąćęłńóśźżŁŚŻ", "cs": "áčďéěíňóřšťúůýž", "tr": "çğıöşüİ"}


def typical_letters(target_lang):
    return TYPICAL_LETTERS.get((target_lang or "").split("-")[0].lower(), "")


class Filter:
    """The characters that can be written, without copying large sets (CJK fonts have tens of thousands of them): for
    adapt_chars 'c in allowed' is enough. Those of 'base' (None: all), plus those of the original text ('added':
    the game already shows them), except the 'excluded' (the ones the game said it cannot draw, see checks.py: they
    apply even if the original has them)."""

    def __init__(self, base=None, excluded=(), added=()):
        self.base, self.excluded, self.added = base, frozenset(excluded or ()), frozenset(added or ())

    def __contains__(self, c):
        if c in self.excluded:
            return False
        return c in self.added or self.base is None or c in self.base


def lacks_letters(allowed, translations, dest_lang):
    """True if a letter of the translations {original: text} is not in the game's fonts and can't be replaced with a
    similar one (the l with a stroke of Polish, a Cyrillic letter, the ¿ of Spanish): where the engine can draw it with
    another font, all the letters of the game are then the real ones, instead of some texts with them and some without.
    The plain letters of _PLAIN are only for the engines that can't."""
    if allowed is None:
        return False
    new = set()
    for source, t in translations.items():
        if isinstance(t, str):
            new.update(set(t).difference(source))
    return any(c not in allowed and (c in _PLAIN or c in "¿¡" or c.isalpha() and adapt_chars(
        c, Filter(allowed), dest_lang) is None) for c in new)


# the letters that Unicode does not take apart into a common one and its accent: the last resort, because the word
# changes more than without an accent
_PLAIN = {"ß": "ss", "ẞ": "SS", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE",
          "œ": "oe", "Œ": "OE", "ı": "i", "ґ": "г", "Ґ": "Г"}
# German is written like this where there are no such letters; without the e it can be another word (schön, schon)
_GERMAN = {"ä": "ae", "ö": "oe", "ü": "ue"}


def newly_replaced(c):
    """True for the characters that up to 0.19.0 had nothing in their place: a text with one of them stayed in the
    original, and now it can be written."""
    return c in _PLAIN or c in "¿¡"


def without_substitutes(text):
    """A text in small letters with the same letters as when it is written in a game that lacks some of them: ae, oe and
    ue count as a, o and u (ä -> ae), ł as l. Only to compare two texts."""
    return re.sub("([aou])e+", r"\1", "".join(_PLAIN.get(c, c) for c in text))


def _in_capitals(text, i):
    """True if the letter is in a word in capitals (ÜBUNG, not Übung)."""
    before, after = text[max(i - 1, 0):i], text[i + 1:i + 2]
    return (after if after.isalpha() and after != "ß" else before).isupper()


def adapt_without(text, excluded, target_lang, partly=False):
    """The text without the 'excluded' characters (the ones the game said it cannot draw), replaced only with ASCII
    characters (è -> e', ò -> o': for the other accented characters it is not known whether the font has them), the
    text itself if it has none, None if one cannot be replaced (e.g. an emoji). partly: that one stays, as in the
    texts written into the games, where the others must change all the same."""
    if not excluded or not isinstance(text, str) or not any(c in excluded for c in text):
        return text
    safe_chars = Filter(ASCII, excluded)
    output = []
    for i, c in enumerate(text):
        substitute = _substitute(text, i, safe_chars, target_lang) if c in excluded else c
        if substitute is None:
            if not partly:
                return None
            substitute = c
        output.append(substitute)
    return "".join(output)


def written_forms(text, excluded, target_lang):
    """The ways a translation can be written in a game whose fonts lack the 'excluded' characters: as it is, without
    them, and as the versions up to 0.19.0 wrote it without them (ö -> o, with ¿ and ¡, ß -> ss also in capitals)."""
    if not excluded:
        return (text,)
    older, lacking = "en" if target_lang.split("-")[0] == "de" else target_lang, set(excluded).difference("¿¡")
    return (text, adapt_without(text, excluded, target_lang, partly=True),
            "".join(adapt_without(c, lacking, older, partly=True) if c in lacking else c for c in text))


def undrawable(text, allowed, target_lang):
    """The characters of the text that cannot be written even when adapted (for the reason in problemi.json)."""
    return "".join(c for c in dict.fromkeys(text) if not c.isspace()
                   and adapt_chars(c, allowed, target_lang) is None)


def adapt_chars(text, allowed, target_lang):
    """Text that uses only drawable characters (allowed=None: no limit). None if impossible."""
    if allowed is None:
        return text
    output = []
    for i, c in enumerate(text):
        substitute = c if c in allowed or c in "\n\r" else _substitute(text, i, allowed, target_lang)
        if substitute is None:
            return None
        output.append(substitute)
    return "".join(output)


def _substitute(text, i, allowed, target_lang):
    """The best drawable characters in place of the one at position i, None if there are none."""
    c, lang = text[i], target_lang.split("-")[0]
    candidates = []
    if c in PUNCTUATION:
        candidates.append(PUNCTUATION[c])
    if c in _FALLBACKS:  # fonts without double quotes or semicolons (e.g. Forager's sprite font)
        candidates.append(_FALLBACKS[c])
    if lang == "it":
        candidates += [s for s in (_ACUTE_IT.get(c), _APOSTROPHE_IT.get(c)) if s]
    elif lang == "de" and c.lower() in _GERMAN:
        s = _GERMAN[c.lower()]
        candidates.append(s if c.islower() else s.upper() if _in_capitals(text, i) else s.capitalize())
    candidates.append("".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)))
    if c in _PLAIN:
        candidates.append("SS" if c == "ß" and _in_capitals(text, i) else _PLAIN[c])
    for s in candidates:
        if (s or c in PUNCTUATION) and all(x in allowed for x in s):
            return s
    return None
