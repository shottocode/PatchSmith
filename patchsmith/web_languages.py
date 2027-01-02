"""The language menu that a web game writes in its code, to tell that it already has the player's language:

    {en: "English", it: "Italiano", de: "Deutsch"}        [{code: "it", name: "Italiano"}, ...]
    [["en", "English"], ["it", "Italiano"], ...]          <option value="it">Italiano</option>

The names must be written in their own language, each next to its code. The libraries have tables like these with all
the languages of the world, and a game may have the menu but not the texts: so the texts are looked for too.
"""
import os
import re

from . import adapter_gamemaker, adapter_webui, interruption, json_languages, language
from .adapter_webjson import JSONFile, MARKER, leaves

MIN_LANGUAGES, MAX_LANGUAGES = 3, 40  # of a menu; with more it is the table of a library
NEAR = 400  # characters between an entry of the menu and the next one (an entry may also have its flag, its font...)
BESIDE = 120  # characters between a name and its code
MIN_SENTENCES, SHARE = 3, 0.1  # of a language, and as a share of those of the fullest one
MAX_JSON = 20 * 1024 * 1024
_LIBRARY = re.compile(r"moment|dayjs|luxon|date-fns|i18n-iso|iso-?639|countries|cldr|intl|languages?-?(?:list|names)|"
                      r"locales?[\w.-]*\.min|globalize|tinymce|ckeditor|videojs|video\.js|hls\.|shaka", re.I)
_CODES = {}  # {language: the ways of writing its code}
for _table in (adapter_gamemaker.LANGUAGE_CODES, adapter_gamemaker.LANGUAGE_NAMES):
    for _code, _words in _table.items():
        _CODES.setdefault(_code, {_code}).update(_words)


def _escaped(name):
    """The name as a regular expression, also with its letters written as \\u00f1 or \\xf1."""
    return "".join(re.escape(c) if c.isascii() else r"(?:%s|\\u0*%x|\\u\{0*%x\}%s)" % (
        re.escape(c), ord(c), ord(c), r"|\\x%x" % ord(c) if ord(c) < 256 else "") for c in name)


_ENDONYMS = sorted(json_languages.NATIVE, key=len, reverse=True)
_NAME = re.compile(r"(?<=[\"'`>])\s{0,20}(?:%s)(?=\s{0,20}(?:\([^()\"'`<]{1,30}\)\s*)?[\"'`<])" % "|".join(
    "(%s)" % _escaped(n) for n in _ENDONYMS), re.I)
_ANY_CODE = re.compile(r"(?<![\w$.])([\"'`]?)[a-z]{2,3}(?:[-_][A-Za-z]{2,4})?\1\s*[:,]\s*[\"'`\[{]")


def _has_code(code, before, after):
    words = "|".join(sorted(map(re.escape, _CODES.get(code, {code}) | {code}), key=len, reverse=True))
    one = r"(?:%s)(?:[-_][a-z]{2,4})?" % words
    return bool(re.search(r"[\"'`]%s[\"'`]|(?<![\w$.])%s\s*:" % (one, one), before, re.I)
                or re.search(r"^[^{}\[\]<>]*?[\"'`]%s[\"'`]" % one, after, re.I))


def menus(code):
    """[{languages}] of the language menus written in a JavaScript or HTML source; the tables of all the languages of
    the world are [None]."""
    found, last = [], 0  # [(start, end, language)]
    for m in _NAME.finditer(code):
        name = json_languages.NATIVE[_ENDONYMS[m.lastindex - 1]]
        if _has_code(name.split("-")[0], code[max(last, m.start() - BESIDE):m.start()], code[m.end():m.end() + BESIDE]):
            found.append((m.start(), m.end(), name))
        last = m.end()
    groups = []
    for start, end, name in found:
        if groups and start - groups[-1][1] <= NEAR:
            groups[-1][1] = end
            groups[-1][2].add(name)
        else:
            groups.append([start, end, {name}])
    return [names if len(_ANY_CODE.findall(code, max(0, start - 5 * NEAR), end + 5 * NEAR)) <= MAX_LANGUAGES else None
            for start, end, names in groups if len(names) >= MIN_LANGUAGES]


def _files(root):
    """(path, source) of the pages and scripts of the game, without the libraries."""
    reader = adapter_webui.Reader(root)
    for path in adapter_webui.web_files(root):
        interruption.check()
        if _LIBRARY.search(os.path.basename(path)):
            continue
        try:
            data = adapter_webui.read(path)
        except OSError:
            continue
        if data is not None:
            yield path, reader.text(path, data)


def _sentences(root, sources):
    """{language: how many sentences are written in it} in the code and in the JSON files of the game."""
    texts = set()
    for path, code in sources:
        interruption.check()
        if path.lower().endswith((".js", ".mjs")):
            texts.update(s for s in adapter_webui.js_literals(code) if 8 <= len(s) <= 600)
        else:
            texts.update(adapter_webui._HTML_TEXT.findall(code))
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d.lower() not in adapter_webui.EXCLUDED_FOLDERS)
        for name in files:
            path = os.path.join(folder, name)
            if not name.lower().endswith(".json") or MARKER in name or os.path.getsize(path) > MAX_JSON:
                continue
            interruption.check()
            try:
                texts.update(v for _, _, v in leaves(adapter_gamemaker.read_original(path, JSONFile).data))
            except (OSError, ValueError, RecursionError):
                continue
    counts = {}
    for text in texts:
        code = language.of_sentence(adapter_webui._decode(text) if "\\" in text else text)
        if code:
            counts[language.comparison_key(code)] = counts.get(language.comparison_key(code), 0) + 1
    return counts


def in_menu(folder, roots, dest_lang):
    """(language, file with the menu, certain) if the game with its pages in these folders has the language 'dest_lang'
    in its menu, or None. certain: the game also has texts in it, and in most of the languages of the menu (a build for
    one language only may keep the whole menu in its code). Another menu may be that of a library."""
    first = None
    for root in dict.fromkeys(os.path.join(folder, *r.split("/")) if r else folder for r in roots):
        sources, counts = list(_files(root)), None
        for path, languages in [(p, m) for p, code in sources for text in (code, *adapter_webui.json_sources(code))
                                for m in menus(text) if m]:
            found = language.best(languages, dest_lang)
            if not found:
                continue
            counts = _sentences(root, sources) if counts is None else counts
            least = max(MIN_SENTENCES, SHARE * max(counts.values(), default=0))
            keys = {language.comparison_key(x) for x in languages}
            there = {k for k in keys if counts.get(k, 0) >= (least if k == language.comparison_key(found) else
                                                            MIN_SENTENCES)}
            certain = language.comparison_key(found) in there and 2 * len(there) >= len(keys)
            result = found, os.path.relpath(path, folder).replace(os.sep, "/"), certain
            if certain:
                return result
            first = first or result
    return first
