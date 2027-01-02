"""Words alone ("Bucket"): the translation that the game's own sentences give them.

A word alone says too little to the translator ("Bucket" became "Cesto"), while in the sentences it is clear what the
thing is ("Fill the bucket" has "secchio"). It is the opposite of what same_names does with the names of two words or
more, where the sentences follow the name. No text is in both, and the sentences are settled first: neither undoes the
other.

The translator is asked only for the words that most of their sentences say differently, as "the bucket", and the answer
is used only if those sentences have it: at least three of them, and more than half. Not for the words that the game
also uses as verbs, nor for those of the menus ("Exit" is not "the exit"), nor for the names of who speaks ("Raven" is
not "the raven"), nor for what the user chose. Each word is asked once (noted as in same_names).
"""
import collections

from . import same_names, series
from .terms import _AFTER_NOUN_WORDS, _BEFORE_NOUN_WORDS, _BEFORE_VERB_WORDS, _ENGINE_WORDS, _STOP_WORDS, _Text, \
    _singular

VOICES = 3  # sentences that must say the word in the same way...
MORE = 2  # ...and how many more than those that say it as it is alone
_MENU_WORDS = frozenset("""
    accept activate aim answer apply attack block build buy call cancel change charge check claim clear close collect
    confirm continue cook copy craft crouch cut delete disable dodge download drop edit enable equip exit feed fight
    finish hide hold import interact invite join jump kick leave like link load lock mark move mute offer open order
    paint paste pause pick place play press preview quit rate read record refresh register reload remove repair report
    request reroll reset rest restart resume retry return review roll run save scan search select sell send share shoot
    show skip sleep sort spin sprint start stop submit support swap switch talk test throw toggle trade travel turn
    undo unlock update upgrade upload view vote wait walk watch zoom""".split())


def _sentences(memory, words, codes):
    """{word: the texts where it is a thing}, of those that are not verbs in this game. words: {basic form: word}."""
    where, nouns, verbs = collections.defaultdict(list), collections.Counter(), collections.Counter()
    for t, v in memory.items():
        text = _Text(same_names.visible(t, codes), True) if isinstance(v, str) and t.count(" ") > 2 else None
        if not text or text.title or len(t) > same_names.LONGEST:
            continue
        for i, b in enumerate(text.bases):
            if b not in words:
                continue
            before = "" if text.starts[i] else text.bases[i - 1]
            after = "" if i + 1 == len(text.bases) or text.starts[i + 1] else text.bases[i + 1]
            if before in _BEFORE_VERB_WORDS or text.starts[i] and after in _BEFORE_NOUN_WORDS:
                verbs[b] += 1
            elif before and (not after or after in _AFTER_NOUN_WORDS):  # not "the bucket list"
                nouns[b] += before in _BEFORE_NOUN_WORDS
                if t not in where[b]:
                    where[b].append(t)
    return {words[b]: texts for b, texts in where.items() if nouns[b] and nouns[b] > verbs[b] * 2}


def _to_ask(project, texts, dest):
    """{word: the texts that say it} for the words alone that most of their sentences say differently."""
    memory, glossary, words = project.memory, project._glossary, {}
    people = {n for names in project._lines_of.values() for n in names}
    for t in texts:
        low, v = t.casefold(), memory.get(t)
        if len(t) > 2 and t.isalpha() and t[0].isupper() and t[1:].islower() and isinstance(v, str) and \
                t not in people and not {low, _singular(t)} & (_STOP_WORDS | _MENU_WORDS | _ENGINE_WORDS) and \
                not glossary.found(t) and glossary.exact(t) is None and not same_names.chosen(project, t):
            words.setdefault(_singular(t), t)
    where = _sentences(memory, words, project._protected) if words else {}
    return {w: voices for w, voices in where.items() if _enough(
        sum(not same_names.respected(memory[w], memory[t], dest) for t in voices), 0, voices)}


def _enough(votes, now, voices):
    return votes >= VOICES and votes * 2 > len(voices) and votes >= now + MORE


def settle(project, backend, orig, dest, contexts=None):
    """After a translation with the local translator (as in same_names.settle): True if it was asked for something."""
    from .project import capitalize_like, entry_problems, label_space, protected_pattern
    from .backend import _weight
    if not getattr(backend, "asks_shorter", getattr(backend, "uses_context", False)) or not project.recovery or \
            project.translation_outcome is not None or not same_names.is_english(orig) or project._user_chose:
        return False
    ours = project._succeeded | project._from_shared | set(
        getattr(project, "_current_texts", ())).intersection(project.fast_texts())
    ready = project._ready_words(list(ours), orig, dest, contexts)
    asked = _to_ask(project, [t for t in project.memory if t in ours and t not in ready and
                              not ((contexts or {}).get(t) or {}).get("own")], dest)
    if not asked:
        return False
    changed = {}
    for w, v in zip(asked, backend.translate_lines(["the " + w.casefold() for w in asked], orig, dest)):
        now = project.memory[w]
        v = same_names.without_article((v or "").strip().rstrip(".!:,;"), dest)
        v = capitalize_like(w, v, dest)

        def votes(word):
            return sum(same_names.respected(word, project.memory[t], dest) for t in asked[w])
        if v and v != now and len(v.split()) <= 2 and _weight(v) <= label_space(w) and \
                _enough(votes(v), votes(now), asked[w]) and not same_names._less_translated(w, v, now) and \
                not entry_problems(w, v, dest, protected_pattern(project._protected(w))):
            changed[w] = v
    if changed:
        series.change(project, changed, contexts)
        project._succeeded.update(changed)
        project.same_names.update(changed)
        project._note_fast(changed)
        project.log("  Words alone: %d now have the translation that the game's sentences give them (e.g. %s: %s)"
                    % (len(changed), *next(iter(changed.items()))))
    for w in asked:
        same_names._note(project, w, heard=True)
    same_names._save_notes(project)
    return True
