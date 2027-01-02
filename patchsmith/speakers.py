"""Who says each sentence of a game, and whether they are a woman or a man: in many languages the words change also for
who speaks ("Sono stanca", "Sono stanco").

Three engines write the name of who speaks next to the sentence: Ren'Py (e "I'm tired."), RPG Maker (MZ; the others with
the names of Yanfly's and VisuStella's plugins, \\n<Eileen>) and TyranoScript (#Eileen). Their readers have a list
'said' of (text, name). The names and the sentences are in memory/<game>.<language>.speakers.json, so that they are
known also when the game is not read again:
  {"lines": {text: [names of who says it]}, "who": {name: "woman", "man", "main" or "unknown"},
   "found": {name: "woman" or "man"}}
"who" is written only by the user (window: "Glossary", tab "Characters"). "main" is the main character, whose choice is
in main_character.py. "found" is what the game's texts say (people.py): it counts where the user chose nothing, and
"unknown" is the user's "not specified" for one of them. Of those found only the women are used: without knowing it the
translators already speak as a man (see the numbers in main_character.py), and asking again would only take time.
"""
import collections
import os
import re

from . import shared_file
from .main_character import CHOICES, WOMAN

TAIL = ".speakers.json"
MAIN = "main"
UNKNOWN = "unknown"
KINDS = CHOICES + (MAIN, UNKNOWN)
LONGEST = 60  # characters of a name: more is a sentence written in its place
# what RPG Maker, Ren'Py and TyranoScript write inside a name: colours, sizes, icons
_CODES = re.compile(r"\\[A-Za-z]+(?:\[[^\]]*\]|<[^>]*>)?|\\[{}$.|!><^]|\{[^{}]*\}|</?[a-zA-Z][^<>]*>")
_ACTOR = re.compile(r"\\[nN]\[(\d+)\]")


def readable(text, actors=None):
    """A text without the codes of the engine. actors: {number: name} of RPG Maker (\\N[1])."""
    text = _ACTOR.sub(lambda m: (actors or {}).get(int(m.group(1))) or m.group(), text or "")
    text = _ACTOR.sub(lambda m: "\0%s\0" % m.group(1), text)  # (a name that is not there: it stays as it is written)
    return re.sub("\0(\\d+)\0", r"\\N[\1]", _CODES.sub("", text))


def clean_name(name, actors=None):
    """A name as the player reads it, "" if there is none. actors: see readable."""
    name = " ".join(readable(name, actors).split()).strip(":\uff1a ")
    return name if any(c.isalpha() for c in name) and len(name) <= LONGEST else ""


def collect(said, actors=None):
    """{text: [names]} from the (text, name) of the readers."""
    output = {}
    for text, name in said:
        name = clean_name(name, actors)
        if name and name not in output.setdefault(text, []):
            output[text].append(name)
    return {t: names for t, names in output.items() if names}


def path(profile, test=False):
    from .project import memory_path
    return memory_path(profile, test)[:-len(".json")] + TAIL


def _read(file):
    """{"who", "lines", "found"} of a game. A missing or damaged file is as if nothing were known."""
    try:
        data = shared_file.read_json(file)
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    who, lines, found = (data.get(k) if isinstance(data.get(k), dict) else {} for k in ("who", "lines", "found"))
    return {"who": {k: v for k, v in who.items() if v in KINDS},
            "lines": {t: [n for n in names if isinstance(n, str)] for t, names in lines.items()
                      if isinstance(names, list)},
            "found": {k: v for k, v in found.items() if v in CHOICES}}


def read(file):
    """(who, lines) of a game: the user's choices and the sentences."""
    data = _read(file)
    return data["who"], data["lines"]


def recognized(file):
    """{name: "woman" or "man"} of the characters found in the game's texts."""
    return _read(file)["found"]


def in_use(file):
    """(who, lines) for the translation: the user's choices, and the women found among the others."""
    data = _read(file)
    who = {**{name: kind for name, kind in data["found"].items() if kind == WOMAN}, **data["who"]}
    return {name: kind for name, kind in who.items() if kind != UNKNOWN}, data["lines"]


def save(file, who=None, lines=None, found=None):
    """Saves the choices, the sentences or the characters found (None: as they are)."""
    before = _read(file)
    given = {"who": None if who is None else {k: v for k, v in who.items() if v in KINDS}, "lines": lines,
             "found": found}
    after = {k: before[k] if v is None else v for k, v in given.items()}
    if after != before:
        os.makedirs(os.path.dirname(file), exist_ok=True)
        shared_file.save_merging(file, after, before)


def names(lines):
    """[(name, how many sentences)], who speaks most first."""
    count = collections.Counter(n for all_of in lines.values() for n in all_of)
    return sorted(count.items(), key=lambda x: (-x[1], x[0].casefold()))
