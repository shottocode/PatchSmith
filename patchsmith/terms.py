"""The terms of a game that its translations call in different ways: "relic" that becomes now "reliquia", now
"artefatto". The translators work on one text at a time, so the same thing can change name from one text to the next.

Only a list for the user, who chooses the right word in the "Glossary" window (gui_glossary): a glossary made by the
program alone also repeated the wrong words everywhere. No translator is needed: the originals are compared with the
translations already saved.

1. The terms (candidates): the short texts of the game (names of items, menus) that are also inside other texts, the
   words written with a capital letter in the middle of a sentence and, in English, the nouns that come back often.
2. Which word of each translation stands for the term (_Alignment): the classic statistical word alignment (IBM model
   1), learned from the game's own texts. Endings do not count ("reliquia" and "reliquie" are one: stem).
3. A term is listed if at least two different words are used for it.

Not for the languages written without spaces (Japanese, Chinese, Thai), where the words of a translation cannot be told
apart this way.
"""
import collections
import re
import unicodedata

from . import language
from .text import _CJK

MIN_TEXTS = 4  # with fewer texts a second word is hardly a sign of anything
MOST_USED = 0.85  # above this share of the texts the term has one translation, with a few exceptions
MAX_WORDS = 3  # in a term
MAX_PAIRS = 2_000_000  # pairs of words (original, translation) to look at: beyond, the longest texts are left out
MAX_LENGTH = 60  # words of a text: in longer ones the alignment is a guess
ROUNDS = 5  # of the alignment
RARE = 3.0  # a word seen once or twice in the originals must not take the translation of the others
MAX_TERMS = 60  # shown at most
WITHOUT_SPACES = ("ja", "zh-hans", "zh-hant", "th")

# (..._WORDS: not texts of the interface)
_STOP_WORDS = set("""
    a an the this that these those my your his her its our their some any no each every all both either neither one
    two three another other such what which who whom whose when where why how if then than as so too very not and or
    but nor yet of in on at by for with without from into onto to up down out off over under again once here there
    is are was were be been being am do does did done doing have has had having will would shall should can could
    may might must ought i you he she it we they me him them us mine yours hers ours theirs myself yourself itself
    yes ok just only also even still already ever never always often now today more most less least much many few
    lot own same about after before between during through until while against because since per via within next
    last first second new old good bad great little big small long short high low right left full empty time times
    day kind part end side place turn head hand look looks don doesn didn won isn aren wasn weren hasn haven couldn
    wouldn shouldn ll ve re get got gets getting give gives gave given go goes went gone going make makes made
    making take takes took taken let lets put puts set sets use uses used using want wants need needs like likes
    know knows see sees say says said come comes came back away please thanks thank hello hey oh ah well really sure
    maybe thing things something anything nothing everything someone anyone everyone way ways lots""".split())
_BEFORE_NOUN_WORDS = set("a an the this that these those my your his her its our their some any no each every all "
                         "another one two three four five of extra random".split())
_AFTER_NOUN_WORDS = set("is are was were has have had can will of for to from in on at by with and or that which when "
                        "if until per".split())
_BEFORE_VERB_WORDS = set("i you we they he she it who to will can could would should must may might don doesn didn let "
                         "not never ll cannot please and or".split())
# names of the settings of Unity's materials, which its games carry among their texts: nobody sees them
_ENGINE_WORDS = set("shader specular diffuse texture parallax bumped unlit vertex tint alpha rendering render mesh "
                    "transparent cutout emission albedo canva canvas header system prefab sprite".split())
_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
_NOT_WORDS = re.compile(r"<[^<>]{1,80}>|\{[^{}]{0,60}\}|\[[^\[\]]{1,60}\]|%[-+ 0-9.]*[a-zA-Z]|"
                        r"\\[a-zA-Z](?:\[[^\]]*\])?")
_SENTENCE = re.compile(r"[.!?:;\n\u2026\"\u201c(*|]\s*$")
_VOWELS = "aeiouyh"
_SLAVIC = re.compile("(?:ami|ach|ych|ich|ego|emu|ow|om|em|ej|ym|im|ov|ами|ями|ах|ях|ого|его|ому|ему|ых|их|ов|ев|"
                     "ом|ем|ой|ей|ый|ий|ая|ые|ие|[aeiouyаеиоуыэюяьй])$")
_GERMANIC = re.compile(r"(?:ern|en|er|es|em|et|ene|ne|e|n|s|t)$")


def _fold(word):
    return "".join(c for c in unicodedata.normalize("NFKD", word) if not unicodedata.combining(c)).casefold()


def _singular(word):
    """An English word in lowercase, without the ending of the plural or of the possessive."""
    w = word.casefold()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 5 and w.endswith("oes") or len(w) > 4 and w.endswith(("sses", "xes", "ches", "shes", "zes")):
        return w[:-2]
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")) else w


def stem(word, lang):
    """What stays of a word of the translation without its ending: enough to say that two forms are the same word."""
    w, base = _fold(word), language.comparison_key(lang)
    if base in ("pl", "cs", "ru", "uk"):
        shorter = _SLAVIC.sub("", w)
        return shorter if len(shorter) >= 3 else w
    if base in ("de", "nl", "sv", "da", "no"):
        shorter = _GERMANIC.sub("", w)
        return shorter if len(shorter) >= 4 else w
    if base in ("tr", "fi", "hu", "ko"):  # many endings, one after the other
        return w[:max(2 if base == "ko" else 4, len(w) * 3 // 5)]
    if len(w) > 3 and w[-1] in "sx":
        w = w[:-1]
    while len(w) > 3 and w[-1] in _VOWELS:
        w = w[:-1]
    return w


class _Text:
    """The words of an original: as they are, their basic form, and whether they begin a sentence."""
    __slots__ = ("words", "bases", "starts", "title")

    def __init__(self, text, english):
        clean = _NOT_WORDS.sub(" \n", text)
        self.words, self.starts, end = [], [], 0
        for m in _WORD.finditer(clean):
            self.words.append(m.group())
            self.starts.append(not self.starts or bool(_SENTENCE.search(clean[end:m.start()])))
            end = m.end()
        self.bases = [_singular(w) if english else w.casefold() for w in self.words]
        inside = [w for w in self.words if len(w) > 3]  # "New Game Plus": capitals that say nothing
        self.title = not any(w.islower() for w in inside)


def candidates(texts, src_lang):
    """{term (tuple of basic forms): (positions of the texts with it, True if it is a name of the game's own)}.
    texts: [_Text]."""
    english = language.comparison_key(src_lang) == "en"
    index = collections.defaultdict(set)  # {basic form: texts}
    for i, t in enumerate(texts):
        for b in t.bases:
            index[b].add(i)
    names, nouns = collections.Counter(), collections.defaultdict(lambda: [0, 0, 0, 0])
    # nouns: {word: [times after an article, times as a verb, times where a noun can be, times]}
    labels = set()
    for t in texts:
        n = len(t.words)
        if 0 < n <= MAX_WORDS:
            labels.add(tuple(t.bases))
        if t.title:
            continue
        i = 0
        while i < n:
            j = i
            while j < n and t.words[j][0].isupper() and not t.words[j].isupper() and not (t.starts[j] and j > i):
                j += 1
            if j > i and not t.starts[i]:
                names.update({tuple(t.bases[a:b]) for a in range(i, j)
                              for b in range(a + 1, min(j, a + MAX_WORDS) + 1)})
            i = max(j, i + 1)
        for i, b in enumerate(t.bases):
            before = "" if t.starts[i] else t.bases[i - 1]
            after = "" if i + 1 == n or t.starts[i + 1] else t.bases[i + 1]
            nouns[b][0] += before in _BEFORE_NOUN_WORDS
            nouns[b][1] += before in _BEFORE_VERB_WORDS or t.starts[i] and after in _BEFORE_NOUN_WORDS
            nouns[b][2] += not after or after in _AFTER_NOUN_WORDS
            nouns[b][3] += 1
    output = {}
    for term in labels | {k for k, n in names.items() if n >= 3} | ({(b,) for b in nouns} if english else set()):
        own = names[term] >= 3 or len(term) > 1 and term in labels
        if english:
            if term[0] in _STOP_WORDS or term[-1] in _STOP_WORDS or _ENGINE_WORDS.intersection(term):
                continue
            as_noun, as_verb, at_end, times = nouns[term[-1]]
            if not own and (as_noun <= as_verb * 2 or as_noun < (1 if term in labels else 3) or at_end * 6 < times):
                continue  # a verb, or an adjective ("additional damage")
        if max(map(len, term)) < 3 or any(b not in index for b in term):
            continue
        where = set.intersection(*(index[b] for b in term))
        if len(term) > 1 and len(where) >= MIN_TEXTS:
            where = {i for i in where if any(tuple(texts[i].bases[k:k + len(term)]) == term
                                             for k in range(len(texts[i].bases) - len(term) + 1))}
        if len({tuple(texts[i].bases) for i in where}) >= MIN_TEXTS:  # ("Rubble 1", "Rubble 2"... are one text)
            output[term] = where, own or term in labels
    return output


class _Alignment:
    """How likely each word of the translations is to stand for each word of the originals (IBM model 1). sources and
    targets: for each text, the basic forms of its words and the stems of those of the translation."""

    def __init__(self, sources, targets):
        # (dict and not set: always in the same order, for the same answer; None: the words that come from nowhere)
        self.sources = [tuple(dict.fromkeys(s)) + (None,) for s in sources]
        self.targets = [tuple(dict.fromkeys(t)) for t in targets]
        self.table = None
        for _ in range(ROUNDS):
            self._learn()

    def _learn(self):
        table, counts = self.table, collections.defaultdict(dict)
        for source, target in zip(self.sources, self.targets):
            if table is not None:
                rows = [(table[s], counts[s]) for s in source]
            for w in target:
                if table is None:
                    share = 1 / len(source)
                    for s in source:
                        row = counts[s]
                        row[w] = row.get(w, 0) + share
                    continue
                chances = [row.get(w, 0) for row, _ in rows]
                total = sum(chances)
                if total:
                    for chance, (_, row) in zip(chances, rows):
                        if chance > total * 0.001:
                            row[w] = row.get(w, 0) + chance / total
        self.table = {}
        for s, row in counts.items():
            total = sum(row.values()) + RARE
            self.table[s] = {w: n / total for w, n in row.items()}

    def words_for(self, i, term):
        """The stems of the translation of the text i that stand for the words of the term, the surest first."""
        output = []
        for w in self.targets[i]:
            best = max(self.sources[i], key=lambda s: self.table[s].get(w, 0))
            if best in term:
                output.append((self.table[best].get(w, 0), w))
        return [w for _, w in sorted(output, reverse=True)]


Term = collections.namedtuple("Term", "name texts used other")
# name: as it goes in the glossary; texts: the originals with it; used: [(word, originals)] the most used first;
# other: the originals where none of those words is used


def find(memory, src_lang, dest_lang, known=()):
    """[Term] of the terms translated in different ways in {original: translation}, those with more texts to change
    first. known: the terms already in the glossary, left out."""
    if {language.comparison_key(src_lang), language.comparison_key(dest_lang)}.intersection(WITHOUT_SPACES):
        return []
    english = language.comparison_key(src_lang) == "en"
    lines = []
    for a, b in memory.items():
        if isinstance(b, str) and b.strip() and a.strip() != b.strip():
            text = _Text(a, english)
            clean = _NOT_WORDS.sub(" \n", b)
            translated, end = [], 0
            for m in _WORD.finditer(clean):  # (with what comes before each word: "combattente d'" + "élite")
                translated.append((stem(m.group(), dest_lang), m.group(), clean[end:m.start()]))
                end = m.end()
            if 0 < len(text.words) <= MAX_LENGTH and translated:
                lines.append((len(text.words) * len(translated), a, text, translated))
    if not english and any(_CJK.search(x[1]) for x in lines[:200]):
        return []
    lines.sort(key=lambda x: x[0])
    room = 0
    for n, line in enumerate(lines):
        room += line[0]
        if room > MAX_PAIRS:
            del lines[n:]
            break
    texts, words = [x[2] for x in lines], [x[3] for x in lines]  # words: [[(stem, word, what is before)]]
    found = candidates(texts, src_lang)
    if not found:
        return []
    alignment = _Alignment([t.bases for t in texts], [[x[0] for x in w] for w in words])
    everywhere = collections.Counter(s for w in words for s in {x[0] for x in w})
    known = {tuple(_singular(w) if english else w.casefold() for w in _WORD.findall(k)) for k in known}
    output, taken = [], collections.defaultdict(set)
    for term in sorted(found, key=lambda t: (-len(t), t)):
        where, own = found[term]
        where = where - taken[term]  # ("heavy" of "Heavy Attack" is not another term)
        used = _renderings(term, where, alignment, everywhere, words)
        if sum(len(c) for _, c in used) * 3 < len(where):
            used = []  # too little is known of how it was translated
        if term in known or len(where) >= MIN_TEXTS and len(used) > 1:
            for n in range(1, len(term)):
                for k in range(len(term) - n + 1):
                    taken[term[k:k + n]] |= where
        if term in known or len(where) < MIN_TEXTS or len(used) < 2 or len(used[0][1]) > MOST_USED * len(where):
            continue
        left = where.difference(*(c for _, c in used))
        weight = (len(where) - len(used[0][1])) * (2 if own else 1)
        output.append((weight, Term(
            _name(term, where, texts), [lines[i][1] for i in sorted(where)],
            [(_shown(c, term, texts), [lines[i][1] for i in sorted(c)]) for _, c in used],
            [lines[i][1] for i in sorted(left)])))
    output.sort(key=lambda x: (-x[0], x[1].name))
    return [t for _, t in output[:MAX_TERMS]]


def _renderings(term, where, alignment, everywhere, words):
    """[(stem, {text: word})]: the words used for a term, each in at least two texts and in one out of twenty.
    everywhere: {stem: number of texts with it}: a word that is in all the others too ("per", "della") stands for
    nothing. For a term of more words, all the words that stand for it ("Guglie infinite")."""
    chosen, votes = {i: alignment.words_for(i, term) for i in where}, collections.Counter()
    for stems in chosen.values():
        votes.update(s for s in stems if len(s) > 2)
    output = collections.defaultdict(dict)
    for i, stems in chosen.items():
        usual = [s for s in stems if votes[s] > 1 and votes[s] * (20 if len(s) > 3 else 4) >= everywhere[s]]
        if not usual:
            continue
        if len(term) == 1:  # among the words that stand for the term, the one that does it most often
            best = max(usual, key=lambda s: (votes[s], s))
            output[best][i] = next(x[1] for x in words[i] if x[0] == best)
            continue
        places = [k for k, x in enumerate(words[i]) if x[0] in usual]
        phrase = words[i][places[0]:places[-1] + 1]
        if len(phrase) < len(term) + 3 and all(x[2] in (" ", "'", "\u2019") for x in phrase[1:]):
            output[tuple(x[0] for x in phrase)][i] = "".join([phrase[0][1]] + [x[2] + x[1] for x in phrase[1:]])
    if len(term) > 1:  # "attacco" next to "attacco leggero": the other word was not recognized
        output = {s: c for s, c in output.items()
                  if len(s) >= len(term) or not any(set(s) < set(other) for other in output)}
    return sorted(((s, c) for s, c in output.items() if len(c) >= max(2, len(where) / 20)),
                  key=lambda x: (-len(x[1]), x[0]))


def _shown(covered, term, texts):
    """The word to show among the forms of one ({text: word}): the most used where the term is in the singular
    ("reliquia", not "reliquie"), in lowercase if it is also written so."""
    forms, lower = collections.Counter(), collections.Counter()
    for i, word in covered.items():
        t = texts[i]
        for k, w in enumerate(t.words):
            if w.casefold() == term[-1]:  # ("relic slot" is often a plural in the translation: "slot per reliquie")
                alone = k + 1 == len(t.words) or t.starts[k + 1] or t.bases[k + 1] in _AFTER_NOUN_WORDS
                forms[word] += 3 if alone else 1
    forms = forms or collections.Counter(covered.values())
    for w, n in forms.items():
        lower[w.casefold()] += n
    best = max(lower.items(), key=lambda x: (x[1], -len(x[0]), x[0]))[0]
    if best in covered.values():
        return best
    return next(w for w in sorted(forms, key=lambda w: (-forms[w], w)) if w.casefold() == best)


def _name(term, where, texts):
    """The term as it goes in the glossary: in the singular if the game ever writes it so ("Atlas" has none), with a
    capital letter only if inside the sentences it is never without."""
    forms, lower, upper = [collections.Counter() for _ in term], 0, 0
    for i in where:
        t = texts[i]
        for k in range(len(t.bases) - len(term) + 1):
            if tuple(t.bases[k:k + len(term)]) == term:
                found = t.words[k:k + len(term)]
                for n, w in enumerate(found):
                    forms[n][w.casefold()] += 1
                if not t.title and not t.starts[k] and not all(w.isupper() for w in found):
                    lower, upper = lower + found[0][0].islower(), upper + found[0][0].isupper()
    name = [b if b in seen else max(sorted(seen), key=seen.get) for b, seen in zip(term, forms)]
    return " ".join(w[:1].upper() + w[1:] for w in name) if upper and not lower else " ".join(name)
