"""The words of the menus that are the same in every game ("Back", "Quit", "Volume"): alone they say too little to a
translator, who may take "Back" for a part of the body and "Volume" for that of a solid. Their translations are ready,
in data/menu_words.tsv: a row for each text, a column for each language, written for PatchSmith as such a word is said
in the menus of that language. An empty cell takes the language without its region; if that is empty too, the
translator does it.

Only words with one sense in a menu are there ("Play", "Bow" and "Draw" are not). Some of them can still be something
else in a game: they are used only if the game has other words of a menu, and no text that says the other sense.
"""
import os
import re

from . import language, rpgmaker_terms

TABLE = os.path.join(os.path.dirname(rpgmaker_terms.TABLE), "menu_words.tsv")
LONGEST = 40  # characters of a text that can be a word of the table
OTHERS = 2  # other words of the table that the game must have, for those with a second sense
_ENDING = re.compile(r"\s*(?::|\.{3}|\u2026)$")
_WITH = {"no": "yes", "easy": "hard", "hard": "easy", "defeat": "victory"}  # a pair: "No" alone is also "number"
_OTHER_SENSE = {  # the texts, in lowercase, that say it
    "back": r"^(?:shoulders?|waist|wrists?|neck|front)$",  # a piece of equipment, or a side
    "credits": r"(?:\d|[}\]>]|%[sd]|\b(?:enough|more|your|my|of|extra|bonus|all|some|few|many|no|for|earn|spend|costs?"
               r"|gain|collect|buy|need|get|insufficient)) credits\b|\bcredits(?: (?:per|each)\b|\s*:)",  # money
    "load": r"\b(?:max|maximum|equip|cargo|weight|heavy|light|medium|current|your|full) load\b(?! (?:game|screen))"
            r"|\bload (?:capacity|limit)\b|\bload:\s*[\d{%]",  # a weight
    "save": r"^spare$",  # somebody
    "volume": r"\bvolume (?:\d+|[ivx]+)\b|^mass$|\bcubic met",  # of a series of books, or of a solid
}
_tables = {}  # {language: {text in lowercase: translation}}


def _table(dest):
    if dest not in _tables:
        _tables[dest] = {text.casefold(): v for text, v in rpgmaker_terms.read(TABLE, dest).items()}
    return _tables[dest]


def _split(text):
    """(the word in lowercase, its ending: ":", "..." or nothing)."""
    core = text.strip() if len(text) <= LONGEST else ""
    ending = _ENDING.search(core)
    return (core[:ending.start()] if ending else core).casefold(), ending.group() if ending else ""


def translation(text, dest):
    """The ready translation of a text that is a word of the table, with its capital letters; None if it is not."""
    word, ending = _split(text)
    found = _table(dest).get(word)
    if found is None or ending.strip(" :") and (word == "yes" or word in _WITH or word in _OTHER_SENSE):
        return None  # ("No..." and "Back..." are said by someone)
    core = text.strip()
    old = core[:len(core) - len(ending)]
    if old.isupper():
        found = language.upper(found, dest)
    elif old.islower() and language.comparison_key(dest) != "de":  # (in German a noun always has a capital letter)
        found = language.lower(found, dest)
    if ending == ":" and language.comparison_key(dest) == "fr":
        ending = "\u00a0:"
    return text.replace(core, found + ending)


def ready(texts, orig, dest, game):
    """{text: translation} of the texts that are a word of the table, in a game in English. game: all its texts."""
    if orig.split("-")[0] != "en" or not _table(dest):
        return {}
    found = {t: (_split(t)[0], v) for t, v in ((t, translation(t, dest)) for t in texts) if v is not None}
    unsure = {word for word, _ in found.values() if word in _WITH or word in _OTHER_SENSE}
    if unsure:
        game = {t.strip().casefold() for t in game}
        words = {_split(t)[0] for t in game}
        others = len([w for w in _table(dest) if w in words and w not in _WITH and w not in _OTHER_SENSE])
        for word in list(unsure):
            if word in _WITH:
                good = _WITH[word] in words
            else:
                sense = re.compile(_OTHER_SENSE[word])
                good = others >= OTHERS and not any(sense.search(t) for t in game)
            if good:
                unsure.discard(word)
    return {t: v for t, (word, v) in found.items() if word not in unsure}
