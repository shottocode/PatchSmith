"""«Something wrong?»: the player says what they see in the game, PatchSmith looks for the cause (the check of checks.py
and what it knows of the game) and offers the fix. look() returns an outcome (outcome.Outcome), as the other operations:
extra["operation"] says which window it needs ("check", "reapply" or "symptom": the reason and the buttons)."""
from . import adapter_unity, auto as automatic, checks, corrections, language, main_character, scan
from .characters import adapt_without
from .outcome import LIVE, Outcome
from .project import Project

# (label, symptom) in the order of the window; "wrong" and "names" open the windows where they are corrected
SYMPTOMS = (("The game is still in its original language", "original"),
            ("Some phrases are not translated", "untranslated"),
            ("Some phrases are wrong, or too long", "wrong"),
            ("A name, or the main character's gender, is wrong", "names"),
            ("Some letters are missing, or show as squares", "letters"),
            ("The game doesn't start, or closes by itself", "crash"))
_NOT_LOADED = ("STARTUP_CRASH", "MOD_CRASH", "BEPINEX_NOT_STARTED", "INCOMPLETE_STARTUP", "MISSING_FILES", "MANIFEST",
               "INSTALL_INTERRUPTED", "RESTORED_BY_GAME", "TRANSLATION_REMOVED", "PAK_NOT_LOADED", "UNREAL_LANGUAGE")
# the problems of the check that explain what the player sees: with one of them there is nothing else to look for
CAUSES = {"original": _NOT_LOADED + ("UPDATED",),
          "untranslated": _NOT_LOADED + ("UPDATED", "SENTENCES_TO_REDO", "SENTENCES_TO_RETRANSLATE", "SERVICE",
                                         "SERVICE_LOG", "TRANSLATOR_STOPPED", "LIVE"),
          "letters": ("MISSING_FONT_CHARS", "WRITING"),
          "crash": ("STARTUP_CRASH", "MOD_CRASH", "CRASH", "GAME_ERROR", "MISSING_FILES", "MANIFEST",
                    "INSTALL_INTERRUPTED")}


def choices(folder):
    """SYMPTOMS for the game of the folder: the main character counts only where the words change (see
    main_character)."""
    path = automatic.find_profile(folder)
    dest = checks._read_profile(path).get("target_language") if path else None
    return tuple(("A name is wrong" if s == "names" and dest and not main_character.has_effect(dest) else label, s)
                 for label, s in SYMPTOMS)


def look(folder, symptom, log=print, translator=None, test=False):
    """The cause of a symptom (a key of CAUSES) in the game of the folder, already fixed when it can be done without
    asking. With the game closed. translator: for the sentences left behind while playing."""
    path = automatic.find_profile(folder)
    profile = checks._read_profile(path) if path else None
    if profile is None or not checks.is_installed(path):
        return _not_in_the_game(folder, symptom, path, test)
    causes = CAUSES[symptom]
    before = checks.fixed_last_time(path, causes)
    if before is not None:  # (e.g. by the check at the opening: the game has not been started since)
        return _with(before, "check")
    never_started = symptom == "original" and checks.never_started(path)
    windows = symptom == "crash" and checks.crash_seen_by_windows(path)
    problems = checks.check(path, apply=True, log=log, translator=translator)
    found = [p for p in problems if p.code in causes]
    e = checks.as_outcome(problems, path)
    if found and all(p.state == "info" for p in found):
        e = Outcome("OK", "\n\n".join(p.message for p in found), engine=e.engine)
        return _with(e, "symptom")
    if found or e.code == "GAME_OPEN":
        return _with(e, "check")
    if symptom == "original":
        return _put_back(folder, path, log, test, never_started)
    if windows:
        return _with(Outcome("OK", windows, engine=e.engine, actions=["restore", "create_report"]), "symptom")
    # (the profile again: the check can have changed it)
    return _with({"untranslated": _untranslated, "letters": _letters, "crash": _crash}[symptom](
        path, checks._read_profile(path), test), "symptom")


def _with(e, operation):
    e.extra["operation"] = operation
    return e


def _not_in_the_game(folder, symptom, path, test):
    text = "PatchSmith's translation is not in this game."
    if symptom in ("letters", "crash"):
        return _with(Outcome("OK", text + " What you see doesn't depend on it."), "symptom")
    for other in automatic.same_games(folder, test=test):
        if not other["moved"] and checks.is_installed(other["profile"]):
            text = "PatchSmith's translation is not in this copy of the game: it is in %s." % other["folder"]
            break
    return _with(Outcome("OK", text, actions=["translate"]), "symptom")


def _put_back(folder, path, log, test, never_started):
    """Nothing is wrong: the translation is written in the game again, and the window says how to see it."""
    outcome = {}
    automatic.reapply(folder, log, test=test, outcome=outcome)
    e = outcome.get("outcome") or Outcome("PARTIAL")
    if e.extra.get("added_language") and not test:  # (the player wants that language, whatever the game's menu says)
        e.extra["added_language"]["is_set"] = checks.choose_added_language(path, log)
    if e.written:
        e.extra["note"] = (
            "The game doesn't seem to have been started from this folder since it was translated. If you have more "
            "than one copy of it, this is the one to start." if never_started else
            "PatchSmith found nothing wrong, and has put the translation back in the game.")
    return _with(e, "reapply")


def _untranslated(path, profile, test):
    try:
        left = corrections.load(path, test=test).apply_filter("remaining")
    except (OSError, ValueError, KeyError, RuntimeError):  # (Fix translations says why)
        left = []
    lines = ["Phrases left without a translation: %d." % len(left)] if left else []
    if profile.get("engine") in ("unity", "web-live") and profile.get("live") == "none":
        lines.append("New phrases while playing: %s." % LIVE["none"])
    if profile.get("texts_left_in"):
        lines.append(automatic._left_in_note(profile["texts_left_in"]))
    lines += ['"Analyze and translate" reads the game again and translates the phrases it finds: those already '
              "translated stay.", "The words inside the pictures can't be translated."]
    e = Outcome("OK", "\n\n".join(lines), engine=profile.get("engine"), actions=["translate"] + ["fix"] * bool(left))
    e.extra["fix"] = "remaining"
    return e


def _crash(_path, profile, _test):
    return Outcome("OK", "PatchSmith found no trace of a crash.\n\nTo know whether it depends on the translation, "
                         "press \"Restore originals\" and start the game. The translations stay saved: \"Analyze and "
                         "translate\" puts them back.", engine=profile.get("engine"), actions=["restore"])


# --- letters that the game doesn't draw ------------------------------------------------------------------------------

def special_letters(profile, translations):
    """The characters of the translations that the game's own texts don't have, and that can be written with common ones
    (è -> e'). The names of the languages don't count: a game can have them without drawing them well."""
    seen = {c for t in translations if t not in language.ENDONYMS for c in t}
    dest = profile["target_language"]
    used = {c for t, v in translations.items() if isinstance(v, str) and v not in language.ENDONYMS for c in v}
    return "".join(sorted(c for c in used - seen if ord(c) > 126 and not c.isspace()
                          and adapt_without(c, c, dest) is not None))


def _own_alphabet(translations, dest):
    """True if the translations are written with letters that have no common one in their place (Cyrillic, Greek...)."""
    letters = "".join(v for v in list(translations.values())[:200] if isinstance(v, str))
    letters = [c for c in letters if c.isalpha()]
    return 2 * sum(ord(c) > 126 and adapt_without(c, c, dest) is None for c in letters) > len(letters)


def _letters(path, profile, test):
    memory = Project(path, lambda _m: None, test=test).memory
    without = profile.get("missing_chars") or ""
    engine, dest = profile.get("engine"), profile["target_language"]
    new = set(special_letters(profile, memory)) - set(without)
    if new and not _own_alphabet(memory, dest):
        example = next((c for c in sorted(new, key=lambda c: (c.isupper(), c)) if c.isalpha()), None)
        text = "The game may not have these letters: %s." % checks._chars_list(new)
        text += "\n\nPatchSmith can write the translations without them%s." % (
            " (%s becomes %s)" % (example, adapt_without(example, new, dest)) if example else "")
        return Outcome("OK", text, engine=engine, actions=["plain_letters"])
    if without:
        return Outcome("OK", "The translations are already written without these letters: %s." % checks._chars_list(
            without), engine=engine, actions=["all_letters", "restore"])
    return Outcome("OK", "The game doesn't have the letters of this language (%s), and PatchSmith can't add them."
                   % language.label(dest), engine=engine, actions=["restore"])


def write_letters(folder, plain, log=print, test=False):
    """The translations in the game written again without the letters of special_letters (plain), or with all of them.
    From now on also those written later (profile["missing_chars"], as when the game itself says that it lacks one),
    and by "Reapply" if the game can't be written now."""
    path = automatic.find_profile(folder)
    profile = checks._read_profile(path)
    project = Project(path, lambda _m: None, test=test)
    before, dest = profile.get("missing_chars") or "", profile["target_language"]
    letters = special_letters(profile, project.memory) if plain else ""
    without = "".join(sorted(set(letters) | set(before))) if plain else ""
    lines = {}  # {text: (XUnity's line now, the new one)}, only of those written by PatchSmith
    if profile.get("engine") == "unity" and not test:
        cache = adapter_unity.xunity_cache_entries(profile["game_folder"], dest)
        ours = automatic.our_values(profile, project.memory, project._read_machine())[0] if cache else {}
        for t, line in cache.items():
            if line in ours.get(t, ()):
                value = project.memory.get(t) if isinstance(project.memory.get(t), str) else line
                value = adapt_without(value, without, dest, partly=True) or value
                if value != line:
                    lines[t] = (line, value)
    _note_letters(path, without)
    outcome, e = {}, None
    try:
        automatic.reapply(folder, log, test=test, outcome=outcome)
        e = outcome.get("outcome") or Outcome("PARTIAL")
        if lines and e.written:  # (Reapply doesn't change the lines that are already there)
            adapter_unity.write_xunity_cache(profile["game_folder"], dest, {t: new for t, (_, new) in lines.items()},
                                             log, substitute={t: old for t, (old, _) in lines.items()})
    except BaseException:
        e = None
        raise
    finally:
        if profile.get("engine") == "unity" and (e is None or not e.written):
            _note_letters(path, before)  # (XUnity's lines are recognized with the letters of before)
        elif not plain:
            checks.forget_fix(path, "font")
    if e.written:
        e.extra["note"] = "The translations are now written without these letters: %s." % checks._chars_list(without) \
            if without else "The translations are now written with all their letters."
    return _with(e, "reapply")


def _note_letters(path, without):
    """The letters that the translations of a game are written without, in its profile (read again: Reapply writes it
    too)."""
    profile = checks._read_profile(path)
    if without != (profile.get("missing_chars") or ""):
        if without:
            profile["missing_chars"] = without
        else:
            profile.pop("missing_chars", None)
        scan.save_json(path, profile)
