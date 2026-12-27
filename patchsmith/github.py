"""PatchSmith's page on GitHub: is there a newer version, and the form to tell how a game went.

- latest_version: once a day, on opening, the window asks GitHub which is the latest release and, if it is newer than
  this one, says so with a button that opens its page (gui.py). Nothing is downloaded or installed, and nothing about
  the user, the PC or the games is sent. It is turned off with "Don't check again" next to the notice ("updates": false
  in settings.json) or with the environment variable PATCHSMITH_UPDATES=0 (as in the tests: no network).
- result_page: the address of the form "How a game went", with the game, the engine, the language and the version
  already filled in. It is only opened in the browser, on request: the user reads it, completes it and sends it.
"""
import json
import os
import re
import urllib.parse
import urllib.request

from . import __version__
from .system import https_context

REPOSITORY = "https://github.com/shottocode/PatchSmith"
DOWNLOAD_PAGE = REPOSITORY + "/releases/latest"
LATEST_API = "https://api.github.com/repos/shottocode/PatchSmith/releases/latest"
RESULT_FORM = "4-result.yml"  # in .github/ISSUE_TEMPLATE
MAX_BYTES = 1 << 20  # of GitHub's answer


def updates_allowed():
    """False if the environment turns the check off (the setting of the window is a separate one)."""
    return os.environ.get("PATCHSMITH_UPDATES") != "0"


def numbers(version):
    """(0, 2, 0, 0) from "0.2.0" or "v0.2"; None if it is not a version number."""
    m = re.fullmatch(r"v?(\d{1,6}(?:\.\d{1,6}){0,3})", version.strip()) if isinstance(version, str) else None
    if not m:
        return None
    parts = [int(n) for n in m.group(1).split(".")]
    return tuple(parts + [0] * (4 - len(parts)))


def is_newer(version, than=__version__):
    new, current = numbers(version), numbers(than)
    return bool(new and current and new > current)


def latest_version(timeout=10):
    """The number of the latest release ("0.3.0"), or None: no connection, GitHub not answering, an answer that is not
    a version. Drafts and pre-releases do not count (GitHub leaves them out of "latest")."""
    if not updates_allowed():
        return None
    request = urllib.request.Request(LATEST_API, headers={"User-Agent": "PatchSmith"})
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=https_context()) as r:
            tag = json.loads(r.read(MAX_BYTES).decode("utf-8")).get("tag_name")
    except (OSError, ValueError, AttributeError):  # (URLError is an OSError; AttributeError: not a dictionary)
        return None
    return tag.strip().lstrip("v") if numbers(tag) else None


def result_page(game="", engine="", languages=""):
    """The address of the form to tell how a game went, with these fields already filled in (their names are the ids of
    the form's fields)."""
    fields = {"template": RESULT_FORM, "title": "Result: %s" % game if game else "", "game": game, "engine": engine,
              "languages": languages, "version": __version__}
    return "%s/issues/new?%s" % (REPOSITORY, urllib.parse.urlencode({k: v for k, v in fields.items() if v}))
