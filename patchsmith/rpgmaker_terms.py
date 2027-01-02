"""The words that RPG Maker itself puts in every new game in English (menus, shop, battle messages, elements, types of
weapons): nearly all the authors leave them as they are, and alone they say too little to a translator ("Clear" takes
off the whole equipment, "Bow" is a weapon, "%1's Party" is not a celebration). Their translations are ready, in
data/rpgmaker_menus.tsv: a row for each text, a column for each language. They were written for PatchSmith, looking at
how each text is used on the screen. An empty cell takes the language without its region ("pt-BR" -> "pt").

%1, %2... are the values that the game puts in the text. XP, VX and VX Ace write all of them as %s, in the order of the
original: a translation with another order can only be used if the two values may be swapped ("50 HP", "HP 50").
"""
import itertools
import os
import re

TABLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "rpgmaker_menus.tsv")
_VALUE = re.compile(r"%\d")
_tables = {}  # {language: {text: translation}}


def read(path, dest):
    """{text: translation} of a table for a language; empty if the table does not have it."""
    with open(path, encoding="utf-8") as f:
        rows = [line.split("\t") for line in f.read().splitlines()]
    names = rows[0]
    columns = [names.index(name) for name in (dest, dest.split("-")[0]) if name in names[1:]]
    cells = {row[0]: [row[i] for i in columns if i < len(row) and row[i]] for row in rows[1:]}
    return {text: found[0] for text, found in cells.items() if found}


def table(dest):
    """{text: translation} for a language; empty if it is not among those of the table."""
    if dest not in _tables:
        _tables[dest] = read(TABLE, dest)
    return _tables[dest]


def translation(text, orig, dest):
    """The ready translation of a text that the game has among the words of RPG Maker (see engine_words in
    adapter_rpgmaker and adapter_rgss); None if there is none."""
    if orig.split("-")[0] != "en":
        return None
    words, core = table(dest), text.strip()
    asked, in_order = core.replace("\u2019", "'"), "%s" in core
    if in_order:
        numbers = itertools.count(1)
        asked = re.sub("%s", lambda _m: "%%%d" % next(numbers), asked)
    found = words.get(asked)
    if found is None and asked.isupper() and "%" not in asked:  # "NEW GAME"
        found = next((v.upper() for k, v in words.items() if k.upper() == asked), None)
    if found is not None and in_order:
        found = found.replace("%3 %2", "%2 %3")
        if _VALUE.findall(found) != sorted(_VALUE.findall(found)):
            return None
        found = _VALUE.sub("%s", found)
    return None if found is None else text.replace(core, found)
