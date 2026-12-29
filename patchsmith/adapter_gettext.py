"""Gettext adapter: games that keep their translations in catalogues, one for each language, next to the executable
(Python and SDL games, many free ones: locale/fr/LC_MESSAGES/game.mo, po/fr.po, lang/fr/menu.po...).

Two catalogues are written, in the same form as the game's (see gettext_files):
- a new one for the target language, in its own folder: the game finds it if it lists the folders, follows the language
  of Windows, or already has that language in its menu;
- one in the place of the original language (en), for the games whose menu only has the languages that the developers
  foresaw: with the original language selected the texts appear translated. If the game has a catalogue there, it is
  replaced with a backup (project.create_backup); if it has none, the file is new.
The catalogues of the other languages are only read. The files added are listed with their fingerprint in
patchsmith-gettext.json, with that of the catalogues that were read (to notice an update of the game).

What is translated: the msgids, that are usually the texts in the original language; if they are keys (menu.start), or
if the game has its own catalogue of the original language, the texts of that catalogue.
"""
import collections
import datetime
import hashlib
import json
import os
import re

from . import adapter_gamemaker, gettext_files, language, legacy
from .adapter_webjson import MARKER, write_atomic
from .gettext_files import Catalogue, Entry, GettextError

MANIFEST = "patchsmith-gettext.json"
MIN_TEXTS = 10
MAX_CATALOGUE = 64 * 1024 * 1024
_TYPE_WORDS = "text/plain; charset="
# folders of the libraries that come with a game, and catalogues of theirs: not texts of the game
_LIBRARY_FOLDER_WORDS = set("""site-packages dist-packages node_modules __pycache__ .git _commonredist redist
    redistributables tcl tcl8 tk tk8 tcl8.6 tk8.6 qt qt5 qt6 pyqt5 pyqt6 pyside2 pyside6 qtwebengine_locales gtk
    gtk-3.0 gtk-4.0 mono wine proton steam_settings docs doc examples lib2to3 msys mingw""".split())
_LIBRARY_DOMAIN_WORDS = re.compile(
    r"^(?:gtk\d*|gtk\d+-properties|gtk-?engines.*|gdk-pixbuf|glib\d*|glib-?networking|gio.*|atk\d*|at-spi2.*|pango|"
    r"gsettings.*|gstreamer.*|gst-.*|gst\w*-1\.0|gettext.*|libc|iso_?\d.*|iso-codes|wxstd.*|wxwidgets.*|libiconv|bfd|"
    r"binutils|gcc|cpplib|gdb|glade.*|gnutls\d*|libgnutls|p11-kit|e2fsprogs|xz|sdl2?_.*|django(?:js)?|babel|"
    r"argparse|optparse|click|setuptools|pip|python\d*|messages-django|humanize|wtforms|flask.*|sphinx.*|qt\w*_.*|"
    r"colorama|gnupg2?|libgpg-error|json-glib-.*|webkit.*|gtksourceview.*|vte.*|shared-mime-info|poppler.*|"
    r"libexif.*|libsoup.*|bash|make|tar|sed|grep|wget|aspell|hunspell|enchant)$", re.I)
_LAUNCHER = re.compile(r"launcher|installer|uninstall|updater|setup", re.I)
_CODE = re.compile(r"([a-z]{2,3})(?:[_-]([A-Za-z]{4}))?(?:[_-]([A-Za-z]{2}|\d{3}))?(?:\.[\w-]+)?(?:@\w+)?")
# languages that are not in language.NAMES, to tell a language folder (ca, sr) from another one (gui, res)
_OTHER_CODE_WORDS = set("""af am an ast az be bg bn br bs ca co cy dv eo et eu fa fil fo fy ga gd gl gu ha hr ht hy ia io
    is jv ka kk km kn ku ky la lb lo lt lv mg mi mk ml mn mr ms mt my nb nds ne nn oc or os pa ps qu ro sa sc se si sk
    sl so sq sr sw ta te tg tk tl tt ug ur uz wa wo xh yi yo zu eng fra fre deu ger ita spa por rus jpn kor zho pol tur
    chs cht""".split())
_REGIONS = {"en": "US", "ja": "JP", "ko": "KR", "zh-CN": "CN", "zh-TW": "TW", "sv": "SE", "da": "DK", "cs": "CZ",
            "el": "GR", "uk": "UA", "ar": "SA", "he": "IL", "vi": "VN", "hi": "IN", "pt": "PT", "no": "NO",
            "es-419": "MX"}
_KEY = re.compile(r"^(?:[a-z0-9]+(?:[_.:/-]+[A-Za-z0-9]+)+|[A-Z0-9]+(?:[_.:/-]+[A-Z0-9]+)+|[A-Za-z]+(?:[._:]\w+)+|"
                  r"[a-z]+(?:[A-Z][a-z0-9]*)+|#?\d+)$")


class Group:
    """The catalogues of the same texts in the languages of the game. pattern: their path, with {L} in place of the
    language ("locale/{L}/LC_MESSAGES/game.mo"); files: {code as the game writes it: relative path}."""

    def __init__(self, folder, pattern, files):
        self.folder, self.pattern, self.files = folder, pattern, files
        self.compiled = pattern.lower().endswith(".mo")
        self._read = {}

    def path(self, code):
        return os.path.join(self.folder, *self.pattern.replace("{L}", code).split("/"))

    def catalogue(self, code):
        """The catalogue of a language as the game made it (from the backup, if PatchSmith replaced it), or None."""
        if code not in self._read:
            try:
                self._read[code] = adapter_gamemaker.read_original(self.path(code), _read)
            except (OSError, ValueError):
                self._read[code] = None
        return self._read[code]

    def languages(self):
        """The codes of the languages that the game has on its own, without PatchSmith's catalogues."""
        return [c for c in sorted(self.files) if self.catalogue(c) and not self.catalogue(c).ours]

    def messages(self):
        """{(context, msgid): Entry} of all the languages: a compiled catalogue only has the messages translated into
        its language."""
        output = {}
        for code in sorted(self.languages(), key=lambda c: (language.comparison_key(c) != "en", c)):
            for e in self.catalogue(code).entries:
                if e.key not in output or output[e.key].plural is None and e.plural is not None:
                    output[e.key] = e
        return output


def _read(path):
    if os.path.getsize(path) > MAX_CATALOGUE:
        raise GettextError("the catalogue is too large")
    with open(path, "rb") as f:
        return gettext_files.read(f.read(), os.path.basename(path).split(MARKER)[0])


def language_code(word):
    """The language (a code that the rest of PatchSmith knows, "pt-BR") of the name of a folder or file (pt_BR,
    zh_Hans, de_DE@euro, french), or None."""
    m = _CODE.fullmatch(word.lower() if word.isupper() else word)
    if not m:
        return adapter_gamemaker._code_of(word.lower())
    base = m.group(1)
    known = {c.split("-")[0] for c in language.NAMES}
    if base not in known and base not in _OTHER_CODE_WORDS:
        return adapter_gamemaker._code_of(word.lower())
    code = "-".join(x for x in (base, m.group(2), m.group(3)) if x)
    three = {"chs": "zh-CN", "cht": "zh-TW", "zho": "zh", "nb": "no", "nn": "no"}.get(base)
    return three or (adapter_gamemaker._short_code(base) or code if len(base) == 3 else code)


def _pattern(rel):
    """(path with {L} in place of the language, language as the game writes it) of a catalogue, or None."""
    parts = rel.split("/")
    stem, extension = parts[-1].rsplit(".", 1)
    folder = -3 if len(parts) > 2 and parts[-2].upper() == "LC_MESSAGES" else -2
    if len(parts) >= -folder and language_code(parts[folder]):
        code = parts[folder]
        parts[folder] = "{L}"
        if stem == code:  # lang/fr/fr.po
            parts[-1] = "{L}." + extension
        return "/".join(parts), code
    if language_code(stem):
        return "/".join(parts[:-1] + ["{L}." + extension]), stem
    for separator in ".-_":  # game.fr.po, game_pt_BR.po, fr.game.po
        pieces = stem.split(separator)
        for size in (2, 1):
            code = separator.join(pieces[-size:])
            if len(pieces) > size and language_code(code) and (size == 1 or len(pieces[-1]) in (2, 4)):
                return "/".join(parts[:-1] + [separator.join(pieces[:-size]) + separator + "{L}." + extension]), code
        if len(pieces) > 1 and language_code(pieces[0]):
            return "/".join(parts[:-1] + ["{L}" + stem[len(pieces[0]):] + "." + extension]), pieces[0]
    return None


def _domain(pattern):
    """The name of the catalogue ("game"), or "" if it only has the language."""
    return re.sub(r"[._-]*\{L\}[._-]*", "", pattern.split("/")[-1].rsplit(".", 1)[0])


def _of_a_library(pattern):
    parts = pattern.split("/")
    folders = {p.lower() for p in parts[:-1]}
    return bool(folders & _LIBRARY_FOLDER_WORDS or _LIBRARY_DOMAIN_WORDS.match(_domain(pattern))
                or any(re.match(r"(?:python|gtk|qt|pygame|kivy|wx)[\d._-]*$", p) for p in folders)
                or _LAUNCHER.search(pattern))


def find_groups(folder, patterns=None):
    """[Group] of the game's catalogues; those of the libraries and of the launchers are left out. patterns: only these
    (of a game already in the profile): the rest of the folder is not looked at."""
    roots = {os.path.join(folder, *p.split("{L}")[0].split("/")[:-1]) for p in patterns} if patterns else {folder}
    found = {}
    for root in sorted(roots):
        for d, folders, files in os.walk(root):
            folders[:] = sorted(f for f in folders if f.lower() not in _LIBRARY_FOLDER_WORDS)
            for f in sorted(files):
                if not f.lower().endswith((".mo", ".po")) or MARKER in f:
                    continue
                rel = os.path.relpath(os.path.join(d, f), folder).replace(os.sep, "/")
                pattern = _pattern(rel)
                if pattern and (pattern[0] in patterns if patterns else not _of_a_library(pattern[0])):
                    found.setdefault(pattern[0], {})[pattern[1]] = rel
    for pattern in [p for p in found if p.lower().endswith(".po")]:  # the game reads the compiled ones, next to them
        if pattern[:-3] + ".mo" in found:
            del found[pattern]
    return [g for g in (Group(folder, p, files) for p, files in sorted(found.items())) if g.languages()]


# --- what is translated -----------------------------------------------------------------------------------------------

def are_keys(ids):
    """True if the msgids are names for the code (menu.start) and not texts."""
    words = [i for i in ids if re.search(r"[^\W\d_]", i)]
    return bool(words) and sum(bool(_KEY.match(i)) for i in words) > 0.6 * len(words)


# messages: {(context, msgid): Entry}; texts: {(context, msgid): [singular, plural or None]} in the original language;
# source: the code of the catalogue of the original language, or None
Source = collections.namedtuple("Source", "messages texts source language")


def source_of(group, origin=language.AUTO):
    """The Source of a group. None if its msgids are keys and the game has no catalogue in the original language."""
    messages, codes = group.messages(), group.languages()
    known = {language_code(c): c for c in codes}
    code = language.best(known, "en" if origin in (None, language.AUTO) else origin)
    catalogue = {e.key: e for e in group.catalogue(known[code]).entries if e.translated} if code else {}
    if not catalogue and are_keys([i for _, i in messages]):
        return None
    texts, keys = {}, bool(catalogue) and are_keys([i for _, i in messages])
    for key, e in messages.items():
        own = catalogue.get(key)
        if keys and not own:  # (the name of a text that the game does not have in the original language)
            continue
        one = own.strings[0] if own else e.id
        more = None if e.plural is None else own.strings[-1] if own and len(own.strings) > 1 else e.plural
        texts[key] = [one, more]
    detected, reason = language.detect([t for pair in texts.values() for t in pair if t])
    if code is None:
        code_language = origin if origin not in (None, language.AUTO) and "words" in reason else detected
    else:
        code_language = code if code in language.NAMES else language.best(language.NAMES, code) or code
    return Source({k: messages[k] for k in texts}, texts, known.get(code), code_language)


def own_names(group):
    """The messages with the name of the language itself ("Français" in the French catalogue): the translation is the
    name of the target language, not a translation."""
    votes, codes = {}, [(c, language.endonym(language_code(c))) for c in group.languages()]
    codes = [(c, name) for c, name in codes if name]
    for code, name in codes:
        for e in group.catalogue(code).entries:
            if e.plural is None and e.strings[0].strip().casefold() == name.casefold():
                votes[e.key] = votes.get(e.key, 0) + 1
    return {key for key, n in votes.items() if n >= 2 and n >= len(codes) - 1}


def official(group, dest_lang):
    """(the code of the game's own catalogue in the target language, the share of the texts that it translates), or
    (None, 0)."""
    known = {language_code(c): c for c in group.languages()}
    code = language.best(known, dest_lang)
    if code is None:
        return None, 0
    done = {e.key for e in group.catalogue(known[code]).entries if e.translated}
    return known[code], len(done) / max(len(group.messages()), 1)


def texts_of(found):
    """The texts to translate of the groups (found: [(Group, Source)]), each one once."""
    output = {}
    for group, source in found:
        skipped = own_names(group)
        for key, pair in source.texts.items():
            if key not in skipped:
                output.update((t, True) for t in pair if t and re.search(r"[^\W\d_]", t))
    return list(output)


def contexts_of(found, dest_lang):
    """{text: context} for the translator: the game's own translations of the text, at most 3 languages."""
    output = {}
    for group, source in found:
        known = {language_code(c): c for c in group.languages()}
        codes = [c for c in ("fr", "de", "es", "pl", "ru", "pt", "tr", "it") if c in known
                 and not language.same_language(c, dest_lang) and known[c] != source.source][:3]
        others = {c: {e.key: e.strings[0] for e in group.catalogue(known[c]).entries if e.translated} for c in codes}
        for key, (one, _more) in source.texts.items():
            if one not in output:
                output[one] = {"key": key[1] if key[1] != one and _KEY.match(key[1]) else key[0] or "", "space": None,
                               "references": {c: t[key] for c, t in others.items() if t.get(key)}}
    return output


# --- the catalogues to write ------------------------------------------------------------------------------------------

def new_code(group, dest_lang):
    """The code of the target language, written as the game writes the others: it, it_IT, it-IT, italian."""
    codes = group.languages()
    names = [c for c in codes if adapter_gamemaker._code_of(c.lower())]
    if len(names) == len(codes):
        name = language.NAMES[dest_lang].split()[-1] if dest_lang in language.NAMES else dest_lang
        return name if names[0][0].isupper() else name.lower()
    base, _, region = dest_lang.partition("-")
    if all(re.fullmatch(r"[A-Za-z]{3}", c) for c in codes):
        base = next((c for c in sorted(adapter_gamemaker.LANGUAGE_CODES.get(base, ())) if len(c) == 3), base)
        return base.upper() if codes[0].isupper() else base
    region = region if dest_lang != "es-419" else ""
    separator = "-" if any("-" in c for c in codes) else "_"
    with_region = [c for c in codes if re.fullmatch(r"[a-z]{2,3}[_-][A-Za-z]{2}", c)]
    if len(with_region) == len(codes) and not region:
        region = _REGIONS.get(dest_lang, base.upper())
    if region and with_region and all(c.islower() for c in with_region):
        region = region.lower()
    code = base + separator + region if region else base
    return code.upper() if all(c.isupper() for c in codes) else code


def source_code(group, source):
    """The code of the catalogue that takes the place of the original language."""
    return source.source or new_code(group, source.language)


def catalogue_for(group, source, translations, dest_lang, kept=None):
    """(Catalogue in the target language, how many texts are translated). kept: the game's own translations, that stay
    as they are ({key: Entry})."""
    names, name, count, entries = own_names(group), language.endonym(dest_lang), 0, []
    forms = len(gettext_files.plural_strings("", "", dest_lang))
    for key, e in source.messages.items():
        one, more = source.texts[key]
        if kept and key in kept and (e.plural is None or len(kept[key].strings) == forms):
            entries.append(kept[key])
            continue
        if key in names and name:
            strings = [name]
        elif e.plural is None:
            strings = [translations.get(one) or one]
        else:
            singular, plural = translations.get(one), translations.get(more)
            strings = gettext_files.plural_strings(singular, plural, dest_lang) if singular and plural else \
                gettext_files.plural_strings(one, more, dest_lang)
        count += strings[0] not in (one, more)
        if not all(strings):  # (an empty text would be taken for one that is not translated)
            continue
        entries.append(Entry(e.id, strings, e.plural, e.context))
    model = group.catalogue(source.source or group.languages()[0])
    header = {k: v for k, v in model.header.items() if k in ("Project-Id-Version", "MIME-Version", "X-Domain")}
    header.setdefault("MIME-Version", "1.0")
    charset = model.charset if "charset" in model.header.get("Content-Type", "") else "utf-8"
    try:
        "".join(s for e in entries for s in [e.id, e.plural or "", e.context or ""] + e.strings).encode(charset)
    except (UnicodeEncodeError, LookupError):
        charset = "utf-8"
    header.update({"Language": dest_lang.replace("-", "_"), "Content-Type": _TYPE_WORDS + charset.upper(),
                   "Content-Transfer-Encoding": "8bit", "Plural-Forms": gettext_files.plural_forms(dest_lang),
                   "X-Generator": gettext_files.GENERATOR})
    return Catalogue(entries, header, charset), count


# --- installation -----------------------------------------------------------------------------------------------------

def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_manifest(folder):
    try:
        with open(os.path.join(folder, MANIFEST), encoding="utf-8") as f:
            m = legacy.load(f)
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) and m.get("patchsmith") else None


def manifest_present(folder):
    return os.path.exists(os.path.join(folder, MANIFEST))


def _path(folder, rel):
    """The path of a file of the manifest, only if it is a catalogue inside the game's folder: a manifest changed by
    hand must not make PatchSmith touch anything else."""
    parts = rel.split("/") if isinstance(rel, str) else []
    if not parts or any(p in ("", ".", "..") or ":" in p or "\\" in p for p in parts) or \
            not rel.lower().endswith((".mo", ".po")):
        return None
    return os.path.join(folder, *parts)


def _files(manifest):
    files = (manifest or {}).get("file")
    return {k: v for k, v in files.items() if isinstance(v, str)} if isinstance(files, dict) else {}


def _original_path(path):
    """The game's own catalogue: the backup, if PatchSmith replaced it."""
    from .project import BACKUP_SUFFIX
    return path + BACKUP_SUFFIX if os.path.exists(path + BACKUP_SUFFIX) else path


def _same_catalogue(path):
    """True if the file is one of PatchSmith's catalogues (it says so in its header)."""
    try:
        return _read(path).ours
    except (OSError, ValueError):
        return False


_ENTRY = {"format": "gettext"}  # (for Project: how to read a catalogue)


def refresh(project):
    """Before reading the catalogues again: those of the game that were replaced, and that an update of the game has
    changed since, become the new originals. Also those that "Restore originals" left there with their old backup: the
    manifest is no longer there to list them."""
    folder = project.profile["game_folder"]
    for group in find_groups(folder, project.profile["gettext"]["patterns"]):
        for code in group.files:
            project._original(group.path(code), entry=_ENTRY)


def install(project, found, translations, dest_lang, translate_anyway=False, log=print):
    """Writes the catalogues of the groups (found: [(Group, Source)]): that of the target language and the one in the
    place of the original language. project: for the backup of the game's own catalogues that are replaced. Returns
    {"texts": how many, "code": the new language as the game writes it, "source": the original one}."""
    folder = project.profile["game_folder"]
    contents, count, codes = {}, 0, None
    for group, source in found:  # everything is ready, and read back, before the first file is written
        own, _share = official(group, dest_lang)
        kept = None
        if own and not translate_anyway:  # a translation of the game that was left halfway: it is completed
            kept = {e.key: e for e in group.catalogue(own).entries if e.translated}
        catalogue, n = catalogue_for(group, source, translations, dest_lang, kept)
        data = gettext_files.write(catalogue, group.compiled)
        pair = own or new_code(group, dest_lang), source_code(group, source)
        for code in dict.fromkeys(pair):
            contents[group.pattern.replace("{L}", code)] = data
        count, codes = count + n, codes or pair
    manifest = read_manifest(folder) or {"patchsmith": True, "version": 1, "file": {}}
    before = _files(manifest)
    replaced = [rel for rel in contents if os.path.exists(_path(folder, rel)) and rel not in before
                and not _same_catalogue(_original_path(_path(folder, rel)))]
    # the new catalogue became the game's own with an update: it stays, and it is replaced with a backup
    for rel in [r for r in contents if r in before and r not in replaced]:
        p = _path(folder, rel)
        if os.path.exists(p) and _sha256(p) != before[rel] and not _same_catalogue(p):
            replaced.append(rel)
            before.pop(rel)
    added = {rel: hashlib.sha256(data).hexdigest() for rel, data in contents.items() if rel not in replaced}
    manifest.update(date=datetime.datetime.now().isoformat(timespec="seconds"), language=dest_lang,
                    replaced=replaced,
                    sources={g.files[c]: _sha256(_original_path(g.path(c))) for g, _ in found for c in g.languages()})
    folders = manifest.get("folders") if isinstance(manifest.get("folders"), list) else []
    for rel in added:  # the folders that are not there yet: "Restore originals" removes them if they stay empty
        parts = rel.split("/")[:-1]
        folders += [d for d in ("/".join(parts[:n + 1]) for n in range(len(parts)))
                    if d not in folders and not os.path.isdir(os.path.join(folder, *d.split("/")))]
    manifest["folders"] = folders
    # first the list of what will be there: a write stopped halfway can still be removed
    write_atomic(os.path.join(folder, MANIFEST), json.dumps(
        dict(manifest, file=dict(before, **added), in_progress=True), indent=2).encode())
    for rel, data in contents.items():
        path = _path(folder, rel)
        if rel in replaced:
            project._prepare_write(path, data)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_atomic(path, data)
    for rel in before:  # catalogues of a previous translation (another language) that are no longer needed
        if rel not in contents:
            _remove(folder, rel, None, log)
    _remove_folders(folder, manifest)  # (a game that lists the folders would offer that language, without its texts)
    manifest["file"] = added
    manifest.pop("in_progress", None)
    write_atomic(os.path.join(folder, MANIFEST), json.dumps(manifest, indent=2).encode())
    log("  Catalogues written: %s (texts: %d)" % (", ".join(sorted(contents)), count))
    return {"texts": count, "code": codes[0], "source": codes[1]}


def _remove(folder, rel, fingerprint, log):
    """Removes one of the added catalogues; it stays if it was changed afterwards. fingerprint None: any content that is
    PatchSmith's."""
    path = _path(folder, rel)
    if path is None or not os.path.exists(path):
        return
    if _sha256(path) != fingerprint and not (fingerprint is None and _same_catalogue(path)):
        log("  ! %s has been changed after the translation: I'm leaving it as is" % rel)
        return
    os.remove(path)


def _remove_folders(folder, manifest):
    """Removes the folders added by PatchSmith that are now empty."""
    folders = manifest.get("folders") if isinstance(manifest.get("folders"), list) else []
    for rel in sorted(folders, key=lambda d: -str(d).count("/")):  # (the innermost first)
        parts = rel.split("/") if isinstance(rel, str) else [""]
        path = os.path.join(folder, *parts)
        if all(p not in ("", ".", "..") and ":" not in p and "\\" not in p for p in parts) and \
                os.path.isdir(path) and not os.listdir(path):
            os.rmdir(path)


def uninstall(folder, log=print):
    """Removes the catalogues that PatchSmith added, with the folders that stay empty. Those of the game that were
    replaced go back with the other files that have a backup (project.restore_file)."""
    manifest = read_manifest(folder)
    if manifest is None:
        return False
    for rel, fingerprint in _files(manifest).items():
        _remove(folder, rel, None if manifest.get("in_progress") else fingerprint, log)
    _remove_folders(folder, manifest)
    os.remove(os.path.join(folder, MANIFEST))
    log("  The catalogues added by PatchSmith have been removed")
    return True


def missing_files(folder, manifest):
    """The catalogues of the translation that are no longer in the game: removed, or put back as they were (an update,
    a check of the files by Steam)."""
    from .project import read_info
    output = [rel for rel in _files(manifest) if _path(folder, rel) and not os.path.exists(_path(folder, rel))]
    for rel in manifest.get("replaced") or []:
        path = _path(folder, rel)
        info = read_info(path) if path and os.path.exists(path) else None
        if info and _sha256(path) == info["original_hash"]:
            output.append(rel)
    return output


def changed_sources(folder, manifest):
    """The game's catalogues that changed, or are gone, after the translation (an update of the game)."""
    from .project import read_info
    before, output = manifest.get("sources"), []
    for rel, fingerprint in before.items() if isinstance(before, dict) else ():
        path = _path(folder, rel)
        if path is None:
            continue
        info = read_info(path) or {}
        if not os.path.exists(path) or \
                _sha256(path) not in [fingerprint, info.get("original_hash")] + (info.get("written_hashes") or []):
            output.append(rel)
    return output
