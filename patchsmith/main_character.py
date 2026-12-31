"""Whether the game's main character is a woman or a man: in many languages the sentences said to them change ("Sei
stanca", "Sei stanco"), and the game's files don't say it. The same for who speaks ("Sono stanca", "Sono stanco"), in
the engines that write their name (see speakers.py).

The choice is of the user, for each game and language (window: "Glossary"). It is in
memory/<game>.<language>.character.json with the texts translated for that character ({text: "woman"}; the entry without
a text is the choice), so that they are redone if it changes. A text said by a woman to a man has "man/woman", by a
woman to nobody "/woman" (see persons). It works with the translators that accept instructions
(the local one and the AI services).

How the local translator is asked (see backend.Local): the sentence is translated as always (or the saved translation
is taken, if there is one), then asked again as "a man addressing a woman" and "a man addressing a man". Of these two
only the words that differ in gender are taken, and put in the first translation (swap): asked alone, the model also
changed other words. For a woman, if nothing changed, the sentence is asked again with a name in front ("Maria, ...",
"Marco, ..."): on real dialogue this found the words that the first question left for a man ("da solo", "sei pigro").
Only the sentences that speak to someone are asked again (addressed). In the tests of December 2026 with the Fast model,
in Italian, 34 sentences of 36 became feminine (7 without saying it), and who speaks stayed as it was.

For who speaks the questions are "a woman speaking about herself" and "a man speaking about himself" or, when the
sentence is also said to someone, "a woman addressing a man" and "a man addressing a man", so that the words for the
listener stay the same. Out of 36 sentences written for the test ("I got hurt", "I'm so nervous") 32 came out right for
a woman and 35 for a man; out of 110 of a real game, said by women, it changed 4, all right, and 1 stayed masculine.
"""
import difflib
import os
import re

from . import shared_file

TAIL = ".character.json"
WOMAN, MAN = CHOICES = ("woman", "man")
OTHER = {WOMAN: MAN, MAN: WOMAN}
CHOICE = ""  # the entry of the file with the choice
# the languages in which the words said to a woman and to a man are different
LANGUAGES = ("it", "es", "fr", "pt", "ro", "ru", "uk", "pl", "cs", "el", "he", "ar", "hi")
STYLE_WORDS = "a %s addressing a %s"  # who speaks, who is spoken to (for Hy-MT3)
ALONE_WORDS = {WOMAN: "a woman speaking about herself", MAN: "a man speaking about himself"}
CALLED_WORDS = {WOMAN: "Maria, %s", MAN: "Marco, %s"}  # the second question, for the sentences in English
SAYS_WORDS = {WOMAN: "Maria: %s", MAN: "Marco: %s"}
_NAME = re.compile(r"^\W*(\w[\w\u0300-\u036f]*)\s*[,\u060c:!]\s*")  # the name at the start of its answers
_OF_ITSELF = re.compile(r"\b(?:I|me|my|myself)\b", re.I)  # who speaks also says something of themself
_WITHOUT_I = re.compile(r"\b(?:we|us|thanks?|sorry)\b", re.I)  # ("Thanks": "obrigado", "obrigada")
_FEW = 4  # words of a sentence that can be about who speaks without saying it ("Tired already.")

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
    "rei rainha|questo questa|quello quella|quel quella|este esta|ese esa|aquel aquella|esse essa|aquele aquela|"
    "этот эта|тот та|цей ця|той та|ten ta|tento tato").split("|"))
# the words for a person, which have nothing in common either (they can change on their own, the short ones cannot)
_PEOPLE_WORDS = frozenset(tuple(pair.split(" ")) for pair in (
    "uomo donna|hombre mujer|homem mulher|homme femme|monsieur madame|garçon fille|bărbat femeie|"
    "мужчина женщина|парень девушка|чоловік жінка|хлопець дівчина|pan pani|mężczyzna kobieta|chłopak dziewczyna|"
    "chłopiec dziewczynka|muž žena|άντρας γυναίκα|גבר אישה|אתה את|رجل امرأة").split("|"))
_PEOPLE = frozenset(w for pair in _PEOPLE_WORDS for w in pair)
# a word: letters, with the marks that some languages write apart from them, and the apostrophes inside
_MARKS = "\u0300-\u036f\u0591-\u05c7\u0610-\u061a\u064b-\u065f\u0900-\u0903\u093a-\u094f"
_WORD = re.compile(r"(?:[^\W\d_]|[%s]|(?<=[^\W\d_])['\u2019](?=[^\W\d_]))+" % _MARKS)
_SENTENCE_END = re.compile(r"(?<=[.!?\u2026])\s+")
_LONGEST = 3  # words of a piece that changes ("al tuo amico" -> "alla tua amica")


def has_effect(dest_lang):
    """True if in this language the words change."""
    return (dest_lang or "").split("-")[0] in LANGUAGES


def addressed(text, origin):
    """True if a text can be said to the main character: it speaks to someone. For the languages without a list of
    words, every sentence."""
    words = _TO_SOMEONE.get((origin or "").split("-")[0])
    return bool(words.search(text)) if words else len(text.split()) > 2 or len(text) > 12


def about_speaker(text, origin):
    """True if a text can say something of who speaks. For the other languages than English, every sentence."""
    if (origin or "").split("-")[0] != "en":
        return True
    return bool(_OF_ITSELF.search(text) or _WITHOUT_I.search(text)) or \
        len(text.split()) <= _FEW and not re.search(r"\?|\byou", text, re.I)


def can_be_called(text, origin):
    """True if a sentence can also be asked with a name in front (CALLED_WORDS): in English, and only about who is
    spoken to."""
    return (origin or "").split("-")[0] == "en" and not _OF_ITSELF.search(text)


def persons(listener, speaker):
    """For whom a text is translated, as it is noted in the file: who is spoken to, and who speaks after a "/"; None if
    neither is known."""
    return "%s/%s" % (listener or "", speaker) if speaker else listener or None


def context(code):
    """{"listener", "speaker"} for the translators, from the code of 'persons'."""
    return {k: v for k, v in zip(("listener", "speaker"), (code or "").split("/")) if v}


def questions(text, origin, listener, speaker, saved=False):
    """How to ask for the words that change, for the local translator: [(choice, [question, question if the first one
    changed nothing])], a question is (as they are, as they are not, True if it has a name in front), and each of the
    two (style, what to put the text into). saved: there was a translation already, perhaps for the other one."""
    output, addressed_to = [], listener or MAN
    for who, words, called in ((speaker, None, SAYS_WORDS), (listener, STYLE_WORDS, CALLED_WORDS)):
        if not who:
            continue
        both = (who, OTHER[who])
        if words:
            asked = [(STYLE_WORDS % (speaker or MAN, w), "%s") for w in both] + [False]
            again = can_be_called(text, origin)
        elif addressed(text, origin):
            asked, again = [(STYLE_WORDS % (w, addressed_to), "%s") for w in both] + [False], False
        else:
            asked = [(ALONE_WORDS[w], "%s") for w in both] + [False]
            again = (origin or "").split("-")[0] == "en"
        output.append((who, [asked] + ([[(None, called[w]) for w in both] + [True]] if again and (
            who == WOMAN or saved) else [])))
    return output


# --- the words that change ----------------------------------------------------------------------------------------


def _in_gender(man, woman):
    """True if two words are the same one, said to a man and to a woman."""
    a, b = man.casefold(), woman.casefold()
    if a == b:
        return False
    common = len(os.path.commonprefix([a, b]))
    return (a, b) in _SHORT_WORDS or (a, b) in _PEOPLE_WORDS or common >= 2 and (a[common:], b[common:]) in _ENDINGS


def _pairs(man, woman):
    """[((first, after the last) word of 'man', the same of 'woman')] of the pieces that differ in gender. If the words
    next to one that changes are others too ("il tasto giusto", "la chiave giusta"), they are a single piece; the other
    differences are not in the list. man and woman: the words of the two translations."""
    output = []
    a, b = [_same(w) for w in man], [_same(w) for w in woman]
    for kind, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if kind != "replace":
            continue
        if i2 - i1 == j2 - j1:
            found = [((i, i + 1), (j, j + 1)) for i, j in zip(range(i1, i2), range(j1, j2)) if _in_gender(man[i],
                                                                                                           woman[j])]
            output += found if len(found) in (0, i2 - i1) else [((i1, i2), (j1, j2))]
        elif max(i2 - i1, j2 - j1) <= _LONGEST and (_in_gender(*(re.sub(r"\W", "", "".join(x)) for x in (
                man[i1:i2], woman[j1:j2]))) or (  # "un amico", "un'amica"; "l'uomo", "la donna"
                    a[i2 - 1].split("'")[-1], b[j2 - 1].split("'")[-1]) in _PEOPLE_WORDS):
            output.append(((i1, i2), (j1, j2)))
        else:
            found = [(i, j) for i in range(i1, i2) for j in range(j1, j2) if _in_gender(man[i], woman[j])]
            if len(found) == 1 and 1 in (i2 - i1, j2 - j1) and not _is_short(a[found[0][0]], b[found[0][1]]):
                (i, j), = found  # "sposato, sai", "sposata, lo sai": the word more is not needed
                output.append(((i, i + 1), (j, j + 1)))
            elif found:
                output.append(((i1, i2), (j1, j2)))
    return output


def _is_short(one, other):
    """True for two articles, or other words that only go with the next one."""
    return (one, other) in _SHORT_WORDS or (other, one) in _SHORT_WORDS


def _in_order(old, new, choice):
    """The words for a man, those for a woman."""
    return (old, new) if choice == WOMAN else (new, old)


def _same(word):
    """A word as it is compared: without capitals, with one kind of apostrophe."""
    return word.casefold().replace("\u2019", "'")


def _as_written(word, like):
    """A word with the capitals of the one it replaces."""
    if len(like) > 1 and like.isupper():
        return word.upper()
    return word[:1].upper() + word[1:] if like[:1].isupper() else word[:1].lower() + word[1:]


def swap(plain, wanted, other, choice, whole=True):
    """The translation 'plain' with the words that change for who is spoken to. wanted, other: the same text said to the
    main character as they are and as they are not (choice: WOMAN or MAN is the first). A sentence of 'wanted' is taken
    whole when the words that change are not in 'plain', which says it in another way (whole=False: then it stays as it
    is, and so do the pieces with other words too). When nothing changes in gender, 'plain'."""
    if not wanted or not other or wanted == other or wanted == plain:
        return plain
    texts = [_SENTENCE_END.split(x) for x in (plain, wanted, other)]
    if len({len(x) for x in texts}) > 1:
        return _swap_one(plain, wanted, other, choice, whole)
    spaces = _SENTENCE_END.findall(plain) + [""]
    return "".join(_swap_one(*three, choice, whole) + space for *three, space in zip(*texts, spaces))


def swap_called(plain, wanted, other, choice):
    """swap, for the answers to the question with a name in front (CALLED_WORDS, SAYS_WORDS): only the words that
    change, and never those of the name. An article alone does not change ("il re" would become "la re")."""
    names = [_NAME.match(x or "") for x in (wanted, other)]
    if not all(names) or names[0].group(1) == names[1].group(1):
        return plain
    return swap(plain, wanted[names[0].end():], other[names[1].end():], choice, whole=False)


def _swap_one(plain, wanted, other, choice, whole):
    """swap, for one sentence."""
    refused = wanted if whole else plain
    spans = {name: list(_WORD.finditer(text)) for name, text in (("plain", plain), ("new", wanted), ("old", other))}
    words = {name: [m.group() for m in found] for name, found in spans.items()}
    if choice == WOMAN:
        pairs = _pairs(words["old"], words["new"])
    else:
        pairs = [(old, new) for new, old in _pairs(words["new"], words["old"])]
    here, there, said = ([_same(w) for w in words[n]] for n in ("plain", "old", "new"))
    if not whole:
        changing = {o1 for (o1, _), _ in pairs}
        pairs = [((o1, o2), (n1, n2)) for (o1, o2), (n1, n2) in pairs
                 if o2 - o1 != n2 - n1 or all(map(_in_gender, *_in_order(there[o1:o2], said[n1:n2], choice)))
                 and not (o2 - o1 == 1 and _is_short(there[o1], said[n1]) and o2 not in changing)]
    if not pairs:
        return plain
    place = {}  # word of 'other' -> the same word of 'plain'
    for i, j, size in difflib.SequenceMatcher(None, here, there, autojunk=False).get_matching_blocks():
        place.update({j + k: i + k for k in range(size)})
    changes = []
    for (o1, o2), (n1, n2) in pairs:
        old, new = there[o1:o2], said[n1:n2]
        start = place.get(o1)
        times = [sum(x[i:i + len(old)] == old for i in range(len(x))) for x in (here, there)]
        # the same word, but perhaps said of someone else: "Il gatto è stanco", "Mr Dupont is waiting for you"
        if times[0] and (times[0] != times[1] or start is None and not _PEOPLE.isdisjoint(old)):
            if any(here[i:i + len(new)] == new for i in range(len(here))):
                continue  # already as it must be
            return refused
        if start is None or here[start:start + len(old)] != old:
            starts = [i for i in range(len(here)) if here[i:i + len(old)] == old]
            if not starts and any(here[i:i + len(new)] == new for i in range(len(here))):
                continue  # already as it must be
            if len(starts) != 1:
                return refused
            start = starts[0]
        end = start + len(old)
        # another word before the one that changes ("hai cresciuto", "sei cresciuta"): they go together
        if min(start, o1, n1) and here[start - 1] != there[o1 - 1] == said[n1 - 1] and \
                here[start - 2:start - 1] == there[o1 - 2:o1 - 1]:
            start, n1 = start - 1, n1 - 1
        first, last = spans["plain"][start], spans["plain"][end - 1]
        piece = wanted[spans["new"][n1].start():spans["new"][n2 - 1].end()]
        changes.append((first.start(), last.end(), _as_written(piece, plain[first.start():last.end()])))
    changes.sort()
    if any(a[1] > b[0] for a, b in zip(changes, changes[1:])):
        return refused
    for start, end, piece in reversed(changes):
        plain = plain[:start] + piece + plain[end:]
    return plain


_CODES = {persons(listener, speaker) for listener in (None,) + CHOICES for speaker in (None,) + CHOICES} - {None}


# --- the choice of a game ---------------------------------------------------------------------------------------------


def path(profile, test=False):
    from .project import memory_path
    return memory_path(profile, test)[:-len(".json")] + TAIL


def read(file):
    """{text: for whom} of a game's file (see persons), with the choice of the game in the entry CHOICE. A missing or
    damaged file is as if nothing had been chosen."""
    try:
        data = shared_file.read_json(file)
    except (OSError, ValueError):
        return {}
    data = data if isinstance(data, dict) else {}
    return {k: v for k, v in data.items() if v in (CHOICES if k == CHOICE else _CODES)}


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
