"""The words that the player has to type: passwords, answers to riddles.

The game compares what was typed with a word written in its code, which stays in the original language: with "say the
word lantern" translated whole, the player reads a word that the game does not accept. So in the texts that give the
word away it stays as it is (clues), and at the end the player is told that some answers are typed in the original
language. The words come from adapter_renpy (renpy_code.answers) and, for RPG Maker, from in_events.

What the player types is nearly always the name of the main character, and many games have a joke for some names:
that is not an answer. It is told from what the game does with it: a name is shown in the sentences, or belongs to
someone of the party.

They stay in the game profile as profile["typed_words"] = {"words": [the words], "kept": [[text, [the words in it]]]}:
Project protects them like the names of the game, each one only in its texts.
"""
import collections
import re

MAX_LENGTH = 60  # letters of an answer: what is longer is a sentence
RARE = 3  # a word said by so many texts at most is there as a clue
OFTEN = 20  # ... and by more than these is an ordinary word: "say nothing"
HIGHLIGHTED = 5  # a word in color in more texts than these is a thing of the game, like the others in that color

# answers that are also ordinary words of every sentence and button: only where it is clear that they must be typed
_ORDINARY = set("yes no y n ok okay true false i me you he she it we they the a an and or not si s\u00ed sim n\u00e3o "
                "nao oui non ja nein \u0434\u0430 \u043d\u0435\u0442".split())
_PASSWORD = (r"pass ?(?:word|code|phrase)|(?:code|magic|secret|key) ?word|parola d['\u2019]ordine|parola chiave|"
             r"contrase\u00f1a|mot de passe|passwort|kennwort|losungswort|losung|senha|palavra-passe|"
             r"\u043f\u0430\u0440\u043e\u043b\w*")
_ANSWER = (r"word|code|answer|solution|parola|codice|risposta|soluzione|palabra|c\u00f3digo|respuesta|"
           r"soluci\u00f3n|mot|r\u00e9ponse|wort|antwort|l\u00f6sung|palavra|resposta|solu\u00e7\u00e3o|"
           r"\u0441\u043b\u043e\u0432\u043e|\u043a\u043e\u0434|\u043e\u0442\u0432\u0435\u0442|"
           r"\u043e\u0442\u0433\u0430\u0434\u043a\u0430")
_TYPE = (r"type|write|scrivi|digita|inserisci|escribe|teclea|introduce|\u00e9cris|\u00e9crivez|tapez|"
         r"schreib|schreibe|tippe|escreva|digite|\u0432\u0432\u0435\u0434\u0438|\u043d\u0430\u043f\u0438\u0448\u0438")
_SAY = r"say|answer|speak|whisper|shout|utter|rispondi|dites|sag|sage|diga|\u0441\u043a\u0430\u0436\u0438"
_GAP = r"[^\w.!?\u2026]+"  # between two words of the same sentence


def _before(words, between):
    """One of these words, and then at most 'between' others, at the end of what comes before."""
    return re.compile(r"(?<!\w)(?:%s)%s(?:\w+%s){0,%d}$" % (words, _GAP, _GAP, between), re.I)


_CALLED_FOR = [_before(_PASSWORD, 6), _before(_ANSWER, 2)]
_SAID = _before(_SAY, 1)
_TYPED = _before(_TYPE, 1)
# "Moonlight: that is the password"
_AFTER = re.compile(r"%s(?:\w+%s){0,3}(?:%s)(?!\w)|%s(?:is|was) (?:the|my|your) (?:%s)(?!\w)" % (
    _GAP, _GAP, _PASSWORD, _GAP, _ANSWER), re.I)
_QUOTES = "\"\u201c\u201d\u201e\u00ab\u00bb\u2039\u203a\u300c\u300d\u300e\u300f"
_SINGLE = "'\u2018\u2019"
_OPENED = re.compile(r"(?:[%s]|(?<!\w)[%s])\x01?$" % (_QUOTES, _SINGLE))
_CLOSED = re.compile(r"[.,;:!?\u2026]{0,3}\x01?[%s%s]" % (_QUOTES, _SINGLE))
_COLORED = re.compile(r"[.,;:!?\u2026]{0,3}[ ]?\x01")
# codes of Ren'Py and RPG Maker: those that make a word stand out, and the others, which are not seen
_STYLE = re.compile(r"\\c\[[^\[\]]*\]|\{/?(?:color|b|i|u|s|font|size|outlinecolor|alpha)\b[^{}]*\}|"
                    r"</?(?:b|i|u|color)\b[^<>]*>", re.I)
_CODE = re.compile(r"\\[A-Za-z]+(?:\[[^\[\]]*\]|<[^<>]*>)?|\\[^A-Za-z\s]|\{[^{}]*\}|\[[^\[\]]*\]|<[^<>]*>")


def answer(text, names=()):
    """The word to type of a text that the game compares with what was typed, or None: nothing to type, only numbers,
    a letter alone ("A, B or C?"), the name of someone of the game (names: in lowercase)."""
    text = text.strip() if isinstance(text, str) else ""
    if not any(c.isalpha() for c in text) or len(text) > MAX_LENGTH or "\n" in text or text.casefold() in names \
            or len(text) == 1 and text < "\u0530":  # (not in the alphabets where it can be a whole word)
        return None
    return text


def _marked(flat, start, end, plain, often, spoken):
    """True if the word between 'start' and 'end' is there as a word to type: in quotes, in capitals, after "the
    password is"... flat: the text with \\x01 in place of the codes of the colors, and without the others."""
    before, after, word = flat[max(0, start - 120):start], flat[end:end + 120], flat[start:end]
    if _OPENED.search(before) and _CLOSED.match(after) or _TYPED.search(before):
        return True
    if plain:
        return False
    if any(r.search(before) for r in _CALLED_FOR) or _AFTER.match(after) or not often and _SAID.search(before):
        return True
    if len(word) < 3 or not word.isupper():
        return False
    others = [c for c in before + after if c.isalpha()]
    return any(c.islower() for c in others) or spoken and not others


def clues(words, spoken, labels=()):
    """[[text, [the words in it that stay as they are, written as they are there]]] of the texts that say a word to
    type. spoken: the sentences of the game; labels: its other texts (buttons, names), where a word alone is not a
    clue."""
    words = {w.casefold() for w in words if len(w) > 1}
    if not words:
        return []
    any_word = re.compile(r"(?<![^\W\d_])(?:%s)(?![^\W\d_])" % "|".join(
        map(re.escape, sorted(words, key=len, reverse=True))), re.I)
    spoken = dict.fromkeys(t for t in spoken if isinstance(t, str))
    found, said, colored = [], collections.Counter(), collections.Counter()
    for text in dict.fromkeys([*spoken, *labels]):
        if not any_word.search(text):
            continue
        flat = _CODE.sub("", _STYLE.sub("\x01", text))
        places = [(m.start(), m.end(), m.group().casefold(), flat[max(0, m.start() - 9):m.start()].rstrip(" ")
                   .endswith("\x01") and bool(_COLORED.match(flat, m.end()))) for m in any_word.finditer(flat)]
        found.append((text, flat, places))
        said.update({w for _s, _e, w, _c in places})
        colored.update({w for _s, _e, w, in_color in places if in_color})
    output = []
    for text, flat, places in found:
        sentence = text in spoken or len(flat.split()) > 3
        kept = []
        for start, end, word, in_color in places:
            plain = word in _ORDINARY
            if _marked(flat, start, end, plain, said[word] > OFTEN, text in spoken) or not plain and (
                    in_color and colored[word] <= HIGHLIGHTED or
                    sentence and len(word) > 2 and said[word] <= RARE):
                kept.append(flat[start:end])
        if kept:
            output.append([text, sorted(set(kept))])
    return output


def profile_entry(words, spoken, labels=()):
    """What goes into the game profile, or None if the game has no answers to type."""
    words = sorted(set(words))
    return {"words": words, "kept": clues(words, spoken, labels)} if words else None


def note(profile, known):
    """Puts in the game profile what profile_entry gives."""
    profile.pop("typed_words", None)
    if known:
        profile["typed_words"] = known


# --- RPG Maker -------------------------------------------------------------------------------------------------------

_TYPE_NAME, _CONDITION, _PARTY = 303, 111, 129  # the commands of the events
_SHOWN_NAME = re.compile(r"\\n\[(\d{1,6})\]", re.I)
_STRING = r"(?:\"[^\"\\\n]*\"|'[^'\\\n]*')"
# the name of a character in a script: $gameActors.actor(2).name().toLowerCase(), $game_actors[2].name.downcase
_NAME = (r"(?:\$gameActors\.actor\(\s*(\d{1,6})\s*\)\.(?:name\(\)|_name)|"
         r"\$game_actors\[\s*(\d{1,6})\s*\]\.name(?!\w))"
         r"(?:\.(?:to(?:Lower|Upper)Case|trim|downcase|upcase|capitalize|swapcase|strip)(?!\w)(?:\(\))?)*")
_COMPARED = (re.compile(_NAME + r"\s*[=!]==?\s*(" + _STRING + ")"),
             re.compile("(" + _STRING + r")\s*[=!]==?\s*" + _NAME),
             re.compile(r"(\[[^\[\]\n]{1,500}\])\.(?:includes|include\?|indexOf|index)[ (]\s*" + _NAME))


def _commands(data):
    """(code, parameters) of the commands of the events, wherever they are."""
    todo = [data]
    while todo:
        value = todo.pop()
        if isinstance(value, dict):
            code, values = value.get("code"), value.get("parameters")
            if isinstance(code, int) and isinstance(values, list):
                yield code, values
            todo += [v for v in value.values() if isinstance(v, (dict, list))]
        elif isinstance(value, list):
            todo += [v for v in value if isinstance(v, (dict, list))]


def in_scripts(code):
    """[(number of the character, text)] of the comparisons with a character's name in a piece of Ruby or JavaScript."""
    output = []
    for regex in _COMPARED if "ctors" in code else ():
        for m in regex.finditer(code):
            groups = [g for g in m.groups() if g]
            number = next(int(g) for g in groups if g.isdecimal())
            output += [(number, s[1:-1]) for g in groups if not g.isdecimal() for s in re.findall(_STRING, g)]
    return output


def in_events(files, system):
    """The words that the events of an RPG Maker game compare with a name typed by the player ("Name Input Processing",
    then the condition "the actor's name is..."): the games without plugins use a character that nobody sees. files:
    the RpgMakerFile of the game, with their final units; system: the data of System."""
    typed, party, compared = set(), set(), []  # (party: also those whose name is shown)
    for key in ("partyMembers", "party_members"):
        members = system.get(key)
        party.update(n for n in members if isinstance(n, int)) if isinstance(members, list) else None
    for f in files:
        for code, values in _commands(f.data):
            if code == _TYPE_NAME and values and isinstance(values[0], int):
                typed.add(values[0])
            elif code == _PARTY and len(values) > 1 and values[1] == 0 and isinstance(values[0], int):
                party.add(values[0])
            elif code == _CONDITION and len(values) > 3 and values[0] == 4 and values[2] == 1 and \
                    isinstance(values[1], int):
                compared.append((values[1], values[3]))
            for text in [t for v in values for t in (v if isinstance(v, list) else [v]) if isinstance(t, str)]:
                party.update(map(int, _SHOWN_NAME.findall(text)))  # (alone, "\\N[2]", it is not a text to translate)
                if code not in (401, 405):
                    compared += in_scripts(text)
    if not typed or not compared:
        return []
    units = [u for f in files for u in f.units.values()]
    typed -= party | {int(n) for u in units for n in _SHOWN_NAME.findall(u.text)}
    names = {name.strip().casefold() for f in files for name in [*f.actors().values(), *(n for _t, n in f.said())]}
    return [w for w in (answer(text, names) for number, text in compared if number in typed) if w]
