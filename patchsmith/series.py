"""Numbered series ("Preset 1", "Preset 2", "Act II", "Slot B"): the same words for all of them.

The translator gets one text at a time, and a different number is enough to change the words ("Preimpostazione 1" and
"Preset 2"). Here one translation holds for the whole series, each text with its own number: the other ones are not
asked at all (ready), and those saved by earlier versions, or by other games, follow the one that most of them use, or
the user's correction (align).

Only where the number changes nothing around itself (renumbered): it is there once in the original and in the
translation; no dates, versions, codes ("F1") and ordinals; where a word comes after it ("5 colpi"), not between one and
many, and not in the languages where the noun changes with the number ("2 удара", "5 ударов").
"""
import collections
import re

from . import language
from .text import _TOKEN, protect

LONGEST = 200  # characters
LABEL = 60  # the saved translations of longer texts are left as they are: they are not seen one under the other
MANY = 200  # texts of a series: with more, the best translation is not looked for again at every group of texts
_DIGITS = re.compile(r"\d+")
# a number on its own: not "F1", "1st", "1.2", "10:30", "5-star", "Slot_5"
_NUMBER = re.compile(r"(?<![\w.,:/\\])(?<!\w[-'\u2019])\d+(?![\w\\])(?![.,:/'\u2019\-]\w)")
_LETTER = re.compile(r"(?<=\w[ (])(?:[A-Z]|[IVXLC]{2,6})(?=[^\w\ufffc]*$)")  # "Slot A", "Act II", at the end only
_WORDS = re.compile(r"[^\W\d_]")
_ATTACHED = re.compile(r"[-'\u2019.]?[^\W\d_]")  # "5th", "5-й", "5'e"; also "5º"
# the languages where a noun has more than two forms after a number (or other ones after 21)
_MANY_FORMS = frozenset("ar be bs cs cy ga gd he hr is iw lt lv mk mt pl ro ru sh sk sl sr uk".split())
_NO_SPACES = {"ja", "ko", "th", "zh"}
# what goes on a number there and changes with it: 2를, 3을; 9つ, 10個
_CHANGES_AFTER = {"ko": re.compile("[을를이가은는과와으로]"), "ja": re.compile("つ")}
# {language: (an article before the number, the numbers that want another one)}: "del 5%", "dell'8%"; "i 5", "gli 8"
_ARTICLES = {
    "it": (re.compile(r"(?:\b(?:il|lo|un|del|dello|al|allo|dal|dallo|nel|nello|sul|sullo|i|gli|dei|degli|ai|agli|dai|"
                      r"dagli|nei|negli|sui|sugli|quei|quegli) |['\u2019])$", re.I),
           re.compile(r"8\d*|1|11(?:\d{3})?")),
    "en": (re.compile(r"\ban? $", re.I), re.compile(r"8\d*|1[18](?:\d{3})?")),
    "hu": (re.compile(r"\baz? $", re.I), re.compile(r"5\d*|1(?:\d{3})?")),
}


def _masked(text, codes=()):
    """A text of the same length without the game's codes ("{0}", "<size=20>"), whose numbers do not count."""
    if "[[" in text:
        return None
    shown, found = protect(text, codes)
    masked = _TOKEN.sub(lambda m: "\ufffc" * len(found[int(m[1])]), shown)
    return masked if len(masked) == len(text) else None


def split(text, codes=()):
    """(what the texts of a series have in common, the number of this one, what comes after it), or None. codes: also
    the function that gives those of a text (Project._protected)."""
    if len(text) > LONGEST or not (_DIGITS.search(text) or _LETTER.search(text)):
        return None
    shown = _masked(text, codes(text) if callable(codes) else codes)
    if not shown or not _WORDS.search(shown):
        return None
    numbers = _DIGITS.findall(shown)
    m = _NUMBER.search(shown) if len(numbers) == 1 else None if numbers else _LETTER.search(shown)
    return (text[:m.start()] + "\0" + text[m.end():], m.group(), shown[m.end():]) if m else None


def _place(number, translation, codes):
    """(a translation without codes, where it has the number), if it has it once and has no other one."""
    shown = _masked(translation, codes)
    if not shown:
        return None
    if not number.isdigit():
        found = list(re.finditer(r"(?<![^\W_])%s(?![^\W_])" % number, shown))
        return (shown, found[0].start()) if len(found) == 1 and not _DIGITS.search(shown) else None
    return (shown, shown.index(number)) if _DIGITS.findall(shown) == [number] else None


def renumbered(translation, old, new, dest, codes=()):
    """The translation of 'new' made from that of 'old', a text of the same series; None if something else than the
    number could change. codes: as in split."""
    (_, a, after), (_, b, _) = split(old, codes), split(new, codes)
    place = _place(a, translation, codes(old) if callable(codes) else codes)
    if not place:
        return None
    shown, start = place
    before, rest, lang = shown[:start], shown[start + len(a):], language.comparison_key(dest).split("-")[0]
    if lang in _NO_SPACES:
        if lang in _CHANGES_AFTER and _CHANGES_AFTER[lang].match(rest):
            return None
    elif _ATTACHED.match(rest) or _WORDS.search(rest) and (not _WORDS.search(after) or lang in _MANY_FORMS):
        return None
    elif _WORDS.search(after) and min(int(a), int(b)) < 2:  # also where it is at the end: "1 more", "Altri 5"
        return None
    article, other = _ARTICLES.get(lang, (None, None))
    if article and article.search(before) and bool(other.fullmatch(a)) != bool(other.fullmatch(b)):
        return None
    return translation[:start] + b + translation[start + len(a):]


def _by_machine(project, text):
    return text in project._succeeded or project.test or project.is_machine(text)


def _by_hand(project, text):
    """True if the user chose the translation: with a correction, also in another game, or with the glossary."""
    return not _by_machine(project, text) and text in project._read_machine() or text in project._from_fixes or \
        project._glossary.exact(text) is not None


def _space(text, contexts):
    """The space of a label, as Project._long_labels counts it."""
    from .project import label_space
    context = (contexts or {}).get(text) or {}
    return label_space(text, (context.get("references") or {}).values(), context.get("space"))


def _of_someone(project, text):
    """True if a translation was made for who says or hears the text: the words are not for the rest of the series."""
    return text in project._said_to or text in project._for_someone


def _best(project, members, contexts=None):
    """The text whose translation holds for the series. members: {text: translation}. First what the user chose, then
    what fits in the buttons of them all (or the shorter one that was asked for some would be lost), then the words that
    most of them use; if they are as many, those with less left in the original language. Of the same words, those with
    the number as in the original ("Danno 1", not "Danno: 1"). contexts: of the texts, for their space."""
    from .project import short_label
    from .backend import _weight
    shapes, same_words, room = collections.defaultdict(list), collections.Counter(), float("inf")
    for t, v in members.items():
        number = split(t, project._protected)[1]
        if short_label(t):
            room = min(room, _space(t, contexts) - len(number))
        place = _place(number, v, project._protected(t))
        if place:
            shape = v[:place[1]], v[place[1] + len(number):]
            shapes[shape].append(t)
            same_words[_only_words(shape)] += 1

    def worth(shape):
        texts, before = shapes[shape], split(shapes[shape][0], project._protected)[0].split("\0")[0]
        kept = {w for w in _only_words([before]).split() if len(w) > 3}.intersection(_only_words(shape).split())
        return (sum(_by_hand(project, t) for t in texts),
                _weight("".join(shape)) <= room,
                same_words[_only_words(shape)], -len(kept),
                shape[0][-1:] == before[-1:] and shape[0].rstrip()[-1:].isalnum() == before.rstrip()[-1:].isalnum(),
                len(texts))
    return shapes[max(shapes, key=worth)][0] if shapes else None


def _only_words(shape):
    return re.sub(r"[\W_]+", " ", " ".join(shape)).strip().casefold()


def like(project, source, value, text, dest):
    """The translation of a text from that of another of its series; None if it would not be good."""
    from .project import entry_problems, protected_pattern
    v = renumbered(value, source, text, dest, project._protected)
    return v if v and not project._broken(text, v)[0] and not entry_problems(
        text, v, dest, protected_pattern(project._protected(text))) else None


def note(project, texts):
    """These texts, or lines of a text, have a translation: the others of their series can use it."""
    for t in texts if project._series is not None else ():
        s = split(t, project._protected)
        if s:
            project._series.setdefault(s[0], {})[t] = None


def _usable(project, text):
    """The translation of a text that can be used for the others of its series, or None."""
    v = project._cores_ok.get(text) or not project._from_scratch and not _of_someone(project, text) and (
        text not in project._min_round or text in project._succeeded) and project.memory.get(text)
    return v if isinstance(v, str) else None


def _best_known(project, key, members, contexts):
    """(the text whose translation holds for the series 'key', its translation), or (None, None)."""
    texts = project._series.get(key, ())
    best, value, size = project._series_best.get(key) or (None, None, 0)
    if MANY < len(texts) < size * 2 and best not in members and _usable(project, best) == value:
        return best, value
    known = {t: _usable(project, t) for t in texts if t not in members}
    known = {t: v for t, v in known.items() if v}
    best = _best(project, known, contexts)
    project._series_best[key] = (best, known[best], len(texts)) if best else None
    return best, known.get(best)


def ready(project, lines, dest, contexts=None):
    """({line: translation made from one of its series}, {line: the one to ask in its place}). From scratch (see
    Project.retranslate) the saved translations do not count, only those made now."""
    if project._person:  # (the words can change with who says them)
        return {}, {}
    if project._series is None:
        project._series = {}
        note(project, project.memory)
    groups, done, waiting = collections.defaultdict(list), {}, {}
    for n in lines:
        s = split(n, project._protected)
        if s:
            groups[s[0]].append(n)
    for key, members in groups.items():
        best, value = _best_known(project, key, set(members), contexts)
        for n in members if best else ():
            v = like(project, best, value, n, dest)
            if v:
                done[n] = v
        left = [n for n in members if n not in done]
        if left:  # ("1" is not like the others: see renumbered)
            first = next((n for n in left if split(n, project._protected)[1] not in ("0", "1")), left[0])
            waiting.update({n: first for n in left if n != first})
    return done, waiting


def follow(project, waiting, mapping, dest):
    """{line: translation} of the lines left aside by ready, once the one asked in their place is in 'mapping'."""
    output = {n: like(project, first, mapping[first], n, dest) for n, first in waiting.items() if mapping.get(first)}
    return {n: v for n, v in output.items() if v}


def asked_once(project, texts):
    """{text: the one of its series that is asked in its place}."""
    first, output = {}, {}
    for t in texts:
        s = split(t, project._protected)
        if s and first.setdefault(s[0], t) != t:
            output[t] = first[s[0]]
    return output


def different(project, dest, texts=None, contexts=None):
    """{text: translation} of the saved machine translations that say their series in another way than the best one (see
    _best). texts: those that the user has just fixed: only their series, which follow them."""
    from . import same_names, shared_translation
    keys = None if texts is None else {s[0] for s in (split(t, project._protected) for t in texts) if s}
    groups, output = collections.defaultdict(dict), {}
    for t, v in project.memory.items() if keys is None or keys else ():
        s = split(t, project._protected) if isinstance(v, str) and not _of_someone(project, t) else None
        if s and (keys is None or s[0] in keys):
            groups[s[0]][t] = v
    received = None
    for key, members in groups.items():
        examples = members if texts is None else {t: v for t, v in members.items() if t in texts}
        best = _best(project, examples, contexts) if len(members) > 1 and (keys or len(key) <= LABEL) else None
        alike = None
        for t, v in members.items() if best else ():
            new = like(project, best, members[best], t, dest) if t != best else None
            if not new or new == v or not _place(split(t, project._protected)[1], v, project._protected(t)) or \
                    not _by_machine(project, t) or _by_hand(project, t) or same_names.chosen(project, t):
                continue
            if received is None:  # (someone may have fixed it)
                received = shared_translation.still_there(project.profile, project.memory, project.test)
            if alike is None:  # if they all have the same words nobody fixed one of them: they follow the user too
                alike = texts is not None and _alike(project, {t: v for t, v in members.items() if t in received})
            if t not in received or alike:
                output[t] = new
    return output


def _alike(project, members):
    """True if the translations of these texts of a series have the same words."""
    words = set()
    for t, v in members.items():
        number = split(t, project._protected)[1]
        place = _place(number, v, project._protected(t))
        words.add(_only_words((v[:place[1]], v[place[1] + len(number):])) if place else v)
    return len(words) == 1


def change(project, translations, contexts=None):
    """Saves these translations (see different), which are machine ones as before."""
    from .backend import _weight
    too_long, problems = getattr(project, "_too_long", {}), False
    project._forget_machine(translations)
    for t, v in translations.items():
        project.memory[t] = v
        space = _space(t, contexts)
        fits = _weight(v) <= space
        if t in too_long:  # (also one that was just asked shorter: it is not asked again at every translation)
            too_long[t] = None if fits else (space, v, True)
        elif (project._problems.get(t) or {}).get("where") == "length":
            problems = True
            if fits:
                del project._problems[t]
            else:
                project._mark_problem(t, value=v)
    project._save_memory()
    if problems:
        project._save_problems()
    if not project.test:
        project._update_machine(translations)


def align(project, orig, dest, names_checked=False, contexts=None):
    """After a translation: the saved translations of a series say it in the same way, without asking the translator.
    Not while the user has some made again: those are the user's choice. names_checked: same_names.settle has already
    been through them, and must not start again the next time because of these changes."""
    from . import same_names
    if not project.recovery or project._from_scratch:
        return
    changed = different(project, dest, contexts=contexts)
    if changed:
        change(project, changed, contexts)
        if names_checked:
            same_names.leave(project, changed, orig, chosen_=False)
        project.log("  Texts that differ only by a number: %d now use the same words as the others" % len(changed))
