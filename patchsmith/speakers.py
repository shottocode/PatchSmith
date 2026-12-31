"""Who says each sentence of a game, and whether they are a woman or a man: in many languages the words change also for
who speaks ("Sono stanca", "Sono stanco").

Three engines write the name of who speaks next to the sentence: Ren'Py (e "I'm tired."), RPG Maker (MZ; the others with
the names of Yanfly's and VisuStella's plugins, \\n<Eileen>) and TyranoScript (#Eileen). Their readers have a list
'said' of (text, name). The names and the sentences are in memory/<game>.<language>.speakers.json, so that they are
known also when the game is not read again:
  {"lines": {text: [names of who says it]}, "who": {name: "woman", "man" or "main"}}
"who" is written only by the user (window: "Glossary", tab "Characters"): PatchSmith does not guess. "main" is the main
character, whose choice is in main_character.py.
"""
import collections
import os
import re

from . import shared_file
from .main_character import CHOICES

TAIL = ".speakers.json"
MAIN = "main"
KINDS = CHOICES + (MAIN,)
LONGEST = 60  # characters of a name: more is a sentence written in its place
# what RPG Maker, Ren'Py and TyranoScript write inside a name: colours, sizes, icons
_CODES = re.compile(r"\\[A-Za-z]+(?:\[[^\]]*\]|<[^>]*>)?|\\[{}$.|!><^]|\{[^{}]*\}|</?[a-zA-Z][^<>]*>")
_ACTOR = re.compile(r"\\[nN]\[(\d+)\]")


def clean_name(name, actors=None):
    """A name as the player reads it, "" if there is none. actors: {number: name} of RPG Maker (\\N[1])."""
    name = _ACTOR.sub(lambda m: (actors or {}).get(int(m.group(1))) or m.group(), name or "")
    name = _ACTOR.sub(lambda m: "\0%s\0" % m.group(1), name)  # (a name that is not there: it stays as it is written)
    name = re.sub("\0(\\d+)\0", r"\\N[\1]", _CODES.sub("", name))
    name = " ".join(name.split()).strip(":\uff1a ")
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


def read(file):
    """(who, lines) of a game. A missing or damaged file is as if nothing were known."""
    try:
        data = shared_file.read_json(file)
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    who, lines = (data.get(k) if isinstance(data.get(k), dict) else {} for k in ("who", "lines"))
    return ({k: v for k, v in who.items() if v in KINDS},
            {t: [n for n in names if isinstance(n, str)] for t, names in lines.items() if isinstance(names, list)})


def save(file, who=None, lines=None):
    """Saves the choices, or the sentences (None: as they are)."""
    before_who, before_lines = read(file)
    before = {"who": before_who, "lines": before_lines}
    after = {"who": before_who if who is None else {k: v for k, v in who.items() if v in KINDS},
             "lines": before_lines if lines is None else lines}
    if after != before:
        os.makedirs(os.path.dirname(file), exist_ok=True)
        shared_file.save_merging(file, after, before)


def names(lines):
    """[(name, how many sentences)], who speaks most first."""
    count = collections.Counter(n for all_of in lines.values() for n in all_of)
    return sorted(count.items(), key=lambda x: (-x[1], x[0].casefold()))
