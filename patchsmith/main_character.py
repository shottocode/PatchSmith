"""Whether the game's main character is a woman or a man: in many languages the sentences said to them change ("Sei
stanca", "Sei stanco"), and the game's files don't say it.

The choice is of the user, for each game and language (window: "Glossary"). It is in
memory/<game>.<language>.character.json with the texts translated for that character ({text: "woman"}; the entry without
a text is the choice), so that they are redone if it changes. It works with the translators that accept instructions
(the local one and the AI services).

How the local translator is asked (see backend.Local): the sentence is translated as always, then again as "a man
addressing a woman" and "a man addressing a man". Of these two only the words that differ in gender are taken, and put
in the first translation (swap): asked alone, the model also changed other words. Only the sentences that speak to
someone are asked again (addressed). In the tests of December 2026 with the Fast model, in Italian, 32 sentences of 36
became feminine (7 without saying it), and who speaks stayed as it was.

What it does not do: the sentences the main character says ("I'm tired"): the files don't say who speaks.
"""
import difflib
import os
import re

from . import shared_file

TAIL = ".character.json"
WOMAN, MAN = CHOICES = ("woman", "man")
CHOICE = ""  # the entry of the file with the choice
# the languages in which the words said to a woman and to a man are different
LANGUAGES = ("it", "es", "fr", "pt", "ro", "ru", "uk", "pl", "cs", "el", "he", "ar", "hi")
STYLE_WORDS = {WOMAN: "a man addressing a woman", MAN: "a man addressing a man"}  # (for Hy-MT3)

# who speaks to someone, in the languages of the games: the others are asked for every sentence
_TO_SOMEONE_WORDS = {
    "en": r"\b(?:you|yourself|thou|thee|welcome)\b|\bget (?:ready|lost|dressed|hurt|well|comfortable)\b|"
          r"(?:^|[.!?\u2026,;:]\s*)(?:(?:please|just|now|always|never|don['\u2019]t|do not)\s+)*"
          r"(?:be|stay|keep|feel|remain|become)\s+\w",
    "es": r"\b(?:tú|te|ti|contigo|usted(?:es)?|vos|eres|estás|fuiste|eras|estabas|has|bienvenid[oa]s?)\b",
    "fr": r"\b(?:tu|te|toi|vous|bienvenue)\b|\bt['\u2019]",
    "de": r"\b(?:du|dich|dir|ihr|euch|willkommen)\b|\b(?-i:Sie|Ihnen)\b",
    "it": r"\b(?:tu|te|ti|voi|vi|sei|hai|eri|benvenut[oaie]|bentornat[oaie])\b",
    "pt": r"\b(?:tu|te|ti|contigo|vocês?|bem-vind[oa]s?)\b",
    "ru": r"\b(?:ты|тебя|тебе|тобой|вы|вас|вам|вами)\b",
    "ja": "あなた|貴方|貴女|君|きみ|キミ|お前|おまえ|オマエ|あんた|アンタ|貴様|ようこそ",
    "zh": "[你妳您]|欢迎|歡迎",
    "ko": "너|넌|널|네가|니가|당신|자네|그대|환영",
}
_TO_SOMEONE = {code: re.compile(words, re.I) for code, words in _TO_SOMEONE_WORDS.items()}

# how a word ends for a man and for a woman, after the part they have in common ("stanc-o", "stanc-a"). Of all the
# languages together: a pair is looked at only if one translation is for a man and the other for a woman
_ENDINGS_WORDS = (
    # Italian, Spanish, Portuguese, Romanian
    "o a|i e|e a|- a|os as|es as|- as|ore rice|ori rici|or riz|e ina|o ina|o etta|- ssa|e essa|- la|lo la|oi e|"
    "i -|i he|"
    "- gina|y ina|ún una|ón ona|ín ina|és esa|o -|ão ã|m a|eu ua|"
    "- ă|u ă|es easă|"
    # French
    "- e|s es|- es|r se|rs ses|eur rice|eurs rices|x se|x ce|f ve|fs ves|er ère|ers ères|et ète|ets ètes|"
    "- ne|- le|- te|- tte|au lle|aux lles|u lle|- he|c que|- ue|on a|ain ine|s ïne|"
    # Russian, Ukrainian
    "- а|ый ая|ий ая|ой ая|ий а|ся ась|ёл ла|ел ла|ён ена|ин на|- ла|ым ой|им ей|им ой|ого у|ого ую|ого ой|в ла|"
    "вся лася|вся лась|ец ица|"
    # Polish, Czech
    "y a|eś aś|em am|ym ą|im ą|ego ą|ien na|ów owa|ął ęła|ąłeś ęłaś|edł ła|edłeś łaś|ý á|ý a|"
    "ám ama|ého ou|ým ou|"
    # Greek, Hebrew, Arabic, Hindi
    "ος η|ος α|ός ή|ός ά|ο η|ό ή|ον ην|- ה|- ת|ה ית|- י|- ة|- ي|- ة\u064b|ा ी|े ी")
_ENDINGS = frozenset(tuple("" if x == "-" else x for x in pair.split(" ")) for pair in _ENDINGS_WORDS.split("|"))
# the short words, which have nothing in common
_SHORT_WORDS = frozenset(tuple(pair.split(" ")) for pair in (
    "il la|lo la|i le|gli le|el la|le la|o a|do da|no na|ao à|pelo pela|os as|dos das|nos nas|mon ma|ton ta|son sa|"
    "seu sua|teu tua|meu minha|mi mia|ce cette|ο η|τον την|στον στην|re regina|rey reina|roi reine|"
    "rei rainha").split("|"))
# a word: letters, with the marks that some languages write apart from them, and the apostrophes inside
_MARKS = "\u0300-\u036f\u0591-\u05c7\u0610-\u061a\u064b-\u065f\u0900-\u0903\u093a-\u094f"
_WORD = re.compile(r"(?:[^\W\d_]|[%s]|(?<=[^\W\d_])['\u2019](?=[^\W\d_]))+" % _MARKS)
_LONGEST = 3  # words of a piece that changes ("al tuo amico" -> "alla tua amica")


def has_effect(dest_lang):
    """True if in this language the words change."""
    return (dest_lang or "").split("-")[0] in LANGUAGES


def addressed(text, origin):
    """True if a text can be said to the main character: it speaks to someone. For the languages without a list of
    words, every sentence."""
    words = _TO_SOMEONE.get((origin or "").split("-")[0])
    return bool(words.search(text)) if words else len(text.split()) > 2 or len(text) > 12


# --- the words that change ----------------------------------------------------------------------------------------


def _in_gender(man, woman):
    """True if two words are the same one, said to a man and to a woman."""
    a, b = man.casefold(), woman.casefold()
    if a == b:
        return False
    common = len(os.path.commonprefix([a, b]))
    return (a, b) in _SHORT_WORDS or common >= 2 and (a[common:], b[common:]) in _ENDINGS


def _pairs(man, woman):
    """([((first, after the last) word of 'man', the same of 'woman')] of the pieces that differ in gender, True if the
    two say the rest with other words too). man and woman: the words of the two translations."""
    output, others = [], False
    a, b = [_same(w) for w in man], [_same(w) for w in woman]
    for kind, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if kind != "replace":
            continue
        if i2 - i1 == j2 - j1:
            found = [((i, i + 1), (j, j + 1)) for i, j in zip(range(i1, i2), range(j1, j2)) if _in_gender(man[i],
                                                                                                           woman[j])]
            others = others or len(found) < i2 - i1
            output += found
        elif max(i2 - i1, j2 - j1) <= _LONGEST and _in_gender(*(re.sub(r"\W", "", "".join(x)) for x in (
                man[i1:i2], woman[j1:j2]))):  # "un amico", "un'amica"
            output.append(((i1, i2), (j1, j2)))
        else:
            others = True
    return output, others


def _same(word):
    """A word as it is compared: without capitals, with one kind of apostrophe."""
    return word.casefold().replace("\u2019", "'")


def _as_written(word, like):
    """A word with the capitals of the one it replaces."""
    if len(like) > 1 and like.isupper():
        return word.upper()
    return word[:1].upper() + word[1:] if like[:1].isupper() else word[:1].lower() + word[1:]


def swap(plain, wanted, other, choice):
    """The translation 'plain' with the words that change for who is spoken to. wanted, other: the same sentence said to
    the main character as they are and as they are not (choice: WOMAN or MAN is the first). The answer is 'wanted' when
    the words that change are not in 'plain', which says it in another way, or when the two sentences differ in other
    words too: "la chiave giusta" and "il tasto giusto" change for the key. When nothing changes in gender, 'plain'."""
    if not wanted or not other or wanted == other or wanted == plain:
        return plain
    spans = {name: list(_WORD.finditer(text)) for name, text in (("plain", plain), ("new", wanted), ("old", other))}
    words = {name: [m.group() for m in found] for name, found in spans.items()}
    if choice == WOMAN:
        pairs, others = _pairs(words["old"], words["new"])
    else:
        pairs, others = _pairs(words["new"], words["old"])
        pairs = [(old, new) for new, old in pairs]
    if not pairs:
        return plain
    if others:
        return wanted
    here, there = ([_same(w) for w in words[n]] for n in ("plain", "old"))
    place = {}  # word of 'other' -> the same word of 'plain'
    for i, j, size in difflib.SequenceMatcher(None, here, there, autojunk=False).get_matching_blocks():
        place.update({j + k: i + k for k in range(size)})
    changes = []
    for (o1, o2), (n1, n2) in pairs:
        old, new = there[o1:o2], [_same(w) for w in words["new"][n1:n2]]
        start = place.get(o1)
        if start is None or here[start:start + len(old)] != old:
            starts = [i for i in range(len(here)) if here[i:i + len(old)] == old]
            if not starts and any(here[i:i + len(new)] == new for i in range(len(here))):
                continue  # already as it must be
            if len(starts) != 1:
                return wanted
            start = starts[0]
        first, last = spans["plain"][start], spans["plain"][start + len(old) - 1]
        piece = wanted[spans["new"][n1].start():spans["new"][n2 - 1].end()]
        changes.append((first.start(), last.end(), _as_written(piece, plain[first.start():last.end()])))
    changes.sort()
    if any(a[1] > b[0] for a, b in zip(changes, changes[1:])):
        return wanted
    for start, end, piece in reversed(changes):
        plain = plain[:start] + piece + plain[end:]
    return plain


# --- the choice of a game ---------------------------------------------------------------------------------------------


def path(profile, test=False):
    from .project import memory_path
    return memory_path(profile, test)[:-len(".json")] + TAIL


def read(file):
    """{text: choice} of a game's file, with the choice of the game in the entry CHOICE. A missing or damaged file is as
    if nothing had been chosen."""
    try:
        data = shared_file.read_json(file)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if v in CHOICES} if isinstance(data, dict) else {}


def chosen(profile, test=False):
    """WOMAN, MAN or None (not said) for the game of this profile."""
    return read(path(profile, test)).get(CHOICE)


def choose(profile, choice, test=False):
    """Saves the choice of a game (None: not said). The texts are redone at the next translation."""
    file = path(profile, test)
    before = read(file)
    after = {k: v for k, v in before.items() if k != CHOICE}
    if choice in CHOICES:
        after[CHOICE] = choice
    if after != before:
        os.makedirs(os.path.dirname(file), exist_ok=True)
        shared_file.save_merging(file, after, before)
