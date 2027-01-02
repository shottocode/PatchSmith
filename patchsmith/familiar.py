"""The characters of a game say "tu" and not "vous" (in Russian "ты" and not "вы", in Turkish "sen" and not "siz").

In English both are "you", and the local translator, which gets one sentence at a time, chose at random: the same
character said "vous" in one sentence and "tu" in the next. In the other languages it nearly always speaks as to a
friend, as the official translations do.

Only the sentences said by someone (speakers.py), in the games in English: in the official translations of a game with
12,683 of them, all the characters except two say "tu" in 97 or more in 100, when nothing in the original says
otherwise. Descriptions, menus and narration are polite in the official texts too, and nobody knows whether a sentence
without a name is one of them. In the games in Spanish or Japanese only 5 in 100 said "vous": they are left as they
are. After a translation (settle) the sentences that say "vous" are asked again with "you" as a term, like those of
the user's glossary (asked for an informal style, the model wrote slang). The new translation is used only if it does
not say "vous" and is as good for the checks.
These stay as they are:
- those that speak to more than one ("you two", "Hello, everyone!") or politely ("sir", "Your Majesty", "How may I help
  you?"), and all those of a character who often speaks politely (a butler);
- the user's corrections, the texts of a shared translation, those that the user chose, and all of them if the user's
  glossary has "you" or "your".
Each sentence is asked once: what stays is noted with the names asked in vain (same_names.py).
"""
import re

from . import interruption, main_character, progress, same_names, speakers
from .text import protect, reassemble_lines, restore_placeholders, split_lines

# what is given to the translator as terms. With "your" too, in French it wrote "ton tâche" and "C'est ton !", in
# Turkish "senin" where it says nothing; in Russian it is a little better
TERMS = {"fr": {"you": "tu"}, "ru": {"you": "ты", "your": "твой"}, "tr": {"you": "sen"}}
_FORMAL_YOU = {"fr": "vous", "ru": "вы", "tr": "siz"}
# the words that say it, also the verbs alone ("Attendez !"); not those that only look like them ("assez", "защите") or
# that are said to a friend too ("Allez, viens !")
_FORMAL = {code: re.compile(words, re.I) for code, words in {
    "fr": r"(?<!rendez-)\b(?:vous|votre|vos|vôtres?)\b|"
          r"\b(?!(?:assez|chez|nez|rez)\b|rendez-vous|allez\s*(?:[,!\u2026]|\.\.\.))[^\W\d_]{2,}ez\b",
    "ru": r"\b(?:вы|вас|вам|вами|ваш\w*)\b|"
          r"\b(?!(?:защ|орб|эл|гран|магн|св|кред|аппет|виз)ите\b)[^\W\d_]{2,}[ийь]те(?:сь)?\b",
    "tr": r"\bsiz(?:i|e|in|de|den|inle|ce)?\b|\b\w+(?:[ıiuü]n[ıiuü]z|s[ae]n[ıi]z)\w*",
}.items()}
# a word with which someone is called: alone, between two commas, after a greeting or a code of the engine
_CALLED = (r"(?:^|[^\w\s{}<>'\u2019-]|\{[^{}]*\}|<[^<>]*>|\b(?:hello|hi|hey|welcome|thanks|thank you|yes|no|dear))\s*"
           r"(?:%s)(?=\s*(?:$|[^\w\s'\u2019-]))")
_MANY = re.compile(
    r"\byou (?:two|three|four|five|all|both|guys|lot|folks|people|ladies|gentlemen|girls|boys|kids|children|fools|"
    r"idiots|lads|gods|cowards|bastards|others)\b|\byourselves\b|\by['\u2019]all\b|"
    r"\b(?:all|both|each|two|three|none|neither|either|some|one|any|most|more|many|few|rest|lot|pair|half) of you\b|" +
    _CALLED % (r"everyone|everybody|(?:\w+ )?(?:gentlemen|ladies|friends|comrades|sisters|brothers|children|girls|"
               r"boys|guys|gals|folks|lads|kids|people|team|soldiers|warriors)"), re.I)
_TITLES = (r"doctor|professor|captain|master|mistress|headmistress|headmaster|commander|general|colonel|major|"
           r"inspector|officer|mister|miss")
_POLITE = re.compile(
    r"\b(?:sir|sire|madam|ma['\u2019]am|milord|milady|m['\u2019]lord|m['\u2019]lady|my (?:lord|lady|king|queen|liege)|"
    r"your (?:majesty|grace|highness|honou?r|excellency|eminence|holiness|lordship|ladyship|worship|patronage)|"
    r"(?:how|what) (?:may|can) i (?:help|assist|serve|do for|get) you|may i (?:help|assist|serve)|at your service)\b|" +
    _CALLED % (r"(?:%s|lord|lady|king|queen|mr\.?|mrs\.?|ms\.?|dr\.?) \w+|%s|princess|prince"
               % (_TITLES, _TITLES)), re.I)
OFTEN = 6  # one sentence in so many, of a character who always speaks politely...
TWICE = 2  # ...and how many at least


def formal(translation, dest, original=""):
    """True if a translation says "vous". original: its text, whose words (a name, "Gomez") do not count."""
    words = _FORMAL.get((dest or "").split("-")[0])
    return bool(words) and any(m.group() not in original for m in words.finditer(translation))


def handles(dest):
    return (dest or "").split("-")[0] in TERMS


def terms(dest):
    return TERMS[dest.split("-")[0]]


def _stays(text):
    """True if the original speaks to more than one, or politely."""
    return bool(_MANY.search(text) or _POLITE.search(text))


def _polite_characters(lines):
    """The characters who often speak politely. lines: {text: [names]}."""
    polite = dict(speakers.names({t: names for t, names in lines.items() if _POLITE.search(t)}))
    return {n for n, count in speakers.names(lines) if polite.get(n, 0) >= max(TWICE, count / OFTEN)}


def _ours(project):
    """The texts whose translation can change: those translated now, and the machine ones already saved. With the Fast
    model only its own of these last: who made the others is not known, perhaps a better translator."""
    from . import ollama, shared_translation
    texts = set(getattr(project, "_current_texts", ()))
    if project._local_model() in ollama.FAST:
        saved = texts.intersection(project.fast_texts())
    else:
        received = shared_translation.still_there(project.profile, project.memory, project.test)
        fixed = {t for t, v in getattr(project, "_shared_origin", {}).items() if v.get("by_hand")}  # (in another game)
        saved = {t for t in texts if project.is_machine(t) and t not in received and t not in fixed}
    return project._succeeded | project._from_shared | saved


def asked_in_vain(dest):
    """What same_names.py notes for a sentence that stays as it is."""
    return {"you": terms(dest)["you"]}  # (not one of the game's names: it has no capital letter)


def _to_ask(project, dest):
    """The texts to ask again, in the order of the game."""
    memory, lines, glossary = project.memory, project._lines_of, project._glossary
    found = [t for t in lines if isinstance(memory.get(t), str) and formal(memory[t], dest, t) and not _stays(t) and
             glossary.exact(t) is None and not same_names._tried(project, t, asked_in_vain(dest))]
    if not found:
        return []
    ours, polite = _ours(project), _polite_characters(lines)
    return [t for t in found if t in ours and not polite.intersection(lines[t])]


def _questions(project, text, names, orig, dest):
    """[(text, line, its codes, the line for the translator, the context)] of the lines of a text that say "vous"."""
    parts, saved, output = split_lines(text), split_lines(project.memory[text]), []
    for (_, n, _), (_, v, _) in zip(parts, saved) if len(parts) == len(saved) else ():
        if n and formal(v, dest, n):
            line, codes = protect(n, project._protected(n))
            said = {a: b for a, b in same_names.found(same_names.visible(line), names).items()
                    if same_names.respected(b, v, dest)}
            output.append((text, n, codes, line, {
                "plain": protect(v, project._protected(n))[0], "you": terms(dest),
                "glossary": {**said, **project._glossary.found(line)},
                **main_character.context(project._persons(text, orig))}))
    return output


def _good(project, text, new, dest):
    """True if the new translation can take the place of the saved one."""
    from .backend import _weight
    from .project import entry_problems, label_space, protected_pattern, short_label
    old = project.memory[text]
    return new != old and not (short_label(text) and _weight(new) > label_space(text)) and \
        len(project._broken(text, new)[0]) <= len(project._broken(text, old)[0]) and \
        not entry_problems(text, new, dest, protected_pattern(project._protected(text)))


def settle(project, backend, orig, dest):
    """After a translation with the local translator (as in same_names.settle): True if it was asked for something."""
    from .backend import TURN_HY
    from .project import _groups, capitalize_like
    if not handles(dest) or not same_names.is_english(orig) or not project._lines_of or not project.recovery or \
            project._local_model() not in TURN_HY or project.translation_outcome is not None or \
            any(project._glossary.exact(word) is not None for word in ("you", "your")):
        return False
    todo = _to_ask(project, dest)
    if not todo:
        return False
    memory, names, you, changed = project.memory, same_names.Saved(project.memory), terms(dest)["you"], []
    project.log("  %d phrases of the characters say \"%s\" instead of \"%s\": asking for them again"
                % (len(todo), _FORMAL_YOU[dest.split("-")[0]], you))
    try:
        if project._counted:
            progress.start(todo)
        for group in _groups(todo, backend.max_texts, backend.max_chars):
            interruption.check()
            if progress.current():
                progress.current().group(group)
            asked = [q for t in group for q in _questions(project, t, names, orig, dest)]
            answers = backend.translate_lines([q[3] for q in asked], orig, dest, contexts=[q[4] for q in asked])
            new = {}
            for (t, n, codes, line, _), v in zip(asked, answers):
                v = restore_placeholders(v, codes, line) if v else None
                if v and not formal(v, dest, n):
                    new.setdefault(t, {})[n] = capitalize_like(n, v, dest, codes)
            better = {}
            for t, lines in new.items():
                parts = split_lines(t)
                saved = {n: v for (_, n, _), (_, v, _) in zip(parts, split_lines(memory[t]))}
                better[t] = reassemble_lines(parts, {**saved, **lines})
            # (all its lines: a message that says "tu" in one and "vous" in the next is worse than before)
            better = {t: v for t, v in better.items() if not formal(v, dest, t) and _good(project, t, v, dest)}
            noted = {t: same_names._noted(project, t) for t in better}
            project._forget_machine(better)
            memory.update(better)
            same_names._save(project, better)
            for t, note in noted.items():
                if note:  # (the names already asked in vain: not again the next time)
                    same_names._note(project, t, note.get("names"), bool(note.get("heard")))
            changed += better
            for t in group:
                if formal(memory[t], dest, t):
                    same_names._note(project, t, asked_in_vain(dest))
                elif (project._problems.get(t) or {}).get("where") == "length" or t in project._too_long:
                    project._too_long[t] = None  # (a label: now it has its space)
    finally:
        progress.finish()
        project._succeeded.update(changed)
        project.same_names.update(changed)
        project._note_fast(changed)
        same_names._save_notes(project)
    project.log("  %d phrases now say \"%s\"" % (len(changed), you))
    return True
