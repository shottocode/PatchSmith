"""The names of a web game written in its JSON data: rooms, items, enemies that the game also looks up.

    {"start": "Dark Forest", "rooms": {"Dark Forest": {"exits": {"north": "Old Mill"}}, "Old Mill": {...}}}

Translated in the file, "Dark Forest" is no longer among the rooms and the game stops. So a value that is also the name
of an object in the data, an id, or a text between quotes in the game's code stays in the original in the file, and
goes into the dictionary of the page (see adapter_webui), which translates it only where it is shown.
The language files are not touched by this: there the key is often the English sentence itself.
"""
import os
import re

from . import adapter_webjson, adapter_webui, interruption
from .adapter_gamemaker import read_original
from .text import DETAIL

OWN_NAMES = 3  # from this many on, the data that name their own objects are not a language file
MAX_CODE_NAME = 60  # longer texts written in the code are sentences, not names
_KEY = re.compile(r"[{,]\s*([^\W\d][\w$]*)\s*:")  # {Sword: 5, Shield: 2}
_SCRIPT = re.compile(r"<script\b[^>]*>(.*?)</script\s*>", re.S | re.I)


def in_data(data):
    """The names in the data of a JSON file: the keys of its objects and the values of the technical ones (id, type,
    key...). A key whose value is the key itself ({"Start": "Start"}) is a text, not a name."""
    found = set()

    def visit(node, key):
        if isinstance(node, dict):
            for k, v in node.items():
                if v != k:
                    found.add(k)
                visit(v, k)
        elif isinstance(node, list):
            for v in node:
                visit(v, key)
        elif isinstance(node, str) and key is not None and adapter_webjson.technical_key(key):
            found.add(node)

    visit(data, None)
    return found


def names_its_objects(data):
    """True if the texts of the data are also the names of other objects in it, as the exits of a room are the names of
    other rooms: data of the game, even if they look like a language file ({"section": {"key": "text"}})."""
    objects, texts = set(), set()

    def visit(node, above):
        for k, v in node.items():
            if isinstance(v, dict):
                objects.add(k)
                visit(v, above | {k})
            elif isinstance(v, str) and v != k and v not in above:  # ({"Options": {"title": "Options"}} is a text)
                texts.add(v)

    if isinstance(data, dict):
        visit(data, frozenset())
    return len(objects & texts) >= OWN_NAMES


def in_code(root, candidates):
    """Those of the candidates that are written in the game's code, except where the code only shows them."""
    candidates, found = {c for c in candidates if len(c) <= MAX_CODE_NAME}, set()
    for path in adapter_webui.web_files(root) if candidates else ():
        interruption.check()
        try:
            data = adapter_webui.read(path)
        except OSError:
            continue
        if data is None:
            continue
        code = adapter_webui.source(data)
        if not path.lower().endswith((".js", ".mjs")):
            code = "\n;\n".join(_SCRIPT.findall(code))
        found.update(candidates.intersection(_KEY.findall(code)))
        for text, shown in adapter_webui.js_literals(code, context=True):
            if not shown and len(text) <= 2 * MAX_CODE_NAME:
                found.update(candidates & {text, adapter_webui._decode(text)})
    return found


def protect(profile, place, names, log=print):
    """Writes in the game profile which texts of the JSON files stay as they are: "keep" in their entries, "names" in
    those of the pages. place: {path in the profile: path on the disk}; names: those found in the data. True if they
    stay in the original language on the screen too, because the game has no page that PatchSmith knows."""
    texts = {}
    for entry in profile["file"]:
        if entry.get("format", "json") != "json" or entry.get("localization") or entry.get("ink"):
            continue
        entry.pop("keep", None)
        try:
            data = read_original(place(entry["path"]), adapter_webjson.JSONFile).data
        except (OSError, ValueError):
            continue
        texts[entry["path"]] = {t for p, t in adapter_webjson.extract(data, entry["include"]) if p[-1:] != (t,)}
    pages = [entry for entry in profile["file"] if entry.get("format") == "web-ui"]
    values = set().union(*texts.values())
    found = values & names
    starts = [entry["path"] for entry in pages] or {p[:p.index("!/") + 2] + "x" if "!/" in p else "x" for p in texts}
    for root in sorted({os.path.dirname(place(p)) for p in starts}):
        found |= in_code(root, values - found)
    for entry in profile["file"]:
        keep = texts.get(entry["path"], set()) & found
        if keep:
            entry["keep"] = sorted(keep)
    for entry in pages:
        entry.pop("names", None)
        if found:
            entry["names"] = sorted(found)
    if found and pages:
        log(DETAIL + "  %d names that the game also uses in its code stay the same in its files: they are translated "
            "on the screen" % len(found))
    elif found:
        log("  Names that the game also uses in its code, which stay in the original language: %d" % len(found))
    return bool(found) and not pages


def left_in(profile, place):
    """What the script in the page cannot translate (see auto.LEFT_IN), or None."""
    for entry in profile["file"]:
        if entry.get("format") == "web-ui":
            report = {}
            adapter_webui.extract_texts(os.path.dirname(place(entry["path"])), report=report)
            for key in ("large", "letters", "drawn"):
                if report[key]:
                    return key
    return None
