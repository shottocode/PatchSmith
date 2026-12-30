"""The window that proposes the installation of the local translator: the two models with what they download, the space
they need and how long this game would take with each. "Analyze and translate" opens it after reading the game (so it
is already known that the game can be translated, and how many texts it has); the "Install…" button opens it without a
game, with the times for 2,000 texts. Nothing is downloaded before the choice.
"""
import math

from . import ollama, progress, theme

EXAMPLE = [40] * 2000  # the texts of a medium game, 40 characters each
MODELS = {"7b": "- Quality (7B), fewer mistakes: %s", "1.8b": "- Fast (1.8B): %s",
          "12b": "- Previous Quality (12B): %s", "4b": "- Previous Fast (4B): %s"}  # (these two only if already there)
BUTTONS = {"7b": "Install Quality (7B)", "1.8b": "Install Fast (1.8B)", "12b": "Install Ollama", "4b": "Install Ollama"}


def _gb(count):
    return math.ceil(count / 1e9)


def _details(option, this_game):
    if not option["fits"]:
        return "not enough space on the disk (%d GB needed)" % _gb(option["space"])
    size = (option["download"] / 1e9, _gb(option["space"]))
    if option["seconds"] is None:
        return "%.1f GB to download, %d GB of free space needed, very slow with this graphics card" % size
    time = progress.duration(option["seconds"])
    if this_game:
        return "%.1f GB to download, %d GB of free space needed, %s for this game" % (size + (time,))
    return "%.1f GB to download, %d GB of free space needed, %s for 2,000 texts" % (size + (time,))


def text(options, texts=0, reason=""):
    """What the window says. texts: how many the game has to translate (0: without a game); reason: why the first
    model is the recommended one."""
    free = ollama.free_space()
    parts = [
        "The game has %d texts to translate. The local translator is needed: it's downloaded only once, then it works "
        "without limits and without the internet." % texts if texts > 1 else
        "The local translator is downloaded only once, then it works without limits and without the internet.",
        "\n".join(MODELS[o["key"]] % _details(o, texts > 1) for o in options)]
    if any(o["fits"] and o["seconds"] is not None for o in options) and not any(o["adjusted"] for o in options):
        parts.append("The times are those of a graphics card with 8 GB of memory: with an older one it takes longer.")
    if reason:
        parts.append(reason)
    try:
        slow = ollama.performance_warning()
    except Exception:  # noqa: BLE001 - only a warning: it must not prevent the installation
        slow = ""
    if slow:
        parts.append("Warning: " + slow)
    if free is not None and not any(o["fits"] for o in options):
        parts.append("Free up some space and press \"Install…\" again, or move PatchSmith's folder to a disk with more "
                     "room.")
    parts.append("It goes in %s (%d GB free)." % (ollama.folder(), free // 1e9) if free is not None else
                 "It goes in %s." % ollama.folder())
    if not all(ollama.MODELS[o["key"]].get("former") for o in options):
        parts.append("Ollama comes from github.com (MIT license), the Hy-MT3 model by Tencent from huggingface.co "
                     "(Apache 2.0 license).")
    return "\n\n".join(parts)


def choose(app, chosen=None, lengths=None, only=None):
    """The model chosen in the window ("7b" or "1.8b"), None if the user gives up. chosen: the model selected by the
    user in the menu, if any; lengths: those of the game's texts to translate, None without a game; only: the one model
    that the waiting operation needs (the others are not proposed)."""
    several = lengths is not None and len(lengths) > 1
    options = [o for o in ollama.choices(only or chosen, lengths if several else EXAMPLE) if only in (None, o["key"])]
    reason = "" if only or chosen else ollama.recommended_model()[1]
    buttons = [(BUTTONS[o["key"]], o["key"]) for o in options if o["fits"]]
    return theme.choose(app.root, app.colors, "Install the local translator?" if buttons else "Not enough space",
                        text(options, len(lengths) if several else 0, reason),
                        buttons + [("Cancel", None)] if buttons else [("OK", None)],
                        "question" if buttons else "warning")
