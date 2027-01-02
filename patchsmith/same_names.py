"""The names of the game's own things ("Master Key", "Shroud of Bones"): the same word for each one everywhere.

The translator gets one text at a time, so the name that the inventory shows alone can be another one inside the
sentences ("Chiave maestra", and "You got the Master Key!" with "chiave principale"). Here the names are recognized: the
texts of the game that are a name and that other texts contain, written in the same way.

It is not a glossary written by the program (see glossary.py: that one made the sentences worse, also because it held
ordinary words). Few things are names here, on purpose: two to five words with capital letters, which stand alone in a
text of the game and are not part of a longer name ("Attack Damage" in "Basic Attack Damage"). A single word is one only
if the user fixed its translation by hand: alone it says too little ("Run", "Lead", "Fragile"), and the sentences
translated with it got worse.

After a translation (settle), only the sentences that say a name differently are asked again, with the name as a term:
most of them are already right, and a term given where it is not needed can end up in the wrong place. Before that the
sentences are heard: when they agree with each other against the name translated alone, they are right more often ("Dark
Knight" alone is "Guerriero Oscuro", in the sentences "Cavaliere Oscuro"), and the name takes their word. In the tests
of January 2027, against the official Italian of four games, the translations as a whole got closer to it.

Each question is asked once: what was asked, and what the user chose, is in <memory>.same-names.json.
"""
import collections
import re

from . import glossary, interruption, language, menu_words, progress, series, shared_file
from .terms import _SENTENCE, _STOP_WORDS
from .text import _TOKEN, protect

TAIL = ".same-names.json"  # {text: {"value": its translation, "names": {name: translation}, "heard": True or False}}
MAX_WORDS = 5
MAX_CHARS = 60
HEARD = 5  # sentences asked how they say a name
AGREE = 3  # sentences more that must use another word for a name to take it (with two it got worse more than better)
LONGEST = 300  # characters of a sentence that says a name
# (..._WORDS: not texts of the interface) "a silver blade", said by a sentence, is "Silver blade" alone
_ARTICLE_WORDS = {
    "it": "il lo la i gli le l' un uno una un'", "es": "el la los las un una unos unas",
    "fr": "le la les l' un une des", "de": "der die das den dem ein eine einen einem", "pt": "o a os as um uma",
    "nl": "de het een", "en": "the a an",
}
# the languages where the beginning of a name can change too, when it is declined
_CASE_WORDS = frozenset("be cs el et fi hr hu lt lv pl ru sk sl sr uk".split())
_WORD = re.compile(r"[^\W\d_](?:[\w'\u2019-]*\w)?")
_LINKING = 3  # letters: the words in lowercase inside a name ("of", "the", "de", "von")


def handles(origin):
    """False for the games in German: every noun has a capital letter, which does not tell a name."""
    return language.comparison_key(origin or "en").split("-")[0] != "de"


def is_english(origin):
    return origin in (None, "", language.AUTO) or language.comparison_key(origin) == "en"


def is_name(text, english=True, words=2):
    """True if a text of the game is a name. words: how many it must have at least."""
    if not 2 < len(text) <= MAX_CHARS or text.isupper() or text.count(" ") >= MAX_WORDS:
        return False
    parts = text.split(" ")
    if len(parts) < words or any(not _WORD.fullmatch(p) for p in parts) or not parts[0][0].isupper() or \
            not parts[-1][0].isupper() or any(not p[0].isupper() and len(p) > _LINKING for p in parts):
        return False
    if english:  # "Level Up", "Cash Out", "New Game": inside the sentences they are not names
        first, last = parts[0].casefold(), parts[-1].casefold()
        return last not in _STOP_WORDS and (first not in _STOP_WORDS or first == "the" and len(parts) > 1)
    return True


def visible(text, codes=()):
    """A text without the game's codes and the names that stay as they are: the translator does not receive them, and a
    name inside a tag (<sprite="Luna Drop">) is not said to anyone. codes: also the function that gives those of a
    text (Project._protected)."""
    return _TOKEN.sub(" ", protect(text, codes(text) if callable(codes) else codes)[0])


def _singulars(name, english):
    """The ways to look for a name: as it is, and in the singular ("Orbital Arrows")."""
    yield name
    if english and len(name) > 4 and name.endswith("s") and not name.endswith("ss"):
        yield name[:-1]
        if name.endswith("ies"):
            yield name[:-3] + "y"
        elif name.endswith("es"):
            yield name[:-2]


def _whole(text, english):
    """True if a text is a longer name ("Basic Attack Damage"): it has its own translation, and its pieces are not
    names there. "Defeat the Dark Knight" is a sentence, also with all the capital letters."""
    return is_name(text.strip(), english) and " the " not in text.casefold()


def inside(text, known, english=True):
    """{name: how many times} of the names inside a text, in the order they have there. known(name): True for those to
    look for. A name next to another word with a capital letter is part of a longer one, and is left out."""
    words = [(m.group(), m.start(), m.end()) for m in _WORD.finditer(text)]
    if len(words) < 2 or _whole(text, english):
        return {}

    def begins(k):
        """True if the word k begins a sentence."""
        return not k or not joined[k] and bool(_SENTENCE.search(text[words[k - 1][2]:words[k][1]]))
    capital = [w[0].isupper() for w, _, _ in words]
    joined = [False] + [text[words[i - 1][2]:words[i][1]] == " " for i in range(1, len(words))] + [False]
    output, i = collections.OrderedDict(), 0
    while i < len(words):
        found = None
        # (a word with a capital letter before the name may only begin the sentence)
        if capital[i] and (not joined[i] or not capital[i - 1] or begins(i - 1)):
            end = i + 1
            while end < len(words) and end - i < MAX_WORDS and joined[end]:
                end += 1
            for j in range(end, i, -1):
                if not capital[j - 1] or joined[j] and capital[j] or j - i == 1 and begins(i):
                    continue
                whole = text[words[i][1]:words[j - 1][2]]
                found = next((n for n in _singulars(whole, english) if known(n)), None)
                if found:
                    break
        if found and len(found) < len(text.strip()):
            output[found] = output.get(found, 0) + 1
            i = j
        else:
            i += 1
    return dict(output)


def times(translation, text):
    """How many times a text has the translation of a name, as it is."""
    return text.casefold().count(translation.casefold())


def respected(translation, text, dest=""):
    """True if a translation says a name as its translation does: the beginning of the words is enough (see
    glossary.missing), and where the names are declined a shorter one ("камень", "камня")."""
    if not glossary.missing({"": translation}, text):
        return True
    if language.comparison_key(dest or "en").split("-")[0] not in _CASE_WORDS:
        return False
    words = [w for w in re.findall(r"[^\W_]+", glossary._fold(translation)) if len(w) > _LINKING]
    text = glossary._fold(text)
    return bool(words) and all(re.search(r"(?<![^\W_])" + re.escape(w[:max(_LINKING, len(w) - 4)]), text)
                               for w in words)


def _different(names, translation, dest):
    """The names ({name: translation}) that a translation says differently."""
    return {n: v for n, v in names.items() if not respected(v, translation, dest)}


class Saved:
    """The names that have a saved translation, {name: translation}, in a translation memory that can change.
    without: those to leave alone."""

    def __init__(self, memory, english=True, without=()):
        self.memory, self.english, self.without = memory, english, without

    def __contains__(self, name):
        v = self.memory.get(name)
        return isinstance(v, str) and v.strip() not in ("", name) and name not in self.without and \
            is_name(name, self.english)

    def __getitem__(self, name):
        return self.memory[name].strip()


def found(text, names, english=True):
    """{name: translation} of the names inside a text."""
    return {n: names[n] for n in inside(text, names.__contains__, english)}


def _sentences(memory, names, english, codes):
    """({name: the texts that say it}, {text: {name: how many times}}), in the whole translation memory: whether a name
    is translated, and how, does not depend on which texts are translated now."""
    where, inside_of = collections.defaultdict(list), {}
    for t, v in memory.items():
        counts = inside(visible(t, codes), names.__contains__, english) if isinstance(v, str) else {}
        if counts:
            inside_of[t] = counts
            for n in counts:
                where[n].append(t)
    return where, inside_of


def _kept(memory, where, codes):
    """The names that three sentences or more say, and all leave as they are: they are not translated ("Batman
    Forever")."""
    return {n for n, texts in where.items() if len(texts) > 2 and all(n in visible(memory[t], codes) for t in texts)}


def while_playing(project, origin):
    """The names that the live translator says as they are from the start, {name: translation}."""
    if project._live_names is None:
        project._live_names = {}
        if handles(origin):
            names = Saved(project.memory, is_english(origin))
            where, _ = _sentences(project.memory, names, names.english, project._protected)
            names.without = _kept(project.memory, where, project._protected)
            project._live_names = names
    return project._live_names


def fixed_by_hand(memory, machine, english=True):
    """{name: translation} of the names, also of one word, whose translation the user fixed: they hold inside the
    sentences too, like the terms of the glossary."""
    return {t: v.strip() for t, v in memory.items() if t in machine and isinstance(v, str) and machine[t] != v and
            v.strip() not in ("", t) and is_name(t, english, words=1)}


def fixed_names(project):
    """The function that gives the names fixed by hand inside a text, {name: translation} (see Glossary); None without
    any. The other names of the game are looked for too: "Light" is not in "the Sword of Light", nor "Wood" in "the
    Woods", if the game has them as texts."""
    origin, memory = project.profile.get("source_language"), project.memory
    english, dest = is_english(origin), project.profile["target_language"]
    # (a word of the menus with an empty one was only chosen, not written by hand, if it is not the ready one: see
    # Project.chosen_by_user)
    machine = {t: v for t, v in project._read_machine().items()
               if v or menu_words.translation(t, dest) in (None, memory.get(t))}
    fixed = fixed_by_hand(memory, machine, english) if handles(origin) else {}
    if not fixed:
        return None

    def known(name):
        return isinstance(memory.get(name), str) and is_name(name, english, words=1)

    def names_in(text):
        text = visible(text, project._protected)
        names = [n for n in inside(text, known, english) if n in fixed]
        # a word alone: not where all the words have a capital letter ("Hit and Run", "Friendly Fire")
        title = not any(w[0].islower() for w in _WORD.findall(text) if len(w) > _LINKING) and \
            " the " not in text.casefold()
        return {n: fixed[n] for n in names if " " in n or not title}
    return names_in


def _notes(project):
    """What was already asked, and what the user chose: see TAIL. The user never writes the file: if it is damaged it
    starts over."""
    if project._names_notes is None:
        path = project.memory_path[:-len(".json")] + TAIL
        try:
            data = shared_file.read_json(path)
        except (OSError, ValueError):
            data = {}
        project._names_notes = {k: v for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}
        project._names_file = shared_file.MergingFile(path, project._names_notes)
    return project._names_notes


def _note(project, text, names=None, heard=False):
    """These names were asked for this translation in vain, or the user chose it. heard: see _heard."""
    notes, value = _notes(project), project.memory[text]
    old = notes.get(text) or {}
    if old.get("value") != value:
        old = {}
    notes[text] = {"value": value, "names": dict(old.get("names") or {}, **(names or {})),
                   "heard": heard or bool(old.get("heard"))}


def _save_notes(project):
    notes = _notes(project)
    for t in [t for t, n in notes.items() if project.memory.get(t) != n.get("value")]:
        del notes[t]
    try:
        project._names_file.save(notes)
    except OSError as e:
        project.log("  ! names of the game not checked (%s: %s)" % (type(e).__name__, e))


def _noted(project, text):
    note = _notes(project).get(text) or {}
    return note if note.get("value") == project.memory.get(text) else {}


def _tried(project, text, different):
    """True if the saved translation of a text stays as it is for these names, {name: translation}."""
    names = _noted(project, text).get("names") or {}
    return all(names.get(n) == v for n, v in different.items())


def chosen(project, text):
    """True if the user chose the saved translation of a text of a numbered series (see leave), or if a word alone was
    already asked (see single_words)."""
    return bool(_noted(project, text).get("heard"))


def leave(project, texts, origin, chosen_=True):
    """The user chose these translations: they are not asked for again because of the names, unless the names change.
    chosen_: False for those that follow their series (see series.align): the series can still change them."""
    from . import familiar  # (it uses this module)
    names = Saved(project.memory, is_english(origin)) if handles(origin) else Saved({})
    for t in texts:
        v = project.memory.get(t)
        if isinstance(v, str):
            different = _different(found(visible(t, project._protected), names, names.english), v,
                                   project.profile["target_language"])
            if chosen_ and familiar.formal(v, project.profile["target_language"], t):
                different.update(familiar.asked_in_vain(project.profile["target_language"]))
            if different or chosen_ and (t in names or " " not in t or series.split(t, project._protected)):
                _note(project, t, different, heard=chosen_)
    _save_notes(project)


def _speaks(name, text):
    """True if a text is a sentence around the name, which says what it is: "The Dark Knight is here!", not the labels
    of the game's files ("Dog Bowl - Title", "Pirate Boss - hard"), which say no more than the name alone."""
    return sum(w.group()[0].islower() for w in _WORD.finditer(text.replace(name, " "))) > 1


def _said(name, text, translation):
    """(the line of a text with a name, the same line of its translation), or None if it is not clear which one."""
    lines, translated = text.split("\n"), translation.split("\n")
    if len(lines) == len(translated):
        text, translation = next(((a, b) for a, b in zip(lines, translated) if name in a), (text, translation))
    return (text.strip(), translation.strip()) if len(text) <= LONGEST and translation.strip() else None


def without_article(text, dest):
    """A text without the article at the beginning, if it has one."""
    articles = _ARTICLE_WORDS.get(language.comparison_key(dest).split("-")[0], "").split()
    m = re.match(r"\w+(?:['\u2019]|(?= ))", text)
    first = m.group().replace("\u2019", "'") if m else ""
    return first.casefold() in articles and text[m.end():].lstrip() or text


def _without_article(word, now, dest):
    """The word that a sentence uses for a name, without an article that the name alone ('now') does not have."""
    return without_article(word, dest) if without_article(now, dest) == now else word


def _less_translated(name, word, now):
    """True if a word for a name leaves in the original language something that its translation ('now') does not: some
    sentences keep a name as it is, and a translated one must not go back."""
    def kept(translation):
        return original & {w.casefold() for w in _WORD.findall(translation)}
    original = {w.casefold() for w in _WORD.findall(name) if len(w) > _LINKING}
    return bool(kept(word) - kept(now))


def _questions(project, where, names, dest):
    """[(name, (a sentence, its translation))]: the names that several sentences say differently, to ask how."""
    codes, output = project._protected, []
    for n, texts in where.items():
        if _noted(project, n).get("heard") or series.split(n, codes):  # ("Act II" is said as "Act I" is)
            continue
        others = [t for t in texts if _speaks(n, visible(t, codes)) and
                  not respected(names[n], project.memory[t], dest)]
        if len(others) >= AGREE:
            pairs = (_said(n, protect(t, codes(t))[0], protect(project.memory[t], codes(t))[0])
                     for t in sorted(others, key=len))
            output += [(n, p) for p in [p for p in pairs if p][:HEARD]]
    return output


def _heard(project, backend, orig, dest, where, names, questions):
    """The names take the word on which the sentences agree, if enough more of them use it: {name: word}."""
    from .project import capitalize_like, entry_problems, label_space, protected_pattern
    from .backend import _weight
    answers = backend.translate_lines([n for n, _ in questions], orig, dest, contexts=[
        {"glossary": {a: b}} for _, (a, b) in questions])
    proposals, codes = collections.defaultdict(collections.Counter), project._protected
    for (n, _), v in zip(questions, answers):
        v = (v or "").strip().rstrip(".!:,;").strip("\"\u00ab\u00bb\u201c\u201d\u201e ")
        v = capitalize_like(n, _without_article(v, names[n], dest), dest)
        if v and "\n" not in v and len(v.split()) <= len(n.split()) + 3 and not _less_translated(n, v, names[n]):
            proposals[n][v] += 1
    changed, pattern = {}, protected_pattern(codes())
    for n, words in proposals.items():
        voices = [project.memory[t] for t in where[n] if _speaks(n, visible(t, codes))]

        def agree(word):
            return sum(respected(word, v, dest) for v in voices)
        now, room = agree(names[n]), max(_weight(names[n]), label_space(n))
        sure = [(agree(v), times_, v) for v, times_ in words.items()
                if _weight(v) <= room and not entry_problems(n, v, dest, pattern)]
        best = max(sure, default=(0, 0, ""))
        if best[0] >= now + AGREE:
            changed[n] = best[2]
    return changed


def _better(project, text, old, new, names, counts, dest, context=None):
    """True if the new translation of a text says more of its names as they are, and is worse in nothing else. names:
    {name: translation}, counts: {name: how many times}, of the text."""
    from .project import entry_problems, label_space, protected_pattern, short_label
    from .backend import _weight
    context = context or {}
    references = list((context.get("references") or {}).values())
    if new == old or len(_different(names, new, dest)) >= len(_different(names, old, dest)) or any(
            times(v, new) > max(counts.get(n, 1), times(v, old)) for n, v in names.items()):
        return False
    if short_label(text) and _weight(new) > max(_weight(old), label_space(text, references, context.get("space"))):
        return False  # (it would not fit: see Project._shorten)
    broken = project._glossary.broken
    return len(broken(text, new)[0]) <= len(broken(text, old)[0]) and not entry_problems(
        text, new, dest, protected_pattern(project._protected(text)), references)


def keep_better(project, before, orig, dest, contexts=None):
    """The sentences redone only for a name fixed by hand ('before': their translations until now) go back to the
    previous translation if the new one is not better."""
    english, back = is_english(orig), []
    for t, old in before.items():
        new = project.memory.get(t)
        if t in project._succeeded and isinstance(old, str) and new != old:
            names = project._glossary.found(t)
            counts = inside(visible(t, project._protected), names.__contains__, english)
            if not _better(project, t, old, new, names, counts, dest, (contexts or {}).get(t)):
                project.memory[t] = old
                back.append(t)
    project._only_words.update(back)  # (who translated them stays noted as it was)
    if back:
        project._save_memory()


def _save(project, texts):
    """Saves the translations of these texts, taken out with project._forget_machine before they changed."""
    project._save_memory()
    if not project.test:
        project._update_machine(texts)


def settle(project, backend, orig, dest, contexts=None):
    """After a translation with the local translator (with the AI services every request costs the user money): the
    sentences say the names of the game as the game does where they are alone. Those translated now, and those already
    saved that are the Fast model's (of the others it is not known who made them: perhaps a better translator). A
    sentence that would get worse stays as it was. True if the translator was asked for something."""
    from .project import TEXTS_PER_GROUP, _groups
    if not getattr(backend, "asks_shorter", getattr(backend, "uses_context", False)) or not project.recovery or \
            project.translation_outcome is not None or not handles(orig):
        return False
    now = project._succeeded | project._from_shared
    ours = now | set(getattr(project, "_current_texts", ())).intersection(project.fast_texts())
    if not ours:
        return False
    english, memory, codes = is_english(orig), project.memory, project._protected
    names = Saved(memory, english)
    where, inside_of = _sentences(memory, names, english, codes)
    names.without = _kept(memory, where, codes) | {  # (the user's glossary already says how it is)
        n for n in where if project._glossary.found(n) or project._glossary.exact(n) is not None}
    where = {n: texts for n, texts in where.items() if n in names}
    # a name that the user has just asked to translate again is not changed back
    questions = [] if project._user_chose else _questions(
        project, {n: texts for n, texts in where.items() if n in ours}, names, dest)
    changed = _heard(project, backend, orig, dest, where, names, questions) if questions else {}
    if changed:
        project._forget_machine(changed)
        memory.update(changed)
        _save(project, changed)
    for n in {n for n, _ in questions}:
        _note(project, n, heard=True)
        if n in changed:
            getattr(project, "_too_long", {}).pop(n, None)
    wanted = {n: names[n] for n in where}

    def said(t):
        return {n: wanted[n] for n in inside_of[t] if n in wanted}
    todo = [t for t in inside_of if t in ours and not _tried(project, t, _different(said(t), memory[t], dest))]
    redone, asked = [], []
    if todo:
        project.log("  %d phrases say a name of the game differently from how it is elsewhere: asking for them again"
                    % len(todo))
    project._same = wanted
    try:
        if todo and project._counted:
            progress.start(todo)
        for group in [g for same in project._by_person(todo, orig) for g in _groups(
                same, min(TEXTS_PER_GROUP, getattr(backend, "max_texts", TEXTS_PER_GROUP)),
                getattr(backend, "max_chars", None))]:
            interruption.check()
            if progress.current():
                progress.current().group(group)
            before, better = {t: memory[t] for t in group}, set()
            project._start_person(group[0], orig)
            project._forget_machine(group)
            try:
                project._translate_group(backend, group, orig, dest, contexts)
                better.update(t for t, old in before.items() if _better(
                    project, t, old, memory[t], said(t), inside_of[t], dest, (contexts or {}).get(t)))
                asked += group
            finally:  # (also with "Stop")
                memory.update({t: v for t, v in before.items() if t not in better})
                redone += better
                project.same_names |= better
                _save(project, group)
    finally:
        progress.finish()
        project._same = {}
        project._succeeded.update([*changed, *redone])
        project._note_fast([*changed, *redone])
        for t in asked:
            different = _different(said(t), memory[t], dest)
            if different:
                _note(project, t, different)
        if questions or asked:
            _save_notes(project)
    if changed or redone:
        project.log("  Names of the game: %d phrases now say them in the same way" % len(redone))
    return bool(questions or todo)
