"""PatchSmith's page on GitHub: is there a newer version.

- latest_version: once a day, on opening, the window asks GitHub which is the latest release and, if it is newer than
  this one, says so with the "Update" button (gui.py, updater.py). Nothing is downloaded or installed on its own, and
  nothing about the user, the PC or the games is sent. It is turned off with "Don't check again" next to the notice
  ("updates": false in settings.json) or with the environment variable PATCHSMITH_UPDATES=0 (as in the tests: no
  network).
- latest_release: the same answer with the release's zip (address, size and SHA-256), for "Update".
"""
import json
import os
import re
import urllib.request

from . import __version__
from .system import https_context

REPOSITORY = "https://github.com/shottocode/PatchSmith"
DOWNLOAD_PAGE = REPOSITORY + "/releases/latest"
LATEST_API = "https://api.github.com/repos/shottocode/PatchSmith/releases/latest"
DOWNLOADS = REPOSITORY + "/releases/download/"
MAX_BYTES = 1 << 20  # of GitHub's answer
MAX_ZIP = 300 * 1024 ** 2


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


def latest_release(timeout=10):
    """The latest release: {"version": "0.3.0", "url", "size", "sha256"} (the last three of its zip, None if it is not
    there or GitHub does not give its fingerprint), or None: no connection, GitHub not answering, an answer that is not
    a version. Drafts and pre-releases do not count (GitHub leaves them out of "latest")."""
    request = urllib.request.Request(LATEST_API, headers={"User-Agent": "PatchSmith"})
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=https_context()) as r:
            answer = json.loads(r.read(MAX_BYTES).decode("utf-8"))
            tag = answer.get("tag_name")
    except (OSError, ValueError, AttributeError):  # (URLError is an OSError; AttributeError: not a dictionary)
        return None
    if not numbers(tag):
        return None
    release = {"version": tag.strip().lstrip("v"), "url": None, "size": None, "sha256": None}
    name = "PatchSmith-%s-windows.zip" % release["version"]
    for asset in answer.get("assets") or []:
        if not isinstance(asset, dict) or asset.get("name") != name:
            continue
        url, size, digest = asset.get("browser_download_url"), asset.get("size"), asset.get("digest")
        if isinstance(url, str) and url.startswith(DOWNLOADS) and isinstance(size, int) and 0 < size <= MAX_ZIP and \
                isinstance(digest, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            release.update(url=url, size=size, sha256=digest.partition(":")[2])
    return release


def latest_version(timeout=10):
    """The number of the latest release, for the daily check; None without an answer or if the check is turned off."""
    release = latest_release(timeout) if updates_allowed() else None
    return release["version"] if release else None
