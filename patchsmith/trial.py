"""A trial before translating a whole game ("Try 20 phrases"): a few of its texts are translated with the chosen
translator and shown next to the originals, to see how it does before waiting for the whole game.

The game is read as "Analyze and translate" does (automatic.try_phrases runs the same procedure), up to the first text
to translate: there Project.translate_texts comes here, the texts chosen are translated and the work ends with
Finished, which nobody stops on the way (as for interruption.Interrupted). So with another translator, or another
model, the same phrases are translated again.

Nothing is written into the game: the functions that would do it stop here (keep_out). Nothing is saved: the profiles
and the translations are read and written in a copy, thrown away at the end, so they stay as they were also if
PatchSmith is closed halfway. (What stays is the reading of an Unreal game's data, when it has no language files: see
unreal_texts. It is long, and the translation needs it.)
"""
import atexit
import contextlib
import functools
import os
import re
import shutil
import tempfile
import threading

from . import progress
from .backend import BackendError, NotInstalled

HOW_MANY = 20
LABELS = 4  # of which, at most, short texts (menus, names of objects): the sentences say more about a translator
LONGEST = 200  # characters: the longer ones only if there are not enough of the others
KEPT = "unreal"  # the subfolder of memory/ that is not copied (see above)

_state = threading.local()  # (only the thread that makes the trial works on the copy)


class Finished(BaseException):
    """The trial has its result: {"pairs": [(original, translation or None)], "texts": how many the whole game has still
    to translate, "seconds": how long they take (None if not known)}."""

    def __init__(self, result):
        super().__init__()
        self.result = result


def running():
    return getattr(_state, "folder", None) is not None


def keep_out(what):
    """Called by the functions that write into a game: during a trial they must not be reached."""
    if running():
        raise RuntimeError("%s: a trial doesn't change the game" % what)


def folder():
    """The folder with the copy of the data, for the thread that is making a trial (None for the others)."""
    return getattr(_state, "folder", None)


def path_of(parts):
    """Where a file of the user's data is during a trial (parts: as for project.data_folder); None: where it always
    is."""
    if not running() or parts[:1] not in (("profiles",), ("memory",)) or parts[:2] == ("memory", KEPT):
        return None
    return os.path.join(_state.folder, *parts)


@contextlib.contextmanager
def run(profiles, memory):
    """A trial, on a copy of these two folders."""
    copy = tempfile.mkdtemp(prefix="patchsmith-")
    throw_away = functools.partial(shutil.rmtree, copy, ignore_errors=True)
    atexit.register(throw_away)  # (PatchSmith closed during the trial: its thread ends without passing below)
    try:
        for name, source in (("profiles", profiles), ("memory", memory)):
            left_out = shutil.ignore_patterns("*.tmp", "*.lock", "copies", "copie", KEPT)
            try:
                shutil.copytree(source, os.path.join(copy, name), ignore=left_out)
            except (OSError, shutil.Error):  # (none yet, or one being saved right now: the others are there)
                os.makedirs(os.path.join(copy, name), exist_ok=True)
        _state.folder = copy
        yield
    finally:
        _state.folder = None
        throw_away()
        atexit.unregister(throw_away)


def _spread(items, how_many):
    """That many, taken at the same distance from one another: from the whole game, not from its first menu."""
    if len(items) <= how_many:
        return list(items)
    return [items[int((i + 0.5) * len(items) / how_many)] for i in range(how_many)]


def _is_sentence(text):
    words = len(text.split())
    return words >= 4 or words < 2 and len(text) >= 12 and not text.isascii()  # (languages without spaces)


def choose(texts, how_many=HOW_MANY):
    """The texts of the trial, in the order of the game: always the same ones for the same game."""
    from .project import _to_translate
    position, seen = {}, set()
    for i, t in enumerate(texts):
        shape = re.sub(r"\d+", "0", t.strip().lower())  # ("Level 1", "Level 2": one is enough)
        if shape not in seen and _to_translate(t):
            seen.add(shape)
            position[t] = i
    sentences, labels, long_ones = [], [], []
    for t in position:
        (long_ones if len(t) > LONGEST else sentences if _is_sentence(t) else labels).append(t)
    wanted = how_many - min(LABELS, len(labels))
    if len(sentences) < wanted:
        sentences += sorted(long_ones, key=len)[:wanted - len(sentences)]
        sentences.sort(key=position.get)
    chosen = _spread(labels, max(min(LABELS, how_many), how_many - len(sentences)))
    chosen += _spread(sentences, how_many - len(chosen))
    return sorted(chosen, key=position.get)


def summary(result):
    """What is said under the phrases."""
    if not result["texts"]:
        return ("Nothing was saved or written into the game: its texts are already translated, and these phrases were "
                "translated again only for the trial.")
    if result["seconds"] is None:
        return "Nothing was saved or written into the game. The whole game has %d texts to translate." % result["texts"]
    return "Nothing was saved or written into the game. The whole game has %d texts to translate: %s." % (
        result["texts"], progress.duration(result["seconds"]))


def translate(project, texts, backend, orig, dest, contexts=None):
    """(from Project.translate_texts) Ends with Finished, or with the error of the translator."""
    from .project import TEXTS_PER_GROUP, _groups
    missing = [t for t in texts if t not in project.memory]
    if isinstance(backend, NotInstalled):
        backend.confirm(project.profile.get("name"), missing or texts)
    chosen = choose(texts)
    # from here on the project works on an empty memory (it is not used again after Finished)
    contexts = project._with_fixes(chosen, contexts)
    project.memory, project._problems = {}, {}
    project._save_memory = project._save_problems = lambda: None
    project._update_machine = lambda _texts: None
    project.log("  Trial: translating %d phrases of the game" % len(chosen))
    if chosen:
        project._translate_missing(chosen, backend, orig, dest, contexts)
    if not project.memory and project.translation_outcome == "TRANSLATOR_BLOCKED":
        raise project.last_error or BackendError(project.translation_reason)
    seconds = None
    if missing and hasattr(backend, "estimate"):  # (at the end: the local translator has just measured its pace)
        seconds = backend.estimate(backend.requests(missing) if hasattr(backend, "requests") else
                                   [sum(len(t) + 1 for t in g) for g in _groups(
                                       missing, min(TEXTS_PER_GROUP, getattr(backend, "max_texts", TEXTS_PER_GROUP)),
                                       getattr(backend, "max_chars", None))])
    raise Finished({"pairs": [(t, project.memory.get(t)) for t in chosen], "texts": len(missing), "seconds": seconds})
