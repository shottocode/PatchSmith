"""The glossary written by the user for a game: how a term is translated ("Slime" -> "Melma"), or that it stays as it
is (translation equal to the term).

It is in memory/<game>.<language>.glossary.json ({term: translation}), next to the game's translation memory, and only
the user fills it in (window gui_glossary): a glossary made by the program made the sentences worse.

What is done with it (see Project):
- a text that is a term gets its translation directly, with any translator and without asking for it;
- a term that stays as it is, is protected like the game's names (text.protect), with any translator;
- inside the sentences the terms go to the translators that accept instructions (the local one and the AI services) as
  a hint, and the answer is checked in a tolerant way (missing): plural and articles are fine;
- the machine translations already saved that do not respect it are redone at the next translation, once for each
  version of the terms (signature); those fixed by hand are never touched.

A term written with a capital letter ("Hope", a character) is looked for in the sentences only with the capital letter;
one in lowercase in any way.
"""
import os
import re
import unicodedata

from . import shared_file
from .language import upper
from .text import _CJK

TAIL = ".glossary.json"
MAX_TERM = 80  # characters: a glossary is made of terms, the sentences are fixed with "Fix translations"
_SHORT_WORD = 3  # letters: articles and prepositions of a translation are not looked for ("Pozione di cura")


def path(profile, test=False):
    from .project import memory_path
    return memory_path(profile, test)[:-len(".json")] + TAIL


def read(file):
    """{term: translation} of a glossary file ({} if there is none). A damaged file is an error (ValueError): it was
    written by the user."""
    try:
        data = shared_file.read_json(file)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError("this is not a glossary")
    return {k: v for k, v in data.items() if isinstance(v, str) and k.strip() and v.strip()}


def save(file, terms, base):
    """Saves the terms, keeping those added in the meantime elsewhere (see shared_file). base: as they were read."""
    os.makedirs(os.path.dirname(file), exist_ok=True)
    shared_file.save_merging(file, dict(terms), base)


def tidy(text):
    """A term or a translation as it is typed: one line, without spaces around it."""
    return " ".join((text or "").split())


def _fold(text):
    """Without accents and capitals ('Città' -> 'citta')."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


def _pattern(term):
    """The expression that finds a term in a text: whole words, also in the English plural; in Chinese, Japanese and
    Korean anywhere."""
    if _CJK.search(term):
        return re.compile(re.escape(term))
    words = term.split()
    last = words[-1]
    end = re.escape(last[:-1]) + "(?:y|ies)" if len(last) > 3 and last[-1] in "yY" else re.escape(last) + "(?:e?s)?"
    body = r"\s+".join([re.escape(w) for w in words[:-1]] + [end])
    # with a capital letter only as it is written, or all in capitals; in lowercase in any way
    flags = 0 if any(c.isupper() for c in term) else re.I
    if not flags:
        body = "(?:%s|%s)" % (body, r"\s+".join(re.escape(w.upper()) for w in words) + "S?")
    return re.compile(r"(?<![^\W_])%s(?![^\W_])" % body, flags)


def missing(terms, translated):
    """The terms ({term: translation}, those of a sentence) whose translation is not in 'translated'. Tolerant: the
    beginning of each word is enough ('spade' for 'spada', 'pozioni di cura' for 'Pozione di cura')."""
    if not terms:
        return []
    text = _fold(translated)
    output = []
    for term, translation in terms.items():
        wanted = _fold(translation)
        if _CJK.search(translation):
            found = wanted in text
        else:
            words = re.findall(r"[^\W_]+", wanted)
            long_words = [w for w in words if len(w) > _SHORT_WORD]
            if long_words:
                found = all(w[:max(_SHORT_WORD, len(w) - 2)] in text for w in long_words)
            else:
                found = all(re.search(r"(?<![^\W_])%s(?![^\W_])" % re.escape(w), text) for w in words)
        if not found:
            output.append(term)
    return output


def signature(terms, names):
    """The version of the terms named ('Slime=Melma'), to know whether a sentence was already redone with them."""
    return "; ".join("%s=%s" % (n, terms[n]) for n in sorted(names))


class Glossary:
    """The terms of a game, ready to be looked for in its texts."""

    def __init__(self, terms=None, names=None, dest=""):
        """names: a function that gives the names inside a text whose translation the user fixed by hand, {name:
        translation} (see same_names). They count as terms inside the sentences only."""
        self._names, self._dest = names, dest
        self.terms = {tidy(k): tidy(v) for k, v in (terms or {}).items() if tidy(k) and tidy(v)}
        self.kept = tuple(k for k, v in self.terms.items() if k == v)
        self._exact = {}
        for k, v in self.terms.items():
            self._exact.setdefault(k.casefold(), (k, v))
        # the longest first: "Fire Sword" is not also "Sword"
        longest = sorted(self.terms.items(), key=lambda x: -len(x[0]))
        self._patterns = [(k, v, _pattern(k), k.split()[0][:-1].casefold()) for k, v in longest if k != v]

    def __bool__(self):
        return bool(self.terms or self._names)

    def exact(self, text):
        """The translation of a text that is a term, with the capitals of the text; None if it is not one."""
        core = text.strip()
        if core in self.terms:
            translated = self.terms[core]
        else:
            term, translated = self._exact.get(core.casefold(), (None, None))
            if term is None:
                return None
            if term == translated:  # stays as it is, also as the game writes it here ('hope' is not the name 'Hope')
                return text if core.isupper() or term.islower() else None
            if len(core) > 1 and core.isupper():
                translated = upper(translated, self._dest)
            elif core[:1].isupper():
                translated = upper(translated[:1], self._dest) + translated[1:]
        start = len(text) - len(text.lstrip())
        return text[:start] + translated + text[start + len(core):]

    def found(self, text):
        """{term: translation} of the terms inside a text (without those that stay as they are, already protected)."""
        output, lowered = {}, text.casefold()
        for term, translation, pattern, beginning in self._patterns:
            rest = pattern.sub("\n", text) if beginning in lowered else text
            if rest != text:
                output[term], text = translation, rest
        if self._names:
            output.update(self._names(text))
        return output

    def broken(self, text, translated):
        """The terms of the text that its translation does not respect (see missing), with the version of them."""
        terms = self.found(text)
        absent = missing(terms, translated)
        return absent, signature(terms, absent)

    def contexts(self, lines, contexts=None):
        """The contexts of the lines (see Project._core_contexts) with the terms of each one ("glossary")."""
        contexts = list(contexts or [None] * len(lines))
        for i, line in enumerate(lines):
            terms = self.found(line)
            if terms:
                contexts[i] = dict(contexts[i] or {}, glossary=terms)
        return contexts
