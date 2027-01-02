"""Scan of the game folder: finds the files that contain readable text."""
import json
import os
import re

from . import (adapter_csv, adapter_gamemaker, adapter_gettext, adapter_ink, adapter_lines, adapter_webjson,
               adapter_xml, interruption, json_languages, language, web_names)
from .text import is_readable_text

EXCLUDED_FOLDERS = {"node_modules", ".git", "__pycache__", ".svn", "swiftshader",
                    "__macosx",  # what a Mac adds to its zips: "._index.html" is not a page
                    # Steam emulators: not part of the game, PatchSmith does not touch them
                    # (e.g. steam_settings/achievements.json)
                    "steam_settings", "steamsettings", "smartsteamemu", "steamemu", "ali213"}
MAX_JSON_SIZE = 64 * 1024 * 1024
OTHER_FORMATS = {
    ".csv": "CSV", ".tsv": "CSV", ".po": "gettext", ".pot": "gettext", ".xml": "XML",
    ".yaml": "YAML", ".yml": "YAML", ".txt": "text", ".rpy": "Ren'Py", ".locres": "Unreal locres",
    ".ks": "KiriKiri/Tyrano", ".csv.import": None, ".translation": "Godot", ".mo": "gettext",
}
# files with a text for each key (see adapter_lines): the first ones are made for the texts of a language, the others
# can be anything else, and count only if the game has the same file in more languages
PAIRS_FORMATS = (".lang", ".txt", ".ini", ".loc", ".properties", ".cfg", ".xml")
# those with often a file for each dialogue or object: what is said of the JSON ones with few texts is true here too
SHORT_FORMATS = (".properties", ".cfg", ".xml")
# the messages of the Java that comes with a game (jre/lib/deploy/messages_it.properties)
_JAVA = re.compile(r"(?:^|/)(?:lib/deploy|(?:jre|jdk)[\w.+-]*)/", re.I)
CHARS_THRESHOLD = 500
STRINGS_THRESHOLD = 10
# a {key: text} file without the language in its name is a text table if at least this share of its values is text
# also for the rules of generic JSON files (sentences, capitalized words): not a list of files or colors
TABLE_SHARE = 0.4
# Files of few texts are judged together with those of the same folder made in the same way (a file for each room, for
# each dialogue): at least SAME_FIELDS of their fields in common, and at least SENTENCES of their texts must be
# sentences (the maps and the animations have names of layers, which the game looks up).
SAME_FIELDS, SENTENCES, MAX_KINDS = 0.5, 0.4, 200
# files that have nothing to do with those next to them: what they say is for programs, or for who installs the game
_ALONE = re.compile(r"(?:^|/)(?:package|package-lock|manifest|[jt]sconfig|composer|bower|app|info|about|version|"
                    r"preferences|options|achievements?|stats|dlc|[\w.-]*\.(?:config|schema|deps|runtimeconfig)|"
                    r"(?:[\w .-]*[_. -])?(?:settings?|config|configuration|saves?|savegame|scores?|highscores?|log|"
                    r"debug|backup|bak|old|copy|copia)[\d_-]*)\.json$", re.I)
# sentences left out, and their share of all those found: from here on the player is told
MANY_LEFT_OUT, VISIBLE_SHARE = 20, 0.1
# fields of a file of few texts that say where to go or what to play: without a sentence in them they are names
_REFERENCES = re.compile(r"(?:^|_)(?:next|go_?to|jump|targets?|triggers?|conditions?|requires?|anims?|animations?|"
                         r"emotions?|expression|pose|portrait|sfx|scene|state|tags?|layers?|tileset|commands?|cmd|"
                         r"function|variable|flags?)$", re.I)
# detected engine -> font characters to respect in the game profiles of the generic search (see Project._adapt)
FONT_ENGINES = {"GameMaker": "gamemaker", "XNA": "xna", "FNA": "xna", "MonoGame": "xna"}


def _game_files(folder):
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d.lower() not in EXCLUDED_FOLDERS)
        for f in sorted(files):
            if adapter_webjson.MARKER in f:  # backups, info and scripts we created
                continue
            yield os.path.join(root, f)


def engine_data(data):
    """The engine whose project data the JSON is, or None. Its strings are the names of the objects, layouts,
    animations, sounds and variables that the game looks up, not texts: translated, the game no longer finds them
    (Construct: data.json of the export, {"project": [name, first layout, plugins, object types...]})."""
    if isinstance(data, dict) and list(data) == ["project"] and isinstance(data["project"], list) \
            and len(data["project"]) > 10 and isinstance(data["project"][0], str):
        return "Construct"
    return None


def _json_candidate(rel, data):
    """The candidate of a JSON file: readable texts by the generic rules and, if the file is a {key: text}
    dictionary (with sections too), also by the rules of localization files (where a single word is a text: 'wood',
    'OK'). A story written in ink has its own rules (see adapter_ink)."""
    if adapter_ink.is_story(data):
        texts = adapter_ink.texts(data)
        return {"path": rel, "ink": True, "readable_strings": len(texts), "chars": sum(len(t) for _, t in texts),
                "stats": {}}
    stat = adapter_webjson.schema_stats(data)
    include, _ = adapter_webjson.suggest_schemas(stat)
    c = {"path": rel, "readable_strings": sum(stat[s]["readable"] for s in include),
         "chars": sum(stat[s]["chars"] for s in include), "stats": stat}
    found = json_languages.Found(data)
    if len(found.texts) > 1:
        c["found"] = found
    values = adapter_gamemaker._strings(data, 1)
    if values is not None:
        texts = [v for v in values if adapter_gamemaker.localization_text(v)]
        c["localization_patterns"] = adapter_gamemaker.json_patterns(data)
        c["localization_texts"] = [len(texts), sum(len(v) for v in texts)]
        c["entries"] = len(values)
        # a text table has only texts and sections: a list of objects is a data file (e.g. PluginInfo.json of the
        # Wwise sounds, with the names and types of the libraries), where a single word is an identifier; and it is
        # not a save or an options file ('High', 'On' translated could no longer be read)
        c["only_texts"] = _sections_only(data) and \
            sum(1 for v in values if is_readable_text(v)) >= TABLE_SHARE * len(values)
        c["table"] = c["only_texts"] and len(values) >= adapter_gamemaker._MIN_JSON_ENTRIES and \
            not adapter_gamemaker._TO_SKIP.search(rel)
        c["codes"] = adapter_webjson.has_codes(data)
    return c


def _sections_only(data, depth=0):
    """True if the dictionary has only simple values, {key: value} sections and lists of texts (tips, credits): not
    lists of objects, nor of files, colors or names."""
    return isinstance(data, dict) and depth < 20 and all(
        _text_list(v) if isinstance(v, list) else not isinstance(v, dict) or _sections_only(v, depth + 1)
        for v in data.values())


def _text_list(items):
    return all(isinstance(v, str) for v in items) and \
        sum(map(is_readable_text, items)) >= TABLE_SHARE * len(items)


def _csv_candidate(rel, f):
    i, code = f.source()
    texts = [t for _, t in f.texts(i)]
    return {"path": rel, "format": "csv", "column": f.header[i].strip().lstrip("\ufeff"),
            "language": code, "languages": sorted(f.full_languages(i)), "readable_strings": len(texts),
            "chars": sum(len(t) for t in texts), "stats": {}}


def _pairs_candidates(folder, files):
    """(candidates, paths left out) of the key=text files with their language in the path (texts/en_US.lang).
    files: {path: (family, language)}, see _pairs_family."""
    candidates, left_out, languages, keys, said = [], [], {}, {}, {}
    files = _named_elsewhere(folder, files)
    for family, code in files.values():
        languages.setdefault(family, set()).add(code)
    for rel, (family, code) in files.items():
        interruption.check()
        path, units, low, f = os.path.join(folder, *rel.split("/")), [], rel.lower(), None
        if low.endswith(PAIRS_FORMATS[0]) or len(languages[family]) > 1 or \
                low.endswith(".xml") and family and adapter_xml.LANGUAGES_FOLDER.search(family):
            try:
                if os.path.getsize(path) <= MAX_JSON_SIZE:
                    f = adapter_gamemaker.read_original(path, adapter_lines.read_file)
                    units = f.texts() if f.mode == "pairs" else []
            except (OSError, adapter_lines.LinesError):
                pass
        texts, places = [t for _, t in units], {p for p, _ in units}
        if texts and not low.endswith(PAIRS_FORMATS[0]) and \
                sum(map(is_readable_text, texts)) < TABLE_SHARE * len(texts):
            texts = []  # the settings of each language (its keys, its font), not its texts
        if code is None and texts:  # (the original, if the files next to it have the same texts in other languages)
            theirs = keys.get(family, set())
            code = language.detect(texts)[0]
            # (data/ui.xml, where data/en/ui.xml has the same texts in the same language, is something else)
            there = "{L}/" in family and any(language.same_language(code, x) for x in languages[family] if x)
            texts = texts if 2 * len(places & theirs) >= min(len(places), len(theirs)) > 0 and not there else []
        c = {"path": rel, "format": "lines", "family": family, "stats": {}, "file_language": code,
             "readable_strings": len(texts), "chars": sum(map(len, texts))}
        if texts:
            keys.setdefault(family, set()).update(places)
            candidates.append(c)
            if low.endswith(SHORT_FORMATS) and "{L}/" in family:
                said.setdefault(_language_folder(c), []).extend(texts[:200])
        elif getattr(f, "references", 0):  # the game has this language, but its texts are elsewhere (in pictures)
            candidates.append(dict(c, readable_strings=f.references, reference=True))
        elif family or low.endswith(".xml"):
            left_out.append(rel)
    # the folders that are really for the languages (not units/german/tank.xml, in English too): see _mark_groups
    spoken = {folder for (folder, code), texts in said.items() if not language.same_language(code, "en")
              and language.same_language(language.detect(texts)[0], code)}
    for c in candidates:
        c["together"] = _language_folder(c) in said and _language_folder(c)[0] in spoken and not c.get("reference")
    return candidates, left_out


def _named_elsewhere(folder, files):
    """The same files, where those without a language in their path have the one that their first tag says (XML), or
    the family of their translations (messages.properties next to messages_fr.properties; the language stays None: the
    texts tell it). These are the last ones."""
    plain = {path: family for family, _ in files.values() if family for path in _without_language(family)}
    named, others = {rel: where for rel, where in files.items() if where[0]}, {}
    unknown = [rel for rel in files if rel not in named]
    for rel in unknown:
        others[rel] = plain.get(rel.lower()), None
    for rel in [r for r in unknown if r.lower().endswith(".xml") and not adapter_gamemaker._TO_SKIP.search(r)][
            :adapter_xml.MAX_ROOTS]:
        interruption.check()
        word = adapter_xml.root_language(os.path.join(folder, *rel.split("/")))
        if word:
            del others[rel]
            named[rel] = rel[:rel.rfind("/") + 1] + "{L}.xml", adapter_xml.language_code(word)
    return dict(named, **others)


def _without_language(family):
    """The paths, in lowercase, that the original next to its translations can have: ui.xml for ui_{L}.xml, {L}_ui.xml,
    uiFrench.xml and {L}/ui.xml; default.xml for {L}.xml."""
    folders, _, name = family.rpartition("/")
    stem, extension = os.path.splitext(name)
    stem = re.sub(r"[\s._-]*\{L\}$|\{L\}[\s._-]*", "", stem) or "default"
    folders = [f for f in folders.split("/") if f != "{L}"] if folders else []
    return ["/".join(folders + [stem + extension]).lower(), family.replace("{L}", "default").lower()]


def _pairs_family(rel):
    """(family, language) if the file may have the texts of a language, or None; (None, None) if only its path does not
    tell (see _named_elsewhere). Not the settings, and not the files of the programs that come with a game (its
    launcher, its installer)."""
    low = rel.lower()
    if not low.endswith(PAIRS_FORMATS) or _JAVA.search(rel):
        return None
    if low.endswith(".xml"):
        found, language_code = adapter_xml.family(rel), adapter_xml.language_code
    else:
        found, language_code = adapter_gettext._pattern(rel), adapter_gettext.language_code
    if adapter_gettext._of_a_library(found[0] if found else rel):
        return None
    where = rel  # (English/Settings.xml and settings_en.properties have the words of a menu: see _not_of_the_game)
    if found and low.endswith(SHORT_FORMATS) and "{L}/" in found[0]:
        where = found[0].split("{L}/")[0]
    elif low.endswith(".properties"):
        where = os.path.dirname(rel)
    if adapter_gamemaker._TO_SKIP.search(where) and (found or not low.endswith((".properties", ".xml"))):
        return None
    if found:
        return found[0], language_code(found[1])
    return (None, None) if low.endswith((".properties", ".xml")) else None


def language_of(c):
    """(language, family) of a candidate, or (None, None): see adapter_gamemaker.path_language and family."""
    if c.get("family"):
        return c["file_language"], c["family"]
    code = adapter_gamemaker.path_language(c["path"])
    return (code, adapter_gamemaker.family(c["path"])) if code else (None, None)


def _mark_localization(candidates):
    """The {key: text} JSON files that are localization files: text tables (see TABLE_SHARE) or files of the
    same family in at least two languages (lang/{L}.json, strings{L}.json), also of few texts if their keys are the
    same. The rules of localization files apply to them: single words are translated too. The short files of the
    folder of a language (locales/en/menu.json, locales/en/pause.json) are one table together."""
    families, folders, same = {}, {}, {}
    for c in candidates:
        if "localization_patterns" in c:
            same.setdefault((os.path.dirname(c["path"]), tuple(c["localization_patterns"])), []).append(c)
    for files in same.values():
        if len({adapter_gamemaker.family(c["path"]) for c in files}) >= adapter_webjson.MIN_RECORDS:
            for c in files:
                c["codes"] = True  # (units/german/tank.json, units/german/gun.json)
    for c in candidates:
        code = adapter_gamemaker.path_language(c["path"])
        if "localization_patterns" in c and code:
            c["family"], c["file_language"] = adapter_gamemaker.family(c["path"]), code
            families.setdefault(c["family"], []).append(c)
            if not c["table"] and c["only_texts"] and not c["codes"] and "{L}/" in c["family"]:
                folders.setdefault(_language_folder(c), []).append(c)
    for files in folders.values():
        files = [c for c in files if not _not_of_the_game(c["family"])]
        if sum(c["entries"] for c in files) >= adapter_gamemaker._MIN_JSON_ENTRIES:
            for c in files:
                c["table"] = not c.get("names_inside")
    for c in candidates:
        if "localization_patterns" in c and (c["table"] or _in_more_languages(c, families.get(c.get("family"), ()))):
            c["localization"] = True
            c["readable_strings"], c["chars"] = c["localization_texts"]


def _language_folder(c):
    """What the files of the same language have in common: the path up to the language, and the language."""
    return c["family"].split("{L}")[0], c["file_language"]


def _not_of_the_game(family):
    """True for the texts of a launcher or a library, for settings and saves ("locales/{L}/settings.json" is not)."""
    return adapter_gettext._of_a_library(family) or adapter_gamemaker._TO_SKIP.search(family.split("{L}/")[0])


def _in_more_languages(c, family):
    """True if the file is there in another language too: both with many texts, or with the same keys."""
    large, keys = c["entries"] >= adapter_gamemaker._MIN_JSON_ENTRIES, set(c["localization_patterns"])
    for other in family:
        if other["file_language"].split("-")[0] == c["file_language"].split("-")[0]:
            continue
        theirs = set(other["localization_patterns"])
        if large and other["entries"] >= adapter_gamemaker._MIN_JSON_ENTRIES or c["only_texts"] and not c["codes"] \
                and not _not_of_the_game(c["family"]) and 2 * len(keys & theirs) >= len(keys | theirs) > 0:
            return True
    return False


def _mark_languages(candidates):
    """The JSON files with the texts of all the languages (see json_languages): c["fields"] = {language: how many texts
    it has}. The short ones, whose few texts do not tell enough, are judged together with those of the same folder."""
    folders = {}
    for c in candidates:
        if "found" in c and not (c.get("localization") and _in_path(c)):
            folders.setdefault((os.path.dirname(c["path"]), frozenset(c["found"].texts)), []).append(c)
    for files in folders.values():
        sure = [(c, json_languages.languages([c["found"]])) for c in files]
        unsure = [c for c, texts in sure if not texts]
        known = len(unsure) < len(files) or bool(json_languages.languages([c["found"] for c in unsure]))
        for c, texts in sure:
            texts = texts or known and json_languages.languages([c["found"]], known=True)
            if texts:
                c["fields"] = {code: len(values) for code, values in texts.items()}


def _in_path(c):
    return bool(c.get("file_language"))


def choose_language(candidates, origin="auto", dest_lang=None, log=None):
    """Of the JSON files with all the languages keeps only the texts of the original language (c["language"]). Returns
    (candidates, the language to translate into if the game has it already)."""
    files = [c for c in candidates if c.get("fields")]
    if not files:
        return candidates, None
    counts = {}
    for c in files:
        for code, n in c["fields"].items():
            counts[code] = counts.get(code, 0) + n
    chosen, dropped, said = json_languages.original_language(counts, origin, dest_lang), set(), {}
    for c in files:
        here = {code: n for code, n in c["fields"].items() if n}
        code = json_languages.original_language(here, chosen or origin) or (
            json_languages.original_language(here, origin, dest_lang) if origin == "auto" else None)
        if not code:
            dropped.add(c["path"])
            if log:
                log("  %s: it has no texts in %s, so it stays as it is" % (c["path"], language.label(origin)))
            continue
        _only_language(c, code)
        others = [x for x, n in here.items() if not language.same_language(x, code)]
        if others:
            said.setdefault((language.known_label(code), len(others)), []).append(c["path"])
    for (name, n), paths in said.items() if log else ():
        log("  All the languages in one file (%s): I only translate %s. The game's official translations (%d) stay as "
            "they are." % (", ".join(paths[:3]) + (", ..." if len(paths) > 3 else ""), name, n))
    total = counts.get(chosen, 0)
    theirs = {code: n for code, n in counts.items() if dest_lang and chosen and language.same_language(code, dest_lang)
              and not language.same_language(code, chosen)}
    present = language.best([code for code, n in theirs.items() if n >= json_languages.FULL * total], dest_lang)
    candidates = [c for c in candidates if c["path"] not in dropped]
    _mark_groups(candidates)
    return candidates, present


def _only_language(c, code):
    """Leaves in the candidate the texts of one language. If the file also has many texts outside its languages it is a
    data file, and the rules of data files apply to all of it; a few of them (a title, a note) stay as they are."""
    found, stat = c["found"], c["stats"]
    include = json_languages.patterns(found, code)
    known = {p for by_pattern in found.patterns.values() for p in by_pattern}
    beside = [p for p in adapter_webjson.suggest_schemas(stat)[0] if p not in known]
    c["language"] = code
    c["include"] = include + (beside if sum(stat[p]["readable"] for p in beside) >= STRINGS_THRESHOLD else [])
    c.pop("localization", None)
    if found.plain and len(c["include"]) == len(include):
        wanted = set(include)
        texts = [v for by_pattern in found.patterns.values() for p, values in by_pattern.items() if p in wanted
                 for v in values if adapter_gamemaker.localization_text(v)]
        c["localization"], c["localization_patterns"] = True, include
        c["readable_strings"], c["chars"] = len(texts), sum(map(len, texts))
    else:
        c["readable_strings"] = sum(stat[p]["readable"] for p in c["include"])
        c["chars"] = sum(stat[p]["chars"] for p in c["include"])


def _mark_groups(candidates):
    """c["group"] = (texts, characters) of all the files that go with this one: those of the same folder made in the
    same way, or of the same language."""
    folders, groups = {}, {}
    for c in candidates:
        c.pop("group", None)
        if (c.get("format") or c.get("ink")) and not c.get("together"):
            continue
        if c.get("localization") and _in_path(c) or c.get("together"):
            groups.setdefault(_language_folder(c), []).append(c)
        elif not _ALONE.search(c["path"]):
            folders.setdefault((os.path.dirname(c["path"]), bool(c.get("fields"))), []).append(c)
    for (_, with_languages), files in folders.items():
        made = []  # [(fields, last keys, files)]
        for c in files:
            fields = set(adapter_webjson.suggest_schemas(c["stats"])[0])
            keys = {adapter_webjson.last_key(p) for p in fields}
            for one, other, same in made:
                if with_languages or _alike(fields, one) or _alike(keys, other):
                    same.append(c)
                    break
            else:
                if len(made) < MAX_KINDS:
                    made.append((fields, keys, [c]))
        groups.update({(files[0]["path"], n): same for n, (_, _, same) in enumerate(made)
                       if with_languages or _sentences(same) >= SENTENCES * sum(c["readable_strings"] for c in same)})
    for files in groups.values():
        _keep_names([c for c in files if "looked_up" in c and not c.get("localization")])
        total = sum(c["readable_strings"] for c in files), sum(c["chars"] for c in files)
        for c in files:
            c["group"] = total


def _keep_names(files):
    """c["keep"] = the texts that are also names for the game, which looks them up: a key or an id in one of these
    files, or the name of one of them ("rooms/Old Mill.json"). For web games see web_names.protect."""
    names = set().union(*[c["looked_up"][0] for c in files])
    stems = {web_names.plain(os.path.splitext(os.path.basename(c["path"]))[0]) for c in files}
    for c in files:
        c["keep"] = sorted(t for t in c["looked_up"][1] if t in names or web_names.plain(t) in stems)


def _alike(one, other):
    return len(one & other) >= SAME_FIELDS * len(one | other) and bool(one)


def _sentences(candidates):
    """How many sentences the JSON files have (see adapter_webjson.is_sentence)."""
    return sum(s["sentences"] for c in candidates if c["stats"]
               for s in map(c["stats"].get, adapter_webjson.suggest_schemas(c["stats"])[0]))


def many_left_out(candidates):
    """True if the files with little text (see above_threshold) have a part of the game's sentences that is seen."""
    out = _sentences([c for c in candidates if not above_threshold(c) and not _ALONE.search(c["path"])])
    return out >= MANY_LEFT_OUT and out >= VISIBLE_SHARE * (out + _sentences(filter(above_threshold, candidates)))


def scan_folder(folder, log=print, engine_files=None, names=None):
    """Returns (candidates, others).

    candidates: [{"path": rel, "readable_strings": n, "chars": c, "stats": {...}}], plus
    "localization" for {key: text} files and "format": "csv" for tables with one column per language.
    The skipped files (too large, unreadable JSON, engine project data) go to the log with how many they are.
    engine_files: list that receives the paths of the engine project data files (see engine_data).
    names: set that receives the names written in the JSON data (see web_names), except those of the language files.
    """
    candidates, others, large, unreadable, engines, named, pairs = [], {}, [], [], {}, {}, {}
    for path in _game_files(folder):
        interruption.check()
        rel = os.path.relpath(path, folder).replace(os.sep, "/")
        extension = os.path.splitext(path)[1].lower()
        if extension == ".json":
            try:
                size = os.path.getsize(path)
                if size > MAX_JSON_SIZE:
                    large.append("%s (%d MB)" % (rel, size // (1024 * 1024)))
                    continue
                # (the original, also of a file already translated)
                f = adapter_gamemaker.read_original(path, adapter_webjson.JSONFile)
            except (OSError, ValueError, UnicodeDecodeError):
                unreadable.append(rel)
                continue
            engine = engine_data(f.data)
            if engine:
                engines.setdefault(engine, []).append(rel)
                if engine_files is not None:
                    engine_files.append(rel)
                continue
            c = _json_candidate(rel, f.data)
            if names is not None and not c.get("ink"):
                named[rel] = web_names.in_data(f.data)
                if c.get("only_texts") and web_names.names_its_objects(f.data):
                    c["table"], c["names_inside"] = False, True
            elif not c.get("ink") and not above_threshold(c):
                c["looked_up"] = web_names.in_data(f.data), {
                    v for _, _, v in adapter_webjson.leaves(f.data) if is_readable_text(v)}
            if c["readable_strings"] or c.get("localization_texts", [0])[0] or "found" in c:
                candidates.append(c)
        elif extension in adapter_csv.EXTENSIONS:
            if os.path.exists(path + ".import"):  # Godot source: the game uses the compiled file
                continue
            f = adapter_csv.table(adapter_gamemaker.read_original(path, lambda x: x))
            if f:
                candidates.append(_csv_candidate(rel, f))
            else:
                others.setdefault(OTHER_FORMATS[extension], []).append(rel)
        elif _pairs_family(rel):
            pairs[rel] = _pairs_family(rel)
        elif OTHER_FORMATS.get(extension):
            others.setdefault(OTHER_FORMATS[extension], []).append(rel)
    found, left_out = _pairs_candidates(folder, pairs)
    candidates += found
    for rel in left_out:
        others.setdefault("XML" if rel.lower().endswith(".xml") else "text", []).append(rel)
    _mark_localization(candidates)
    _mark_languages(candidates)
    if names is not None:
        tables = {c["path"] for c in candidates if c.get("localization")}
        names.update(*[found for rel, found in named.items() if rel not in tables])
    candidates = [c for c in candidates if c["readable_strings"] or c.get("fields")]
    _mark_groups(candidates)
    candidates.sort(key=lambda c: -c["chars"])
    if large:
        log("  ! %d JSON files too large, not read (over %d MB): %s" % (
            len(large), MAX_JSON_SIZE // (1024 * 1024), ", ".join(large[:3])))
    if unreadable:
        log("  ! %d .json files not read because they are not valid JSON: %s" % (
            len(unreadable), ", ".join(unreadable[:3])))
    for engine, paths in sorted(engines.items()):
        log("  Project data of %s, not translated (names that the game looks up, not texts): %s" % (
            engine, ", ".join(paths[:3])))
    return candidates, others


def above_threshold(c):
    """True if the candidate has enough texts to enter the game profile. A CSV table with one column per language
    always enters (it is surely a translation table: see adapter_csv.CSVFile.table), and so does a story written in
    ink; for localization files the number of texts is enough (one-word labels are short). The files of a group (see
    _mark_groups) count together."""
    if c.get("format") == "csv" or c.get("ink"):
        return True
    if c.get("reference"):
        return False
    strings, chars = c.get("group") or (c["readable_strings"], c["chars"])
    if c.get("fields"):
        return strings >= adapter_csv.MIN_TEXTS
    if c.get("localization") and _in_path(c) and not c["table"]:  # (there in other languages, with the same keys)
        return True
    if c.get("localization") or c.get("format") == "lines":
        return strings >= STRINGS_THRESHOLD
    return chars >= CHARS_THRESHOLD and strings >= STRINGS_THRESHOLD


def create_profile(name, folder, candidates, origin, dest_lang, backend, web_roots=(), engine=None, log=None):
    """Game profile with the files above the threshold and the proposed schemas (can be edited by hand).

    web_roots: index.html of web games (relative paths): they become 'web-ui' entries for the menus.
    engine: the detected engine ('GameMaker', 'XNA'...): for GameMaker and XNA the translations adapt to the characters
    of the game's fonts (profile["game_engine"]; GameMaker is also profile["engine"]).
    log: to write which files with few texts are left out.
    """
    file, excluded = [], []
    candidates = [c for c in candidates if not c.get("reference")]
    if any(c.get("fields") and not c.get("language") for c in candidates):  # (from the command line)
        candidates = choose_language(candidates, origin, dest_lang, log)[0]
    for index in web_roots:
        file.append({"path": index, "format": "web-ui"})
    for c in candidates:
        if not above_threshold(c):
            excluded.append(c)
            continue
        if c.get("format") == "csv":
            file.append({"path": c["path"], "format": "csv", "column": c["column"], "localization": True})
            continue
        if c.get("format") == "lines":
            file.append({"path": c["path"], "format": "lines"})
            continue
        if c.get("ink"):
            file.append({"path": c["path"], "format": "json", "ink": True, "include": ["root"], "exclude": []})
            continue
        if c.get("localization"):
            file.append({"path": c["path"], "format": "json", "localization": True,
                         "include": c["localization_patterns"], "exclude": [],
                         **({"language": c["language"]} if c.get("language") else {})})
            continue
        if c.get("language"):
            file.append({"path": c["path"], "format": "json", "include": c["include"], "exclude": [],
                         "language": c["language"]})
            continue
        include, exclude = adapter_webjson.suggest_schemas(c["stats"])
        if not above_threshold(dict(c, group=None)):
            names = {p for p in include if not c["stats"][p]["sentences"]
                     and _REFERENCES.search(adapter_webjson.last_key(p))}
            include, exclude = [p for p in include if p not in names], exclude + sorted(names)
        file.append({
            "path": c["path"],
            "format": "json",
            "include": include,
            "exclude": exclude,
            **({"names_inside": True} if c.get("names_inside") else {}),
            **({"keep": c["keep"]} if c.get("keep") else {}),
        })
    if log and excluded:
        log("  %d files with little text not included (fewer than %d texts or %d characters): %s" % (
            len(excluded), STRINGS_THRESHOLD, CHARS_THRESHOLD, ", ".join(
                "%s (%d texts, %d characters)" % (c["path"], c["readable_strings"], c["chars"])
                for c in excluded[:3])))
    profile = {
        "name": name,
        "game_folder": os.path.abspath(folder).replace(os.sep, "/"),
        "source_language": origin,
        "target_language": dest_lang,
        "backend": backend,
        "file": file,
        "_note": "Move the patterns between 'include' and 'exclude' to decide what to translate. Values that don't "
                 "appear to be text (id, file, colors...) are ignored anyway.",
    }
    font = FONT_ENGINES.get(engine)
    if font:
        profile["game_engine"] = font
        if font == "gamemaker":
            profile["engine"] = "gamemaker"
    return profile


def print_summary(candidates, others, log=print, detail=None):
    if not candidates:
        log("No readable text file found.")
    else:
        log("Files with readable text (first 15):")
        for c in candidates[:15]:
            marker = "*" if above_threshold(c) else " "
            kind = " (CSV table, column %s)" % c["column"] if c.get("format") == "csv" else \
                " (language file)" if c.get("localization") or c.get("format") == "lines" else ""
            log("  %s %7d characters %5d strings  %s%s" % (marker, c["chars"], c["readable_strings"],
                                                            c["path"], kind))
        log("  (* = included in profile)")
        if len(candidates) > 15:
            log("  ... and %d more files (%d included in the profile)" % (
                len(candidates) - 15, sum(1 for c in candidates[15:] if above_threshold(c))))
    for fmt, items in sorted(others.items()):
        log("Other text files (%s, not read here): %d, for example, %s" % (fmt, len(items), items[0]))
    if detail:
        for c in candidates:
            if c["path"] != detail:
                continue
            log("Patterns in %s:" % detail)
            for pattern, s in sorted(c["stats"].items(), key=lambda x: -x[1]["chars"]):
                if s["readable"]:
                    log("  %6d chars %4d/%-4d %s" % (s["chars"], s["readable"], s["strings"], pattern))
                    for e in s["examples"][:2]:
                        log("              > %s" % e)


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp_file = path + ".tmp"
    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(temp_file, path)
